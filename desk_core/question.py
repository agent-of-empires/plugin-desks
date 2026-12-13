"""The question card, every desk's: the orchestrator's body and two to six options, one button
each, each with its own note field (optional, required or none), one of them recommended. A
click records the decision; its one effect relays the pick and the note to the session named on
the card (the one whose file it answers, or "session"). With no session the decision goes to the
orchestrator as an event and closes when it takes it: it acts on the answer as the desk
instructions say. Nothing here reaches GitHub."""
import re

from .desk import Button, Done, Effect, Kind, Refused
from .flow import CommandError

ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,19}$")
NOTES = ("optional", "required", "none")
MIN, MAX = 2, 6


def kind(extra=(), label="Question", states=("open", "failed")):
    """The question kind: a button per option, then the desk's own (Drop, Set aside)."""
    return Kind("question", label, [Button("pick", "", choice=True, states=states), *extra], choices=True, media=True)


def options(p):
    """The card's options from "options" (or "choices"): [{id, label, text?, note?, rec?}]."""
    cs = p.get("options", p.get("choices"))
    if not isinstance(cs, list) or not MIN <= len(cs) <= MAX:
        raise CommandError(f'options: {MIN} to {MAX} of {{"id", "label", "text"?, "note"?: "optional" | "required" | '
                           '"none"}}')
    out, seen = [], set()
    for c in cs:
        cid = str((c or {}).get("id") or "").strip().lower() if isinstance(c, dict) else ""
        if not ID.match(cid) or cid in seen:
            raise CommandError(f"options: each needs a short unique id (a-z, 0-9, - or _), not {cid!r}")
        seen.add(cid)
        label = " ".join(str(c.get("label") or "").split())[:40]
        if not label:
            raise CommandError(f"options: {cid} needs a label, the button's words")
        note = str(c.get("note") or "optional")
        if note not in NOTES:
            raise CommandError(f"options: {cid}'s note is one of {', '.join(NOTES)}")
        text = str(c.get("text") or "").strip()[:800]
        out.append({"id": cid, "label": label, **({"text": text} if text else {}), "note": note})
    rec = p.get("rec", p.get("pick"))
    if rec is not None:
        rec = str(rec).lower()
        if rec == "pick":
            rec = None  # the action itself: no option recommended over another
        elif rec not in seen:
            raise CommandError(f"rec: one of the option ids ({', '.join(sorted(seen))})")
    for c in out:
        c["pick"] = c["id"] == rec
    return out


def relay_session(item, d):
    """The session a decision's answer goes to: the one named on the card, else the one whose
    file the card answers; None: the orchestrator acts on it."""
    c = d.get("card") or item.get("card") or {}
    return c.get("session") or (c.get("source") or {}).get("session")


def plan(d):
    return ["answer"] if relay_session({}, d) else []


def answer_text(d):
    ch = d.get("choice") or {}
    line = f"The maintainer picked {ch.get('label') or d.get('action')}" + (f": {ch['text']}" if ch.get("text") else ".")
    return line if line.endswith(".") else line + "."


def answer(w, item, d, p, dry, lines=None):
    """The decision into the session, as a file it is pointed to. Guard: the card's question is
    still the session's open one (no newer file of that kind since the card)."""
    w.still_open(item, d)
    sid = relay_session(item, d) or item.get("session")
    if not sid:
        raise Refused("Nothing sent: the card names no session.")
    lines = list(lines or [answer_text(d)])
    if d.get("note"):
        lines.append(f"Their note, verbatim (it is their instruction):\n{d['note']}")
    extra = str(p.get("text") or "").strip()
    if extra:
        lines.append(f"From the orchestrator:\n{extra[:4000]}")
    text = "\n\n".join(lines)
    if dry:
        return Done(f"Would tell session {sid[:8]}", text=text)
    path = w.tell(sid, text, d.get("choice", {}).get("id") or d["action"])
    return Done(f"Told the session ({path.rsplit('/', 1)[-1]})", text=text)


def effect(prefix, run=answer):
    return Effect("answer", f"{prefix}.session.answer", run, 30000)


# ---- old card kinds ------------------------------------------------------------------------
# The Build desk's Plan, Decision and Demo cards (stores from before the question card) read as
# question cards, with the same buttons as options; a decision on one keeps its meaning.
OLD = {
    "plan": [{"id": "approve_plan", "label": "Approve plan", "text": "Build it as planned.", "note": "optional",
              "rec": True},
             {"id": "send_back", "label": "Send back", "text": "Change the plan as the note says, then write it again.",
              "note": "required"}],
    "demo": [{"id": "demo_ok", "label": "Looks right",
              "text": "The demo shows it working: finish, push to your branch and write pr.json.", "note": "optional",
              "rec": True},
             {"id": "send_back", "label": "Send back", "text": "Fix what the note says, then show it again.",
              "note": "required"}],
}
OTHER = {"id": "other", "label": "Other", "text": "None of these: go on as the note says.", "note": "required"}


def upgrade_card(c, d=None, session=None):
    """An old Plan, Decision or Demo card (and the decision on it) as a question card. Those
    answered the item's session: "session" keeps that when the card names none."""
    k = (c or {}).get("kind")
    if k not in ("plan", "decision", "demo"):
        return False
    if session and not c.get("session") and not (c.get("source") or {}).get("session"):
        c["session"] = session
    if k == "decision":
        opts = [{**{x: ch[x] for x in ("id", "label", "text", "pick") if x in ch}, "note": "optional"}
                for ch in c.get("choices") or []] + [{**OTHER, "pick": False}]
    else:
        rec = c.get("rec")
        opts = [{**{x: v for x, v in o.items() if x != "rec"}, "pick": rec == o["id"] if rec else bool(o.get("rec"))}
                for o in OLD[k]]
    c.update({"kind": "question", "choices": opts, "was": k})
    if any(o.get("pick") for o in opts):
        c["rec"] = "pick"
    else:
        c.pop("rec", None)
    ids = {o["id"] for o in opts}
    if d and d.get("action") in ids | {"other"}:  # a Drop or Not now keeps its own action
        ch = next((o for o in opts if o["id"] == d["action"]), None) or {**OTHER}
        d["choice"] = d.get("choice") or {"id": ch["id"], "label": ch["label"], "text": ch.get("text") or ""}
        d["action"] = "pick"
    if d and isinstance(d.get("card"), dict):
        upgrade_card(d["card"], session=session)
    return True
