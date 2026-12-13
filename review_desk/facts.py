"""Facts: what GitHub says about the watched repositories' open PRs and issues, as far as the
desk itself needs it: the open items (titles, heads, closes, for the cards' head checks), CI and
reviews at a PR's head (a review card's CI chip and whom it waits on), and the two cards that
need no judgement: a PR GitHub would merge (merge card) and fork PRs whose workflows wait for
approval (the fork CI card). Finding the PRs and issues that need the maintainer is the
orchestrator's, with gh. GitHub REST, plus GraphQL for a first read.

`cache` carries reads between passes: a PR's reviews are read again only when its updated_at or
head moved, CI once per head and again only while it is pending. Everything here reads; nothing
writes to GitHub.
"""
import re
from datetime import datetime, timedelta, timezone

from .gh import GhError, RateLimited, short_reason
from .keys import card_key
from .rpc import log

RISK_PATHS = [(".github/", "workflows"), ("build.rs", "build.rs"), ("xtask/", "xtask"),
              ("scripts/", "scripts"), ("flake.nix", "flake.nix"), ("Cargo.toml", "Cargo.toml"),
              ("Cargo.lock", "Cargo.lock"), ("package.json", "package.json"),
              ("package-lock.json", "lockfile"), ("pnpm-lock.yaml", "lockfile"),
              ("yarn.lock", "lockfile"), ("bun.lockb", "lockfile"), ("uv.lock", "lockfile")]
RISKY_PATCH = re.compile(r"pull_request_target|secrets\.|curl |wget |https?://|GITHUB_TOKEN|"
                         r"permissions:|base64|eval ", re.I)
# machine accounts that are plain GitHub users (type "User") show it only in their login,
# by convention a "-bot" suffix (a project's release or automation bot)
BOT_SUFFIXES = ("[bot]", "-bot")
DETAIL_WINDOW = timedelta(days=30)  # older PRs get no reads unless pinned or the maintainer's
# PRs read each pass beyond the pinned and the maintainer's own: the most recently updated (in
# DETAIL_WINDOW). CI, bots and rebases bump updated_at on nearly every PR of a busy repository.
RECENT_BUDGET = 20
GRAPHQL_BATCH = 10  # PRs per GraphQL query; statusCheckRollup over many PRs times out
NO_CI_WAIT = timedelta(hours=1)  # a head with no checks yet is read again for this long
SLOW_TTL = timedelta(hours=1)  # branch rules


def ts(s):
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def login(obj):
    return ((obj or {}).get("user") or {}).get("login") or ""


def is_bot(obj):
    u = (obj or {}).get("user") or {}
    name = u.get("login") or ""
    return u.get("type") == "Bot" or name.lower().endswith(BOT_SUFFIXES)


def latest_reviews(reviews):
    """Latest state-bearing review per person, as GitHub's latestReviews: a COMMENTED
    review does not replace an approval or a change request."""
    out = {}
    for r in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        if is_bot(r) or r.get("state") not in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            continue
        out[login(r)] = r
    return out


def check_state(gh, repo, sha):
    """{'state': green|failing|pending|none, 'failing': [...], 'pending': [...]} at sha."""
    runs = gh.get(f"repos/{repo}/commits/{sha}/check-runs?per_page=100") or {}
    st = gh.get(f"repos/{repo}/commits/{sha}/status") or {}
    return ci_summary(runs.get("check_runs", []), st.get("statuses", []))


def ci_summary(runs, statuses):
    """CI from check runs ({name, status, conclusion}) and commit statuses ({context, state}),
    as REST names them."""
    failing, pending, seen = [], [], 0
    for c in runs:
        seen += 1
        res = c.get("conclusion")
        if c.get("status") != "completed":
            pending.append(c.get("name"))
        elif res not in ("success", "skipped", "neutral"):
            failing.append(f"{c.get('name')}: {res}")
    for s in statuses:
        seen += 1
        if s.get("state") == "pending":
            pending.append(s.get("context"))
        elif s.get("state") != "success":
            failing.append(f"{s.get('context')}: {s.get('state')}")
    state = "failing" if failing else "pending" if pending else "green" if seen else "none"
    return {"state": state, "failing": failing[:8], "pending": pending[:8]}


