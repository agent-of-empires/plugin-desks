"""Notifications about new cards, on the desks whose switch is on: aoe's ui.notify, with "push" for the phone (an aoe
before plugin API 51 ignores it and shows the message on the dashboard only) and no toast in aoe (one before API 54
shows it too). One for each card, and when many come, one that says how many wait; the orchestrator's answer to a
question asked on the page; and a promise that is late (due.py), once. The desks share a phone and aoe's cap of 10 in 10
minutes, so they share this too. With an interval, one for all desks or a desk's own, all of these wait in the desk's
store for the next mark on the clock, and go as one."""
import hashlib
import html
import json
import re
import time
from collections import deque
from datetime import datetime

from . import slots
from .places import some
from .rpc import HostError, log
from .state import ENDED
from .store import write_json
from .times import EVERY, ts


FEW, WINDOW = 3, 600  # cards that get a notification of their own, within so many seconds
GATHER = 60  # seconds the next ones wait for each other
APART = 120  # seconds between two that count: with FEW at most 8 in WINDOW, under aoe's cap
TITLE_MAX, BODY_MAX = 90, 140  # about two lines of body on a phone
NAMED, NAME_MAX = 2, 50  # the new cards a counting one names
ANSWERS = 2  # answers and late promises told within WINDOW: with the cards' 8 at most, 10, aoe's cap
REFUSED = "refused"
UNKNOWN = (-32603, -32006)  # no answer in time, a failure inside aoe, or aoe is gone: it may have been sent

CODE = re.compile(r"^\s*(```|~~~).*?(^\s*\1|\Z)", re.S | re.M)
LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
BREAK = re.compile(r"</?(?:br|p|div|li|ul|ol|tr|t[dh]|table|h\d|summary|details|blockquote)\b[^>]*>", re.I)
TAG = re.compile(r"<!--.*?-->|</?[a-z][^>]*>", re.S | re.I)
LEAD = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)]|#{1,6}|>)\s+)+(?:\[[ x]\]\s+)?", re.M | re.I)
RULE = re.compile(r"^[\s|:*_-]+$", re.M)
MARK = re.compile(r"`+|~~|\*+(?=\S)|(?<=\S)\*+|(?<!\w)_+(?=\w)|(?<=\w)_+(?!\w)")
CELL = re.compile(r"^\s*\||\s\|(?=\s)|\|\s*$", re.M)


def plain(md):
    """Markdown and the page's HTML as a phone shows it: its words, a line for each of its lines."""
    s = LINK.sub(r"\1", CODE.sub("\n", str(md or "")))
    s = LEAD.sub("", RULE.sub("", TAG.sub("", BREAK.sub("\n", s))))
    s = html.unescape(MARK.sub("", CELL.sub(" ", s)))
    return "\n".join(" ".join(x.split()) for x in s.split("\n") if x.strip())


def asks(card):
    """What a card asks: its first question, else the first one in its body, else how the body begins."""
    qs = card.get("questions") or []
    if qs:
        more = len(qs) - 1
        tail = f" (and {more} more question{'s' * (more > 1)})" if more else ""
        return slots.at_word(plain(qs[0].get("text")), BODY_MAX - len(tail)) + tail
    body = plain(card.get("body"))
    q = next((x for x in re.split(r"(?<=[.!?:])\s+|\n", body) if x.endswith("?")), None)
    return slots.at_word(q or body, BODY_MAX)


def mark(every, now):
    """The last time a batch was due, on the clock of this computer's time zone."""
    zone, step = datetime.fromtimestamp(now).astimezone().utcoffset().total_seconds(), every * 60
    return (now + zone) // step * step - zone


def tag(kind, to):
    """The push tag of one card's notification: kind and its link, within aoe's 1 to 128 character rule and distinct
    per card even when the link is near the limit."""
    s = f"{kind}-{to}"
    return s if len(s) <= 128 else f"{kind}-{hashlib.sha256(to.encode()).hexdigest()[:32]}"


