"""The page state pushed with ui.state.set: every item's summary in the orchestrator's order,
the focused item in full (its context, its card, its feed and its cards' records),
kept under the host's 64 KiB payload cap (docs/framework.md "The page schema")."""
import base64
import hashlib
import json
import re
import zlib
from datetime import datetime, timezone

from .card import SUMMARY_MAX, picked, summary as answer_line
from .due import public as due_public
from .prline import job as pr_job, shown as pr_line
from .watch import quote

LIMIT = 64 * 1024
MARGIN = 1024  # headroom for the host's own framing of the payload
ENDED = ("done", "dropped")
ASKED = "asked"  # the stage of an item that is a message of the maintainer's to the desk, until its answer starts work
SUMMARY = ("key", "title", "url", "num", "repo", "author", "stage", "state", "parked", "note", "asks", "result",
           "updatedAt", "session", "closedAt", "sessionGone", "lastFeed")
SHORT = {"result": 400, "title": 200, "note": 300}
DETAILS_MAX = 6
LINE_MAX = 140
HISTORY_SHOWN = 12
WORDS_SHOWN = 600  # characters of a text of the maintainer's that the page has at once; it asks for the rest
WORDS_ID = "words"


def size(obj):
    """Bytes of the payload as JSON with non-ASCII escaped: an upper bound on any compact
    serialization the host does."""
    return len(json.dumps(obj).encode())


def pack(obj):
    """The object in a third or less of its bytes, for a page that holds more than fits (the page's unpack.ts)."""
    return {"z": base64.b64encode(zlib.compress(json.dumps(obj, separators=(",", ":")).encode())).decode()}


def compact(obj):
    """The bytes the host counts: compact JSON in UTF-8."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"))


def moment(at):
    """An ISO time as seconds; 0 for none."""
    try:
        return datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def clip(s, n):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"


def links(it):
    """(what the item's number opens, its PR's link when that is another one). An item that began as an
    issue keeps the issue's link, also when the PR was later sent as its link."""
    url, repo, pr = it.get("url"), it.get("repo"), it.get("pr")
    if not (repo and pr):
        return url, None
    its_pr = f"https://github.com/{repo}/pull/{pr}"
    if not re.match(re.escape(its_pr) + r"(?!\d)", url or "", re.I):
        return url, its_pr
    if it.get("num") and str(it["num"]) != str(pr):
        return f"https://github.com/{repo}/issues/{it['num']}", its_pr
    return url, None


# the groups of the list in their order, as the page and the terminal name them; "wait" is In progress
GROUPS = {"need": "Needs you", "late": "Late", "wait": "In progress", "waiting": "Waiting", "queued": "Queued", "park": "Parked", "done": "Done"}


def group_of(it, desk=None):
    """The group an item is listed in; `desk` has the stages that name a group of their own."""
    st = it.get("state") or "open"
    if st == "open":
        return "need"
    if st in ENDED:
        return "done"
    if st == "answered":  # an answer not read yet stays in view, and its Undo with it
        return "wait"
    if (it.get("due") or {}).get("late"):
        return "late"
    if it.get("parked") or str(it.get("stage") or "").lower() == "parked":  # an orchestrator may park it by its stage
        return "park"
    return (desk and desk.stage_group(it.get("stage"))) or "wait"


def is_question(asks):
    """Whether the line a session stopped with asks for something; DONE-, SLOT-, READY and a NEED- for a slot, as
    NEED-rust-slot, are for the orchestrator."""
    return bool(re.match(r"PLAN-|QUESTION|NEED-(?!(\S*-)?slot\b)", asks["text"]))


def asks_note(it):
    """What the item's session asks, as a row's note shows it (asksOf in model.ts)."""
    return f"Asks: {it['asks']['text']}" if it.get("asks") and is_question(it["asks"]) else ""


def waits_note(it):
    return f"Waits for {it['waits']['for']}" if it.get("waits") else ""


def card_ask(it):
    """What the item's open card asks, in a line."""
    c = it.get("card") or {}
    q = next((q.get("text") for q in c.get("questions") or []), None)
    ask = q or it.get("note") or next((x for x in (TAGS.sub(" ", x).strip() for x in (c.get("body") or "").splitlines()) if x), "")
    return " ".join(str(ask).split())


