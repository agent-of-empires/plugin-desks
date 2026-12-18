"""The GitHub watch on each item's PR (docs/framework.md "The GitHub watch"): every WATCH_EVERY the
worker reads the PR, its reviews, its review comments and its conversation with conditional
requests (a 304 costs no quota), and its checks and whether it can merge with one GraphQL query for
all of them (picture.py), and raises one `github` event per item for what is new since the last
read: a push, a review, a comment, a CI conclusion, a conflict, a merge or a close. The first
read of a PR only records where it stands. The maintainer's own posts (and so the sessions',
which post as them) raise nothing. It reads; it writes nothing to GitHub."""
import time

from . import picture
from .gh import GhError, short_reason
from .times import iso, ts

WATCH_EVERY = 300  # seconds between two reads of one PR
WATCH_PER_TICK = 6  # PRs read in one tick at most, the longest unread first
SLOW_FACTOR = 2  # under twice the quota floor, each PR is read half as often
NEW_MAX = 20  # entries in one event
TEXT_MAX = 200
SEEN_REVIEWERS = 20
FULL_PAGE, PAGES_MAX = 100, 10  # a list's page size, and how many of its pages are read
SHAPE = 3  # of item["watch"]; one from before is read afresh once (upgrade)
SAID_MAX, SAID_TEXT = 100, 300  # the comments a drafted reply can quote: how many are kept, and how much of each
# what wakes the orchestrator at once rather than in the next batch
URGENT_WHAT = {"merged", "closed"}


def clip(s, n=TEXT_MAX):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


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
    items = items[:WATCH_PER_TICK]
    if not items:
        return
    pics, why = picture.read(w.gh, list({(it["repo"], int(it["pr"])): None for it in items}))
    for it in items:
        if low(w):
            break
        poll(w, it, pics.get((it["repo"], int(it["pr"]))), why)


def poll(w, it, pic=None, pic_error=None):
    """One read of the item's PR: what changed since the last read becomes one github event. `pic`:
    its checks and merge state (picture.py), None when that read failed."""
    repo, n = it["repo"], int(it["pr"])
    pr_id = f"{repo}#{n}"
    st = it.get("watch") or {}
    if st.get("pr") != pr_id:  # a new PR on the item: a new baseline
        if st.get("pr") and it.get("card"):  # its card named a head of the other PR
            it["card"].pop("head", None)
        st = {"pr": pr_id}
    it["watch"] = st
    first = "state" not in st
    if st.get("shape") != SHAPE:
        if not first:
            upgrade(st, it.get("card") or {})
        st["shape"] = SHAPE
    st["t"] = time.time()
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
            if state == "open" and not first and st.get("head") and head != st["head"]:
                new.append({"what": "pushed", "head": head})
                # nothing is known of the new head yet: whatever its checks say is news
                st.update({"ci": "", "failed": [], "optional": [], "conflict": False, "left": ""})
            if not first and state != st.get("state"):
                by = ((pr.get("merged_by") or {}).get("login") or "") if state == "merged" else ""
                new.append({"what": state if state in ("merged", "closed") else "reopened", "url": pr.get("html_url") or "",
                            **({"by": by} if by else {})})
            st.update({"state": state, "head": head, "url": pr.get("html_url") or st.get("url") or ""})
        if st.get("state") not in ("merged", "closed"):
            if mark_card(w, it, st.get("head")) and new and new[0]["what"] == "pushed":
                new[0]["card"] = it["card"]["n"]
            # the PR may have been pushed to between the two reads: then the next one tells
            if pic and pic["head"] == st.get("head"):
                note_picture(st, pic, me, new)
            got = pages(get, st, "reviews", f"repos/{repo}/pulls/{n}/reviews?per_page=100")
            if got is not None:
                st["moves"] = moves_of(got, me, st.get("moves"))
                reviews(st, got, me, new)
                note_you(st, got, me, "review")
            got = get("rc", f"repos/{repo}/pulls/{n}/comments?per_page=100&sort=created&direction=desc")
            comments(st, "review_comment", "rc", got, me, new)
            note_you(st, got, me, "comment")
            got = pages(get, st, "ic", f"repos/{repo}/issues/{n}/comments?per_page=100")
            comments(st, "comment", "ic", got, me, new)
            note_you(st, got, me, "comment")
        st.pop("error", None)
        if pic_error:
            st["error"] = pic_error
    except GhError as e:  # what was read before it still counts; the rest is read next time
        st["error"] = short_reason(e)
        from .rpc import log
        log(f"watch {pr_id}: {st['error']}")
    finally:
        refresh_moves(st)
    if new and not first:
        urgent = any(x["what"] in URGENT_WHAT or (x["what"] == "ci" and x.get("state") == "failure")
                     or (x["what"] == "review" and x.get("state") == "CHANGES_REQUESTED") for x in new)
        w.event({"type": "github", "key": it["key"], "repo": repo, "pr": n,
                 **({"session": it["session"]} if it.get("session") else {}),
                 "new": [fenced(x) for x in new[:NEW_MAX]], **({"more": len(new) - NEW_MAX} if len(new) > NEW_MAX else {})},
                wake=wake_for(new), urgent=urgent)
        it["updatedAt"] = w.stamp()


