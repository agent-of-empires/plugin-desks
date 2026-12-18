"""Whether it is time to ask the orchestrator to look for new work. At each refresh (about every 15
minutes) the worker asks GitHub, with one conditional request a repository, which issues and PRs changed;
only then, or after QUIET_MAX without one, does the orchestrator get its refresh message. The code
says what changed (a `changed` event); what of it is work is the desk instructions' call."""
import time

from .commands import ENDED
from .gh import GhError, short_reason
from .rpc import log
from .watch import low

QUIET_MAX = 2 * 3600  # seconds without a refresh message at most, for what this look does not see
ROWS = 50  # the issues and PRs read of one repository, the last updated first
TOLD_MAX = 20  # of them in one event


def due(w):
    """One look: True when the refresh message goes out. When nothing could be read it does, as
    before this look existed."""
    st, live = w.store.data["look"], [it for it in w.store.items.values() if it.get("state") not in ENDED]
    repos = {r.lower(): r for r in [*(p.get("repo") for p in w.projects), *(it.get("repo") for it in live)] if r}
    # the watch tells what is new on these
    watched = {(it["repo"].lower(), it["pr"]) for it in live if it.get("repo") and it.get("pr")}
    seen = st["repos"] = {k: v for k, v in (st.get("repos") or {}).items() if k in repos}
    read, found = False, False
    for key, repo in repos.items() if not low(w) else ():
        was = seen.get(key) or {}
        try:
            status, rows, etag = w.gh.get_cached(
                f"repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page={ROWS}", was.get("etag"))
        except GhError as e:
            log(f"look at {repo}: {short_reason(e)}")
            continue
        if status == 304:
            read = True
            continue
        if not isinstance(rows, list):
            continue
        read = True
        seen[key] = {"etag": etag, "at": max([was.get("at") or "", *(r.get("updated_at") or "" for r in rows)])}
        if not was:  # the first look: nothing to compare with
            found = True
            continue
        new = [r for r in rows if (r.get("updated_at") or "") > was["at"] and (key, r.get("number")) not in watched]
        if new:
            found = True
            w.event({"type": "changed", "repo": repo, "items": [line(r) for r in new[:TOLD_MAX]],
                     **({"more": len(new) - TOLD_MAX} if len(new) > TOLD_MAX else {})}, wake=False)
    if read and not found and time.time() - (st.get("told") or 0) < QUIET_MAX:
        return False
    st["told"] = time.time()
    return True


def line(r):
    title = " ".join(str(r.get("title") or "").split())
    return {"num": r.get("number"), "what": "pr" if r.get("pull_request") else "issue", "state": r.get("state"),
            "untrusted": {"title": title[:100], "by": (r.get("user") or {}).get("login") or ""}}