def status_line(it, sessions=None, labels=None):
    """The one status of an item that has not ended, from what the desk knows of it: {of, text, at?}, the first of
    these that says something. A wait ranks over the PR job and the sessions, with its age. Typed text (`note`, `stage`)
    is shown only where no fact does; an idle session ranks under the note and over the stage. `of` tells the views which it is; "at" is since when."""
    def line(of, text, at=None):
        return {"of": of, "text": text, **({"at": at} if at else {})}
    if it.get("state") == "answered":
        return line("answer", "Answer sent", (it.get("answer") or {}).get("at"))
    if (it.get("state") or "open") == "open" and it.get("card"):
        return line("card", card_ask(it), it["card"].get("at"))
    if asks_note(it):
        return line("asks", asks_note(it), it["asks"].get("at"))
    if it.get("waits"):
        return line("waits", waits_note(it), it["waits"].get("since"))
    if job := pr_job(it):
        return line("pr", job)
    mine = {sid: s for sid, s in (sessions or {}).items() if s.get("key") == it.get("key") and session_state(s) != "archived"}
    if works := next((s for s in mine.values() if s.get("lastStatus") == "Running"), None):
        return line("session", "Session working", works.get("statusAt"))
    s = mine.get(it.get("session")) or next(iter(mine.values()), {})
    if s.get("lastStatus") in ("Stopped", "Error"):
        return line("session", "Session stopped" if s["lastStatus"] == "Stopped" else "Session in error", s.get("statusAt"))
    if it.get("note"):
        return line("note", it["note"], it.get("stageAt"))
    if s.get("lastStatus") == "Idle":  # not Waiting: that one shows a prompt
        return line("idle", "Session idle", s.get("statusAt"))
    stage = str(it.get("stage") or "")
    if stage:
        label = (labels or {}).get(stage.lower(), stage)
        return line("stage", label[:1].upper() + label[1:], it.get("stageAt"))
    return line("none", "In progress", it.get("stageAt"))


def message(it):
    """Where the answer to a message the maintainer sent the desk is, and when they last wrote: a reply on its card is
    the next question. None for any other item, and once the answer started work (another stage)."""
    asked = it.get("askedAt") or next((x["at"] for x in reversed(it.get("feed") or []) if x.get("ask") and x.get("of") == "desk"), None)
    if not asked or str(it.get("stage") or "").lower() != ASKED or it.get("state") in ENDED:
        return None
    answers = [a for a in (*(h.get("answer") for h in it.get("history") or []), it.get("answer")) if a]
    replies = [a for a in answers if a.get("button") != "Got it" or a.get("text")]
    read = answers and answers[-1] not in replies
    return {"status": f"You asked · {'answered in a card' if read or it.get('state') == 'open' else 'answering'}",
            "at": replies[-1].get("at") if replies else asked}


def left_status(it):
    """A parked item's: when its last card asked the maintainer, else since when it is parked."""
    asked = next((h["at"] for h in reversed(it.get("history") or []) if h.get("at")), None)
    return {"status": "Left for now", **({"asked": asked} if asked else {"at": it.get("stageAt")})}


def last_answer(it):
    """The item's last answer and when it was given, for its row in the list, also once the orchestrator
    read it. None for an ended item: its history keeps the answer and no marker is added to its row."""
    if (it.get("state") or "open") in ENDED:
        return None
    a, at = it.get("answer"), None
    if not a:
        h = next((h for h in reversed(it.get("history") or []) if h.get("answer")), None)
        if not h:
            return None
        a, at = h["answer"], h.get("closedAt")
    line = a.get("summary") or answer_line(a)
    if not line:
        return None
    return {"at": a.get("at") or at, "summary": clip(line, SUMMARY_MAX)}


def summary(it, short=SHORT, desk=None, sessions=None):
    it = {**it, "url": links(it)[0]}
    out = {"group": group_of(it, desk)}
    for k in SUMMARY:
        v = it.get(k)
        if v in (None, "", [], {}) or (k == "parked" and v is not True):
            continue
        out[k] = v
    if la := last_answer(it):
        out["lastAnswer"] = la
    for k, n in short.items():
        if k in out:
            out[k] = clip(out[k], n)
    out.update(due_public(it))
    if said := message(it):
        out["message"] = said
    if it.get("card"):
        out["card"] = {"n": it["card"].get("n")}
    if hold := hold_ms(it):
        out["holdMs"] = hold
    if it.get("state") not in ENDED:
        said = status_line(it, sessions, {s[0]: s[1] for s in desk.stages} if desk else None)
        # typed text the row already has (its note, its stage) is not sent twice
        if said["of"] not in ("note", "stage", "none") and (said["of"] != "card" or said["text"] != it.get("note")):
            out["line"] = {**said, "text": clip(said["text"], LINE_MAX)}
    return out