# the facts a PR's REST reads give, in one GraphQL query for a batch of PRs (see Facts.prefetch)
PR_FIELDS = """fragment F on PullRequest {
  state headRefOid mergeable mergeStateStatus
  reviews(last: 100) { nodes { databaseId state submittedAt commit { oid } author { __typename login } } }
  head: commits(last: 1) { nodes { commit { statusCheckRollup { contexts(first: 100) { nodes {
    __typename ... on CheckRun { name status conclusion } ... on StatusContext { context state } } } } } } }
}"""


def gql_user(author):
    """A GraphQL author as REST's user: a Bot's login gains REST's "[bot]" suffix."""
    a = author or {}
    bot = a.get("__typename") == "Bot"
    name = a.get("login")
    return {"login": f"{name}[bot]" if bot and name and not name.endswith("[bot]") else name,
            "type": "Bot" if bot else "User"}


def gql_nodes(node, key):
    return [x for x in ((node or {}).get(key) or {}).get("nodes") or [] if x]


def lower(v):
    return v.lower() if isinstance(v, str) else v


REVIEW_KEYS = ("id", "state", "submitted_at", "commit_id")


def slim(obj, keys):
    """The fields a fact uses, so the cache does not keep bodies."""
    out = {k: obj.get(k) for k in keys}
    u = obj.get("user") or {}
    out["user"] = {"login": u.get("login"), "type": u.get("type")}
    return out


