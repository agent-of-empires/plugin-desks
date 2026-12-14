"""Decisions: a click records one on the item's card; the orchestrator takes it and carries it out
with the desk's effect commands, one per effect, each passing the core's checks here and then the
desk's own guard. Nothing reaches GitHub from a click.

The core's checks: the action is one the card's kind declares and offers now; the click saw the
card as it is; a required note, switch or choice is there; an effect runs only for a decision that
asks for it, after the ones before it, once. With no note the text posted is the text the card
showed (shown_text)."""
import json

from .desk import Done, Pending, Refused, Retry
from .facts import iso

ENDED = ("done", "dropped")
BUSY = ("decided", "working")


class CommandError(Exception):
    def __init__(self, msg, **extra):
        super().__init__(msg)
        self.extra = extra


def buttons(desk, item):
    """The card's buttons now, for the page and for checking a click: the kind's offered ones, a
    choice button once per card choice, a variant button once per variant."""
    c = item.get("card") or {}
    k = desk.kind(c.get("kind"))
    if not k:
        return []
    out = []
    for b in k.buttons:
        if not b.offered(item):
            continue
        if b.choice:
            for ch in c.get("choices") or []:
                out.append({**b.page(item), "choice": ch["id"], "label": f"{b.label} {ch['label']}".strip(),
                            "note": ch.get("note") or b.note})
        elif b.variants:
            out.append(b.page(item))
            for vid, label in b.variants(item) or []:
                out.append({**b.page(item), "variant": vid, "label": label, "note": "optional"})
        else:
            out.append(b.page(item))
    return out


def button(desk, item, action):
    k = desk.kind((item.get("card") or {}).get("kind"))
    return next((b for b in (k.buttons if k else []) if b.action == action and b.offered(item)), None)


def seen_current(item, seen):
    """The click names the card version it came from; a change since makes it stale."""
    if not isinstance(seen, dict):
        return False
    head = ((item.get("card") or {}).get("head") or "")[:7]
    return str(seen.get("updatedAt") or "") == str(item.get("updatedAt") or "") and str(seen.get("head7") or "") == head


def variant_of(b, item, params):
    v = str(params.get("variant") or "")
    if not v:
        return None
    return next(((vid, label) for vid, label in (b.variants(item) if b and b.variants else []) if vid == v), False)


def why_not(desk, item, params):
    """Why a click does not record a decision, in the maintainer's words, or None."""
    st = item.get("state")
    action = str(params.get("action") or "")
    if st == "asked":
        return "Nothing done: it waits on the answer to your note; it comes back with it."
    if st in BUSY:
        return ("Nothing done: it is queued for the orchestrator; Undo it first to change it." if st == "decided"
                else "Nothing done: the orchestrator is carrying out your decision now.")
    if st in ENDED:
        return "Nothing done: this work has ended."
    if st == "set_aside":
        return "Nothing done: it is set aside. Bring it back first."
    if st not in ("open", "failed") or not item.get("card"):
        return "Nothing done: there is no card to decide on now."
    b = button(desk, item, action)
    if not b:
        return f"Nothing done: this card offers no {action or 'such'} button now; reload the page."
    if not seen_current(item, params.get("seen")):
        return "The card changed since you read it; read it again before you click."
    note = str(params.get("reason") or "").strip()
    variant = variant_of(b, item, params)
    if variant is False:
        return "Nothing done: that option is not the card's now; reload the page."
    ch = next((c for c in item["card"].get("choices") or [] if c["id"] == str(params.get("choice") or "")), None)
    if b.choice and not ch:
        return "Nothing done: pick one of the card's options."
    if (ch.get("note") if b.choice and ch.get("note") else b.note) == "required" and not note and not variant:
        return "Write your note first."
    ticks = params.get("ticks")
    if ticks is not None and (not isinstance(ticks, list)
                              or not set(map(str, ticks)) <= {t["id"] for t in item["card"].get("ticks") or []}):
        return "Nothing done: the ticked rows are not the card's; reload the page."
    if b.ticks == "required" and not [x for x in ticks or [] if x]:
        return "Tick a row first."
    if b.switch and not (params.get("switches") or {}).get(action):
        return "Nothing done: turn the switch on first."
    if b.form:
        _, why = b.form(item["card"], params.get("answers"))
        if why:
            return why
    if (item.get("card") or {}).get("cut"):
        return "Nothing done: the card was cut to fit the page; open the session to read it."
    return None