def fenced(x):
    """A new thing as the orchestrator gets it: a review's or comment's body under "untrusted"."""
    if "text" not in x or x["what"] not in ("review", "comment", "review_comment"):
        return x
    return {**{k: v for k, v in x.items() if k != "text"}, "untrusted": {"text": x["text"]}}


def wake_for(new):
    """How soon the orchestrator hears of it: with its next message for pushes that left no card
    behind (their CI result follows), at the next look for new work for bots' comments, else in the
    next batch."""
    rest = [x for x in new if x["what"] != "pushed" or x.get("card")]
    return "later" if rest and all(x.get("bot") for x in rest) else bool(rest)


def mark_card(w, it, head):
    """Keep on the open card the PR head it is about (card.put's "head", else the first one read after it
    was written) and whether the PR has moved on since. True when this read found that."""
    card = it.get("card")
    if not card or not head:
        return False
    moved, before = not head.startswith(card.setdefault("head", head)), bool(card.get("outdated"))
    if moved != before:
        card["outdated"] = moved
        it["updatedAt"] = w.stamp()
    return moved and not before


def upgrade(st, card):
    """A watch from an earlier version: its etags go, so one poll reads everything again. What that
    read finds from before its last read is old, seen then or not, and raises nothing. A card older
    than that last read was written for the head it found."""
    if st.get("head") and not st.get("error") and card.get("at") and (st.get("t") or 0) >= ts(card["at"]).timestamp():
        card.setdefault("head", st["head"])
    for k in ("etags", "since", "runs", "statuses"):
        st.pop(k, None)
    st["from"] = iso_at(st.get("t")) or ""
    for k in ("review", "rc", "ic"):
        st.setdefault(k, 0)


CI_TOLD = ("success", "failure", "approval", "cancelled")


def note_picture(st, pic, me, new):
    """The PR's checks and merge state as GitHub shows them now, and what of it is news. Its first
    reading is the baseline; on a watch from before pictures (it has a CI word, whose old rule called a
    cancelled run a failure) only what went wrong is news: a failure, a conflict."""
    first, known = "merge" not in st, "ci" in st
    ci = pic["ci"]
    if ci != st.get("ci") and ci in CI_TOLD and (not first or (known and (ci == "failure" or not st["ci"]))):
        new.append({"what": "ci", "state": ci, "head": st["head"], **({"text": clip(", ".join(pic["failed"]))} if pic["failed"] else {}),
                    **({"optional": clip(", ".join(pic["optional"]))} if pic["optional"] else {})})
    if pic["conflict"] is not None:  # None: GitHub is working it out; what it said last stands
        if pic["conflict"] and not st.get("conflict") and (not first or known):
            new.append({"what": "conflict"})
        st["conflict"] = pic["conflict"]
    left = pic["left"] if pic["left"] and not pic["queued"] and pic["left"]["by"].lower() != me else None
    if left and left["at"] > st.get("leftAt", "") and not first:
        new.append({"what": "left_queue", "text": left["why"]})
    if left:
        st["leftAt"] = left["at"]
    # auto-merge that no check, conflict or review explains, the same on two reads in a row
    standing = f"{st['head']} {pic['merge']}"
    idle = (pic["auto"] and not pic["queued"] and ci in ("success", "none") and not st.get("conflict")
            and pic["review"] not in ("changes_requested", "review_required")
            and pic["merge"] not in ("", "unknown", "clean"))
    if idle and st.get("autoIdle") == standing and not st.get("autoTold"):
        new.append({"what": "auto_merge_waiting", "merge": pic["merge"]})
        st["autoTold"] = True
    elif not idle or st.get("autoIdle") != standing:
        st["autoTold"] = False
    st.update({"ci": ci, "failed": pic["failed"], "optional": pic["optional"], "merge": pic["merge"],
               "queued": pic["queued"], "left": left["why"] if left else "", "autoIdle": standing if idle else ""})


def pages(get, st, name, path):
    """The rows of a list's pages that changed, or None when none did. Each page is a conditional
    read of its own: a new row lands on the last page, and the full ones before it stay a 304."""
    full, rows, n = st.setdefault("full", {}), None, 1
    read = []
    try:
        while n <= PAGES_MAX:
            page = name if n == 1 else f"{name}:{n}"
            body = get(page, path if n == 1 else f"{path}&page={n}")
            if isinstance(body, list):
                read.append(page)
                rows = (rows or []) + body
                full[page] = len(body) >= FULL_PAGE
            if not full.get(page):
                break
            n += 1
    except GhError:  # the pages read are not used, so the next poll must get them again
        for page in read:
            st["etags"].pop(page, None)
        raise
    return rows