class Facts:
    """One pass over one repository (`cfg` is its Config.for_repo view). gh needs get(path)
    and get_all(path). `cache` persists across passes (see the module docstring); `used`
    names the cache keys this pass relied on, so the caller can drop the rest."""

    def __init__(self, gh, cfg, cache=None, now=None, ci_cards=True, pinned=()):
        self.gh, self.cfg = gh, cfg
        self.ci_cards, self.pinned = ci_cards, set(pinned)
        self.repo, self.me = cfg["repo"], cfg["maintainer"]
        self.cache = cache if cache is not None else {}
        self.now = now or datetime.now(timezone.utc)
        self.used = set()
        self.fresh = set()  # cache keys GraphQL filled this pass: not read again over REST now

    def cached(self, key):
        self.used.add(key)
        return self.cache.get(key)

    def keep(self, key, value):
        self.used.add(key)
        self.cache[key] = value
        return value

    # reads ----------------------------------------------------------------------
    def detail(self, pr):
        """A PR's reviews, read again only when its updated_at or head moved."""
        n = pr["number"]
        key, stamp = f"pr:{self.repo}#{n}", [pr.get("updated_at"), pr["head"]["sha"]]
        c = self.cached(key)
        if c and c["stamp"] == stamp:
            return c
        return self.keep(key, {"stamp": stamp, "reviews": [
            slim(r, REVIEW_KEYS) for r in self.gh.get_all(f"repos/{self.repo}/pulls/{n}/reviews")]})

    def reviews(self, n):
        return (self.cache.get(f"pr:{self.repo}#{n}") or {}).get("reviews") or []

    def files(self, n, head):
        key = f"files:{self.repo}#{n}:{head}"
        c = self.cached(key)
        return c if c is not None else self.keep(key, [
            {"filename": f.get("filename"), "patch": (f.get("patch") or "")[:4000]}
            for f in self.gh.get_all(f"repos/{self.repo}/pulls/{n}/files", etag=False)])

    def slow(self, key, read):
        """A value read again after SLOW_TTL."""
        c = self.cached(key)
        if c and self.now - ts(c["at"]) < SLOW_TTL:
            return c["v"]
        return self.keep(key, {"at": iso(self.now), "v": read()})["v"]

    def ci(self, pr):
        """CI at the PR's head. Green is kept for the head; pending and failing are read every
        pass (a re-run of a failed or cancelled job shows without a push; unchanged, the read is
        a 304, which costs no quota); a head with no checks yet is read during NO_CI_WAIT.
        Returns (ci, read now)."""
        head = pr["head"]["sha"]
        key = f"ci:{self.repo}@{head}"
        c = self.cached(key)
        if c and (key in self.fresh or c["ci"]["state"] == "green"
                  or (c["ci"]["state"] == "none" and self.now - ts(c["first"]) >= NO_CI_WAIT)):
            return c["ci"], False
        self.keep(key, {"ci": check_state(self.gh, self.repo, head), "first": (c or {}).get("first") or iso(self.now)})
        return self.cache[key]["ci"], True

    def is_fork(self, pr):
        return ((pr["head"].get("repo") or {}).get("full_name") or "") != self.repo

    def waiting_runs(self, pr, ci_read):
        """Fork runs held for approval at head: read with CI, and every pass while some wait
        (an approval elsewhere moves neither the PR nor its CI)."""
        head = pr["head"]["sha"]
        key = f"runs:{self.repo}@{head}"
        c = self.cached(key)
        if c is not None and not c and not ci_read:
            return []
        runs = self.gh.get(f"repos/{self.repo}/actions/runs?head_sha={head}&per_page=100") or {}
        return self.keep(key, approvable_runs(runs.get("workflow_runs", []), self.repo, head))

    def pr_fact(self, pr, ci, runs):
        """What a review card shows of its PR: CI at the head, and the reviews and requests that
        say whom it waits on."""
        head, author = pr["head"]["sha"], login(pr)
        latest = latest_reviews([r for r in self.detail(pr)["reviews"] if login(r) != author])
        return {"repo": self.repo, "num": pr["number"], "head": head[:7], "ci": {**ci, "waitingApproval": len(runs)},
                "reviews": [{"by": u, "state": r["state"], "atHead": r.get("commit_id") == head}
                            for u, r in latest.items()],
                "requested": [u.get("login") for u in pr.get("requested_reviewers") or []],
                "teams": [t["slug"] for t in pr.get("requested_teams") or [] if t.get("slug")]}

    def candidates(self, prs):
        """The PRs read in full, picked from the listing: pinned ones (a live card, a running
        review session, one in the orchestrator's order), the maintainer's own (authored, or
        requesting their review in person) and the RECENT_BUDGET most recently updated others
        from the last DETAIL_WINDOW (a push to a fork PR whose runs wait for approval is recent)."""
        me = (self.me or "").lower()
        out, rest = set(), []
        for p in sorted(prs, key=lambda p: p.get("updated_at") or "", reverse=True):
            mine = bool(me) and (login(p).lower() == me or any(((u or {}).get("login") or "").lower() == me
                                                               for u in p.get("requested_reviewers") or []))
            if p["number"] in self.pinned or mine:
                out.add(p["number"])
                continue
            at = ts(p.get("updated_at"))
            if at and self.now - at < DETAIL_WINDOW:
                rest.append(p["number"])
        return out | set(rest[:RECENT_BUDGET])

    def prefetch(self, prs):
        """Reviews, CI at head and merge state in GraphQL, GRAPHQL_BATCH PRs a query, for the
        PRs the desk has no reads for (all of them on a first read), filled in as the REST reads
        would have left them. Later passes read over REST with ETags (a 304 costs no quota). A
        batch GraphQL refuses, or a PR whose head moved since the listing, is read over REST."""
        todo = [p for p in prs if f"pr:{self.repo}#{p['number']}" not in self.cache]
        if not todo or not hasattr(self.gh, "graphql"):
            return
        owner, name = self.repo.split("/", 1)
        for i in range(0, len(todo), GRAPHQL_BATCH):
            batch = todo[i:i + GRAPHQL_BATCH]
            fields = " ".join(f"p{p['number']}: pullRequest(number: {p['number']}) {{ ...F }}" for p in batch)
            query = (f"query($owner: String!, $name: String!) {{ rateLimit {{ cost }} "
                     f"repository(owner: $owner, name: $name) {{ {fields} }} }}\n{PR_FIELDS}")
            try:
                data = self.gh.graphql(query, {"owner": owner, "name": name})
            except RateLimited:
                raise
            except GhError as e:
                log(f"{self.repo}: GraphQL read of {len(batch)} PRs failed ({short_reason(e)}); reading them over REST")
                continue
            got = (data or {}).get("repository") or {}
            for p in batch:
                if got.get(f"p{p['number']}"):
                    self.fill(p, got[f"p{p['number']}"])

    def fill(self, pr, node):
        n, head = pr["number"], pr["head"]["sha"]
        if node.get("headRefOid") != head:
            return  # pushed since the listing: REST reads it at the listed head
        keys = {"pr": f"pr:{self.repo}#{n}", "ci": f"ci:{self.repo}@{head}"}
        self.keep(keys["pr"], {
            "stamp": [pr.get("updated_at"), head],
            "reviews": [{"id": r.get("databaseId"), "state": r.get("state"), "submitted_at": r.get("submittedAt"),
                         "commit_id": (r.get("commit") or {}).get("oid"), "user": gql_user(r.get("author"))}
                        for r in gql_nodes(node, "reviews")]})
        last = gql_nodes(node, "head")
        rollup = (((last[-1] if last else {}).get("commit") or {}).get("statusCheckRollup") or {})
        ctx = gql_nodes(rollup, "contexts")
        ci = ci_summary([{"name": c.get("name"), "status": lower(c.get("status")), "conclusion": lower(c.get("conclusion"))}
                         for c in ctx if c.get("__typename") == "CheckRun"],
                        [{"context": c.get("context"), "state": lower(c.get("state"))}
                         for c in ctx if c.get("__typename") == "StatusContext"])
        self.keep(keys["ci"], {"ci": ci, "first": iso(self.now)})
        self.fresh |= set(keys.values())

    # cards that need no judgement ------------------------------------------------
    def ci_item(self, pr, runs, approved):
        n, head = pr["number"], pr["head"]["sha"]
        files = self.files(n, head)
        if any(f.get("patch") is None for f in files):  # names only, from GraphQL: read the patches
            self.cache.pop(f"files:{self.repo}#{n}:{head}", None)
            files = self.files(n, head)
        risky = [(f, label) for f in files for p, label in RISK_PATHS
                 if f["filename"].startswith(p) or f["filename"].endswith("/" + p) or f["filename"] == p]
        hits = sorted({m.group(0).strip() for f, _ in risky for m in RISKY_PATCH.finditer(f["patch"])})
        return {
            "num": str(n), "title": pr["title"], "author": login(pr), "url": pr["html_url"],
            "head": head, "head7": head[:7],
            "first": pr.get("author_association") in ("FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER"),
            "since": min(r.get("created_at") for r in runs), "approved": approved,
            "risk": ", ".join(sorted({label for _, label in risky})),
            "note": ("Diff of the risky files mentions: " + ", ".join(hits[:8]) + "." if hits else ""),
        }

    # the pass ---------------------------------------------------------------------
    def listed(self, prs, issues):
        """What the listing alone tells: the open items, no cards. Sent on while the rest of
        the read runs, so a first read shows what is open at once."""
        return {"prs": [], "ci": {},
                "open_prs": {f"{self.repo}#{p['number']}": p for p in prs},
                "open_issues": {f"{self.repo}#{i['number']}": i for i in issues}}

    def run(self, on_listed=None):
        """The pass. on_listed(facts) is called after the listing with listed()."""
        repo = self.repo
        prs = self.gh.get_all(f"repos/{repo}/pulls?state=open&sort=updated&direction=desc")
        issues = [i for i in self.gh.get_all(f"repos/{repo}/issues?state=open&sort=updated&direction=desc")
                  if "pull_request" not in i]
        if on_listed:
            on_listed(self.listed(prs, issues))
        out = self.listed(prs, issues)
        ci_items = []
        wanted = self.candidates(prs)
        self.prefetch([p for p in prs if p["number"] in wanted])
        for pr in prs:
            if pr["number"] not in wanted:
                continue
            ci, ci_read = self.ci(pr)
            runs = (self.waiting_runs(pr, ci_read)
                    if self.ci_cards and self.is_fork(pr) and not pr.get("draft") else [])
            out["prs"].append(self.pr_fact(pr, ci, runs))
            if runs:
                latest = latest_reviews([r for r in self.reviews(pr["number"]) if login(r) != login(pr)])
                approved = bool(latest) and all(r["state"] == "APPROVED" for r in latest.values())
                ci_items.append(self.ci_item(pr, runs, approved))
        if ci_items:
            items = sorted(ci_items, key=lambda i: i["since"])
            out["ci"][card_key(repo, "ci")] = {"kind": "ci", "repo": repo, "num": "0", "title": "Fork CI waiting for approval",
                                               "rec": "ci_approve", "items": items}
        return out


