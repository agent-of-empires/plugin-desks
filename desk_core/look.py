"""Whether it is time to ask the orchestrator to look for new work. At each refresh (about every 15
minutes) the worker asks GitHub, with one conditional request a repository (shared by the desks, gh.get_shared), which issues and PRs changed;
only then, or after QUIET_MAX without one, does the orchestrator get its refresh message. The code
says what changed (a `changed` event); what of it is work is the desk instructions' call."""
import json
import time

from .commands import ENDED
from .gh import GhError, short_reason
from .rpc import log
from .picture import nodes
from .watch import follows, low, watch_of

QUIET_MAX = 2 * 3600  # seconds without a refresh message at most, for what this look does not see
ROWS = 50  # the issues and PRs read of one repository, the last updated first
TOLD_MAX = 20  # of them in one event


def due(w):
    """One look: whether the refresh message goes out, now (True) or, for what changed, with the next message
    ("wait"). When nothing could be read it does, as before this look existed. A change does not put off the message
    of QUIET_MAX: in a busy repository it would never come."""
    st, live = w.store.data["look"], [it for it in w.store.items.values() if it.get("state") not in ENDED]
    repos = {r.lower(): r for r in [*(p.get("repo") for p in w.projects), *(it.get("repo") for it in live)] if r}
    # the watch tells what is new on these
    watched = {(repo.lower(), n) for it in live for repo, n in follows(it)}
    seen = st["repos"] = {k: v for k, v in (st.get("repos") or {}).items() if k in repos}
    read, found = not repos, None  # no repository: nothing to read, which is no failure to
    for key, repo in repos.items() if not low(w) else ():
        was = seen.get(key) or {}
        try:
            rows = w.gh.get_shared(f"repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page={ROWS}")
        except GhError as e:
            log(f"look at {repo}: {short_reason(e)}")
            continue
        if not isinstance(rows, list):
            continue
        read = True
        seen[key] = {"at": max([was.get("at") or "", *(r.get("updated_at") or "" for r in rows)])}
        if not was:  # the first look: nothing to compare with
            found = True
            continue
        new = [r for r in rows if (r.get("updated_at") or "") > was["at"] and (key, r.get("number")) not in watched]
        if new:
            found = found or "wait"
            w.event({"type": "changed", "repo": repo, "items": [line(r) for r in new[:TOLD_MAX]],
                     **({"more": len(new) - TOLD_MAX} if len(new) > TOLD_MAX else {})}, wake=False)
    if read and found is not True and time.time() - (st.get("told") or 0) < QUIET_MAX:
        return found or False
    st["told"] = time.time()
    return True


def read_loose(w):
    """The maintainer's open PRs, in the repositories this desk has items in, that no live item of any desk names. Only
    a desk that has followed one of their PRs looks: another (a review desk) has none to keep. One seen at two looks
    in a row is told once, as `loose_prs`; what is left stays in the state command."""
    st = w.store.data["look"]
    repos = loose_repos(w)
    if not repos:
        st["loose"] = {}
        return
    if not follows_mine(w):
        prune_loose(st, repos)
        return
    q = json.dumps(f"is:pr is:open archived:false sort:updated author:{w.maintainer}")
    try:
        rows = w.gh.graphql(f"query{{search(type:ISSUE,first:100,query:{q}){{nodes{{... on PullRequest"
                            "{number title repository{nameWithOwner}}}}}").get("search") or {}
    except GhError as e:
        log(f"look for open PRs: {short_reason(e)}")
        prune_loose(w.store.data["look"], loose_repos(w))  # the lock was given up for the read
        return
    st = w.store.data["look"]  # the lock was given up for the read: items may have changed meanwhile
    repos = loose_repos(w)
    if not repos:
        st["loose"] = {}
        return
    if not follows_mine(w):
        prune_loose(st, repos)
        return
    was, seen = st.get("loose") or {}, {}
    for r in nodes(rows):
        repo = (r.get("repository") or {}).get("nameWithOwner") or ""
        if repo.lower() in repos:
            k = f"{repo}#{r['number']}"
            seen[k] = {"repo": repo, "num": r["number"], "title": " ".join(str(r.get("title") or "").split())[:100],
                       "told": (was.get(k) or {}).get("told", False)}
    st["loose"] = seen
    new = [x for k, x in seen.items() if k in was and not x["told"] and x in not_named(w, seen)]
    for x in new:
        x["told"] = True
    if new:
        w.event({"type": "loose_prs", "items": [loose_line(x) for x in new]})


def loose_repos(w):
    """The repositories this desk's items are in: each item's own, and those of the PRs it follows (otherPrs)."""
    return {r.lower() for it in w.store.items.values()
            for r in [it.get("repo"), *(repo for repo, _ in follows(it))] if r}


def follows_mine(w):
    """Whether this desk has followed one of the maintainer's PRs: only then does it look."""
    return bool(w.maintainer) and not low(w) and any(
        watch_of(it, *x).get("mine") for it in w.store.items.values() for x in follows(it))


def prune_loose(st, repos):
    """Drop cached PRs outside the desk's repositories."""
    st["loose"] = {k: x for k, x in (st.get("loose") or {}).items() if (x.get("repo") or "").lower() in repos}


def not_named(w, seen):
    named = {(repo.lower(), n) for d in {w, *w.host.workers.values()} for it in d.store.items.values()
             if it.get("state") not in ENDED for repo, n in follows(it)}
    return [x for x in seen.values() if (x["repo"].lower(), x["num"]) not in named]


def loose_line(x):
    return {"repo": x["repo"], "num": x["num"], "untrusted": {"title": x["title"]}}


def line(r):
    title = " ".join(str(r.get("title") or "").split())
    return {"num": r.get("number"), "what": "pr" if r.get("pull_request") else "issue", "state": r.get("state"),
            "untrusted": {"title": title[:100], "by": (r.get("user") or {}).get("login") or ""}}