def snapshot(card):
    """What the card showed, which the decision is bound to (media are the page's, not the guard's)."""
    return {k: v for k, v in card.items() if k not in ("media",)}


def record(w, item, params):
    """The click as a decision on the card: decided, Queued, the orchestrator told at once."""
    action = str(params.get("action"))
    note = str(params.get("reason") or "").strip()
    c = item["card"]
    b = button(w.desk, item, action)
    d = {"action": action, "label": b.page(item)["label"], "at": iso(w.now()), "version": item.get("updatedAt"), "head": c.get("head"),
         "asOf": c.get("asOf"), "was": item.get("state"), "card": snapshot(c), "effects": []}
    if b.choice:
        ch = next(x for x in c.get("choices") or [] if x["id"] == str(params.get("choice")))
        d["choice"] = {"id": ch["id"], "label": ch["label"], "text": ch.get("text") or ""}
        d["label"] = f"{b.label} {ch['label']}".strip()
    if b.form:
        from .question import summary
        d["answers"], _ = b.form(c, params.get("answers"))
        d["choice"] = {"id": "form", "label": summary(d["answers"]), "text": ""}
        d["label"] = "Answered"
    v = variant_of(b, item, params)
    if v:
        d["variant"] = v[0]
        d["label"] = v[1]
    if note:
        d["note"] = note[:2000]
    if isinstance(params.get("ticks"), list) and (b.ticks or not any(x.ticks for x in w.desk.kind(c["kind"]).buttons)):
        d["ticks"] = [str(x) for x in params["ticks"] if x][:50]
    if b.switch:
        d["switch"] = True
    if w.desk.record:
        w.desk.record(w, item, d, params)
    item.update({"state": "decided", "decision": d, "result": None, "updatedAt": w.stamp()})
    w.orch.event({"type": "decided", "key": item["key"], "action": action,
                  **({"answers": d["choice"]["label"]} if d.get("answers") else
                     {"choice": d["choice"]["id"]} if d.get("choice") else {}),
                  **({"note": note[:600]} if note else {})})


def undo(w, item):
    if item.get("state") != "decided":
        return "Too late to undo: the orchestrator is carrying it out." if item.get("state") == "working" else "Nothing to undo."
    was = (item.get("decision") or {}).get("was") or "open"
    item.update({"state": was if was in ("open", "failed") else "open", "decision": None, "updatedAt": w.stamp()})
    w.orch.event({"type": "undone", "key": item["key"]}, wake=False)
    return None


def plan_of(desk, d):
    """[(effect id, who)] the decision asks for, in order. A plan is a list of effect ids, or a
    function of the decision; an effect run once per ticked row (Effect.each) is one step per
    ticked id."""
    plan = desk.plans.get(d.get("action"))
    plan = plan(d) if callable(plan) else list(plan or [])
    out = []
    for x in plan:
        eid, who = x if isinstance(x, tuple) else (x, None)
        e = desk.effect(eid)
        if e and e.each and who is None:
            out += [(eid, t) for t in d.get("ticks") or []]
        else:
            out.append((eid, who))
    return out


def ran(d):
    """(effect id, who) -> its record, for the effects that ran: done, or refused when soft."""
    return {(e["effect"], e.get("who")): e for e in d.get("effects") or [] if e.get("ok") or e.get("soft")}


def steps(desk, item, d):
    done = ran(d)
    out = []
    for eid, who in plan_of(desk, d):
        e = desk.effect(eid)
        x = {"command": e.command, "params": {"key": item["key"], **({e.each: who} if e.each and who else {})}}
        if (eid, who) in done:
            x["done"] = True
        out.append(x)
    return out


