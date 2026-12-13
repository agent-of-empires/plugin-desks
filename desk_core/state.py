"""The page state pushed with ui.state.set: every card's summary plus the one focused
card in full, kept under the host's 64 KiB payload cap. Each summary carries the
orchestrator's section, note and recommended button; the full card its body ("brief");
cards come in the orchestrator's order."""
import json

LIMIT = 64 * 1024
MARGIN = 1024  # headroom for the host's own framing of the payload

SUMMARY = ("key", "repo", "kind", "num", "title", "author", "url", "head7", "state", "rec", "recNote",
           "fit", "verdict", "blocked", "dismissOnly", "result", "doneAt", "decision", "session",
           "opened", "what", "draftFor", "updatedAt", "section", "note",
           "pinned", "headMoved", "back", "queue", "reviewAgain", "checks",
           "movedTo", "again", "stack", "noDraft", "waitOn", "closed", "sessionClosed", "setAsideAt",
           "offer", "admin", "ready")
# what the page shows of a decision: the shown text and the effects stay with the orchestrator
DECISION = ("action", "reason", "note", "rewrite", "at", "takenAt", "dismiss", "picks")
SHORT = {"recNote": 300, "what": 300, "result": 400, "title": 200, "note": 300}
FULL_LISTS = ("findings", "inline", "qa", "stale", "items")


def size(obj):
    """Bytes of the payload as JSON with spaces after separators and non-ASCII escaped:
    an upper bound on any compact serialization the host does."""
    return len(json.dumps(obj).encode())


def clip(s, n):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"


def summary(card, short=SHORT):
    out = {k: card[k] for k in SUMMARY if card.get(k) not in (None, "", [])}
    for k, n in short.items():
        if k in out:
            out[k] = clip(out[k], n)
    if isinstance(out.get("decision"), dict):
        out["decision"] = {k: v for k, v in out["decision"].items() if k in DECISION}
    if card.get("kind") == "pr" and card.get("stale"):
        out["stale"] = [{"login": s["login"], "head7": s.get("head7", "")} for s in card["stale"]]
    if card.get("kind") == "ci":
        out["items"] = [{k: i.get(k) for k in ("num", "title", "author", "url", "head7", "risk", "first",
                                               "approved", "since")} for i in card.get("items") or []]
    return out


def section_of(c, v):
    """Where the orchestrator put a card: the maintainer's Bring back (pinned) wins; an unplaced
    card needs him, unless its PR moved since the draft ("": it waits for a new review)."""
    if c.get("pinned"):
        return "needs_you"
    return (v or {}).get("section") or ("" if c.get("headMoved") else "needs_you")


def placed(cards, view):
    """Cards with the orchestrator's section and note, in its order: ordered keys first,
    then the rest oldest-updated first."""
    view = view or {}
    rank = {k: i for i, k in enumerate(view.get("order") or [])}
    out = []
    for c in cards.values():
        v = (view.get("cards") or {}).get(c["key"]) or {}
        section = section_of(c, v)
        # the orchestrator's body (the full card only: it is too long for every summary) and its pick
        out.append({**c, "section": section, **({"note": v["note"]} if v.get("note") else {}),
                    **({"brief": v["body"]} if v.get("body") else {}), **({"rec": v["rec"]} if v.get("rec") else {})})
    return sorted(out, key=lambda c: (c.get("state") == "done", rank.get(c["key"], len(rank)),
                                      c.get("updatedAt") or ""))


