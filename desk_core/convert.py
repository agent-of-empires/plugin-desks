"""A store from before the one card kind, in today's shape, at load (store.Store.convert). The only
place an old shape is read: every open card of any kind becomes the one kind with its body, its
choices as options and its context; a decision the orchestrator had not taken (or was carrying
out) is delivered to it as an answer; closed cards stay readable as records."""

from datetime import datetime, timezone

from .times import iso

OPEN = ("open", "failed")
DECIDED = ("decided", "working")
# what an old kind's buttons said, as plain buttons on the converted card (the orchestrator acts on them)
BUTTONS = {
    "start": ["Start", "Not now", "Drop"], "pr": ["Open PR", "Open as draft"], "stack": ["Open the stack"],
    "reply": ["Post reply", "Leave it"], "merge": ["Merge", "Not now"], "merge_stack": ["Merge the stack"],
    "task": ["Done", "Can't do it"], "new_issue": ["File it"], "comment": ["Post it"], "labels": ["Change them"],
    "rerequest": ["Re-request"], "dismiss": ["Dismiss it"], "plan": ["Approve plan", "Send back"],
    "demo": ["Looks right", "Send back"],
}
# the session events that still mean something; the rest served the old cards
EVENTS = ("session_file", "session_status", "purge", "rules_changed")
RENAMED = {"review_status": "session_status", "review_done": "session_file"}
ACTIONS = {"approve_plan": "Approve plan", "demo_ok": "Looks right", "open_draft": "Open as draft",
           "merge_admin": "Admin merge", "cant": "Can't do it"}
OLD_KEYS = ("decision", "updates", "lastUpdate", "idea", "rec", "head7", "offer", "job", "by", "prs", "prDraft",
            "prUrl", "head", "sessionGone")
STORE_KEYS = ("watch", "skips", "factCards", "legacy")
BODY_MAX = 6000  # a converted body, with its old shown texts folded in


def fold(summary, text):
    return f"<details><summary>{summary}</summary>\n\n{text}\n\n</details>"


def body_of(c, extra=()):
    """The old card's body with what it showed beside it: shown texts, steps, a failure."""
    parts = [str(c.get("body") or "").strip()]
    for s in c.get("steps") or []:
        parts.append(f"- {s.get('text') or ''}" + (f"\n  <code>{s['command']}</code>" if s.get("command") else ""))
    for label, text in extra:
        if text:
            parts.append(fold(label, text))
    for field, text in (c.get("shown") or {}).items():
        if isinstance(text, list):
            text = "\n".join(f"- {x.get('path')}:{x.get('line')}: {x.get('text')}" for x in text if isinstance(x, dict))
        if text:
            parts.append(fold({"title": "Title", "body": "The text to post"}.get(field, "Drafted text"), str(text)))
    body = "\n\n".join(p for p in parts if p)
    return body if len(body) <= BODY_MAX else body[:BODY_MAX - 1] + "…"


def card_of(c, buttons=None, extra=()):
    """An old card as the one kind: body, questions (choices become one question), or buttons."""
    out = {"n": c.get("n") or 1, "at": c.get("asOf") or c.get("at"), "body": body_of(c, extra) or "(no text)"}
    if c.get("questions"):
        out["questions"] = c["questions"]
    elif c.get("choices"):
        opts = [{"label": x.get("label") or x.get("id"), **({"text": x["text"][:200]} if x.get("text") else {}),
                 **({"rec": True} if x.get("pick") else {})} for x in c["choices"]][:4]
        opts.sort(key=lambda o: not o.get("rec"))
        out["questions"] = [{"id": "q1", "header": "Choice", "text": "Which one?", "options": opts}]
    else:
        labels = buttons if buttons is not None else BUTTONS.get(c.get("kind"), [])
        if labels:
            out["buttons"] = [{"label": b, **({"rec": True} if i == 0 and c.get("rec") else {})}
                              for i, b in enumerate(labels)]
    session = c.get("session") or (c.get("source") or {}).get("session")
    if session:
        out["session"] = session
    if c.get("media"):
        out["media"] = c["media"]
    return out


def answer_of(d):
    """An old decision as an answer: the button's label, the form's answers, the note."""
    action = str(d.get("action") or "")
    label = d.get("label") or ACTIONS.get(action) or action.replace("_", " ").capitalize()
    return {"at": d.get("at"), **({"button": label} if label and label != "Answered" else {}),
            **({"answers": d["answers"]} if d.get("answers") else {}),
            **({"text": d["note"]} if d.get("note") else {})}