def take(w, p):
    """decided -> working: answers with what the maintainer decided, the card as it showed and the
    commands to run."""
    item = w.item(p)
    key, st = item["key"], item.get("state")
    if st == "working" and p.get("resume") is True:
        pass
    elif st == "working":
        raise CommandError(f"{key} is being carried out already (taken {(item.get('decision') or {}).get('takenAt')}); "
                           'send "resume": true if no one else is carrying it out')
    elif st != "decided":
        raise CommandError(f"{key} has no decision waiting (it is {st}): the maintainer may have undone it")
    d = item["decision"]
    if st == "decided":
        d["takenAt"] = iso(w.now())
        item.update({"state": "working", "updatedAt": w.stamp()})
    out = {"ok": True, "key": key, "kind": d["card"].get("kind"), "action": d["action"], "head": d.get("head"),
           "steps": steps(w.desk, item, d), "note": d.get("note") or None, "shown": d["card"].get("shown") or {},
           "effects": d.get("effects") or []}
    for k in ("answers", "ticks", "switch") if d.get("answers") else ("choice", "ticks", "switch"):
        if d.get(k):
            out[k] = d[k]
    if d.get("variant"):
        out["variant"] = d["variant"]
    out["what"] = ("the maintainer's note is their instruction: re-check, apply it, show the result with dry, then run it"
                   if d.get("note") else "no note: carry out what the card showed, unchanged; dry-run each step first")
    if w.desk.taken:
        out.update(w.desk.taken(w, item, d) or {})
    if not out["steps"]:  # nothing for the desk to run: the answer is yours to act on
        finish(w, item, d)
        out.update({"state": item.get("state"), "what": "the maintainer's answer, for you to act on as the desk "
                    "instructions say" + (" (their note is their instruction)" if d.get("note") else "")})
    return out


def fail(w, p):
    """The orchestrator could not carry it out: the card fails with why."""
    item = w.item(p)
    if item.get("state") not in BUSY:
        raise CommandError(f"{item['key']} has no decision being carried out (it is {item.get('state')})")
    why = " ".join(str(p.get("why") or "").split())[:600]
    if not why:
        raise CommandError("why: say in a line or two why it could not be done")
    if item["key"] in w.deciding:
        raise CommandError(f"{item['key']}: a command on it is running now")
    failed(w, item, item["decision"], why, p)
    return {"ok": True, "key": item["key"], "state": "failed"}


def failed(w, item, d, why, exc=None):
    """The decision failed: the card says why, and what was done before. The desk's failed hook
    may mark more (a moved head waits for a new card)."""
    done = [e["line"] for e in d.get("effects") or [] if e.get("ok")]
    result = why + (f" Done before that: {'; '.join(done)}." if done else "")
    item.update({"state": "failed", "result": result, "updatedAt": w.stamp()})
    if w.desk.failed:
        w.desk.failed(w, item, d, result, exc)


def shown_text(d, field, sent):
    """The text to post: the card's, unchanged, without a note; the orchestrator's adjustment with one."""
    shown = ((d.get("card") or {}).get("shown") or {}).get(field)
    if sent is None:
        return shown, False
    same = json.dumps(sent, sort_keys=True) == json.dumps(shown, sort_keys=True) if not isinstance(sent, str) \
        else str(sent).strip() == str(shown or "").strip()
    if not d.get("note") and not same:
        raise CommandError(f"{field}: with no note from the maintainer the {field} posted is the one the card showed; "
                           "leave it out or send it unchanged; nothing posted")
    return sent, not same


def deciding(w, p, effect):
    """The item being carried out and its decision, for this step; refuses what the decision did
    not ask for: an effect not in its plan, a row not ticked, a step done, a step out of order."""
    item = w.item(p)
    key, d = item["key"], item.get("decision") or {}
    if item.get("state") == "decided":
        raise CommandError(f"{key}: take the decision first with {w.desk.prefix}.decision.take")
    if item.get("state") != "working":
        raise CommandError(f"{key} has no decision being carried out (it is {item.get('state')})")
    if key in w.deciding:
        raise CommandError(f"{key}: another command on it is running now")
    who = None
    plan = plan_of(w.desk, d)
    if effect.each:
        who = str(p.get(effect.each) or "")
        whos = [x for e, x in plan if e == effect.id]
        if who not in whos and d.get("ticks") is not None:
            raise CommandError(f"the maintainer did not tick {who or 'anyone'} for {effect.command} (ticked: "
                               f"{', '.join(d.get('ticks') or []) or 'nobody'}); nothing done")
        if who not in whos:  # rows the card listed (a stack's branches, bottom first)
            raise CommandError(f"{effect.command}: {effect.each} is one of {', '.join(map(str, whos)) or 'none'}, as "
                               "the card listed them; nothing done")
    if (effect.id, who) not in plan:
        names = ", ".join(dict.fromkeys(w.desk.effect(e).command for e, _ in plan)) or "nothing"
        raise CommandError(f"the maintainer decided {d.get('action')}; it asks for no {effect.command} (it asks for "
                           f"{names}); nothing done")
    done = ran(d)
    if (effect.id, who) in done:
        raise CommandError(f"done already: {done[(effect.id, who)].get('line')}")
    for e, x in plan[:plan.index((effect.id, who))]:
        if (e, x) not in done:
            what = w.desk.effect(e)
            raise CommandError(f"run {what.command}{f' for {x}' if x else ''} first, as the decision orders")
    return item, d, who