def hold_ms(it):
    """How long the item's answer still waits before the orchestrator hears of it, in ms: the page counts from
    when it gets this, so a clock set apart from the worker's does not matter."""
    until = (it.get("answer") or {}).get("holdUntil")
    if not until:
        return 0
    return max(0, round((datetime.fromisoformat(until.replace("Z", "+00:00")) - datetime.now(timezone.utc)).total_seconds() * 1000))


TAGS = re.compile(r"<[^>]+>|[*_`#>]+")


def waiting(did, it):
    """An item that waits for the maintainer, in a line for the overview: which, since when, and what it asks.
    None for an item that does not wait: an answered or ended item is not in the waiting list."""
    if (it.get("state") or "open") != "open":
        return None
    c = it.get("card") or {}
    out = {"desk": did, "key": it["key"], "title": clip(it.get("title"), 120), "num": it.get("num"), "repo": it.get("repo"),
           "at": c.get("at") or it.get("updatedAt"), "ask": clip(card_ask(it), LINE_MAX)}
    return {k: v for k, v in out.items() if v not in (None, "")}


def session_state(s):
    """A session's lifecycle word, derived from its archived flag and last aoe status."""
    if s.get("archived"):
        return "archived"
    st = s.get("lastStatus")
    if st is None and s.get("state") in ("running", "idle", "stopped"):
        return s["state"]  # attach's first classification, until a poll observes a status
    if st in ("Idle", "Waiting"):
        return "idle"
    if st in ("Stopped", "Error"):
        return "stopped"
    return "running"


def session_rows(it, sessions):
    """The item's sessions as rows shown with its context: {id, role?, status?, state?, archived?}.
    Live sessions come first, oldest first; then the archived ones."""
    rows = []
    for sid, s in (sessions or {}).items():
        if not isinstance(s, dict) or s.get("key") != it.get("key"):
            continue
        st = session_state(s)
        row = {"id": sid, **{k: v for k, v in (("role", s.get("role")), ("status", s.get("lastStatus")), ("state", st)) if v},
               **({"archived": True} if st == "archived" else {})}
        rows.append((st == "archived", s.get("created") or "", row))
    rows.sort(key=lambda x: (x[0], x[1]))
    return [r for _, _, r in rows]


def recent(rows, n=3):
    """At most n session rows for the card: the newest live rows first, then archived ones to fill; live first."""
    live = [r for r in rows if not r.get("archived")]
    archived = [r for r in rows if r.get("archived")]
    if len(live) >= n:
        return live[-n:]
    return live + archived[-(n - len(live)):]


def context(it, sessions=None):
    """The item's context for the top of its card: about, origin (and its link), now, and the
    aoe status of each of its sessions. None for an item that has none of either."""
    rows = session_rows(it, sessions)
    ctx = {k: it[k] for k in ("about", "origin", "originUrl", "now") if it.get(k)}
    if not ctx and not rows:
        return None
    if rows:
        ctx["sessions"] = recent(rows)
    return ctx


def is_review(card):
    """Whether the drafts on the card are a review (card.review), not replies."""
    return any(r.get("kind") for r in card.get("replies") or [])


def words_id(text):
    return WORDS_ID + hashlib.sha256(text.encode(errors="replace")).hexdigest()[:24]


def folded(x, field="text"):
    """{text}, long, as the page gets it: how it begins, and under "more" what to ask for to have it whole (Worker.words)."""
    text = x.get(field) or ""
    if len(text) <= WORDS_SHOWN:
        return x
    return {**x, field: text[:WORDS_SHOWN].rstrip() + "…",
            "more": {"id": words_id(text), "type": "text/plain", "size": len(text.encode(errors="replace"))}}


def answer_words(a):
    """The maintainer's texts in an answer."""
    return [a.get("text"), *(x.get("other") for x in a.get("answers") or [])]


def own_words(it):
    """Every text of the maintainer's on an item."""
    said = [it.get("answer"), *(h.get("answer") for h in list(it.get("history") or []))]
    return [t for t in (*(x.get("text") for x in list(it.get("feed") or []) if x.get("by") == "you"),
                        *(t for a in said if a for t in answer_words(a))) if t]


