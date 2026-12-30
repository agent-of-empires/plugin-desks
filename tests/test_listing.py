"""aoe suddenly lists none of the desks' sessions (desk_core/listing.py): nothing is started, forgotten or sent until it lists
one again, and one session that is really gone is told from that."""
import os
from pathlib import Path
from unittest import mock

from desk_core import host as H
from desk_core import places, view
from desk_core import worker as W
from desk_core.rpc import HostError
from desk_terminal.screen import lines
from tests.test_desks import Desks


def row(sid, **kw):
    return {"id": sid, "title": sid, "status": "Idle", **kw}


class NoneListed(Desks):
    """Two desks with an orchestrator each, one work session, and a session of the maintainer's own."""

    def setUp(self):
        super().setUp()
        plain, self.lost, self.fails = self.host_call, False, None  # fails: what sessions.list answers instead

        def call(m, p=None, **kw):
            if m == "projects.list":
                return {"projects": [{"name": "w", "path": "/p"}]}
            if m == "sessions.list" and self.fails is not None:
                if isinstance(self.fails, HostError):
                    raise self.fails
                return self.fails
            if m == "sessions.message.send" and self.lost:
                self.calls.append((m, p))
                raise HostError({"message": "session not found", "data": {"kind": "session_not_found"}})
            return plain(m, p, **kw)
        self.host.call = self.host_call = call
        p = mock.patch.object(W.Worker, "run_aoe", lambda w, args, timeout=60: (1, "", "no aoe in this test"))
        p.start()
        self.addCleanup(p.stop)
        self.all = [row("O1"), row("O2"), row("S1"), row("mine")]
        self.listed = list(self.all)
        for did, sid in (("build", "O1"), ("notes", "O2")):
            (self.root / did / "desk.json").write_text(
                '{"version": 2, "instructions": "- Ask.", "orch": {"session": "%s", "onHost": true, "briefed": true}}' % sid)
        self.host.start()
        self.build, self.notes = (self.host.workers[d] for d in ("build", "notes"))
        self.build.aoe_dir = Path(self.tmp.name) / "aoe"
        self.build.provider_call("provider.build.item.put", {"title": "First"})
        self.assertTrue(self.build.provider_call("provider.build.session.attach", {"key": "w1", "session": "S1"})["ok"])
        self.host.listing.look()

    def tick(self):
        for w in self.host.workers.values():
            w.last_sync = 0.0
        self.host.handle("__tick__", {})

    def made(self):
        return [a[a.index("-t") + 1] for a in self.spawned if "add" in a]

    def orchs(self):
        return [self.host.workers[d].store.data["orch"]["session"] for d in ("build", "notes")]

    def assertHeld(self):
        self.assertEqual((self.made(), self.orchs(), list(self.build.store.data["sessions"])), ([], ["O1", "O2"], ["S1"]))
        self.assertEqual(self.entry()["desks"]["noneListed"], {"looks": self.host.listing.looks})

    def test_all_gone_however_it_shows(self):
        def deleted():
            for sid in ("O1", "O2", "S1"):
                self.host.handle("session.lifecycle.changed", {"session_id": sid, "kind": "deleted"})

        def unfound():
            self.lost = True
            self.build.orch.host_status = "Idle"
            self.build.store.data["orch"]["nudged"] = None
            self.build.orch.refresh()
        for how in (self.tick, deleted, unfound):
            with self.subTest(how.__name__):
                self.setUp()
                self.listed = [row("new")]  # another data folder's list can have sessions of its own
                how()
                self.assertHeld()
                self.tick()
                self.assertHeld()
                self.lost, self.listed = False, list(self.all)
                self.host.handle("desks.look", {"origin": "dashboard"})
                self.assertNotIn("noneListed", self.entry()["desks"])
                self.tick()
                self.assertEqual((self.made(), self.orchs()), ([], ["O1", "O2"]))

    def test_a_look_that_fails_or_is_late_takes_nothing_for_gone(self):
        def deleted():
            for sid in ("O1", "O2", "S1", "T1", "P1"):
                self.host.handle("session.lifecycle.changed", {"session_id": sid, "kind": "deleted"})

        def unfound():
            self.lost = True
            for w in (self.build, self.notes):
                w.orch.host_status = "Idle"
                w.store.data["orch"]["nudged"] = None
                w.orch.refresh()

        def forgets():
            out = self.build.provider_call("provider.build.session.forget", {"session": "S1"})
            self.assertFalse(out["ok"])
        error = HostError({"message": "timed out", "data": {"kind": "timeout"}})
        kept = lambda: (self.made(), self.orchs(), *(list(self.build.store.data[k]) for k in ("sessions", "trashed")), self.build.store.data["orch"]["old"])
        for how, fails in ((deleted, error), (deleted, {}), (deleted, None), (unfound, error), (unfound, None), (forgets, error)):
            with self.subTest(how.__name__, fails=fails):  # None: it answers, and lists them all again
                self.setUp()
                self.build.store.data["trashed"]["T1"] = {"key": "w1", "session": "T1"}
                self.build.store.data["orch"]["old"] = ["P1"]
                self.all = self.listed = [*self.all, row("T1", trashed=True), row("P1")]
                was, self.fails = kept(), fails
                self.assertEqual(was, ([], ["O1", "O2"], ["S1"], ["T1"], ["P1"]))
                how()
                self.tick()
                self.assertEqual(kept(), was)
                self.lost, self.fails = False, None
                self.tick()
                self.assertEqual(kept(), was)

    def test_one_that_went_while_the_look_failed_is_replaced_at_the_next_good_list(self):
        self.fails = HostError({"message": "timed out"})
        self.host.handle("session.lifecycle.changed", {"session_id": "O1", "kind": "deleted"})
        self.assertEqual(self.made(), [])
        self.fails, self.listed = None, [row("O2"), row("S1")]
        self.tick()
        self.tick()
        self.assertEqual(self.made(), ["Build orchestrator"])

    def test_a_start_with_an_empty_list_holds_too(self):
        self.build.save()
        self.listed = []
        self.restart()
        self.build = self.host.workers["build"]
        self.assertHeld()

    def test_one_gone_or_removed_on_purpose_gets_a_new_one(self):
        for name, listed, made in (("the others are there", [row("O2"), row("S1")], 1), ("only the maintainer's own is", [row("mine")], 2),
                                   ("all are in the trash", [row(s, trashed=True) for s in ("O1", "O2", "S1")], 2)):
            with self.subTest(name):
                self.setUp()
                self.listed = listed
                self.tick()
                self.tick()
                self.assertEqual(len(self.made()), made)
                self.assertNotIn("noneListed", self.entry()["desks"])

    def test_a_first_install_starts_as_ever(self):
        for w in (self.build, self.notes):
            w.store.data["orch"]["session"] = None
        self.build.store.data["sessions"].clear()
        self.listed = []
        self.tick()
        self.assertEqual(len(self.made()), 2)

    def test_the_last_one_in_this_profile_is_gone_when_another_profile_lists_a_work_session(self):
        self.host.listing.seen, self.listed = set(), []
        self.set("notes", False)
        self.build.store.data["sessions"]["S1"]["profile"] = "other"
        self.build.cfg["profile"] = "main"
        with mock.patch.object(W.Worker, "profile_rows", lambda w, p: None):  # it can't say yet
            self.tick()
            self.assertEqual((self.made(), self.host.listing.before is None), ([], False))
        with mock.patch.object(W.Worker, "profile_rows", lambda w, p: [row("S1", profile=p, trashed=False)]):
            self.tick()
            self.tick()
        self.assertEqual((len(self.made()), list(self.build.store.data["sessions"])), (1, ["S1"]))

    def test_an_answer_waits_and_goes_out_once(self):
        self.build.provider_call("provider.build.card.put", {"key": "w1", "body": "Go?", "buttons": ["Go"], "session": "S1"})
        self.host.handle("answer", {"desk": "build", "key": "w1", "card": 1, "button": "Go", "origin": "dashboard"})
        self.build.store.items["w1"]["answer"]["holdUntil"] = "2000-01-01T00:00:00.000Z"
        self.build.release()
        told = lambda: [p for m, p in self.calls if m == "sessions.message.send" and p["session_id"] == "S1"]
        self.fails = HostError({"message": "timed out"})
        self.build.provider_call("provider.build.events", {})
        self.assertEqual((told(), len(self.build.store.data["relays"])), ([], 1))
        self.fails, self.listed = None, []
        self.tick()
        self.assertEqual((told(), len(self.build.store.data["relays"])), ([], 1))
        self.listed = list(self.all)
        self.tick()
        self.tick()
        self.assertEqual((len(told()), self.build.store.data["relays"]), (1, []))

    def test_a_desk_turned_off_and_on_starts_anew_and_the_others_still_wait(self):
        self.listed = []
        self.tick()
        self.set("build", False)
        self.set("build", True)
        self.build = self.host.workers["build"]
        self.tick()
        self.assertEqual((self.made(), self.orchs()), (["Build orchestrator"], [None, "O2"]))
        self.assertEqual((list(self.build.store.data["sessions"]), self.build.store.data["orch"]["old"]), (["S1"], ["O1"]))  # both may still come back
        self.build.orch.created(0, "ID: N1", "")
        self.listed = [row("N1")]
        self.tick()
        self.assertEqual((self.orchs(), "noneListed" in self.entry()["desks"]), (["N1", "O2"], True))
        self.build.save()
        self.restart()  # it still knows which desk started anew
        self.assertEqual((self.orchs(), "noneListed" in self.entry()["desks"]), (["N1", "O2"], True))
        self.set("notes", False)
        self.set("notes", True)  # the last one: the sessions are gone for good
        self.assertNotIn("noneListed", self.entry()["desks"])
        self.tick()
        self.assertEqual((self.made()[1:], list(self.host.workers["build"].store.data["sessions"])), (["Notes orchestrator"], ["S1"]))

    def test_a_desk_that_starts_after_one_that_started_anew_still_waits(self):
        self.build.store.data["sessions"].clear()
        self.build.store.data["orch"].update({"session": "N1", "anew": True})
        self.build.save()
        self.listed = [row("N1")]
        self.restart()
        self.assertEqual((self.orchs(), self.made(), "noneListed" in self.entry()["desks"]), (["N1", "O2"], [], True))

    def press(self, method, origin="dashboard"):
        self.host.handle(method, {"origin": origin})
        return self.entry()["desks"].get("noneListed")

    def test_start_new_ones_is_there_only_after_a_look_that_found_none(self):
        self.listed = []
        self.tick()
        self.tick()  # the desks' own looks do not count
        self.assertEqual(self.entry()["desks"]["noneListed"], {"looks": 0})
        self.fails = HostError({"message": "timed out"})
        self.assertEqual(self.press("desks.look"), {"looks": 1})
        self.assertEqual(self.press("desks.start"), {"looks": 1})
        self.fails = None
        self.assertEqual(self.press("desks.look"), {"looks": 2, "none": True})
        self.assertIn("only from a signed-in dashboard click", self.press("desks.start", "token")["said"])
        self.assertEqual((self.made(), self.orchs()), ([], ["O1", "O2"]))
        self.listed = list(self.all)  # this very look finds them
        self.assertIsNone(self.press("desks.start"))
        self.tick()
        self.assertEqual((self.made(), self.orchs()), ([], ["O1", "O2"]))

    def test_a_press_from_a_page_that_is_behind_starts_none(self):
        self.listed = []
        self.press("desks.start")  # the list went just now: this look is the first to see it
        self.press("desks.start")  # and nobody has asked for one yet
        self.assertEqual((self.made(), self.orchs()), ([], ["O1", "O2"]))
        self.press("desks.look")
        self.press("desks.start")
        for n, w in enumerate((self.build, self.notes), 1):
            w.orch.created(0, f"ID: N{n}", "")
        self.press("desks.start")  # they are made, and aoe does not list them yet
        self.press("desks.start")
        self.assertEqual((len(self.made()), self.orchs()), (2, ["N1", "N2"]))

    def started_anew(self):
        """After Start new ones: the new orchestrators are N1 and N2."""
        self.listed = []
        self.tick()
        self.press("desks.look")
        self.assertIsNone(self.press("desks.start"))
        self.press("desks.start")  # a second press starts no more
        self.assertEqual(sorted(self.made()), ["Build orchestrator", "Notes orchestrator"])
        for n, w in enumerate((self.build, self.notes), 1):
            w.orch.created(0, f"ID: N{n}", "")
        self.listed = [row("N1"), row("N2")]
        self.tick()
        self.restart()
        self.spawned.clear()
        self.build, self.notes = (self.host.workers[d] for d in ("build", "notes"))
        self.tick()
        self.assertEqual((self.orchs(), self.made()), (["N1", "N2"], []))

    def test_after_start_new_ones_the_work_sessions_stay_and_go_on_when_they_are_back(self):
        self.started_anew()
        s = self.build.store.data["sessions"]
        self.assertEqual((s["S1"]["lastStatus"], self.build.store.items["w1"].get("session"), self.build.to_purge()), ("Stopped", "S1", []))
        self.listed += [row("O1"), row("S1", status="Running")]
        self.tick()
        self.assertEqual((s["S1"]["lastStatus"], self.orchs(), self.made()), ("Running", ["N1", "N2"], []))
        self.assertEqual([x["id"] for x in self.build.to_purge()], ["O1"])  # one orchestrator a desk
        self.listed = [row("N1"), row("N2"), row("O1")]  # from now on a missing one is gone, as ever
        self.tick()
        self.assertEqual(list(s), [])

    def test_an_answer_for_a_session_that_did_not_come_back_goes_to_the_new_orchestrator(self):
        self.started_anew()
        self.build.provider_call("provider.build.card.put", {"key": "w1", "body": "Go?", "buttons": ["Go"], "session": "S1"})
        self.lost = True
        self.build.store.data["relays"].append({"session": "S1", "key": "w1", "card": 1, "text": "Go"})
        self.build.relay()
        self.assertEqual(self.build.store.data["relays"], [])
        self.assertIn("relay_failed", [e["type"] for e in self.build.store.data["orch"]["events"]])

    def test_a_desk_that_was_off_starts_a_new_one_too_and_keeps_its_sessions(self):
        self.set("build", False)
        self.listed = []
        self.tick()
        self.press("desks.look")
        self.press("desks.start")
        self.notes.orch.created(0, "ID: N2", "")
        self.listed = [row("N2")]
        self.set("build", True)
        self.build = self.host.workers["build"]
        self.tick()
        self.assertEqual(self.made(), ["Notes orchestrator", "Build orchestrator"])
        self.assertEqual((list(self.build.store.data["sessions"]), self.build.store.data["orch"]["old"]), (["S1"], ["O1"]))

    def test_the_terminal_says_it_with_the_same_button(self):
        self.listed = []
        self.tick()
        self.assertTrue(self.host.act({"method": "desks.look", "desk": "build"})["ok"])
        for params in ({}, {"tab": "build"}, {"desk": "build", "key": places.DESK}):
            rows = [r for s in view.view(self.host, params)["sections"] for r in s["rows"]]
            at = [r["text"] for r in rows].index(places.NONE_LISTED)
            drawn = lines({"sections": [{"rows": [rows[at]]}]}, 44, compact=True)  # the narrow list
            self.assertEqual(" ".join(x["text"] for x in drawn), places.NONE_LISTED)
            buttons = [(r["text"], r["open"]["method"]) for r in rows[at + 1:at + 3] if r["text"].startswith("[")]
            self.assertEqual(buttons, [("[ Look again ]", "desks.look"), ("[ Start new ones ]", "desks.start")])
        self.listed = list(self.all)
        self.assertTrue(self.host.act({"method": "desks.look", "desk": "build"})["ok"])
        self.assertIsNone(self.host.listing.public())

    def test_the_desks_never_start_an_aoe_of_their_own(self):
        with mock.patch.dict(os.environ), mock.patch.object(H.Host, "run", lambda h: 0), mock.patch.object(H.sys, "stdout"):
            os.environ.pop("AOE_NO_AUTOSTART", None)
            self.assertRaises(SystemExit, H.main, {})
            self.assertEqual(os.environ["AOE_NO_AUTOSTART"], "1")
