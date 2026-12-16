"""The page state pushed with ui.state.set: every item's summary in the orchestrator's order,
the focused item in full (its context, its card, its feed and its cards' records),
kept under the host's 64 KiB payload cap (docs/framework.md "The page schema")."""
import base64
import json
import re
import zlib

from .card import summary as answer_line
from .watch import line as watch_line

LIMIT = 64 * 1024
MARGIN = 1024  # headroom for the host's own framing of the payload
ENDED = ("done", "dropped")
SUMMARY = ("key", "title", "url", "num", "repo", "author", "stage", "state", "parked", "note", "result",
           "updatedAt", "session", "closedAt", "sessionGone", "lastFeed")
SHORT = {"result": 400, "title": 200, "note": 300}
DETAILS_MAX = 6
HISTORY_SHOWN = 12


def size(obj):
    """Bytes of the payload as JSON with non-ASCII escaped: an upper bound on any compact
    serialization the host does."""
    return len(json.dumps(obj).encode())


def pack(obj):
    """The object in a third or less of its bytes, for a page that holds more than fits (the page's unpack.ts)."""
    return {"z": base64.b64encode(zlib.compress(json.dumps(obj, separators=(",", ":")).encode())).decode()}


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


def summary(it, short=SHORT):
    it = {**it, "url": links(it)[0]}
    out = {}
    for k in SUMMARY:
        v = it.get(k)
        if v in (None, "", [], {}) or (k == "parked" and v is not True):
            continue
        out[k] = v
    for k, n in short.items():
        if k in out:
            out[k] = clip(out[k], n)
    if it.get("card"):
        out["card"] = {"n": it["card"].get("n")}
    return out


TAGS = re.compile(r"<[^>]+>|[*_`#>]+")


def waiting(did, it):
    """An item that waits for the maintainer, in a line for the overview: which, since when, and what it asks."""
    c = it.get("card") or {}
    q = next((q.get("text") for q in c.get("questions") or []), None)
    ask = q or it.get("note") or next((x for x in (TAGS.sub(" ", x).strip() for x in (c.get("body") or "").splitlines()) if x), "")
    out = {"desk": did, "key": it["key"], "title": clip(it.get("title"), 120), "num": it.get("num"), "repo": it.get("repo"),
           "at": c.get("at") or it.get("updatedAt"), "ask": clip(" ".join(str(ask).split()), 140)}
    return {k: v for k, v in out.items() if v not in (None, "")}


def context(it, sessions=None):
    """The item's context for the top of its card: about, origin (and its link), now, and the
    aoe status of each of its sessions. None for an item that has none."""
    ctx = {k: it[k] for k in ("about", "origin", "originUrl", "now") if it.get(k)}
    if not ctx:
        return None
    rows = [{"id": sid, **{k: v for k, v in (("role", s.get("role")), ("status", s.get("lastStatus"))) if v}}
            for sid, s in (sessions or {}).items()
            if isinstance(s, dict) and s.get("key") == it.get("key")]
    if rows:
        ctx["sessions"] = rows[-3:]
    return ctx


def is_review(card):
    """Whether the drafts on the card are a review (card.review), not replies."""
    return any(r.get("kind") for r in card.get("replies") or [])


def record(h):
    """A closed card's record for the page: its answer in a line."""
    out = {k: h[k] for k in ("n", "at", "body", "questions", "buttons", "closed", "closedAt") if h.get(k)}
    if h.get("replies") and not is_review(h):
        out["replies"] = len(h["replies"])
    a = h.get("answer")
    if a:
        out["answer"] = {**{k: a[k] for k in ("at", "button", "text", "review") if a.get(k)},
                         "summary": a.get("summary") or answer_line(a)}
    if h.get("reports"):
        out["reports"] = h["reports"][-5:]
    return out