def short_words(r):
    return {**r, "answer": folded(r["answer"])} if r.get("answer") else r


def shown(h):
    """A closed card as the page shows it."""
    return short_words(record(h))


def for_page(f):
    """A full item with the maintainer's long texts folded: the page has one entry for every desk."""
    f = {**f, "feed": [folded(x) if x.get("by") == "you" else x for x in f["feed"]],
         "history": [short_words(h) for h in f["history"]]}
    if f.get("answer"):
        a = folded(f["answer"])
        f["answer"] = {**a, **({"answers": [folded(x, "other") for x in a["answers"]]} if a.get("answers") else {})}
    return f


def record(h):
    """A closed card's record for the page: its answer in a line."""
    out = {k: h[k] for k in ("n", "at", "body", "questions", "buttons", "closed", "closedAt") if h.get(k)}
    if h.get("replies") and not is_review(h):
        out["replies"] = len(h["replies"])
    a = h.get("answer")
    if a:
        out["answer"] = {**{k: a[k] for k in ("at", "button", "text", "files", "review", "from", "label") if a.get(k)},
                         "summary": a.get("summary") or answer_line(a)}
        others = [x for x in a.get("answers") or [] if x.get("other")]
        if others and len("; ".join(picked(a))) > SUMMARY_MAX:  # cut in the summary
            out["answer"]["others"] = [folded({"header": x["header"], "text": x["other"]}) for x in others]
    if h.get("reports"):
        out["reports"] = h["reports"][-5:]
    return out


def full(it, sessions=None, desk=None):
    """The item as the card view shows it."""
    out = summary(it, {}, desk, sessions)
    if links(it)[1]:
        out["prUrl"] = links(it)[1]
    ctx = context(it, sessions)
    if ctx:
        out["context"] = ctx
    c = it.get("card") or {}
    if c:
        out["card"] = {"n": c.get("n"), "body": c.get("body") or "",
                       **{k: c[k] for k in ("questions", "buttons", "replies", "outdated", "rewritten", "diff") if c.get(k)},
                       **({"media": len(c["media"])} if c.get("media") else {})}
        if c.get("replies"):
            out["card"]["replies"] = [{**r, **({"quote": q} if (q := quote(it, r)) else {})} for r in c["replies"]]
    if it.get("answer"):
        a = it["answer"]  # with no edited text: the page shows which changed, and Undo finds them as typed
        out["answer"] = {**{k: v for k, v in a.items() if k != "holdUntil"},
                         **({"replies": [{k: e[k] for k in ("i", "skip") if k in e} for e in a["replies"]]}
                            if a.get("replies") else {})}
    pr = pr_line(it)
    if pr:
        out["watch"] = pr
    out["feed"] = list(it.get("feed") or [])[-30:]
    out["history"] = [record(h) for h in (it.get("history") or [])][-HISTORY_SHOWN:]
    return out


def ordered(items, order):
    """The orchestrator's order first, then the rest, oldest change first; ended items last."""
    rank = {k: i for i, k in enumerate(order or [])}
    return sorted(items.values(), key=lambda it: (it.get("state") in ENDED, rank.get(it["key"], len(rank)),
                                                  it.get("updatedAt") or ""))


def shrink(f):
    """A full item smaller: its last lines and records, then its texts cut (no answer from a cut card)."""
    f["history"] = [{**h, "body": clip(h.get("body"), 300)} for h in f["history"][-3:]]
    f["feed"] = [{**x, "text": clip(x.get("text"), 600)} for x in f["feed"][-8:]]


