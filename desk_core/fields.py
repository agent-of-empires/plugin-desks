"""What each command takes: a field it does not know or a value of the wrong type is refused, with the field
and the ones it takes named, before anything changes. null is a field left out."""
import json

from .errors import CommandError

TYPES = {
    "text": (lambda v: isinstance(v, str), "a string"),
    "flag": (lambda v: isinstance(v, bool), "true or false"),
    "number": (lambda v: isinstance(v, (int, str)) and not isinstance(v, bool), "a number"),  # "7" and "#7" too
    "list": (lambda v: isinstance(v, list), "a list"),
    "object": (lambda v: isinstance(v, dict), "an object"),
    "origin": (lambda v: isinstance(v, (str, dict)), 'a string or {"text", "url"}'),
}


def of(text="", number="", flag="", list_=""):
    return {k: t for t, names in (("text", text), ("number", number), ("flag", flag), ("list", list_))
            for k in names.split()}


KEY = of("key")
ITEM = {**of("title repo branch base link stage note about now", number="issue pr", list_="otherPrs"), "origin": "origin", "due": "object", "waits": "object"}
COMMANDS = {
    "brief": {},
    "events": of(number="ack"),
    "state": of("key", list_="states"),
    "view.set": of("memory", list_="order"),
    "item.put": {**KEY, **ITEM, **of(flag="parked", list_="settled")},
    "item.update": of("key text", number="card"),
    "item.end": of("key as why"),
    "card.put": {**KEY, **of("body session rec head", list_="questions buttons media", flag="replies review"), **ITEM},
    "card.drop": of("key", number="card"),
    "approval.put": of("key head method said keep", number="card pr", flag="admin drop"),
    "line.put": of("key what as ofDesk session after base go", number="minutes place", flag="small"),
    "session.plan": of("key role repo project branch base title brief tool slug", flag="sandbox"),
    "session.attach": {**of("key session role profile tool brief", flag="sandbox"), **ITEM},
    "session.forget": of("key session"),
    "instructions.put": of("text why"),
}
# inside a card.put and an item's context
QUESTION = of("header question text rec", list_="options", flag="multi")
OPTION = of("label description text")
BUTTON = of("label")
MEDIA = of("file caption link")
ORIGIN = of("text url")
DUE = of("what at")
WAITS = of("for on since")


def check(what, p, takes):
    """CommandError naming the first wrong field of `p` ("what" it is part of) and the fields it takes."""
    if not isinstance(p, dict):
        raise CommandError(f"{what}: a JSON object, not {shown(p)}; nothing changed")
    known = f"it takes {', '.join(takes)}" if takes else "it takes none"
    extra = [k for k in p if k not in takes]
    if extra:
        raise CommandError(f"{what}: no field {', '.join(json.dumps(k) for k in extra[:5])}; {known}; nothing changed")
    for k, v in p.items():
        ok, kind = TYPES[takes[k]]
        if v is not None and not ok(v):
            raise CommandError(f'{what}: "{k}" is {kind}, not {shown(v)}; {known}; nothing changed')


def shown(v):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 60 else s[:59] + "…"