def full(it, sessions=None):
    """The item as the card view shows it."""
    out = summary(it, {})
    if links(it)[1]:
        out["prUrl"] = links(it)[1]
    ctx = context(it, sessions)
    if ctx:
        out["context"] = ctx
    c = it.get("card") or {}
    if c:
        out["card"] = {"n": c.get("n"), "body": c.get("body") or "",
                       **{k: c[k] for k in ("questions", "buttons", "replies", "outdated") if c.get(k)}}
    if it.get("answer"):
        a = it["answer"]  # with no edited text: the page shows which changed, and Undo finds them as typed
        out["answer"] = {**a, **({"replies": [{k: e[k] for k in ("i", "skip") if k in e} for e in a["replies"]]}
                                 if a.get("replies") else {})}
    pr = watch_line(it)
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


def build(data, focus_key=None, ctx=None, limit=LIMIT - MARGIN, extra=None, status=None, recent=(), media=None):
    """The payload for the page. Trims, in order: summary text, ended items, other summaries, the
    focused item's feed and records, and last its card's body (the page then sends no answer from it)."""
    items = data["items"]
    order = ordered(items, data["orch"].get("order"))
    payload = {"v": 1, "status": status if status is not None else data.get("status") or {},
               "items": [summary(it) for it in order], "focus": None, "omitted": 0}
    if ctx:
        payload["ctx"] = ctx
    payload.update(extra or {})
    if focus_key in items:
        payload["focus"] = full(items[focus_key], data.get("sessions"))
    if size(payload) <= limit:
        add_media(payload, media, limit)
        add_details(payload, order, focus_key, recent, limit, data.get("sessions"))
        return payload
    payload["items"] = [summary(it, {k: 80 for k in SHORT}) for it in order]
    if size(payload) > limit:
        keep = [s for s in payload["items"] if s.get("state") not in ENDED or s["key"] == focus_key]
        payload["omitted"] += len(payload["items"]) - len(keep)
        payload["items"] = keep
    while size(payload) > limit and len(payload["items"]) > 1:
        drop = next((i for i in range(len(payload["items"]) - 1, -1, -1)
                     if payload["items"][i]["key"] != focus_key and payload["items"][i].get("state") != "open"), None)
        if drop is None:
            drop = next((i for i in range(len(payload["items"]) - 1, -1, -1) if payload["items"][i]["key"] != focus_key), None)
        if drop is None:
            break
        payload["items"].pop(drop)
        payload["omitted"] += 1
    f = payload["focus"]
    if f and size(payload) > limit:
        shrink(f)
    if f and is_review(f.get("card") or {}) and size(payload) > limit:
        # a drafted review is never cut (card.REVIEW_SENT): the rest of the item makes way
        f["feed"], f["history"] = [], []
        if f.get("context"):
            f["context"] = {k: clip(v, 300) if k in ("about", "origin", "now") else v for k, v in f["context"].items()}
    if f and (f.get("card") or {}).get("replies") and size(payload) > limit:
        f["card"]["replies"] = [{**r, "body": clip(r["body"], 400)} for r in f["card"]["replies"]]
        f["card"]["cut"] = True
    if f and f.get("card") and size(payload) > limit:
        f["card"]["body"] = clip(f["card"]["body"], 1500)
        f["card"]["cut"] = True
    if f and size(payload) > limit:
        payload["focus"] = {k: f[k] for k in ("key", "title", "stage", "state") if k in f}
        payload["focus"]["cut"] = True
    add_media(payload, media, limit)
    return payload


def add_media(payload, media, limit):
    """The focused card's media, in order, while it fits; one that does not fit goes as its caption."""
    if not media or not media.get("items"):
        return
    out = []
    payload["media"] = {"key": media["key"], "items": out}
    for m in media["items"]:
        out.append(m)
        if (m.get("src") or m.get("poster")) and size(payload) > limit:
            out[-1] = {**{k: v for k, v in m.items() if k not in ("src", "poster")},
                       "why": m.get("why") or "too large to show with this card"}
        if size(payload) > limit:
            out.pop()
            break
    if not out:
        del payload["media"]


def add_details(payload, order, focus_key, recent, limit, sessions):
    """Full items beyond the focused one, so the page opens them with no wait: the focused item's
    neighbours in Needs you, then the ones opened most recently, each whole and only while it fits."""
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
        details[k] = full(by_key[k], sessions)
        payload["details"] = details
        if size(payload) > limit:
            del details[k]
    if not details:
        payload.pop("details", None)
