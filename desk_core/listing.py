"""When aoe suddenly lists none of the sessions the desks know, its list is not to be trusted: it can be another data folder's.
Until one of them is listed again, no orchestrator is started, no session forgotten and nothing sent.

A session is gone only when aoe says where it went (its trash, archived), or still lists others that it listed before. A
`deleted` event says neither: aoe makes it by comparing its lists, so it comes for every session at once. A look that fails says
nothing at all."""
import json

from . import roster
from .rpc import HostError, log
from .store import write_json
from .worker import by_hand, not_signed_in

LEFT = ("aoe listed none of the desks' sessions, and the maintainer started new orchestrators. The work sessions stay attached to their items, "
        "in case they come back, and show as Stopped until then. Look for one in aoe before you start its work again.")


class Listing:
    """What aoe's list for its own profile says about the desks' sessions."""

    def __init__(self, host):
        self.host = host
        self.seen = set()  # every session of the last list that could be trusted, the maintainer's own too
        self.before = None  # while none is listed: those that would end it
        self.none = False  # whether the last look the maintainer asked for found none; one that failed did not
        self.said = None  # why the last press was refused
        self.away = set()  # the maintainer started new orchestrators without them: kept, not needed, until one is listed again
        self.path = host.root / "away.json"
        self.renew = set()  # desks turned off meanwhile: turned on again, they start anew
        self.looks = 0  # how often the maintainer asked meanwhile

    def own(self, w):
        """The sessions of a desk that aoe should list in its own profile."""
        data = w.store.data
        orch = None if data["orch"].get("anew") else data["orch"]["session"]
        return {sid for sid in (orch, *data["sessions"]) if sid and not w.foreign(w.profile_of(sid))} - self.away

    def known(self):
        """(those the desks that are on need, all that a trusted list can show)"""
        need, on = set().union(*(self.own(w) for w in self.host.workers.values())), self.host.wanted()
        more = {x.get("session") for x in self.host.designer.designs}
        for w in self.host.workers.values():
            more |= {*w.store.data["trashed"], *w.store.data["orch"]["old"]}
        for did in set(self.host.registry) - set(self.host.workers):
            d = roster.store(self.host.root, did) or {}
            o, s = (x if isinstance(x, dict) else {} for x in (d.get("orch"), d.get("sessions")))
            more |= {o.get("session"), *s}
            if did in on and o.get("session") and not o.get("anew"):  # it starts after the others
                need |= {o["session"]} - self.away
        return need, need | self.seen | self.away | more - {None}

    def elsewhere(self):
        """Whether another profile still lists a session of a desk."""
        for w in list(self.host.workers.values()):
            data = w.store.data["sessions"]
            for p in {w.profile_of(sid) for sid in data}:
                if w.foreign(p) and any(r["id"] in data for r in w.profile_rows(p) or []):
                    return True
        return False

    def rows(self):
        """sessions.list's rows, once they are judged. HostError when aoe can't say."""
        need, shows = self.known()  # before the call: a session made while aoe lists is not one that is missing
        rows = self.asked()
        self.judge({r.get("id") for r in rows}, need, shows)
        return rows

    def asked(self):
        """sessions.list's rows. HostError when aoe can't say, or its answer has no list, which is not an empty one."""
        rows = (self.host.call("sessions.list", {}) or {}).get("sessions")
        if not isinstance(rows, list):
            raise HostError({"message": "the answer has no list of sessions"})
        return rows

    def judge(self, ids, need, shows):
        if ids & self.away:  # their list is back, and one still missing from it is gone
            self.away = set()
            self.save()
        if self.before is None:
            if need and not ids & shows and not (len(need) == 1 and self.elsewhere()):
                log(f"aoe lists none of the desks' {len(need)} session(s): nothing is started, forgotten or sent until it does")
                self.before, self.looks, self.none, self.said = shows, 0, False, None
                self.host.push_page()
            else:
                self.trust(ids)
        elif back := ids & self.before:
            self.end(ids, f"aoe lists {len(back)} of the desks' sessions again")
        elif not self.waiting():
            self.leave(ids, "every desk was started anew")
        elif len(need) == 1 and self.elsewhere():  # it could not say so when this began
            self.end(ids, "another profile lists a session of the desks")

    def waiting(self):
        """Whether a desk still waits for one of its sessions, or has yet to start."""
        on = self.host.workers
        return any(did not in on or self.holds(on[did]) and self.own(on[did]) & self.before for did in self.host.wanted())

    def end(self, ids, why):
        log(f"{why}: the desks go on")
        self.before = None
        self.renew.clear()
        self.trust(ids)
        for w in self.host.workers.values():
            w.last_sync = 0.0  # what is missing now is gone, and what waits goes out, at the next tick
        self.host.push_page()

    def trust(self, ids):
        self.seen = ids
        for w in self.host.workers.values():
            w.store.data["orch"].pop("anew", None)

    def look(self):
        """Ask aoe now: the ids it lists, None when it can't say."""
        try:
            return {r.get("id") for r in self.rows()}
        except HostError as e:
            log(f"sessions.list: {e}")
            self.none = False
            return None

    def holds(self, w):
        """Whether the desk waits for the list."""
        return self.before is not None and not w.store.data["orch"].get("anew")

    def hides(self, w, sid):
        """Whether this session of the desk may only be missing from the list."""
        return self.before is not None and (self.holds(w) or sid in self.before)

    def keeps(self, w, sid):
        """Whether the desk keeps this session although aoe does not list it."""
        return self.hides(w, sid) or sid in self.away

    def missing(self, w, sid):
        """The same, once aoe was asked: before a session it does not find is taken for gone. One it still lists is not gone, and
        when aoe can't say, nobody knows: the next good list tells."""
        ids = self.look()
        return ids is None or sid in ids or self.keeps(w, sid)

    # the way out when they are gone for good: new orchestrators, for a desk turned off and on or for all ------------------
    def turned(self, did, on):
        """The maintainer turned the desk off or on."""
        if self.before is not None and not on:
            self.renew.add(did)

    def starts(self, w):
        """A desk that was turned off and on meanwhile goes on without its orchestrator, which is listed for removal should it come back."""
        if self.before is not None and w.desk.id in self.renew:
            self.renew.discard(w.desk.id)
            w.orch.retire("the desk was turned off and on while aoe did not list it")
            w.store.data["orch"]["anew"] = True

    def press(self, params):
        """Look again."""
        self.looks, self.said = self.looks + 1, None
        self.none = self.look() is not None and self.before is not None

    def start(self, params):
        """Start new ones: an orchestrator for each desk that is on, unless this look finds a session after all, or fails. Only after
        Look again found none: a page that is behind may still show the button."""
        self.said = None if by_hand(params) else not_signed_in(params, "Start new orchestrators")
        if self.said or self.before is None or not self.none:
            return
        ids = self.look()
        if ids is None or self.before is None:
            return
        for w in self.host.workers.values():
            if self.holds(w):
                w.orch.retire("the maintainer started new ones while aoe did not list it")
                if w.store.data["sessions"]:
                    w.orch.note(LEFT)
        self.leave(ids, "the maintainer started new orchestrators")
        self.host.each(self.begin, "desks.start")

    def begin(self, w):
        w.sync_sessions()
        w.orch.ensure()
        w.save()
        w.push()

    def leave(self, ids, why):
        """The desks go on without the ones that are not listed. Those stay attached all the same: one may still come back."""
        self.away |= self.before - ids
        self.save()
        self.end(ids, why)

    def load(self):
        try:
            self.away = {x for x in json.loads(self.path.read_text(encoding="utf-8"))["ids"] if isinstance(x, str)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError, KeyError, TypeError) as e:
            log(f"{self.path} can't be used: {e}; sessions that were missing before count as gone")

    def save(self):
        try:
            write_json(self.path, {"ids": sorted(self.away)})
        except OSError as e:
            log(f"{self.path}: {e}")

    def public(self):
        return None if self.before is None else {"looks": self.looks, **({"none": True} if self.none else {}), **({"said": self.said} if self.said else {})}