def effect_command(effect):
    """The command for one effect: the core's checks, then the desk's guard and write."""
    def run(w, p):
        item, d, who = deciding(w, p, effect)
        dry = p.get("dry") is True
        w.deciding.add(item["key"])
        try:
            out = effect.run(w, item, d, {**p, **({"_who": who} if who else {})}, dry)
        except Refused as e:
            soft = effect.soft and not hasattr(e, "head")  # a moved head fails the decision, soft or not
            if soft and not dry:
                return {**complete(w, item, d, effect.id, Done(str(e)), who, ok=False), "error": str(e)}
            if soft:
                return {"ok": False, "dry": True, "key": item["key"], "error": str(e)}
            failed(w, item, d, str(e), e)
            return {"ok": False, "key": item["key"], "state": "failed", "error": str(e),
                    "note": "the card failed with this reason; nothing more to do for this decision"}
        except Retry as e:
            raise CommandError(f"{e}. Try again, or fail the decision with {w.desk.prefix}.decision.fail") from None
        finally:
            w.deciding.discard(item["key"])
        if isinstance(out, str):
            out = Done(out)
        if dry:
            return {"ok": True, "dry": True, "key": item["key"], "would": out.line,
                    **({"text": out.text} if out.text is not None else {}), **out.answer}
        if isinstance(out, Pending):
            item["updatedAt"] = w.stamp()
            return {"ok": True, "key": item["key"], "line": out.line, "pending": True, **out.answer}
        return {**complete(w, item, d, effect.id, out, who), **out.answer}
    return run


def complete(w, item, d, eid, out, who=None, ok=True):
    """An effect ran (or, soft, was refused): recorded on the decision, and the decision finished
    once all of its plan has."""
    e = {"effect": eid, "ok": ok, "line": out.line, "at": iso(w.now())}
    if who:
        e["who"] = who
    if not ok:
        e["soft"] = True
    if out.text is not None:
        e["text"] = out.text
    if out.changed:
        e["changed"] = True
    d["effects"] = (d.get("effects") or []) + [e]
    item["updatedAt"] = w.stamp()
    left = [s for s in steps(w.desk, item, d) if not s.get("done")]
    res = {"ok": ok, "key": item["key"], "line": out.line,
           "next": [s["command"] + "".join(f" {v}" for k, v in s["params"].items() if k != "key") for s in left]}
    if not left:
        finish(w, item, d)
        res["state"] = item["state"]
    return res


def result_of(d):
    """What a finished decision did, its lines joined, with any text adjusted to the note in full."""
    effects = d.get("effects") or []
    result = ". ".join(e["line"].rstrip(".") for e in effects) + "." if effects else \
        (f"Answered: {d['choice']['label']}." if d.get("choice") else f"{d.get('label') or 'Done'}.")
    for e in effects:
        if e.get("ok") and e.get("changed") and e.get("text") is not None:
            result += f"\n\nPosted text ({e['effect']}, adjusted to your note):\n\n{e['text']}"
    return result


def finish(w, item, d):
    """Every effect ran. The desk's finish hook may take it from here (a review card stays as the
    record of what was decided); otherwise the card closes into the item's history with what was
    done and the desk's finished says where the item goes."""
    result = result_of(d)
    if w.desk.finish and w.desk.finish(w, item, d, result):
        return
    close_card(w, item, d, result)
    item.update({"state": "active", "result": result, "updatedAt": w.stamp()})
    w.desk.finished(w, item, d)


def close_card(w, item, d, result):
    c = item.get("card") or {}
    item.setdefault("history", []).append({
        "kind": c.get("kind"), "n": c.get("n"), "action": (d or {}).get("action"), "label": (d or {}).get("label"),
        **({"choice": d["choice"]["label"]} if (d or {}).get("choice") else {}),
        "note": (d or {}).get("note") or "", "result": result or "", "at": iso(w.now())})
    item.update({"card": None, "decision": None})
