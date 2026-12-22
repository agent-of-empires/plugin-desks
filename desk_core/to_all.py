"""The maintainer's message to every desk that is on, written on All (docs/framework.md "A message to all desks").

Each desk's orchestrator gets it as an event of its own, which its store keeps until it is read. Here is only the
last message and the desks it went to: <data dir>/to_all.json."""
import json

from . import card, roster, slots
from .rpc import log
from .store import write_json

KIND = "to_all"  # the event's type
SHOWN = 160  # characters of the last message on the page
REPLY = ("The maintainer sent this to every desk at once. Follow it from now on, and keep in your memory what a later "
         "session of yours must know of it. It changes no desk instructions: propose no change to yours for it, and "
         "where they say otherwise, they win. ")
ASKS = ('Only if it asks you something, answer with card.put {title, body: the answer first, in plain words, '
        'buttons: ["Got it"]}; else write no card and no feed line for it')
ASKS_IN_SETUP = "Only if it asks you something, answer here in your session: a desk that is not set up has no cards"


class ToAll:
    def __init__(self, host):
        self.host = host
        self.path = host.root / "to_all.json"
        self.last = None  # {id, at, text, desks: [the ids it went to]}

    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            ok = all(isinstance(d[k], str) for k in ("id", "at", "text")) and all(isinstance(x, str) for x in d["desks"])
            self.last = d if ok else None
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError, KeyError, TypeError) as e:
            log(f"{self.path} can't be used: {e}; the page shows no last message")

    def send(self, mid, text):
        """To every desk that is on, or to none: why not, or None."""
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            return "Nothing sent: write the message first."
        if why := card.too_long(text, "your message"):
            return why
        workers = list(self.host.workers.values())
        if not workers:
            return "Nothing sent: no desk is on."
        try:
            for w in workers:
                if mid in (roster.unread(w.store.data, KIND) or []):
                    continue  # a try that was cut off reached this desk
                w.event({"type": KIND, "id": mid, "text": text, "reply": REPLY + (ASKS_IN_SETUP if w.setting_up() else ASKS)},
                        wake=None, urgent=True)
                w.save()
            last = {"id": mid, "at": workers[0].iso_now(), "text": text, "desks": [w.desk.id for w in workers]}
            write_json(self.path, last)
        except OSError as e:
            for w in workers:
                w.orch.withdraw(KIND, mid)
                try:
                    w.save()
                except OSError as again:  # the next save takes it out
                    log(f"{w.desk.id}: {again}")
            return f"Nothing sent: it could not be saved ({e})."
        self.last = last
        log(f"a message to all desks: {', '.join(last['desks'])}")
        return None

    def forget(self, did):
        """The desk was removed: another one may get its id."""
        if self.last and did in self.last["desks"]:
            self.last["desks"].remove(did)
            try:
                write_json(self.path, self.last)
            except OSError as e:
                log(f"{self.path}: {e}")

    def state(self, did):
        """Whether the desk's orchestrator was given the last message: "read", or what it waits for. None: it was not
        sent to this desk."""
        if not self.last or did not in self.last["desks"]:
            return None
        w = self.host.workers.get(did)
        unread = roster.unread(w.store.data, KIND) if w else self.host.counts(did)[KIND]
        if unread is not None and self.last["id"] not in unread:
            return "read"
        return "off" if not w else "paused" if w.paused() else "waits"

    def public(self):
        last = self.last
        return {"at": last["at"], "text": slots.at_word(last["text"], SHOWN), "n": len(last["desks"])} if last and last["desks"] else None