def record_of(h):
    """An old history entry (kind, n, action, label, choice, note, result, at) as a card record."""
    result = str(h.get("result") or "")
    closed = ("answered" if h.get("action") else "replaced" if result.startswith("Replaced") else
              "set aside" if h.get("action") == "set_aside" else "withdrawn")
    choice = h.get("choice")
    choice = choice.get("label") if isinstance(choice, dict) else choice
    ans = {**({"button": h["label"]} if h.get("label") and h["label"] != "Answered" else {}),
           **({"summary": str(choice)} if choice else {}), **({"text": h["note"]} if h.get("note") else {})}
    return {"n": h.get("n"), "at": h.get("at"), "body": h.get("body") or "", "was": h.get("kind"),
            **({"answer": {"at": h.get("at"), **ans}} if ans and h.get("action") else {}),
            "closed": closed, "closedAt": h.get("at"),
            "reports": [{"at": h.get("at"), "text": result}] if result else []}


def item(it, events, card=None, buttons=None, extra=(), notes=None):
    """One item in today's shape. card: its old open card (a desk's own projection), else it["card"]."""
    old = card if card is not None else (it.get("card") or {})
    notes = notes if notes is not None else []
    d = it.get("decision") or {}
    state = it.get("state") or "active"
    it["feed"] = [{"at": u.get("at"), "by": "orch", "text": u.get("text") or ""} for u in it.get("updates") or []
                  if isinstance(u, dict)][-30:]
    if it.get("lastUpdate"):
        it["lastFeed"] = it["lastUpdate"]
    it["history"] = [h if "closed" in h else record_of(h) for h in it.get("history") or [] if isinstance(h, dict)]
    if it.get("idea") and not it.get("origin"):
        it["origin"] = "Your New work: " + " ".join(str(it["idea"]).split())[:300]
    new = card_of(old, buttons, extra) if old else None
    now = iso(datetime.now(timezone.utc))
    if state in OPEN and new:
        if state == "failed" and it.get("result"):
            new["body"] += "\n\n" + fold("Why it failed before", str(it["result"]))
        it.update({"card": new, "state": "open"})
    elif state in DECIDED and new:  # the orchestrator reads it as any answer, and the card closes then
        a = answer_of(d)
        it.update({"card": new, "state": "answered", "answer": {"n": new["n"], **a, "at": a.get("at") or now}})
        events.append({"type": "answer", "key": it["key"], "card": new["n"]})
        if state == "working":
            notes.append(f"{it['key']}: you were carrying out its answer when the desk changed; finish it with "
                         "your own tools")
    elif new:  # set aside, or ended with a card
        it["history"].append({**new, "closed": "set aside" if state == "set_aside" else "ended",
                              "closedAt": it.get("setAsideAt") or now, "reports": []})
        it["card"] = None
        if state not in ("done", "dropped"):
            it["state"] = "active"
    else:
        it["card"] = None
        if state not in ("done", "dropped"):
            it["state"] = "active"
    if it.get("state") != "answered":
        it["answer"] = None
    for k in OLD_KEYS:
        it.pop(k, None)
    return it


def store(data, items=None):
    """The whole store: each item through item() (or the desk's own, given), the store's old
    sections dropped, and every answer delivered as an event for the orchestrator."""
    events, notes = [], []
    for key, it in list(data.get("items", {}).items()):
        data["items"][key] = (items or item)(it, events, notes=notes)
    for k in STORE_KEYS:
        data.pop(k, None)
    o = data.get("orch") or {}
    o["events"] = [{**e, "type": RENAMED.get(e.get("type"), e.get("type"))} for e in o.get("events") or []
                   if RENAMED.get(e.get("type"), e.get("type")) in EVENTS]
    o["events"] = (o["events"] + [{**e, "now": True} for e in events])[-50:]
    o["notes"] = (list(o.get("notes") or []) + ["The desk changed: every card is now one kind you write, and you carry "
                                                "out answers with your own tools, as your new brief says"
                                                + ("; answers from before come with these events." if events else "."),
                                                *notes])[-20:]
    o["briefed"] = False  # the commands changed: the full brief again
    o.pop("view", None)
    data["orch"] = o
    return data