def build(data, focus_key=None, ctx=None, limit=LIMIT - MARGIN, extra=None, status=None, recent=(), media=None, desk=None, latest=None, panes=None, avail=None):
    """The payload for the page. `latest` goes first when there is no room. Trims, in order: summary text, ended items, other summaries, the
    focused item's feed and records, and last its card's body (the page then sends no answer from it).
    Its card's media then take what room is left, or can be made without a row or a word of the card going (add_media)."""
    items = data["items"]
    order = ordered(items, data["orch"].get("order"))
    payload = {"v": 1, "status": status if status is not None else data.get("status") or {},
               "items": [summary(it, desk=desk, sessions=data.get("sessions")) for it in order], "focus": None, "omitted": 0,
               "omittedDone": 0}
    if ctx:
        payload["ctx"] = ctx
    payload.update(extra or {})
    if focus_key in items:
        payload["focus"] = for_page(full(items[focus_key], data.get("sessions"), desk))
        if panes:
            payload["focus"]["panes"] = list(panes)
    if size(payload) <= limit:
        add_media(payload, media, limit)
        add_details(payload, order, focus_key, recent, limit, data.get("sessions"), desk, avail)
        if latest and size({**payload, "latest": latest}) <= limit:
            payload["latest"] = latest
        return payload
    held = hold_panes(payload)  # pane names are optional: drop them before trimming, and put back what fits after
    payload["items"] = short(payload["items"])
    if size(payload) > limit:  # the last-answer marker is optional: drop it before dropping rows
        for s in payload["items"]:
            s.pop("lastAnswer", None)
    if size(payload) > limit:
        keep = [s for s in payload["items"] if s.get("state") not in ENDED or s["key"] == focus_key]
        kept = {s["key"] for s in keep}
        payload["omitted"] += len(payload["items"]) - len(keep)
        payload["omittedDone"] += sum(s.get("group") == "done" for s in payload["items"] if s["key"] not in kept)
        payload["items"] = keep
    reserve_omitted_done_rev(payload)
    stay = {focus_key, *(s["key"] for s in payload["items"] if s.get("holdMs"))}  # without its row a held answer has no Undo
    f = payload["focus"]
    if f and size(payload) > limit and "lastAnswer" in f:  # the marker is optional: drop it before dropping rows
        del f["lastAnswer"]
    while size(payload) > limit and len(payload["items"]) > 1:
        drop = next((i for i in range(len(payload["items"]) - 1, -1, -1)
                     if payload["items"][i]["key"] not in stay and payload["items"][i].get("state") != "open"), None)
        if drop is None:
            drop = next((i for i in range(len(payload["items"]) - 1, -1, -1) if payload["items"][i]["key"] not in stay), None)
        if drop is None:
            break
        row = payload["items"].pop(drop)
        payload["omitted"] += 1
        payload["omittedDone"] += row.get("group") == "done"
        reserve_omitted_done_rev(payload)
    if f and size(payload) > limit and any("quote" in r for r in (f.get("card") or {}).get("replies") or []):
        f["card"]["replies"] = [{k: v for k, v in r.items() if k != "quote"} for r in f["card"]["replies"]]
    if f and size(payload) > limit:
        shrink(f)
    for k in ("history", "feed"):  # the oldest first: an older answer never costs the card its own
        while f and f.get("card") and f[k] and size(payload) > limit:
            f[k] = f[k][1:]
    if f and (f.get("card") or {}).get("replies") and size(payload) > limit:
        # drafts are cut last, as a cut card can't be answered: the rest of the item makes way first
        if f.get("context"):
            f["context"] = {k: clip(v, 300) if k in ("about", "origin", "now") else v for k, v in f["context"].items()}
        if size(payload) > limit:
            f.pop("context", None)
        if size(payload) > limit:
            f["card"]["replies"] = [{**r, "body": clip(r["body"], 400)} for r in f["card"]["replies"]]
            f["card"]["cut"] = True
    if f and f.get("card") and size(payload) > limit:
        f["card"]["body"] = clip(f["card"]["body"], 1500)
        f["card"]["cut"] = True
    if f and size(payload) > limit:
        payload["focus"] = {k: f[k] for k in ("key", "title", "stage", "state", "group") if k in f}
        payload["focus"]["cut"] = True
    add_media(payload, media, limit)
    if payload["omittedDone"]:
        kept = {s["key"] for s in payload["items"]}
        rows = [{"key": it["key"], "title": clip(it.get("title") or it["key"], 200),
                 "result": clip(it.get("result"), 400) if it.get("result") else None,
                 "closedAt": it.get("closedAt") or None}
                for it in order if group_of(it, desk) == "done" and it["key"] not in kept]
        payload["omittedDoneRev"] = omitted_done_rev(rows)
    restore_panes(payload, held, limit)
    return payload


def hold_panes(payload):
    """The pane names removed from the payload before trimming: {focus: names, details: {key: names}}."""
    held = {}
    f = payload.get("focus")
    if f and "panes" in f:
        held["focus"] = f.pop("panes")
    for k, d in (payload.get("details") or {}).items():
        if "panes" in d:
            held.setdefault("details", {})[k] = d.pop("panes")
    return held


