"""The compile line (docs/framework.md "The compile line"): one for all desks, kept in <data dir>/compile-line.json. It
says which heavy build runs, which wait and in what order, and which sessions ask for a turn. One big build runs at a
time; a small one may run beside it. The orchestrators change it with line.put; each tick looks at the clock and tells
the desk whose turn it is, or whose build is past its time. It starts nothing and ends nothing by itself."""
import json
import re
from datetime import datetime, timedelta, timezone

from .due import time_of, words
from .errors import CommandError
from .requests import slot_ask
from .state import ENDED, clip
from .store import set_aside, write_json
from .times import iso, ts

IDLE_AFTER = 30 * 60  # seconds a turn may stay untaken before the orchestrator hears of it again and the page marks it
OVER_AFTER = 10 * 60  # seconds past its expected end before a running build is asked about
MINUTES_MAX = 24 * 60
SHOWN = 6  # running rows, waiting rows and asks the page gets
STATES = ("waiting", "running", "over")
BASE = re.compile(r"[0-9a-f]{7,40}")
TOLD_AGAIN = 30 * 60  # seconds between two line_ask events of a session
OTHER = 'another build of the same item goes on the line as a "what" with its "session", without "key"'


class Line:
    def __init__(self, host):
        self.host, self.path = host, host.root / "compile-line.json"
        self.rows = self.load()

    def load(self):
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))["rows"]
            for r in rows:
                ts(r["at"]), r["desk"], r.get("key") or r["what"], r.get("started") and ts(r["until"])
            return rows
        except FileNotFoundError:
            return []
        except (OSError, ValueError, RecursionError, KeyError, TypeError, AttributeError) as e:
            set_aside(self.path, f"it can't be read ({e})")
            return []

    def save(self):
        write_json(self.path, {"v": 1, "rows": self.rows})

    # its rows ---------------------------------------------------------------------------------
    def item(self, r):
        w = self.host.workers.get(r["desk"])
        return w and w.store.items.get(r.get("key") or "")

    def name(self, r):
        return r.get("what") or (self.item(r) or {}).get("title") or r.get("key")

    def title(self, did):
        desk = self.host.registry.get(did) or getattr(self.host.workers.get(did), "desk", None)
        return desk.title if desk else did

    def row(self, did, key):
        return next((r for r in self.rows if key and (r["desk"], r.get("key")) == (did, key)), None)

    def holds(self, did, s):
        """Whether a build on the line is this session's. One put there for its item before any session was known
        becomes its."""
        row = self.row(did, s.get("key"))
        if row and not row.get("session"):
            row["session"] = s["session"]
            self.save()
        return any(r["desk"] == did and r.get("session") == s["session"] for r in self.rows)

    def running(self):
        return [r for r in self.rows if r.get("started")]

    def waiting(self):
        return [r for r in self.rows if not r.get("started")]

    def stays(self, r):
        """A build that runs stays until it is over, also when its desk is removed. A waiting row goes with its desk and
        with its item; a desk that is off keeps its rows."""
        if r.get("started"):
            return True
        if r["desk"] not in self.host.workers:
            return r["desk"] in self.host.registry
        return bool(not r.get("key") or (self.item(r) or {"state": "done"}).get("state") not in ENDED)

    def ready(self, r, now):
        """Whether it may go as far as it and its desk are concerned."""
        w = self.host.workers.get(r["desk"])
        return bool(w) and not w.paused() and (not r.get("after") or ts(r["after"]) <= now)

    def turns(self, now):
        """The waiting rows that can go now: each small one, and the first big one while no big one runs."""
        rows = [r for r in self.waiting() if self.ready(r, now)]
        big = [] if any(not r.get("small") for r in self.running()) else [r for r in rows if not r.get("small")][:1]
        return [r for r in rows if r.get("small") or r in big]

    # the command ------------------------------------------------------------------------------
    def put(self, w, p, now=None):
        now = now or datetime.now(timezone.utc)
        to = p.get("as")
        if to not in STATES:
            raise CommandError(f'as: {" or ".join(STATES)}')
        did = p.get("ofDesk") or w.desk.id
        if did != w.desk.id and to != "over":
            raise CommandError('ofDesk: only to say that another desk\'s build is over; nothing changed')
        what = p.get("what") and words(p["what"], "what: the build in a few words")
        if not p.get("key") and not what:
            raise CommandError('send "key", or "what" for a build of no item')
        known = self.host.workers[did].store.data["sessions"] if did in self.host.workers else {}
        if p.get("session") and p["session"] not in known:
            raise CommandError(f"session: {p['session']} is not one of this desk's; nothing changed")
        same = [r for r in self.rows if r["desk"] == did and (r.get("key") == p["key"] if p.get("key") else not r.get("key") and r["what"] == what)]
        had = same[0] if same else {}
        if not p.get("key") and p.get("session") and had.get("session") not in (None, p["session"]):
            raise CommandError(f"{what} is on the line already, for session {had['session']}: name this one in other words; nothing changed")
        its = [s for s in known.values() if p.get("key") and s.get("key") == p["key"] and s.get("state") == "running"]
        asks = sorted((s for s in its if (s.get("slot") or {}).get("ask")), key=lambda s: s["slot"]["ask"]["at"])
        if to == "over":
            if did != w.desk.id and not had.get("started"):
                raise CommandError(f"{p.get('key') or what} of {self.title(did)} does not run; only its own desk takes it off the line; nothing changed")
            if not same and not asks:
                raise CommandError(f"{p.get('key') or what} is not on the line of {self.title(did)}")
            self.rows = [r for r in self.rows if r not in same]
            took = [s["session"] for s in asks] if not same else [] if had.get("started") else [had.get("session")]
            for s in known.values():  # the line moved on: an ask that waits to be told goes now
                (s.get("slot") or {}).pop("told", None)
        else:
            if to == "waiting" and had.get("started"):
                raise CommandError(f"{self.name(had)} runs; send \"over\" first when it ended; {OTHER}; nothing changed")
            row = {**(had or {"desk": did, "at": min([iso(now), *(s["slot"]["ask"]["at"] for s in asks)])}), **self.given(p, what)}
            if p.get("session"):
                row["session"] = p["session"]
            elif not had and asks:  # a build is one session's: the one that asked first
                row["session"] = asks[0]["session"]
            # what a session asks while its build runs is for the next one
            took = [] if had.get("started") and row.get("session") == had.get("session") else [row.get("session")]
            rest = [r for r in self.rows if r not in same]
            run, wait = [r for r in rest if r.get("started")], [r for r in rest if not r.get("started")]
            place = p.get("place")
            if place is None:
                place = self.waiting().index(same[0]) if same and not same[0].get("started") else len(wait)
            else:
                place = number(place, "place", len(wait) + 1) - 1
            if to == "running":
                self.start(row, run, wait[:place], now)
                self.rows = [*run, row, *wait]
            else:
                for k in ("started", "until", "heard"):
                    row.pop(k, None)
                self.rows = [*run, *wait[:place], row, *wait[place:]]
        for s in (known[x] for x in took if x in known):
            slot_ask(self.host.workers[did].session_dir(s["session"]), s)  # what it wrote until now is this ask
            if s.get("slot"):
                s["slot"].update({"ask": None, "had": list(s["slot"]["seen"])})
        self.settle(now)
        self.save()
        w.push()

    def given(self, p, what):
        out = {k: v for k, v in (("key", p.get("key")), ("what", what)) if v}
        if p.get("minutes") is not None:
            out["minutes"] = number(p["minutes"], "minutes", MINUTES_MAX)
        if p.get("small") is not None:
            out["small"] = p["small"]
        if p.get("after") is not None:
            out["after"] = p["after"] and time_of(p["after"], "after")
        if p.get("base"):
            if not BASE.fullmatch(p["base"].lower()):
                raise CommandError("base: the commit it builds, 7 to 40 characters of it")
            out["base"] = p["base"].lower()
        if p.get("go"):
            out["go"] = words(p["go"], "go: who said it may run")
        return out

    def start(self, row, run, ahead, now):
        big = [] if row.get("small") else [r for r in run if not r.get("small")]
        if big:
            raise CommandError(f"{self.name(big[0])} ({self.title(big[0]['desk'])}) runs until about {big[0]['until']}; nothing changed")
        ahead = [] if row.get("small") else [r for r in ahead if not r.get("small") and self.ready(r, now)]
        if ahead and not row.get("started"):
            raise CommandError(f'{self.name(ahead[0])} ({self.title(ahead[0]["desk"])}) is before it; send "place": 1 to go first; nothing changed')
        lacks = [k for k in ("minutes", "go") if not row.get(k)]
        if lacks:
            raise CommandError(f'{" and ".join(lacks)}: a running build needs "minutes", how long it takes, and "go", who said it may run; nothing changed')
        row.setdefault("started", iso(now))
        until = ts(row["started"]) + timedelta(minutes=row["minutes"])
        if until <= now:
            raise CommandError("minutes: counted from its start, so more than it has run; nothing changed")
        if row.get("until") != iso(until):
            row["until"] = iso(until)
            row.pop("heard", None)

    # the clock --------------------------------------------------------------------------------
    def settle(self, now):
        """What follows from the rows as they are: whose turn it is and since when, and the waits their items show."""
        turns = self.turns(now)
        for r in self.rows:
            if r not in turns:
                for k in ("turn", "called", "idle"):
                    r.pop(k, None)
            else:
                r.setdefault("turn", iso(now))
        mine = {(r["desk"], r.get("key")): r for r in self.waiting()}
        for did, w in self.host.workers.items():
            for it in w.store.items.values():
                r, had = mine.get((did, it["key"])), it.get("waits") or {}
                if had and not had.get("line"):
                    continue
                want = {"for": "its turn to compile", "on": "people", "line": True, "since": r["at"], **({"old": True} if r.get("idle") else {})} if r else {}
                if want != had:
                    it["waits"], it["updatedAt"] = want or None, w.stamp()
                    w.push()

    def tick(self, now=None):
        now, was, told = now or datetime.now(timezone.utc), json.dumps(self.rows), set()
        self.rows = [r for r in self.rows if self.stays(r)]
        self.settle(now)
        for r in self.turns(now):
            since = (now - ts(r["turn"])).total_seconds()
            if not r.get("called"):
                r["called"] = True
                told |= self.tell(r, "line_turn", **({} if r.get("go") else {"go": "nobody yet"}))
            elif since >= IDLE_AFTER and not r.get("idle"):
                r["idle"] = True
                told |= self.tell(r, "line_idle", since=r["turn"])
        for r in self.running():
            own = self.host.workers.get(r["desk"])
            own = bool(own) and not own.paused()
            heard = [d for d in r.get("heard") or [] if d in self.host.workers]
            if (now - ts(r["until"])).total_seconds() >= OVER_AFTER and (r["desk"] not in heard if own else not heard):
                if to := self.tell(r, "line_over_time", until=r["until"]):  # nobody to hear it now: asked again at the next tick
                    r["heard"], told = sorted(x.desk.id for x in to), told | to
        if json.dumps(self.rows) != was:
            self.settle(now)
            for w in told:
                w.save()
            self.save()
        if told:  # last: a message gives up the lock, and commands change the line meanwhile
            self.host.each(lambda w: w in told and w.orch.wake(), "wake")

    def tell(self, r, kind, **more):
        """An event to the build's desk; when that is off or paused, to the desks that wait for it. Returns the workers
        to wake after the walk."""
        w = self.host.workers.get(r["desk"])
        to = [w] if w and not w.paused() else [x for x in (self.host.workers.get(d) for d in {q["desk"] for q in self.waiting()}) if x and not x.paused()]
        for x in to:
            x.event({"type": kind, "desk": r["desk"], **({"key": r["key"]} if r.get("key") else {}), "what": self.name(r), **more, **({} if x is w else {"hint": f'when it ended send "as": "over" with "ofDesk": "{r["desk"]}"'})}, wake=None, urgent=True)
        return set(to)

    # what is shown ----------------------------------------------------------------------------
    def asks(self):
        """The sessions whose ask nobody put on the line yet."""
        return [(did, s) for did, w in self.host.workers.items() for s in asking(w) if not self.row(did, s.get("key")) and not self.holds(did, s)]

    def lines(self):
        """The line for the orchestrators ("compileLine" in the state command)."""
        keep = ("desk", "key", "started", "until", "at", "after", "minutes", "small", "base", "go", "turn")
        out = {k: [{"what": self.name(r), **{x: r[x] for x in keep if r.get(x)}} for r in rows]
               for k, rows in (("running", self.running()), ("waiting", self.waiting()))}
        out["asks"] = [{"desk": did, "key": s.get("key"), "session": s["session"], "at": s["slot"]["ask"]["at"],
                        "untrusted": {k: s["slot"]["ask"][k] for k in ("request", "file")}} for did, s in self.asks()]
        return {k: v for k, v in out.items() if v}

    def public(self):
        """The line for the page and the terminal, or None when there is nothing on it."""
        def row(r):
            it = self.item(r)
            return {"desk": r["desk"], "from": self.title(r["desk"]), "what": clip(self.name(r), 80), **({"key": r["key"]} if it else {}),
                    **{k: r[k] for k in ("started", "until", "at", "after", "minutes", "small", "go", "turn", "idle") if r.get(k)},
                    **({"base": r["base"][:7]} if r.get("base") else {})}
        run, wait = self.running(), self.waiting()
        asks = [{"desk": did, "from": self.title(did), "session": s["session"], "key": s.get("key"), "at": s["slot"]["ask"]["at"],
                 "what": clip((self.host.workers[did].store.items.get(s.get("key") or "") or {}).get("title") or s.get("title") or s["session"], 80),
                 "text": clip(s["slot"]["ask"]["request"], 100)} for did, s in self.asks()]
        if not (run or wait or asks):
            return None
        return {"now": [row(r) for r in run[:SHOWN]], "next": [row(r) for r in wait[:SHOWN]], "wait": len(wait), "asks": asks[:SHOWN],
                "more": sum(max(0, len(x) - SHOWN) for x in (run, wait, asks))}


def asking(w):
    """The running sessions of live items that asked for a turn (requests.slot_ask)."""
    return [s for s in w.store.data["sessions"].values() if s.get("state") == "running" and (s.get("slot") or {}).get("ask")
            and (w.store.items.get(s.get("key") or "") or {}).get("state") not in ENDED]


def number(v, what, most):
    n = str(v).strip()
    if not re.fullmatch(r"\d{1,5}", n) or not 1 <= int(n) <= most:
        raise CommandError(f"{what}: a number from 1 to {most}")
    return int(n)
