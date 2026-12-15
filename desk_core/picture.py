"""What GitHub shows on a PR besides its conversation: its CI in one word, and whether it can merge
(a conflict, the merge queue, auto-merge). One GraphQL query reads it for every PR a tick reads, at a
point of GraphQL's own hourly 5,000, not the REST quota. It reports; what to do is not decided here."""
import json

from .gh import GhError, short_reason

FAILED = {"failure", "timed_out", "startup_failure", "stale", "error"}
# a run waiting for a maintainer to approve it (a fork PR's workflows): not a failure
AWAITING = "action_required"
CHECK_PAGES = 5  # pages of 100 checks read for one PR

CHECKS = """statusCheckRollup{contexts(first:100%s){pageInfo{hasNextPage endCursor} nodes{__typename
 ... on CheckRun{name status conclusion startedAt isRequired(pullRequestNumber:%d) checkSuite{workflowRun{event workflow{name}}}}
 ... on StatusContext{context state createdAt isRequired(pullRequestNumber:%d)}}}}"""
MERGE = """headRefOid mergeable mergeStateStatus reviewDecision isInMergeQueue autoMergeRequest{enabledAt}
 baseRef{refUpdateRule{requiredStatusCheckContexts}
  rules(first:50){nodes{parameters{... on RequiredStatusChecksParameters{requiredStatusChecks{context}}}}}}
 timelineItems(last:3,itemTypes:[ADDED_TO_MERGE_QUEUE_EVENT,REMOVED_FROM_MERGE_QUEUE_EVENT]){nodes{__typename
  ... on RemovedFromMergeQueueEvent{createdAt reason actor{login}}}}"""
SUITES = "checkSuites(first:100){nodes{status conclusion createdAt workflowRun{event workflow{name}}}}"


def query(prs):
    """The query for [(repo, number, cursor)]: all of it, or only the next checks of one with a cursor."""
    out = []
    for i, (repo, n, after) in enumerate(prs):
        owner, name = repo.split("/")
        checks = CHECKS % (f",after:{json.dumps(after)}" if after else "", n, n)
        out.append(f"p{i}:repository(owner:{json.dumps(owner)},name:{json.dumps(name)}){{pullRequest(number:{n}){{"
                   + ("" if after else MERGE) + f" commits(last:1){{nodes{{commit{{{'' if after else SUITES} {checks}}}}}}}}}}}")
    return "query{" + "\n".join(out) + "}"


def read(gh, prs):
    """The pictures of [(repo, number)]: ({(repo, number): picture}, why the read failed or None)."""
    raw, want, why = {}, [(repo, n, None) for repo, n in prs], None
    for _ in range(CHECK_PAGES):
        if not want:
            break
        try:
            data = gh.graphql(query(want))
        except GhError as e:
            why = short_reason(e)
            for repo, n, _after in want:  # half its checks would be a wrong word
                raw.pop((repo, n), None)
            break
        more = []
        for i, (repo, n, _after) in enumerate(want):
            pr = (data.get(f"p{i}") or {}).get("pullRequest")
            if not pr:
                continue
            commit = ((nodes(pr.get("commits")) or [{}])[0]).get("commit") or {}
            got = (commit.get("statusCheckRollup") or {}).get("contexts") or {}
            x = raw.setdefault((repo, n), {"pr": pr, "suites": nodes(commit.get("checkSuites")), "checks": []})
            x["checks"] += nodes(got)
            if (got.get("pageInfo") or {}).get("hasNextPage"):
                more.append((repo, n, got["pageInfo"]["endCursor"]))
        want = more
    return {k: picture(**x) for k, x in raw.items()}, why


def nodes(conn):
    return [x for x in (conn or {}).get("nodes") or [] if x]


def workflow(run):
    run = run or {}
    return (run.get("workflow") or {}).get("name") or "", run.get("event") or ""


def picture(pr, suites, checks):
    base = pr.get("baseRef") or {}
    required = set((base.get("refUpdateRule") or {}).get("requiredStatusCheckContexts") or [])
    for rule in nodes(base.get("rules")):
        required |= {c["context"] for c in (rule.get("parameters") or {}).get("requiredStatusChecks") or []}
    queue = nodes(pr.get("timelineItems"))
    last = queue[-1] if queue else {}
    left = None
    if last.get("__typename") == "RemovedFromMergeQueueEvent" and last.get("reason") != "merged":
        left = {"at": last.get("createdAt") or "", "by": (last.get("actor") or {}).get("login") or "",
                "why": str(last.get("reason") or "").replace("_", " ")}
    return {"head": pr.get("headRefOid") or "", **ci(checks, suites, required),
            # None while GitHub works it out
            "conflict": {"CONFLICTING": True, "MERGEABLE": False}.get(pr.get("mergeable")),
            "merge": str(pr.get("mergeStateStatus") or "").lower(), "review": str(pr.get("reviewDecision") or "").lower(),
            "queued": bool(pr.get("isInMergeQueue")), "left": left, "auto": bool(pr.get("autoMergeRequest"))}


def ci(checks, suites, required):
    """The head's checks in one word, and the names behind it: {ci, failed, optional}.

    Only the latest run of a check counts: an older one, cancelled or failed, was superseded. When the
    branch rules require checks, those alone make the word and `optional` names the others that
    failed. A fork's held workflow has no check runs at all, only a suite that says action_required;
    it makes the word "approval" while a required check has not reported and nothing is running that may
    yet report it, since a held workflow that nothing requires can stay held for good on a PR that merges."""
    latest = {}
    for c in checks:
        run = c.get("__typename") != "StatusContext"
        state = str((c.get("conclusion") if c.get("status") == "COMPLETED" else "pending") if run else c.get("state")).lower()
        # a run that has not started is the newest there is
        at = c.get("startedAt" if run else "createdAt") or ("" if state != "pending" else "~")
        name = (c.get("name") if run else c.get("context")) or "a check"
        key = (*workflow((c.get("checkSuite") or {}).get("workflowRun")), name)
        if key not in latest or at >= latest[key][0]:
            latest[key] = (at, name, state, bool(c.get("isRequired")) or name in required)
    held = {}
    for s in suites:
        if s.get("workflowRun"):
            key, at = workflow(s["workflowRun"]), s.get("createdAt") or ""
            if key not in held or at >= held[key][0]:
                held[key] = (at, s.get("conclusion"))
    running = any(s.get("workflowRun") and s.get("status") not in (None, "COMPLETED") for s in suites)
    held = [k[0] or "a workflow" for k, (_, c) in held.items() if str(c).lower() == AWAITING]
    rows = [(name, state, req) for _, name, state, req in latest.values()]
    missing = required - {name for name, _, _ in rows}
    judged = [r for r in rows if r[2]] if required or any(r[2] for r in rows) else rows

    def named(words, of=judged):
        return list(dict.fromkeys(name for name, state, _ in of if state in words))
    failed, waiting, cancelled = named(FAILED), named({AWAITING}), named({"cancelled"})
    if not running and (missing or judged is rows):  # nothing required is known, or some of it has yet to report
        waiting += held
    if failed:
        word, names = "failure", failed
    elif waiting:
        word, names = "approval", waiting
    elif named({"pending", "expected"}) or missing or (running and judged is rows):
        word, names = "pending", []
    elif cancelled and (judged is not rows or len(cancelled) == len(judged)):
        word, names = "cancelled", cancelled
    else:
        word, names = ("success" if judged else "none"), []
    optional = named(FAILED, [r for r in rows if r not in judged])
    return {"ci": word, "failed": names, "optional": optional}
