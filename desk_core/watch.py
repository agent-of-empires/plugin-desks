"""The GitHub watch on each item's PR (docs/framework.md "The GitHub watch"): the worker reads the
PR, its reviews, its review comments, its conversation and its head's checks every WATCH_EVERY
with conditional requests (a 304 costs no quota), and raises one `github` event per item for what
is new since the last read: a review, a comment, a CI conclusion, a merge or a close. The first
read of a PR only records where it stands. The maintainer's own posts (and so the sessions',
which post as them) raise nothing. It reads; it writes nothing to GitHub."""
import time

from .gh import GhError, short_reason
from .times import iso

WATCH_EVERY = 300  # seconds between two reads of one PR
WATCH_PER_TICK = 6  # PRs read in one tick at most, the longest unread first
SLOW_FACTOR = 2  # under twice the quota floor, each PR is read half as often
NEW_MAX = 20  # entries in one event
TEXT_MAX = 200
SEEN_REVIEWERS = 20
FAILED = {"failure", "timed_out", "cancelled", "startup_failure", "stale"}
# a run waiting for a maintainer to approve it (a fork PR's workflows): not a failure
AWAITING = {"action_required"}
# what wakes the orchestrator at once rather than in the next batch
URGENT_WHAT = {"merged", "closed"}


def clip(s, n=TEXT_MAX):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def ci_of(runs, status):
    """The head's checks and its commit statuses in one word: failure, approval (a run waits for a
    maintainer's approval), pending, success, or none; and the names of the failed or waiting ones.
    A failure wins over approval, approval over pending."""
    states, failed, waiting = [], [], []
    for r in (runs or {}).get("check_runs") or []:
        if r.get("status") != "completed":
            states.append("pending")
        elif r.get("conclusion") in FAILED:
            states.append("failure")
            failed.append(r.get("name") or "a check")
        elif r.get("conclusion") in AWAITING:
            states.append("approval")
            waiting.append(r.get("name") or "a check")
        else:
            states.append("success")
    for s in (status or {}).get("statuses") or []:
        st = s.get("state")
        states.append({"error": "failure", "failure": "failure", "pending": "pending"}.get(st, "success"))
        if st in ("error", "failure"):
            failed.append(s.get("context") or "a status")
    if not states:
        return "none", []
    if "failure" in states:
        return "failure", failed
    if "approval" in states:
        return "approval", waiting
    return ("pending" if "pending" in states else "success"), []


def due(w, it, now):
    """Whether the item's PR is read now: a live item with a repo and a PR, not merged or closed,
    and WATCH_EVERY (or twice that while the quota is under twice its floor) since its last read."""
    if it.get("state") in ("done", "dropped") or not it.get("repo") or not it.get("pr"):
        return False
    st = it.get("watch") or {}
    if st.get("pr") == f"{it['repo']}#{it['pr']}" and st.get("state") in ("merged", "closed"):
        return False
    every = WATCH_EVERY * (SLOW_FACTOR if low(w, SLOW_FACTOR) else 1)
    return now - (st.get("t") or 0) >= every


def low(w, factor=1):
    from .config import QUOTA_FLOOR
    r = w.gh.rate
    return bool(r) and r.get("remaining", QUOTA_FLOOR * factor) < QUOTA_FLOOR * factor and r.get("reset", 0) > time.time()


def tick(w):
    """Read the PRs that are due, the longest unread first, while the desk runs and the quota allows."""
    if w.paused() or low(w):
        return
    now = time.time()
    items = sorted((it for it in w.store.items.values() if due(w, it, now)),
                   key=lambda it: (it.get("watch") or {}).get("t") or 0)
    for it in items[:WATCH_PER_TICK]:
        if low(w):
            break
        poll(w, it)