class Phone:
    def __init__(self, host):
        self.host = host
        self.all = 0  # the interval of every desk without its own
        self.seen = None  # the workers at the last look: one that is new since had its desk turned on
        self.cards = {}  # (desk, item) -> (its card's number, when it came), not told yet
        self.sent = deque()  # when a card last got a notification of its own
        self.counted = -APART  # when the last one that counts went
        self.answered = deque()  # when an answer was last told
        self.unable = False  # the last reply came from an aoe that can't reach a phone

    # the interval ----------------------------------------------------------------------------
    def load(self):
        try:
            every = json.loads((self.host.root / "notify.json").read_text(encoding="utf-8"))["every"]
            self.all = every if every in EVERY else 0
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            log(f"notify.json can't be read, so notifications come right away: {e}")

    def every(self, w):
        own = w.store.data["every"]
        return own if own in EVERY else self.all

    def choose(self, params, refusal):
        """The interval of one desk (None: as all desks), or of all for any other place."""
        did, every = params.get("desk"), params.get("every")
        w, why = self.host.workers.get(did), refusal
        if not why and (isinstance(every, bool) or every not in (EVERY if not w else (None, *EVERY))):
            why = "Nothing changed: that is no interval of the notifications."
        if not why and not w and did != "manage":
            why = "Nothing changed: that desk is off or gone."
        if not why:
            try:
                if w:
                    w.msgs.pop("manage", None)
                    old, w.store.data["every"] = w.store.data["every"], every
                    w.save(must=True)
                else:
                    write_json(self.host.root / "notify.json", {"v": 1, "every": every})
                    self.all = every
            except OSError as e:
                why = f"The interval was not saved: {e}."
                if w:
                    w.store.data["every"] = old
        if why and w:
            w.msg("manage", why)
        elif why:
            self.host.say(why)
        else:
            self.host.said = {}
        self.host.built.clear()
        self.host.push_page()
        self.host.soon("__phone__")

    # what waits for a batch ------------------------------------------------------------------
    def hold(self, w, kind, it, **more):
        rows = w.store.data["batch"]
        old = next((r for r in rows if (r["kind"], r["key"]) == (kind, it["key"])), {})
        row = {"at": time.time(), "every": self.every(w), **old, "kind": kind, "key": it["key"], "n": (it.get("card") or {}).get("n"), **more}
        w.store.data["batch"] = [*(r for r in rows if r is not old), row]
        w.save()

    def still(self, w, r):
        """The item of what waited, unless that is settled: its card answered, replaced or withdrawn, its promise kept. An
        answer to a question goes until the maintainer answered the card it is about."""
        it = w.store.items.get(r["key"]) or {}
        if r["kind"] == "answer":
            done = [it.get("answer"), *(h for h in it.get("history") or [] if h.get("answer"))]
            return it if it and not any(x and x.get("n") == r["n"] for x in done) else None
        if r["kind"] == "late":
            return it if it.get("state") not in ENDED and (it.get("due") or {}).get("late") else None
        return it if it.get("state") == "open" and it["card"]["n"] == r["n"] else None

    def batch(self):
        """What waited on the desks whose mark has passed, as one notification. It takes the place of one that counts,
        under aoe's cap."""
        now, due, seen = time.time(), [], self.seen
        self.seen = list(self.host.workers.values())
        for w in self.host.workers.values():
            rows, every = w.store.data["batch"], self.every(w)
            if rows and not w.store.data["notify"]:
                w.store.data["batch"] = []
                w.save()
                continue
            changed = any(r["every"] != every for r in rows) or rows and seen is not None and w not in seen
            for r in rows:
                if changed or r["kind"] == "late" and w.paused():  # it waits for the next mark from now
                    r.update(every=every, at=now)
            if changed:
                w.save()
            if rows and (not every or min(r["at"] for r in rows) < mark(every, now)):
                due.append((w, rows))
        if not due or time.monotonic() < self.counted + APART:
            return
        new, took = {}, []
        for w, rows in due:
            go = [r for r in rows if not (r["kind"] == "late" and w.paused())]
            w.store.data["batch"] = [r for r in rows if r not in go]
            try:
                w.save(must=True)  # before it goes: a restart must not tell it again
            except OSError as e:
                log(f"{w.desk.id}: its notifications wait, as its store can't be saved: {e}")
                w.store.data["batch"] = rows
                continue
            took.append((w, go))
            for r in sorted(go, key=lambda r: ("card", "late", "answer").index(r["kind"])):  # an item once
                if it := self.still(w, r):
                    new.setdefault((w.desk.id, r["key"]), (w, it, r))
        if not new:
            return
        self.counted = time.monotonic()
        rows = list(new.values())
        if len(rows) > 1:
            said = self.many([it for _, it, r in rows if r["kind"] == "card"], [(it, r["kind"]) for _, it, r in rows if r["kind"] != "card"])
        else:
            (w, it, r), = rows
            said = (self.one(w, it) if r["kind"] == "card" else self.one_late(w, it, it["due"]) if r["kind"] == "late" else
                    self.one_answer(w, it, r["text"]))
        if said in ("rate_limited", REFUSED):  # it did not go: again with the next that may
            for w, go in (x for x in took if self.host.workers.get(x[0].desk.id) is x[0]):
                since = {(r["kind"], r["key"]) for r in w.store.data["batch"]}
                w.store.data["batch"] = [*(r for r in go if (r["kind"], r["key"]) not in since), *w.store.data["batch"]]
                w.save()

    def card(self, w, it):
        self.cards.pop((w.desk.id, it["key"]), None)
        if w.store.data["notify"] and self.every(w):
            return self.hold(w, "card", it)
        self.cards[(w.desk.id, it["key"])] = (it["card"]["n"], time.monotonic())
        self.host.soon("__phone__")

    def answer(self, w, it, text):
        """The orchestrator answered a question asked on the page: told at once, as they wait for it. Past ANSWERS in
        WINDOW it is on the page only."""
        if not w.store.data["notify"]:
            return
        if self.every(w):
            return self.hold(w, "answer", it, text=slots.at_word(plain(text), BODY_MAX))
        if not self.room():
            log(f"no notification for an answer: {ANSWERS} went in the last 10 minutes")
            return
        self.one_answer(w, it, plain(text))

    def one_answer(self, w, it, text):
        to = slots.link_to(w.desk, it["key"])
        title = slots.at_word(it.get("title") or it["key"], TITLE_MAX - len("Answer: "))
        return self.send("Answer: " + title, slots.at_word(text, BODY_MAX), to, tag("answer", to))

    def room(self):
        """Take one of the ANSWERS places, when there is one."""
        now = time.monotonic()
        while self.answered and now - self.answered[0] >= WINDOW:
            self.answered.popleft()
        if len(self.answered) >= ANSWERS:
            return False
        self.answered.append(now)
        return True

    def late(self):
        """The promises that became late, once each: together when there are several, and later when there is no room. A
        desk whose switch is off tells none of them, not when it is switched on either; a paused one waits."""
        rows = [(w, it, it["due"]) for w in self.host.workers.values() if not w.paused() for it in w.store.items.values()
                if it.get("state") not in ENDED and (it.get("due") or {}).get("late") and not it["due"].get("phoned")]
        for w, it, due in rows:
            if w.store.data["notify"] and self.every(w):
                due["phoned"] = True
                self.hold(w, "late", it)
        rows = [r for r in rows if not r[2].get("phoned")]
        new = [r for r in rows if r[0].store.data["notify"]]
        room = new and self.room()
        for w, _, due in rows:
            if room or not w.store.data["notify"]:
                due["phoned"] = True
                w.save()  # before it goes: a restart must not tell it again
        if not room:
            return
        if len(new) == 1:
            (w, it, due), = new
            said = self.one_late(w, it, due)
        else:
            names = [slots.at_word(it.get("title") or it["key"], NAME_MAX) for _, it, _ in new[:NAMED]]
            more = [f"and {len(new) - NAMED} more"] if len(new) > NAMED else []
            said = self.send(f"{len(new)} promises are late", "; ".join([*names, *more]), "all", "late")
        if said in ("rate_limited", REFUSED):  # it did not go: the next tick with room tries again
            for w, _, due in new:  # the records it told of: an item may have another promise by now
                due.pop("phoned", None)
                w.save()

    def one_late(self, w, it, due):
        to = slots.link_to(w.desk, it["key"])
        title = slots.at_word(it.get("title") or it["key"], TITLE_MAX - len("Late: "))
        return self.send("Late: " + title, f"Promised: {due['what']} by {ts(due['at']).astimezone().strftime('%H:%M')}", to, tag("late", to))

    def untold(self):
        """The new cards that still wait, on the desks whose switch is on: [(worker, item)]."""
        out = []
        for (did, key), (n, _) in list(self.cards.items()):
            w = self.host.workers.get(did)
            it = w and w.store.items.get(key)
            fresh = it and w.store.data["notify"] and it.get("state") == "open" and (it.get("card") or {}).get("n") == n
            if fresh and not self.every(w):
                out.append((w, it))
                continue
            del self.cards[(did, key)]
            if fresh:  # the interval was chosen meanwhile
                self.hold(w, "card", it)
        return out

    def tell(self):
        self.late()
        self.batch()
        while new := self.untold():
            now = time.monotonic()
            while self.sent and now - self.sent[0] >= WINDOW:
                self.sent.popleft()
            w, it = new[0]
            if len(self.sent) < FEW:
                del self.cards[(w.desk.id, it["key"])]
                self.sent.append(now)
                self.one(w, it)
                continue
            if now < max(self.counted + APART, min(at for _, at in self.cards.values()) + GATHER):
                return  # the tick asks again
            self.cards.clear()
            self.counted = now
            if len(new) == 1:
                self.one(w, it)
            else:
                self.many([it for _, it in new])

    def one(self, w, it):
        to = slots.link_to(w.desk, it["key"])
        return self.send(slots.at_word(it.get("title") or it["key"], TITLE_MAX), asks(it["card"]), to, to)

    def many(self, new, others=()):
        """It replaces the one before it, so it counts every card that waits, not only the new ones, but for those that a
        later batch tells. others: [(item, "late" or "answer")]."""
        n = 0
        for w in self.host.workers.values():
            if w.store.data["notify"]:
                later = {(r["key"], r["n"]) for r in w.store.data["batch"] if r["kind"] == "card"}
                n += sum((it["key"], it["card"]["n"]) not in later for it in w.needs_you())
        kinds = [kind for _, kind in others]
        also = " and ".join(some(kinds.count(k), one) for k, one in (("late", "late promise"), ("answer", "answer")) if k in kinds)
        told = new or [it for it, _ in others]
        names = [slots.at_word(it.get("title") or it["key"], NAME_MAX) for it in told[:NAMED]]
        if len(told) > NAMED:
            names.append(f"and {len(told) - NAMED} more")
        if not new:
            return self.send(also, "; ".join(names), "all", "cards")
        return self.send(f"{n} card{'s need' if n != 1 else ' needs'} you", "New: " + "; ".join(names) + (f". Also {also}" if also else ""),
                         "all", "cards")

    def send(self, title, body, to, tag):
        """What became of the push: aoe's word, REFUSED when aoe answered with an error, None when nobody knows."""
        try:
            said = self.host.call("ui.notify", {"title": title, "body": body, "link": {"page": slots.PAGE_ID, "value": to},
                                                "push": {"tag": tag}, "toast": False})
        except Exception as e:  # the card is on the page all the same
            log(f"ui.notify: {type(e).__name__}: {e}")
            return REFUSED if isinstance(e, HostError) and e.code not in UNKNOWN else None
        push = said.get("push") if isinstance(said, dict) else None
        if self.unable != (push is None):  # the page says so under the switch
            self.unable = push is None
            self.host.each(lambda w: w.push(), "push")
        if push == "rate_limited":
            log("aoe sent no notification to the phone: the plugin is at aoe's cap")
        return push
