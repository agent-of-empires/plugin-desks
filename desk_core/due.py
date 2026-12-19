"""Promises and waits (docs/framework.md "Promises and waits"): when the orchestrator said something happens, and what an
item waits for and since when. It sets both with item.put; each tick looks at the clock. A time that comes wakes the
orchestrator; a promise still open LATE_AFTER later is late on the page and goes to the phone once (phone.py), also
while the orchestrator is out of usage. Nothing here starts anything."""
from datetime import datetime, timezone

from . import fields
from .errors import CommandError
from .times import iso, ts

LATE_AFTER = 10 * 60  # seconds the orchestrator has to do it, or to say what became of it, before it is late
OLD = {"people": 24 * 3600, "checks": 2 * 3600}  # seconds until a wait is old, by what it is on; line.py marks its own
WHAT_MAX = 80


def words(v, what):
    v = " ".join(str(v or "").split())
    if not v or len(v) > WHAT_MAX:
        raise CommandError(f"{what}, at most {WHAT_MAX} characters")
    return v


def time_of(v, what):
    try:
        at = datetime.fromisoformat(str(v or "").replace("Z", "+00:00"))
    except ValueError:
        at = None
    if at is None or at.tzinfo is None:
        raise CommandError(f'{what}: a time with its zone, such as "2026-01-31T22:00:00Z"')
    return iso(at)


def due_of(v, it, now):
    """item.put's "due": the same promise again keeps its record; {} takes it away."""
    if not v:
        return None
    fields.check("due", v, fields.DUE)
    row = {"what": words(v.get("what"), 'due.what: what happens by then, such as "Starts"'), "at": time_of(v.get("at"), "due.at")}
    old = it.get("due") or {}
    if {k: old.get(k) for k in row} == row:
        return old
    if ts(row["at"]) <= now:
        raise CommandError(f"due.at: {row['at']} has passed; send the new time")
    return row


def waits_of(v, it, now):
    """item.put's "waits": the same wait again keeps its start; {} takes it away."""
    if not v:
        return None
    fields.check("waits", v, fields.WAITS)
    on = v.get("on") or "people"
    if on not in OLD:
        raise CommandError(f"waits.on: {' or '.join(OLD)}")
    row = {"for": words(v.get("for"), 'waits.for: what it waits for, such as "dana\'s review"'), "on": on}
    old = it.get("waits") or {}
    same = {k: old.get(k) for k in row} == row
    if v.get("since") is None:
        return old if same else {**row, "since": iso(now)}
    since = time_of(v["since"], "waits.since")
    if ts(since) > now:
        raise CommandError(f"waits.since: {since} is still to come")
    return old if same and old["since"] == since else {**row, "since": since}


def public(it):
    """The two as the page, the terminal and the orchestrator get them."""
    d, x = it.get("due"), it.get("waits")
    return {**({"due": {k: d[k] for k in ("what", "at", "late") if d.get(k)}} if d else {}),
            **({"waits": {k: x[k] for k in ("for", "since", "old") if x.get(k)}} if x else {})}


def tick(w, now=None):
    """What the clock changed since the last tick on the desk's live items."""
    now, told = now or datetime.now(timezone.utc), False
    for it in w.store.items.values():
        if it.get("state") in ("done", "dropped"):
            continue
        d, x, about = it.get("due"), it.get("waits"), {"key": it["key"], "title": it.get("title")}
        past = d and (now - ts(d["at"])).total_seconds()
        if d and past >= 0 and not d.get("told"):
            d["told"] = told = True
            w.event({"type": "due", **about, "what": d["what"], "by": d["at"]}, wake=None, urgent=True)
        if d and past >= LATE_AFTER and not d.get("late"):
            d["late"] = True
            it["updatedAt"] = w.stamp()
            w.push()
        if x and not x.get("line") and not x.get("old") and (now - ts(x["since"])).total_seconds() >= OLD[x["on"]]:
            x["old"] = told = True
            it["updatedAt"] = w.stamp()
            w.event({"type": "wait_old", **about, "for": x["for"], "since": x["since"]}, wake=None)
            w.push()
    if told:
        w.orch.wake()