def build(data, focus_key=None, ctx=None, limit=LIMIT - MARGIN, view=None, extra=None, recent=(), media=None):
    """The payload for the page. Trims, in order: the log, summary text, done cards, the
    focused card's long text and lists, other summaries, and last the focused body (which
    the page then refuses to post), until it fits."""
    cards = data["cards"]
    order = placed(cards, view)
    by_key = {c["key"]: c for c in order}
    payload = {
        "v": 1,
        "status": data.get("status") or {},
        "cards": [summary(c) for c in order],
        "focus": None,
        "omitted": 0,
    }
    if ctx:
        payload["ctx"] = ctx
    for k, v in (extra or {}).items():
        payload[k] = v[:50] if isinstance(v, list) else v
    if focus_key and focus_key in cards:
        payload["focus"] = dict(by_key[focus_key])
    if size(payload) <= limit:
        add_media(payload, media, limit)
        add_details(payload, order, by_key, focus_key, recent, limit)
        return payload

    tight = {k: 80 for k in SHORT}
    payload["cards"] = [summary(c, tight) for c in order]
    if size(payload) <= limit:
        return payload
    keep = [s for s in payload["cards"] if s.get("state") != "done"]
    payload["omitted"] += len(payload["cards"]) - len(keep)
    payload["cards"] = keep
    if size(payload) <= limit:
        return payload

    f = payload["focus"]
    if f:
        # the body is what gets posted: it is cut last, and the page refuses to post a cut body
        for key in ("options", "related", "checked", "impact", "fitNote", "declineDraft"):
            if key in f:
                f[key] = clip(f[key], 300)
        if "brief" in f:
            f["brief"] = clip(f["brief"], 800)
        for key in FULL_LISTS:
            if isinstance(f.get(key), list):
                f[key] = [shrink(x, 400) for x in f[key]]
        if size(payload) > limit:
            for key in FULL_LISTS:
                if isinstance(f.get(key), list) and len(f[key]) > 10:
                    f["omitted_" + key] = len(f[key]) - 10
                    f[key] = f[key][:10]
    while size(payload) > limit and payload["cards"]:
        drop = next((i for i, s in enumerate(payload["cards"])
                     if s.get("key") != focus_key and s.get("state") in ("set_aside", "closed", "failed")), None)
        if drop is None:
            drop = next((i for i in range(len(payload["cards"]) - 1, -1, -1)
                         if payload["cards"][i].get("key") != focus_key), None)
        if drop is None:
            break
        payload["cards"].pop(drop)
        payload["omitted"] += 1
    if size(payload) > limit and f and "body" in f:
        f["body"] = clip(f["body"], 4000)
        f["bodyCut"] = True
    if size(payload) > limit and f:
        payload["focus"] = {k: f[k] for k in ("key", "kind", "num", "title", "state") if k in f}
        payload["focus"]["bodyCut"] = True
    add_media(payload, media, limit)
    return payload


def add_media(payload, media, limit):
    """The focused card's media, in order, while it fits; an image that does not fit goes as its link."""
    if not media or not media.get("items"):
        return
    items = []
    payload["media"] = {"key": media["key"], "items": items}
    for m in media["items"]:
        items.append(m)
        if (m.get("src") or m.get("poster")) and size(payload) > limit:
            items[-1] = {**{k: v for k, v in m.items() if k not in ("src", "poster")},
                         "why": m.get("why") or "too large to show with this card"}
        if size(payload) > limit:
            items.pop()
            break
    if not items:
        del payload["media"]


DETAILS_MAX = 6


def add_details(payload, order, by_key, focus_key, recent, limit):
    """Full cards beyond the focused one, so the page opens them with no wait: the focused
    card's neighbours in the list (next first), then the cards opened most recently. Each
    goes in whole or not at all, and only while the payload stays under the limit."""
    open_keys = [c["key"] for c in order if c.get("state") != "done"]
    want = []
    if focus_key in open_keys:
        i = open_keys.index(focus_key)
        want += open_keys[i + 1:i + 2] + open_keys[max(0, i - 1):i]
    want += [k for k in reversed(list(recent or ())) if k in by_key]
    details = {}
    for k in want:
        if k == focus_key or k in details or len(details) >= DETAILS_MAX:
            continue
        details[k] = dict(by_key[k])
        payload["details"] = details
        if size(payload) > limit:
            del details[k]
    if not details:
        payload.pop("details", None)


def shrink(x, n):
    if isinstance(x, str):
        return clip(x, n)
    if isinstance(x, dict):
        return {k: (clip(v, n) if isinstance(v, str) else v) for k, v in x.items()}
    return x