def names(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


CHECK_OK = ("success", "neutral", "skipped")


def merge_ready(gh, repo, num, me=""):
    """What a merge of a PR needs, read now (no kept answers): approvals at the head, change
    requests, the required checks, draft, base, GitHub's mergeable state, a merge queue on the
    base, the methods the repository allows. "missing" lists what stops a merge now and "ready"
    says nothing does; "approvalLast" says the maintainer's approval at the head is the one thing
    missing (Approve and queue). Raises GhError; a PR GitHub does not have is {"state": None}."""
    p = gh.get(f"repos/{repo}/pulls/{num}", etag=False) or {}
    if not p.get("head"):
        return {"repo": repo, "num": str(num), "state": None, "missing": ["no such pull request"], "ready": False,
                "approvalLast": False}
    head, author, me = p["head"]["sha"], login(p), str(me or "")
    base = (p.get("base") or {}).get("ref") or "main"
    reviews = gh.get_all(f"repos/{repo}/pulls/{num}/reviews", etag=False)
    latest = latest_reviews([r for r in reviews if login(r) != author])
    approved = [{"by": u, "at": (r.get("commit_id") or "")[:7], "atHead": r.get("commit_id") == head}
                for u, r in latest.items() if r["state"] == "APPROVED"]
    cr = sorted(u for u, r in latest.items() if r["state"] == "CHANGES_REQUESTED")
    dismissed = sorted({login(r) for r in reviews if r.get("state") == "DISMISSED" and r.get("commit_id") == head})
    rules = gh.get(f"repos/{repo}/rules/branches/{base}", etag=False) or []
    rules = [x for x in rules if isinstance(x, dict)] if isinstance(rules, list) else []
    queue = any(x.get("type") == "merge_queue" for x in rules)
    need = max([int((x.get("parameters") or {}).get("required_approving_review_count") or 0)
                for x in rules if x.get("type") == "pull_request"] or [0])
    required = sorted({str(c.get("context")) for x in rules if x.get("type") == "required_status_checks"
                       for c in (x.get("parameters") or {}).get("required_status_checks") or [] if c.get("context")})
    runs = (gh.get(f"repos/{repo}/commits/{head}/check-runs?per_page=100", etag=False) or {}).get("check_runs") or []
    statuses = (gh.get(f"repos/{repo}/commits/{head}/status", etag=False) or {}).get("statuses") or []
    states = {}
    for r in runs:
        states[r.get("name")] = "pending" if r.get("status") != "completed" else \
            "passed" if r.get("conclusion") in CHECK_OK else "failed"
    for st in statuses:
        states[st.get("context")] = {"success": "passed", "pending": "pending"}.get(st.get("state"), "failed")
    failing = sorted(k for k, v in states.items() if v == "failed")
    pending = sorted(k for k, v in states.items() if v == "pending")
    req_states = {k: states.get(k, "missing") for k in required}
    req_bad = sorted(k for k, v in req_states.items() if v != "passed")
    info = gh.get(f"repos/{repo}") or {}
    methods = [m for m, k in (("squash", "allow_squash_merge"), ("merge", "allow_merge_commit"),
                              ("rebase", "allow_rebase_merge")) if info.get(k)]
    mstate, mergeable = p.get("mergeable_state"), p.get("mergeable")
    at_head = [a["by"] for a in approved if a["atHead"]]
    others = [u for u in at_head if u.lower() != me.lower()]
    blocking = []
    if p.get("state") != "open":
        blocking.append("it is not open")
    if p.get("draft"):
        blocking.append("it is a draft")
    if cr:
        blocking.append("changes requested by " + names(cr))
    if mergeable is False:
        blocking.append("a merge conflict")
    if req_bad:
        blocking.append("required checks not passed: " + ", ".join(f"{k} ({req_states[k]})" for k in req_bad))
    if not queue and not methods:
        blocking.append("the repository allows no merge method")
    approvals = []
    if not at_head:
        approvals.append("no approval at the head")
    elif need and len(at_head) < need:
        approvals.append(f"{need - len(at_head)} more approval{'s' if need - len(at_head) > 1 else ''} at the head")
    missing = blocking + approvals
    if not missing and mstate not in ("clean", "unstable"):
        missing.append(f"GitHub's merge state is {mstate or 'unknown'}")
    # the maintainer's approval is the one thing missing: nothing else blocks, the others at the
    # head fall one short of what is needed, the maintainer has not approved at the head nor
    # wrote it, and with no required checks named every check has passed
    approval_last = (not blocking and bool(me) and author.lower() != me.lower()
                     and me.lower() not in (u.lower() for u in at_head)
                     and len(others) + 1 >= (need or 1) and len(others) < (need or 1)
                     and (bool(required) or not failing and not pending)
                     and mstate in ("blocked", "clean", "unstable"))
    checks = {"state": "failure" if failing else "pending" if pending else "success" if states else None,
              "failing": failing, "pending": pending,
              "required": ("failed" if req_bad else "passed") if required else None}
    return {"repo": repo, "num": str(num), "state": p.get("state"), "title": p.get("title") or "",
            "author": author, "url": p.get("html_url") or "", "head": head, "head7": head[:7],
            "draft": bool(p.get("draft")), "base": base,
            "approved": approved, "approvalsNeeded": need or None, "changesRequested": cr, "dismissed": dismissed,
            "checks": checks, "requiredChecks": req_states, "mergeable": mergeable, "mergeableState": mstate,
            "queue": queue, "methods": methods, "missing": missing, "ready": not missing,
            "approvalLast": approval_last}


def approvable_runs(runs, repo, head):
    """The runs a maintainer can approve for a fork PR at `head`: held for approval (status
    waiting, or conclusion action_required), started by the fork's own pull_request event, from
    a head repository other than the base, at that head; each run once.

    A run in the base repository is not approvable whatever its conclusion: GitHub answers 403
    "not from a fork pull request". That includes pull_request_review relays (a workflow run
    for a review event) and pull_request_target runs, which run from the base and are never
    held for fork approval; REST reports no approvable flag for them."""
    out, seen = [], set()
    for r in runs or []:
        held = r.get("status") == "waiting" or r.get("conclusion") == "action_required"
        src = ((r.get("head_repository") or {}).get("full_name") or "").lower()
        if (held and r.get("event") == "pull_request" and src and src != repo.lower()
                and r.get("head_sha") == head and r.get("id") not in seen):
            seen.add(r.get("id"))
            out.append(r)
    return out


def merge_facts(parts):
    """One pass per watched repository, combined."""
    out = {"prs": [], "ci": {}, "open_prs": {}, "open_issues": {}}
    for f in parts:
        out["prs"] += f["prs"]
        for k in ("ci", "open_prs", "open_issues"):
            out[k].update(f[k])
    return out
