"""Notifications about new cards, on the desks whose switch is on: aoe's ui.notify, with "push" for the phone (an aoe
before plugin API 51 ignores it and shows the message on the dashboard only) and no toast in aoe (one before API 54
shows it too). One for each card, and when many come, one that says how many wait; the orchestrator's answer to a
question asked on the page; a change to the desk instructions that waits for approval, on any desk; and a promise that
is late (due.py), once. The desks share a phone and aoe's cap of 10 in 10 minutes, so they share this too."""
import html
import re
import time
from collections import deque

from . import slots
from .rpc import HostError, log
from .state import ENDED
from .times import ts

FEW, WINDOW = 3, 600  # cards that get a notification of their own, within so many seconds
GATHER = 60  # seconds the next ones wait for each other
APART = 120  # seconds between two that count: with FEW at most 8 in WINDOW, under aoe's cap
TITLE_MAX, BODY_MAX = 90, 140  # about two lines of body on a phone
NAMED, NAME_MAX = 2, 50  # the new cards a counting one names
ANSWERS = 2  # answers, late promises and changes to the instructions told within WINDOW: with the cards' 8 at most, 10, aoe's cap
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


class Phone:
    def __init__(self, host):
        self.host = host
        self.cards = {}  # (desk, item) -> (its card's number, when it came), not told yet
        self.sent = deque()  # when a card last got a notification of its own
        self.counted = -APART  # when the last one that counts went
        self.answered = deque()  # when an answer was last told
        self.unable = False  # the last reply came from an aoe that can't reach a phone

    def card(self, w, it):
        self.cards.pop((w.desk.id, it["key"]), None)
        self.cards[(w.desk.id, it["key"])] = (it["card"]["n"], time.monotonic())
        self.host.soon("__phone__")

    def answer(self, w, it, text):
        """The orchestrator answered a question asked on the page: told at once, as they wait for it. Past ANSWERS in
        WINDOW it is on the page only."""
        if not w.store.data["notify"]:
            return
        if not self.room():
            log(f"no notification for an answer: {ANSWERS} went in the last 10 minutes")
            return
        to = slots.link_to(w.desk, it["key"])
        title = slots.at_word(it.get("title") or it["key"], TITLE_MAX - len("Answer: "))
        self.send("Answer: " + title, slots.at_word(plain(text), BODY_MAX), to, f"answer:{to}")

    def proposed(self, w, prop):
        """A change to the desk instructions waits for approval: told at once, whether or not the desk's switch is on, as
        it waits for the maintainer. Past ANSWERS in WINDOW it is on the page only. True when the notification went (or may
        have), False when it did not: the caller asks again with the next change."""
        if not self.room():
            log(f"no notification for a change to the instructions: {ANSWERS} went in the last 10 minutes")
            return False
        title = slots.at_word("Instructions change: " + w.desk.name, TITLE_MAX)
        body = slots.at_word(plain(prop["why"]) or "Waits for your approval", BODY_MAX)
        said = self.send(title, body, slots.link_to(w.desk, "instructions"), f"proposed:{w.desk.id}")
        return said not in ("rate_limited", REFUSED)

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
            to = slots.link_to(w.desk, it["key"])
            title = slots.at_word(it.get("title") or it["key"], TITLE_MAX - len("Late: "))
            said = self.send("Late: " + title, f"Promised: {due['what']} by {ts(due['at']).astimezone().strftime('%H:%M')}", to, f"late:{to}")
        else:
            names = [slots.at_word(it.get("title") or it["key"], NAME_MAX) for _, it, _ in new[:NAMED]]
            more = [f"and {len(new) - NAMED} more"] if len(new) > NAMED else []
            said = self.send(f"{len(new)} promises are late", "; ".join([*names, *more]), "all", "late")
        if said in ("rate_limited", REFUSED):  # it did not go: the next tick with room tries again
            for w, _, due in new:  # the records it told of: an item may have another promise by now
                due.pop("phoned", None)
                w.save()

    def untold(self):
        """The new cards that still wait, on the desks whose switch is on: [(worker, item)]."""
        out = []
        for (did, key), (n, _) in list(self.cards.items()):
            w = self.host.workers.get(did)
            it = w and w.store.items.get(key)
            if it and w.store.data["notify"] and it.get("state") == "open" and (it.get("card") or {}).get("n") == n:
                out.append((w, it))
            else:
                del self.cards[(did, key)]
        return out

    def tell(self):
        self.late()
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
        self.send(slots.at_word(it.get("title") or it["key"], TITLE_MAX), asks(it["card"]), to, to)

    def many(self, new):
        """It replaces the one before it, so it counts every card that waits, not only the new ones."""
        n = sum(len(w.needs_you()) for w in self.host.workers.values() if w.store.data["notify"])
        names = [slots.at_word(it.get("title") or it["key"], NAME_MAX) for it in new[:NAMED]]
        if len(new) > NAMED:
            names.append(f"and {len(new) - NAMED} more")
        self.send(f"{n} cards need you", "New: " + "; ".join(names), "all", "cards")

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