def poll(w, it):
    """One read of the item's PR: what changed since the last read becomes one github event."""
    repo, n = it["repo"], int(it["pr"])
    pr_id = f"{repo}#{n}"
    st = it.get("watch") or {}
    if st.get("pr") != pr_id:  # a new PR on the item: a new baseline
        st = {"pr": pr_id}
    it["watch"] = st
    st["t"] = time.time()
    first = "state" not in st
    etags = st.setdefault("etags", {})
    me = (w.maintainer or "").lower()
    new = []

    def get(name, path):
        status, body, etag = w.gh.get_cached(path, etags.get(name))
        if etag:
            etags[name] = etag
        return None if status == 304 else body

    try:
        pr = get("pr", f"repos/{repo}/pulls/{n}")
        if pr is not None:
            state = "merged" if pr.get("merged_at") else str(pr.get("state") or "open")
            head = (pr.get("head") or {}).get("sha") or ""
            if not first and state != st.get("state"):
                by = ((pr.get("merged_by") or {}).get("login") or "") if state == "merged" else ""
                new.append({"what": state if state in ("merged", "closed") else "reopened", "url": pr.get("html_url") or "",
                            **({"by": by} if by else {})})
            if head != st.get("head"):
                etags.pop("checks", None)
                etags.pop("status", None)
            st.update({"state": state, "head": head, "url": pr.get("html_url") or st.get("url") or ""})
        if st.get("state") not in ("merged", "closed"):
            reviews(st, get("reviews", f"repos/{repo}/pulls/{n}/reviews?per_page=100"), first, me, new)
            comments(st, "review_comment", "rc", get("rc", f"repos/{repo}/pulls/{n}/comments?per_page=100&sort=created&direction=desc"),
                     first, me, new)
            comments(st, "comment", "ic", get("ic", f"repos/{repo}/issues/{n}/comments?per_page=100&since={st.setdefault('since', iso_now())}"),
                     first, me, new)
            if st.get("head"):
                runs = get("checks", f"repos/{repo}/commits/{st['head']}/check-runs?per_page=100")
                status = get("status", f"repos/{repo}/commits/{st['head']}/status")
                if runs is not None or status is not None:
                    st["runs"] = runs if runs is not None else st.get("runs")
                    st["statuses"] = status if status is not None else st.get("statuses")
                ci, failed = ci_of(st.get("runs"), st.get("statuses"))
                if not first and ci != st.get("ci") and ci in ("success", "failure", "approval"):
                    new.append({"what": "ci", "state": ci, **({"text": clip(", ".join(failed))} if failed else {})})
                st["ci"] = ci
        st.pop("error", None)
    except GhError as e:  # what was read before it still counts; the rest is read next time
        st["error"] = short_reason(e)
        from .rpc import log
        log(f"watch {pr_id}: {st['error']}")
    finally:
        # bulky bodies are not kept: only what the next comparison needs
        st["runs"] = slim_runs(st.get("runs"))
        st["statuses"] = slim_status(st.get("statuses"))
    if new and not first:
        urgent = any(x["what"] in URGENT_WHAT or (x["what"] == "ci" and x.get("state") == "failure")
                     or (x["what"] == "review" and x.get("state") == "CHANGES_REQUESTED") for x in new)
        w.event({"type": "github", "key": it["key"], "repo": repo, "pr": n,
                 **({"session": it["session"]} if it.get("session") else {}),
                 "new": new[:NEW_MAX], **({"more": len(new) - NEW_MAX} if len(new) > NEW_MAX else {})}, urgent=urgent)
        it["updatedAt"] = w.stamp()


def iso_now():
    from datetime import datetime, timezone
    return iso(datetime.now(timezone.utc))


def reviews(st, got, first, me, new):
    if got is None:
        return
    seen = st.get("review", 0)
    latest = dict(st.get("reviewers") or {})
    for r in got if isinstance(got, list) else []:
        rid, by, state = r.get("id") or 0, ((r.get("user") or {}).get("login") or ""), r.get("state") or ""
        if state == "PENDING":
            continue
        if state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[by] = state
        if rid > seen:
            st["review"] = max(st.get("review", 0), rid)
            if not first and by.lower() != me:
                new.append({"what": "review", "by": by, "state": state, "url": r.get("html_url") or "",
                            **({"text": clip(r["body"])} if r.get("body") else {})})
    st["reviewers"] = dict(list(latest.items())[-SEEN_REVIEWERS:])


def comments(st, what, name, got, first, me, new):
    if got is None:
        return
    seen = st.get(name, 0)
    rows = sorted((c for c in (got if isinstance(got, list) else []) if (c.get("id") or 0) > seen), key=lambda c: c["id"])
    for c in rows:
        st[name] = max(st.get(name, 0), c["id"])
        by = (c.get("user") or {}).get("login") or ""
        if first or by.lower() == me:
            continue
        new.append({"what": what, "by": by, "id": c["id"], "url": c.get("html_url") or "", "text": clip(c.get("body")),
                    **({"path": c["path"]} if c.get("path") else {}),
                    **({"line": c.get("line") or c.get("original_line")} if c.get("line") or c.get("original_line") else {}),
                    **({"inReplyTo": c["in_reply_to_id"]} if c.get("in_reply_to_id") else {})})


def slim_runs(runs):
    if not isinstance(runs, dict):
        return None
    return {"check_runs": [{k: r.get(k) for k in ("name", "status", "conclusion")} for r in runs.get("check_runs") or []][:100]}


def slim_status(status):
    if not isinstance(status, dict):
        return None
    return {"statuses": [{k: s.get(k) for k in ("context", "state")} for s in status.get("statuses") or []][:100]}


def line(it):
    """The PR's state for the page: {pr, state, ci?, approved, changes, at} from the last read."""
    st = it.get("watch") or {}
    if not st.get("state") or st.get("pr") != f"{it.get('repo')}#{it.get('pr')}":
        return None
    by = (st.get("reviewers") or {}).values()
    return {"pr": it["pr"], "state": st["state"], **({"ci": st["ci"]} if st.get("ci") else {}),
            "approved": sum(1 for s in by if s == "APPROVED"), "changes": sum(1 for s in by if s == "CHANGES_REQUESTED"),
            "at": iso_at(st.get("t")), **({"error": st["error"]} if st.get("error") else {})}


def iso_at(t):
    from datetime import datetime, timezone
    return iso(datetime.fromtimestamp(t, timezone.utc)) if t else None
