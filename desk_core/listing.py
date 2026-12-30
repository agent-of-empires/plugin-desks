"""When aoe suddenly lists none of the sessions the desks know, its list is not to be trusted: it can be another data folder's.
Until one of them is listed again, no orchestrator is started, no session forgotten and nothing sent.

A session is gone only when aoe says where it went (its trash, archived), or still lists others that it listed before. One that was
made since is no such proof: `aoe add` may have made it in the other data folder. A
`deleted` event says neither: aoe makes it by comparing its lists, so it comes for every session at once. A look that fails says
nothing at all.

The lock is free while aoe answers, so what is here can change meanwhile. `turn` counts these changes: an answer asked for before one is
not used, and who looks reads its own session again afterwards."""
import json

from . import roster
from .rpc import HostError, log
from .store import write_json
from .worker import by_hand, not_signed_in

TRIES = 3  # answers a look asks for while others change what it is about
LEFT = ("aoe listed none of the desks' sessions, and the maintainer started new orchestrators. The work sessions stay attached to their items, "
        "in case they come back, and show as Stopped until then. Look for one in aoe before you start its work again.")


class Listing:
    """What aoe's list for its own profile says about the desks' sessions."""

    def __init__(self, host):
        self.host = host
        self.seen = set()  # every session of the last list that could be trusted, the maintainer's own too
        self.before = None  # while none is listed: those that would end it
        self.known_then = set()  # all that the desks knew when that began
        self.none = False  # whether the last look the maintainer asked for found none; one that failed did not
        self.said = None  # why the last press was refused
        self.away = set()  # the maintainer started new orchestrators without them: kept, not needed, until one is listed again
        self.path = host.root / "away.json"
        self.renew = set()  # desks turned off meanwhile: turned on again, they start anew
        self.turn = 0  # how often `before`, `away` or a desk's `anew` changed
        self.unread = False  # away.json is there and could not be read yet: no session counts as gone
        self.looks = 0  # how often the maintainer asked meanwhile

    def own(self, w):
        """The sessions of a desk that aoe should list in its own profile."""
        data = w.store.data
        orch = None if data["orch"].get("anew") else data["orch"]["session"]
        return {sid for sid in (orch, *data["sessions"]) if sid and not w.foreign(w.profile_of(sid))} - self.away

    def known(self):
        """({desk that is on: those it needs}, all the desks know, those of them that show a list to be the right one: the ones in the last
        that was, or after a start all)"""
        owns, on = {did: self.own(w) for did, w in list(self.host.workers.items())}, self.host.wanted()
        more = {x.get("session") for x in self.host.designer.designs}
        for w in self.host.workers.values():
            o = w.store.data["orch"]
            more |= {*w.store.data["trashed"], *(() if o.get("anew") else o["old"])}  # anew: some made since, the others are in `away`
        for did in set(self.host.registry) - set(self.host.workers):
            d = roster.store(self.host.root, did) or {}
            o, s = (x if isinstance(x, dict) else {} for x in (d.get("orch"), d.get("sessions")))
            more |= {None if o.get("anew") else o.get("session"), *s}
            if did in on and o.get("session") and not o.get("anew"):  # it starts after the others
                owns[did] = {o["session"]} - self.away
        known = set().union(*owns.values()) | more - {None}
        return owns, known, (self.seen or known) | self.away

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
        for _ in range(TRIES):
            turn = self.turn
            owns, known, proof = self.known()  # before the call: a session made while aoe lists is not one that is missing
            rows = self.asked()
            ids = {r.get("id") for r in rows}
            elsewhere = len(set().union(*owns.values())) == 1 and not ids & proof and self.elsewhere()
            if self.turn == turn:
                self.judge(ids, owns, known, proof, elsewhere)
                return rows
        raise HostError({"message": "what the desks wait for changed while aoe listed its sessions"})

    def asked(self):
        """sessions.list's rows. HostError when aoe can't say, or its answer has no list, which is not an empty one."""
        rows = (self.host.call("sessions.list", {}) or {}).get("sessions")
        if not isinstance(rows, list):
            raise HostError({"message": "the answer has no list of sessions"})
        return rows

    def judge(self, ids, owns, known, proof, elsewhere):
        """Nothing here gives up the lock. elsewhere: another profile lists a session of the desks, asked when one alone is missing."""
        need = set().union(*owns.values())
        if ids & self.away:  # their list is back, and one still missing from it is gone
            self.save(set())
            self.away = set()
            self.turn += 1
        if self.before is None:
            if not need <= ids and not ids & proof and not elsewhere:
                log(f"aoe lists none of the desks' {len(need)} session(s): nothing is started, forgotten or sent until it does")
                self.before, self.looks, self.none, self.said, self.turn = proof, 0, False, None, self.turn + 1
                self.known_then = known
                self.host.push_page()
            else:
                self.trust(ids)
        elif back := ids & self.before:
            self.end(ids, f"aoe lists {len(back)} of the desks' sessions again")
        elif not self.waiting(owns):
            if self.leave(ids):
                self.end(ids, "every desk was started anew")
        elif elsewhere:  # it could not say so when this began
            self.end(ids, "another profile lists a session of the desks")

    def waiting(self, owns):
        """Whether a desk still waits for one of its sessions, or has yet to start."""
        on = self.host.workers
        return any(did not in on or did not in owns or self.holds(on[did]) and owns[did] & self.before for did in self.host.wanted())

    def end(self, ids, why):
        log(f"{why}: the desks go on")
        self.before, self.turn = None, self.turn + 1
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
        """Whether nothing may be sent to this session of the desk now."""
        return self.before is not None and (self.holds(w) or sid in self.before)

    def keeps(self, w, sid):
        """Whether the desk keeps this session although aoe does not list it: while the list is not to be trusted, all of them,
        a new orchestrator too."""
        return self.before is not None or self.unread or sid in self.away

    def missing(self, w, sid):
        """The same, once aoe was asked: before a session it does not find is taken for gone. One it still lists is not gone, and
        when aoe can't say, nobody knows: the next good list tells. The caller reads its own session again: the lock was free."""
        ids = self.look()
        return ids is None or sid in ids or self.keeps(w, sid)

    # the way out when they are gone for good: new orchestrators, for a desk turned off and on or for all ------------------
    def turned(self, did, on):
        """The maintainer turned the desk off or on."""
        if self.before is not None and not on:
            self.renew.add(did)

    def starts(self, w):
        """A desk that was turned off and on meanwhile goes on without its orchestrator, which is listed for removal should it come back.
        While its missing ones can't be saved it waits, as the others do."""
        if self.before is not None and w.desk.id in self.renew:
            self.renew.discard(w.desk.id)
            data = w.store.data
            mine = {data["orch"]["session"], *data["orch"]["old"], *data["trashed"], *data["sessions"]}
            if not self.put_away(mine & (self.before | self.known_then)):  # not what it made since: aoe may list that
                return
            w.orch.retire("the desk was turned off and on while aoe did not list it")
            data["orch"]["anew"] = True

    def press(self, params):
        """Look again."""
        self.looks, self.said = self.looks + 1, None
        self.none = self.look() is not None and self.before is not None

    def start(self, params):
        """Start new ones: an orchestrator for each desk that is on, unless this look finds a session after all, or fails. Only after
        Look again found none: a page that is behind may still show the button."""
        self.said = None if by_hand(params) else not_signed_in(params, "Start new orchestrators")
        hold = self.before
        if self.said or hold is None or not self.none:
            return
        self.none = False  # one start for each look that found none: another press can come while aoe answers
        ids = self.look()
        if ids is None or self.before is not hold:  # over, or begun anew, meanwhile
            return
        if not self.leave(ids):
            self.none = True  # the button stays, to try again
            return
        for w in self.host.workers.values():
            if self.holds(w):
                w.orch.retire("the maintainer started new ones while aoe did not list it")
                if w.store.data["sessions"]:
                    w.orch.note(LEFT)
        self.end(ids, "the maintainer started new orchestrators")
        self.host.each(self.begin, "desks.start")

    def begin(self, w):
        w.sync_sessions()
        w.orch.ensure()
        w.save()
        w.push()

    def leave(self, ids):
        """Whether the desks can go on without the ones that are not listed."""
        return self.put_away((self.before | self.known_then) - ids)

    def put_away(self, sids):
        """These stay attached although nothing needs them any more: one may still come back. Whether that is saved: until it is, a
        restart would forget them, so the desks wait on."""
        if self.unread:
            self.load()
        away = self.away | sids
        why = "it can't be read" if self.unread else self.save(away)
        if why:
            self.said = f"Desks can't save which sessions are missing ({why}), so it waits. Nothing was changed; try again."
            self.host.push_page()
            return False
        self.away, self.turn = away, self.turn + 1
        return True

    def load(self):
        was, self.unread = self.unread, False
        try:
            self.away |= {x for x in json.loads(self.path.read_text(encoding="utf-8"))["ids"] if isinstance(x, str)}
        except FileNotFoundError:
            pass
        except OSError as e:
            self.unread = True  # the next tick tries again
            if not was:
                log(f"{self.path}: {e}; no session counts as gone until it can be read")
        except (ValueError, RecursionError, KeyError, TypeError) as e:
            log(f"{self.path} can't be used: {e}; sessions that were missing before count as gone")
        self.turn += was and not self.unread

    def save(self, away):
        """Why it could not be saved, or None."""
        try:
            write_json(self.path, {"ids": sorted(away)})
        except OSError as e:
            log(f"{self.path}: {e}")
            return e.strerror or type(e).__name__

    def public(self):
        return None if self.before is None else {"looks": self.looks, **({"none": True} if self.none else {}), **({"said": self.said} if self.said else {})}