DECIDING = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")


def is_bot(user):
    """A GitHub bot: the account type, or the [bot] login GitHub gives an app."""
    login = str((user or {}).get("login") or "")
    return (user or {}).get("type") == "Bot" or login.endswith("[bot]")


def later(a, b):
    if not a:
        return b or ""
    if not b:
        return a
    return a if a >= b else b


def moves_of(got, me, before=None):
    """Each reviewer's latest deciding review, from the rows read now and the ones kept `before`. A
    comment is not one, nor is a bot's comment (a COMMENTED review). A bot's approval, changes
    request or dismissal is; so is the maintainer's own, marked "you"."""
    latest = {m["by"]: {**m, "at": m.get("at") or "", "id": 0} for m in before or []}
    for r in got if isinstance(got, list) else []:
        user = r.get("user") or {}
        by, state = str(user.get("login") or ""), r.get("state") or ""
        if not by or state not in DECIDING:
            continue
        at, rid = r.get("submitted_at") or "", r.get("id") or 0
        prev = latest.get(by)
        if prev is None or (at, rid) >= (prev["at"], prev["id"]):
            latest[by] = {"by": by, "state": state, "at": at, "commit": r.get("commit_id") or "", "id": rid,
                          **({"you": True} if by.lower() == me else {})}
    rows = sorted(latest.values(), key=lambda m: (m["at"], m["id"]))[-SEEN_REVIEWERS:]
    for m in rows:
        m.pop("id", None)
    return rows


def note_you(st, rows, me, kind):
    """The latest time the maintainer posted in this body. A bot's post does not count."""
    if not isinstance(rows, list):
        return
    seen = ""
    for row in rows:
        user = row.get("user") or {}
        by = str(user.get("login") or "")
        if by.lower() != me or is_bot(user):
            continue
        if kind == "review" and (row.get("state") or "") == "PENDING":
            continue
        seen = later(seen, row.get("submitted_at") if kind == "review" else (row.get("created_at") or ""))
    if seen:
        st["youAt"] = later(st.get("youAt") or "", seen)


def refresh_moves(st):
    moves = st.get("moves")
    if not isinstance(moves, list):
        return
    head = st.get("head") or ""
    you_at = st.get("youAt") or ""
    for m in moves:
        commit = m.get("commit") or ""
        if commit and head:
            m["headMoved"] = commit != head
        else:
            m.pop("headMoved", None)
        at = m.get("at") or ""
        m["youPosted"] = bool(you_at and at and you_at > at)


def _names(logins):
    shown = list(logins)
    if len(shown) > 3:
        shown = [*shown[:3], f"{len(shown) - 3} more"]
    if len(shown) <= 1:
        return "".join(shown)
    if len(shown) == 2:
        return f"{shown[0]} and {shown[1]}"
    return ", ".join(shown[:-1]) + " and " + shown[-1]


def _clauses(rows, one, many):
    if not rows:
        return []
    posted = [r for r in rows if r.get("youPosted")]
    if (posted and len(posted) != len(rows)) or any(r.get("you") for r in rows):
        return [one(r) for r in rows]
    return [many(rows, bool(posted))]


def phrase(moves):
    """Plain words for an open PR's changes requests. No sha, no time, no instruction."""
    changes = [m for m in moves or [] if m.get("state") == "CHANGES_REQUESTED"]
    if not changes:
        return ""
    still = [m for m in changes if m.get("headMoved") is False]
    pushed = [m for m in changes if m.get("headMoved") is True]
    unknown = [m for m in changes if "headMoved" not in m]

    def tail(posted):
        return "; you posted since" if posted else ""

    def name(r):
        return "you" if r.get("you") else r["by"]

    def one_still(r):
        return f"changes requested by {name(r)}, nothing pushed since{tail(r.get('youPosted'))}"

    def many_still(rows, posted):
        return f"changes requested by {_names(r['by'] for r in rows)}, nothing pushed since{tail(posted)}"

    def one_pushed(r):
        whose = "your" if r.get("you") else f"{r['by']}'s"
        return f"pushed since {whose} review{tail(r.get('youPosted'))}"

    def many_pushed(rows, posted):
        word = "review" if len(rows) == 1 else "reviews"
        return f"pushed since {_names(r['by'] for r in rows)}'s {word}{tail(posted)}"

    def one_unknown(r):
        return f"changes requested by {name(r)}{tail(r.get('youPosted'))}"

    def many_unknown(rows, posted):
        return f"changes requested by {_names(r['by'] for r in rows)}{tail(posted)}"

    parts = [*_clauses(still, one_still, many_still), *_clauses(pushed, one_pushed, many_pushed),
             *_clauses(unknown, one_unknown, many_unknown)]
    return " · ".join(parts)


