"""What GitHub shows on a PR besides its conversation: its CI in one word, and whether it can merge
(a conflict, the merge queue, auto-merge). One GraphQL query reads it for every PR a tick reads, at a
point of GraphQL's own hourly 5,000, not the REST quota. It reports; what to do is not decided here."""
import json

from .gh import GhError, short_reason

FAILED = {"failure", "timed_out", "startup_failure", "stale", "error"}
# a run waiting for a maintainer to approve it (a fork PR's workflows): not a failure
AWAITING = "action_required"
PAGES = 6  # pages of 100 checks, and of review threads (the first of FEW, as GitHub counts what is asked for), read for one PR
FEW = 20

CHECKS = """statusCheckRollup{contexts(first:100%s){pageInfo{hasNextPage endCursor} nodes{__typename
 ... on CheckRun{name status conclusion startedAt isRequired(pullRequestNumber:%d) checkSuite{workflowRun{event workflow{name}}}}
 ... on StatusContext{context state createdAt isRequired(pullRequestNumber:%d)}}}}"""
MERGE = """state headRefOid updatedAt isDraft mergeable mergeStateStatus reviewDecision isInMergeQueue autoMergeRequest{enabledAt}
 baseRef{refUpdateRule{requiredStatusCheckContexts}
  rules(first:50){nodes{parameters{... on RequiredStatusChecksParameters{requiredStatusChecks{context}}}}}}
 timelineItems(last:3,itemTypes:[ADDED_TO_MERGE_QUEUE_EVENT,REMOVED_FROM_MERGE_QUEUE_EVENT]){nodes{__typename
  ... on RemovedFromMergeQueueEvent{createdAt reason actor{login}}}}"""
# what reviewers said and who is asked to look: a point for each 100 threads, for their comments
ASKED = " reviewRequests(first:50){nodes{requestedReviewer{... on User{login}}}}"
THREADS = """ reviewThreads(last:%d%s){totalCount pageInfo{hasPreviousPage startCursor}
  nodes{isResolved path line comments(last:50){nodes{databaseId createdAt state author{__typename login}}}}}"""
SUITES = "checkSuites(first:100){nodes{status conclusion createdAt workflowRun{event workflow{name}}}}"


def query(prs, ours=()):
    """The query for [(repo, number, what, cursor)]: all of it, or only the next "checks" or "threads" of one with a
    cursor. `ours`: the (repo, number) whose review threads are read too."""
    out = []
    for i, (repo, n, what, at) in enumerate(prs):
        owner, name = repo.split("/")
        checks = CHECKS % (f",after:{json.dumps(at)}" if at else "", n, n)
        commit = f" commits(last:1){{nodes{{commit{{{'' if at else SUITES} {checks}}}}}}}"
        part = (THREADS % (100, f",before:{json.dumps(at)}") if what == "threads" else commit if at
                else MERGE + (ASKED + THREADS % (FEW, "") if (repo, n) in ours else "") + commit)
        out.append(f"p{i}:repository(owner:{json.dumps(owner)},name:{json.dumps(name)}){{pullRequest(number:{n}){{{part}}}}}")
    return "query{viewer{url} " + "\n".join(out) + "}"  # the login's own page: which one it is, and on which GitHub


def read(gh, prs, ours=()):
    """The pictures of [(repo, number)]: ({(repo, number): picture}, why the read failed or None)."""
    raw, want, why = {}, [(repo, n, "", None) for repo, n in prs], None
    for _ in range(PAGES):
        if not want:
            break
        asking = gh.asking()
        try:
            data = gh.graphql(query(want, ours))
        except GhError as e:
            why = short_reason(e)
            for repo, n, *_ in want:  # half its checks would be a wrong word
                raw.pop((repo, n), None)
            break
        viewer = (data.get("viewer") or {}).get("url")
        gh.told(viewer, asking)
        more = []
        for i, (repo, n, what, _) in enumerate(want):
            pr = (data.get(f"p{i}") or {}).get("pullRequest")
            if not pr or (what and (repo, n) not in raw):  # another page of it failed
                raw.pop((repo, n), None)
                continue
            threads = pr.get("reviewThreads") or {}
            if what == "threads":
                raw[repo, n]["pr"]["reviewThreads"]["nodes"] += threads.get("nodes") or []
            if (threads.get("pageInfo") or {}).get("hasPreviousPage"):
                more.append((repo, n, "threads", threads["pageInfo"]["startCursor"]))
            commit = ((nodes(pr.get("commits")) or [{}])[0]).get("commit") or {}
            got = (commit.get("statusCheckRollup") or {}).get("contexts") or {}
            x = raw.setdefault((repo, n), {"pr": pr, "suites": nodes(commit.get("checkSuites")), "checks": [], "viewer": viewer})
            x["checks"] += nodes(got)
            if (got.get("pageInfo") or {}).get("hasNextPage"):
                more.append((repo, n, "checks", got["pageInfo"]["endCursor"]))
        want = more
    return {k: picture(**x) for k, x in raw.items()}, why


def nodes(conn):
    return [x for x in (conn or {}).get("nodes") or [] if x]


def workflow(run):
    run = run or {}
    return (run.get("workflow") or {}).get("name") or "", run.get("event") or ""


def picture(pr, suites, checks, viewer=None):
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
    return {"viewer": viewer, "state": str(pr.get("state") or "open").lower(), "head": pr.get("headRefOid") or "", "updated": pr.get("updatedAt") or "", **ci(checks, suites, required),
            # None while GitHub works it out
            "conflict": {"CONFLICTING": True, "MERGEABLE": False}.get(pr.get("mergeable")),
            "merge": "draft" if pr.get("isDraft") else str(pr.get("mergeStateStatus") or "").lower(), "review": str(pr.get("reviewDecision") or "").lower(),
            "queued": bool(pr.get("isInMergeQueue")), "left": left, "auto": bool(pr.get("autoMergeRequest")),
            # a team's request is not shown to every gh login, so only people count
            "requested": [r["requestedReviewer"]["login"] for r in nodes(pr.get("reviewRequests")) if (r.get("requestedReviewer") or {}).get("login")],
            "threads": [t for t in map(thread, nodes(pr["reviewThreads"])) if t] if pr.get("reviewThreads") else None,
            "threadsMore": ((pr.get("reviewThreads") or {}).get("totalCount") or 0) > len((pr.get("reviewThreads") or {}).get("nodes") or [])}


def thread(t):
    """A review thread: who began it, who wrote in it, and who wrote last."""
    said = [{"by": (c.get("author") or {}).get("login") or "ghost", "bot": (c.get("author") or {}).get("__typename") == "Bot", "at": c.get("createdAt") or "",
             "id": c.get("databaseId")} for c in nodes(t.get("comments")) if c.get("state") != "PENDING"]  # one not submitted yet answers nothing
    return said and {**said[0], "at": said[-1]["at"], "last": said[-1]["by"], "lastBot": said[-1]["bot"], "writers": [c["by"] for c in said],
                     "resolved": bool(t.get("isResolved")), "path": t.get("path") or "", "line": t.get("line")}


def ci(checks, suites, required):
    """The head's checks in one word, and the names behind it: {ci, failed, open, passed, optional}; `open`: those that count and have no result yet.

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
    return {"ci": word, "failed": names, "open": [*named({"pending", "expected"}), *sorted(missing)], "passed": named({"success", "neutral", "skipped"}), "optional": optional}