def restore_panes(payload, held, limit):
    """Put back the pane names the trims left room for, the focused item first, then its details."""
    if not held:
        return
    f = payload.get("focus")
    if "focus" in held and f and "cut" not in f and size({**payload, "focus": {**f, "panes": held["focus"]}}) <= limit:
        f["panes"] = held["focus"]
    for k, names in (held.get("details") or {}).items():
        d = (payload.get("details") or {}).get(k)
        if d and size({**payload, "details": {**payload["details"], k: {**d, "panes": names}}}) <= limit:
            d["panes"] = names


def omitted_done_rev(rows):
    """The revision of omitted Done rows (key, title, result, closedAt), for the payload and the read reply."""
    left = [[r["key"], r.get("title") or r["key"], r.get("result") or None, r.get("closedAt") or None] for r in rows]
    return hashlib.sha256(json.dumps(left, separators=(",", ":")).encode()).hexdigest()[:16]


def reserve_omitted_done_rev(payload):
    """Keep room for the omitted Done revision key in the payload's budget as soon as it is owed, so setting it
    after the last fit check cannot take the payload over the limit. It is the same 16 hex characters as the revision."""
    if payload["omittedDone"] and "omittedDoneRev" not in payload:
        payload["omittedDoneRev"] = "0" * 16


def latest(items, n=6, each=2):
    """The last lines of the items' updates, the newest first and at most `each` of one item, for the page of a desk
    with no card open."""
    from .phone import plain
    lines = [{"key": it["key"], "at": x["at"], "by": x.get("by"), "text": clip(" ".join(plain(x.get("text")).split()), 200)}
             for it in items.values() for x in (it.get("feed") or [])[-each:] if x.get("at")]
    return sorted(lines, key=lambda x: x["at"], reverse=True)[:n]


def short(rows):
    """The rows with their long texts cut to one line; the last-answer marker is clipped too, since it is
    optional and must not push the payload over budget."""
    out = []
    for s in rows:
        s = {k: clip(v, 80) if k in SHORT else v for k, v in s.items()}
        if "line" in s:
            s["line"] = {**s["line"], "text": clip(s["line"]["text"], 80)}
        if isinstance(s.get("lastAnswer"), dict):
            s["lastAnswer"] = {**s["lastAnswer"], "summary": clip(s["lastAnswer"].get("summary", ""), 80)}
        out.append(s)
    return out


def bare(media):
    """The media with no previews: what the page needs to ask for the pictures."""
    return {**media, "items": [{k: v for k, v in m.items() if k not in ("src", "poster")} for m in media["items"]]}


def add_media(payload, media, limit):
    """The media of the focused card, with its previews when they fit, else its names and ids. Its room comes from
    the rows' texts, then from the item's feed and records, never from a row or the card; past that, as many
    in order as fit."""
    if not (media and media.get("items")):
        return
    rows, names = payload["items"], bare(media)
    for items, m in ((rows, media), (short(rows), media), (rows, names), (short(rows), names)):
        if size({**payload, "items": items, "media": m}) <= limit:
            payload.update(items=items, media=m)
            return
    payload["items"] = short(rows)
    if "feed" in (payload["focus"] or {}):
        shrink(payload["focus"])
    for n in range(len(names["items"]), 0, -1):
        payload["media"] = {**names, "items": names["items"][:n]}
        if compact(payload) <= limit:
            return
    del payload["media"]


def add_details(payload, order, focus_key, recent, limit, sessions, desk=None, avail=None):
    """Full items beyond the focused one, so the page opens them with no wait: the focused item's
    neighbours in Needs you, then the ones opened most recently, each whole and only while it fits.
    `avail(item)` is the item's pane names, the same list the focused item carries."""
    need = [it["key"] for it in order if it.get("state") == "open"]
    want = []
    if focus_key in need:
        i = need.index(focus_key)
        want += need[i + 1:i + 2] + need[max(0, i - 1):i]
    by_key = {it["key"]: it for it in order}
    want += [k for k in reversed(list(recent or ())) if k in by_key]
    details = {}
    for k in want:
        if k == focus_key or k in details or len(details) >= DETAILS_MAX:
            continue
        details[k] = for_page(full(by_key[k], sessions, desk))
        if avail and (names := avail(by_key[k])):
            details[k]["panes"] = list(names)
        payload["details"] = details
        if size(payload) > limit:
            del details[k]
    if not details:
        payload.pop("details", None)