def is_new(st, name, rid, at):
    """Whether a row is news: past the last one seen, and not from before an upgrade's last read. The
    first read of a list (no last one yet) is the baseline."""
    return name in st and rid > st[name] and not (at and at <= st.get("from", ""))


def merge_phrase(st):
    """Plain words for what keeps an open PR from merging besides its checks and reviews."""
    return " · ".join([*(["conflicts with its base branch"] if st.get("conflict") else []),
                       *([f"left the merge queue ({st['left']})"] if st.get("left") else []),
                       *(["auto-merge is on but not moving"] if st.get("autoTold") else [])])


def reviews(st, got, me, new):
    last = st.get("review", 0)
    latest = dict(st.get("reviewers") or {})
    for r in got if isinstance(got, list) else []:
        rid, by, state = r.get("id") or 0, ((r.get("user") or {}).get("login") or ""), r.get("state") or ""
        if state == "PENDING":
            continue
        if state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[by] = state
        last = max(last, rid)
        if is_new(st, "review", rid, r.get("submitted_at")) and by.lower() != me:
            new.append({"what": "review", "by": by, "state": state, "url": r.get("html_url") or "",
                        **({"bot": True} if is_bot(r.get("user")) and state == "COMMENTED" else {}),
                        **({"text": clip(r["body"])} if r.get("body") else {})})
    st["review"] = last
    st["reviewers"] = dict(list(latest.items())[-SEEN_REVIEWERS:])


def comments(st, what, name, got, me, new):
    if not isinstance(got, list):
        return
    last = st.get(name, 0)
    said = st.setdefault("said", {})
    for c in sorted((c for c in got if c.get("id")), key=lambda c: c["id"]):
        last = max(last, c["id"])
        by = (c.get("user") or {}).get("login") or ""
        if by.lower() != me:  # a read returns a body once (then 304s): keep it for the card that answers it
            said[str(c["id"])] = {"by": by, "text": clip(c.get("body"), SAID_TEXT)}
        if by.lower() == me or not is_new(st, name, c["id"], c.get("created_at")):
            continue
        new.append({"what": what, "by": by, "id": c["id"], "url": c.get("html_url") or "", "text": clip(c.get("body")),
                    **({"bot": True} if is_bot(c.get("user")) else {}),
                    **({"path": c["path"]} if c.get("path") else {}),
                    **({"line": c.get("line") or c.get("original_line")} if c.get("line") or c.get("original_line") else {}),
                    **({"inReplyTo": c["in_reply_to_id"]} if c.get("in_reply_to_id") else {})})
    st[name] = last
    for k in sorted(said, key=int)[:-SAID_MAX]:
        del said[k]


def quote(it, r):
    """What a drafted reply answers, as the watch read it: {by, text}, or None."""
    said = (it.get("watch") or {}).get("said") or {}
    return said.get(str(r.get("comment") or "")) or said.get(str(r.get("inReplyTo") or ""))


def public_move(m):
    out = {"by": m.get("by") or "", "state": m.get("state") or ""}
    if m.get("at"):
        out["at"] = m["at"]
    if m.get("commit"):
        out["commit"] = m["commit"]
    if "headMoved" in m:
        out["headMoved"] = bool(m["headMoved"])
    if "youPosted" in m:
        out["youPosted"] = bool(m["youPosted"])
    if m.get("you"):
        out["you"] = True
    return out


def line(it):
    """The PR's state for the page: {pr, state, ci?, approved, changes, moves?, next?, at} from the
    last read. next is the plain phrase for an open PR that conflicts, left the merge queue, waits on
    auto-merge or has a changes request."""
    st = it.get("watch") or {}
    if not st.get("state") or st.get("pr") != f"{it.get('repo')}#{it.get('pr')}":
        return None
    by = (st.get("reviewers") or {}).values()
    moves = st.get("moves") or []
    out = {"pr": it["pr"], "state": st["state"], **({"ci": st["ci"]} if st.get("ci") else {}),
           "approved": sum(1 for s in by if s == "APPROVED"), "changes": sum(1 for s in by if s == "CHANGES_REQUESTED"),
           "at": iso_at(st.get("t")), **({"error": st["error"]} if st.get("error") else {})}
    if moves:
        out["moves"] = [public_move(m) for m in moves]
    if st.get("state") == "open":
        if st.get("conflict"):
            out["conflict"] = True
        nxt = " · ".join(x for x in (merge_phrase(st), phrase(moves)) if x)
        if nxt:
            out["next"] = nxt
    return out


def iso_at(t):
    from datetime import datetime, timezone
    return iso(datetime.fromtimestamp(t, timezone.utc)) if t else None
