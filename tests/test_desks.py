"""One plugin, several desks: which desks are on (each desk's definition, its page's Turn on and Turn
off), the update from the on settings to definitions, a desk that is off (no orchestrator, its
commands refuse, its page says so) or held back by a damaged definition, two desks side by side, the
home pane's count across desks and the shared disk floor."""
import io
import json
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from desk_core import definition
from desk_core import worker as W
from desk_core.errors import CommandError
from desk_core.host import Host
from desk_core.rpc import HostError
from desks.build import DESK
from desks.review import DESK as REVIEW
from tests.helpers import REPO, FakeGh

FIX = Path(__file__).parent / "fixtures"

# a second desk for the tests: the Build desk under another id and prefix
NOTES = replace(DESK, id="notes", title="Notes desk", prefix="notes", icon="note", orch_title="Notes orchestrator",
                group="Notes desk", about="A desk for the tests.", convert=None)


class Desks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.gh = FakeGh()
        self.host = Host({"build": DESK, "notes": NOTES}, io.StringIO(), io.StringIO(), gh=self.gh, root=self.root)
        self.settings = {}  # the plugin's settings, desk_<id> from before definitions among them
        self.unread = None  # a HostError every config.get gets
        self.calls = []
        self.listed = []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "config.get":
                if self.unread:
                    raise self.unread
                return {"value": self.settings.get(p["key"])}
            if m == "sessions.list":
                return {"sessions": self.listed}
            if m == "projects.list":
                return {"projects": []}
            return {}
        self.host.call = call
        self.host.disk_free_gb = lambda: 500.0
        self.spawned = []  # every aoe CLI run, never run for real
        p = mock.patch.object(W.Worker, "spawn", lambda w, argv, done: self.spawned.append(argv))
        p.start()
        self.addCleanup(p.stop)

    def on(self):
        return sorted(self.host.workers)

    def page(self, did):
        return [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", did)][-1]

    def home_pane(self):
        return [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "home-pane"][-1]

    def set(self, did, on, origin="dashboard"):
        self.host.handle("desk.set", {"desk": did, "enabled": on, "origin": origin})

    def choose(self, *ids):
        """The maintainer turns each desk on or off on its page."""
        for d in ("build", "notes"):
            self.set(d, d in ids)

    def definition(self, did):
        return json.loads((self.root / did / "definition.json").read_text())

    def asked(self, did):
        return sum(m == "config.get" and p["key"] == f"desk_{did}" for m, p in self.calls)

    def put_card(self, did, title):
        w = self.host.workers[did]
        key = f"w{w.next_id()}"
        w.store.items[key] = {"key": key, "title": title, "stage": "Start", "state": "open", "repo": REPO,
                              "card": {"n": 1, "body": "Start it?", "buttons": [{"label": "Start"}]},
                              "updatedAt": "2026-12-10T10:00:00.000Z"}
        w.store.data["orch"]["order"].append(key)
        w.push()
        return key


class OnAndOff(Desks):
    def test_every_desk_is_on_by_default(self):
        self.host.start()
        self.assertEqual(self.on(), ["build", "notes"])
        self.assertEqual(self.definition("notes"), {"version": 1, "starter": "notes", "enabled": True})
        self.assertTrue(self.host.provider_call("provider.build.state", {})["ok"])
        self.assertTrue(self.host.provider_call("provider.notes.state", {})["ok"])
        self.assertNotIn("off", self.page("build"))

    def test_a_desk_set_off_has_no_orchestrator_and_its_commands_refuse(self):
        self.settings = {"desk_build": False}
        self.host.start()
        self.assertEqual(self.on(), ["notes"])
        self.assertEqual(self.page("build"), {"v": 1, "off": True, "title": "Build desk", "turnOn": True})
        out = self.host.provider_call("provider.build.state", {})
        self.assertEqual(out, {"ok": False, "error": "The Build desk is off: nothing done. The maintainer "
                                                     "turns it on on its page."})
        with self.assertRaises(LookupError):
            self.host.provider_call("provider.build.nope", {})
        # no orchestrator was made for it, and it reads nothing
        self.assertFalse(any("Build orchestrator" in a for a in self.spawned))
        self.assertNotIn("build", self.host.workers)
        # a click that reaches an off desk does nothing
        self.host.handle("focus", {"desk": "build", "key": "w1", "origin": "dashboard"})
        self.assertEqual(self.on(), ["notes"])

    def test_every_desk_off(self):
        self.settings = {"desk_build": False, "desk_notes": "false"}
        self.host.start()
        self.assertEqual(self.on(), [])
        self.assertEqual(self.home_pane()["blocks"],
                         [{"kind": "note", "text": "No desk is on: open a desk's page to turn it on", "tone": "neutral"}])
        self.assertTrue(self.page("notes")["off"])

    def test_a_desk_turned_off_keeps_its_data_and_gets_no_message(self):
        self.host.start()
        w = self.host.workers["build"]
        w.save_rules("Keep at most 2 work sessions at a time.", "orchestrator", "setup", "set up")
        w.save()
        self.choose("notes")
        self.assertEqual(self.on(), ["notes"])
        self.assertTrue(self.page("build")["off"])
        self.calls.clear()
        self.host.handle("__tick__", {})
        self.host.handle("session.status.changed", {"session_id": "O1", "to": "Idle"})
        self.assertFalse(any(m == "sessions.message.send" and p.get("session_id") == w.orch.st.get("session")
                             for m, p in self.calls))
        self.assertFalse(any(m == "ui.state.set" and p["id"] == "build" for m, p in self.calls))
        self.choose("build", "notes")
        self.assertIn("at most 2 work sessions", self.host.workers["build"].instructions())
        self.assertNotIn("off", self.page("build"))

    def test_turning_off_leaves_the_orchestrator_session_and_the_store_alone(self):
        self.listed = [{"id": "O1", "title": "Build orchestrator", "status": "Idle"}]
        self.host.start()
        self.host.workers["build"].store.data["orch"]["session"] = "O1"
        self.host.workers["build"].save()
        before = (self.root / "build" / "desk.json").read_bytes()
        self.calls.clear()
        self.spawned.clear()
        self.set("build", False)
        self.assertEqual((self.on(), self.definition("build")["enabled"]), (["notes"], False))
        self.assertEqual((self.root / "build" / "desk.json").read_bytes(), before)
        self.assertEqual((self.spawned, {m for m, _ in self.calls}), ([], {"ui.state.set"}))
        self.set("build", True)
        self.assertEqual(self.host.workers["build"].store.data["orch"]["session"], "O1")

    def test_only_a_signed_in_click_turns_a_desk_on_or_off(self):
        self.host.start()
        self.set("build", False, origin="token")
        self.assertEqual((self.on(), self.definition("build")["enabled"]), (["build", "notes"], True))
        self.assertIn("Refused: Turn a desk on or off only from", self.page("build")["ctx"]["msgs"]["power"])
        self.set("build", False)
        self.set("build", True, origin="token")
        self.assertEqual(self.on(), ["notes"])
        self.assertIn("Refused: Turn a desk on or off only from", self.page("build")["msg"])
        at = self.page("build")["msgAt"]
        self.set("build", True, origin="token")  # the same words again: the page still sees an answer
        self.assertNotEqual(self.page("build")["msgAt"], at)
        self.set("build", True)
        self.set("build", False)
        self.assertNotIn("msg", self.page("build"))
        for bad in ({"desk": "nope", "enabled": True}, {"desk": "build", "enabled": "yes"}, {"enabled": True}):
            self.host.handle("desk.set", {**bad, "origin": "dashboard"})
        self.assertEqual(self.on(), ["notes"])

    def test_a_choice_that_could_not_be_saved_changes_nothing_and_says_so(self):
        self.host.start()
        with mock.patch.object(definition, "save", side_effect=OSError("disk full")):
            self.set("build", False)
        self.assertEqual((self.on(), self.definition("build")["enabled"]), (["build", "notes"], True))
        self.assertIn("disk full", self.page("build")["ctx"]["msgs"]["power"])

    def test_a_command_that_outlives_turn_off_leaves_the_page_off(self):
        self.host.start()
        w = self.host.workers["build"]
        self.set("build", False)
        w.push()
        self.assertTrue(self.page("build")["off"])


class Adopt(Desks):
    """The first start on the version that has definitions, over what an install has."""

    def restart(self):
        self.host = Host(self.host.templates, io.StringIO(), io.StringIO(), gh=self.gh, root=self.root)
        call, self.calls = self.host_call, []
        self.host.call = call
        self.host.disk_free_gb = lambda: 500.0
        self.host.start()

    def setUp(self):
        super().setUp()
        self.host_call = self.host.call
        self.host.templates = {"build": DESK, "review": REVIEW}
        self.before = {}
        for did, fixture in (("build", "build-store-v1.json"), ("review", "review-store-23a20b7.json")):
            (self.root / did).mkdir(parents=True)
            shutil.copy(FIX / fixture, self.root / did / "desk.json")
            self.before[did] = (self.root / did / "desk.json").read_bytes()

    def test_the_old_setting_says_whether_it_is_on(self):
        for value, on in ((None, True), (True, True), ("true", True), (False, False), ("off", False), (0, False)):
            with self.subTest(value=value):
                for did in ("build", "review"):
                    definition.path(self.root, did).unlink(missing_ok=True)
                self.settings = {"desk_build": True, "desk_review": value}
                self.restart()
                self.assertEqual(self.on(), ["build", "review"] if on else ["build"])
                self.assertEqual(self.definition("review"), {"version": 1, "starter": "review", "enabled": on})

    def test_adopting_never_touches_a_store(self):
        self.settings = {"desk_build": False, "desk_review": False}
        self.restart()
        for did, before in self.before.items():
            p = self.root / did / "desk.json"
            self.assertEqual((p.read_bytes(), self.definition(did)["enabled"]), (before, False))
            self.assertEqual(sorted(x.name for x in p.parent.iterdir()), ["definition.json", "desk.json"])
        self.set("build", True)  # the store of an older version is still converted, as at any load
        self.assertEqual((self.host.workers["build"].store.converted, len(self.host.workers["build"].store.items)), (True, 9))

    def test_the_setting_is_read_once_and_the_page_wins_over_what_it_left(self):
        self.settings = {"desk_review": False}
        self.restart()
        self.set("review", True)
        self.host.handle("plugin.settings.changed", {"changed_keys": ["desk_review"]})
        self.assertEqual(self.on(), ["build", "review"])
        self.restart()
        self.assertEqual((self.on(), self.asked("build"), self.asked("review")), (["build", "review"], 0, 0))

    def test_a_setting_that_cannot_be_read_yet_is_not_taken_as_on(self):
        self.settings = {"desk_review": False}
        self.unread = HostError({"code": -32603, "message": "config is locked"})
        self.restart()
        self.assertEqual((self.on(), self.spawned), ([], []))
        self.assertFalse(definition.path(self.root, "review").exists())
        page = self.page("review")
        self.assertIn("aoe did not say whether it was on in the plugin's settings (config is locked", page["why"])
        self.assertTrue(page["turnOn"])
        self.assertIn("has not started", self.host.provider_call("provider.review.state", {})["error"])
        self.host.handle("__tick__", {})
        self.assertEqual(self.on(), [])
        self.unread = None
        self.host.handle("__tick__", {})
        self.assertEqual((self.on(), self.definition("review")["enabled"]), (["build"], False))
        self.assertNotIn("why", self.page("review"))
        self.assertEqual((self.root / "review" / "desk.json").read_bytes(), self.before["review"])

    def test_an_answer_with_no_value_is_no_answer(self):
        call = self.host_call
        self.host_call = lambda m, p=None, **kw: {} if m == "config.get" else call(m, p, **kw)
        self.restart()
        self.assertEqual(self.on(), [])
        self.assertFalse(definition.path(self.root, "build").exists())
        self.set("build", True)  # the maintainer knows: nothing to wait for
        self.assertEqual((self.on(), self.definition("build")["enabled"]), (["build"], True))

    def test_a_definition_that_cannot_be_written_yet_leaves_the_choice_for_the_next_start(self):
        self.settings = {"desk_review": False}
        with mock.patch.object(definition, "save", side_effect=OSError("disk full")):
            self.restart()
        self.assertEqual(self.on(), ["build"])
        self.restart()
        self.assertEqual((self.on(), self.definition("review")["enabled"]), (["build"], False))

    def test_a_definition_that_is_none_stops_its_desk_only(self):
        p = definition.path(self.root, "build")
        for body, says in (('{"version": 1, "star', "can't be read"), ('{"version": 2, "id": "build"}', '"version" is 2'),
                           ('{"version": 1, "starter": "nope", "enabled": true}', '"starter" is "nope"')):
            with self.subTest(body), mock.patch("desk_core.host.log") as log:
                p.write_text(body)
                self.restart()
                self.assertEqual(self.on(), ["review"])
                page = self.page("build")
                self.assertIn(str(p), page["why"])
                self.assertIn(says, page["why"])
                self.assertFalse(page["turnOn"])
                self.assertIn(says, self.host.provider_call("provider.build.state", {})["error"])
                self.assertTrue(self.host.provider_call("provider.review.state", {})["ok"])
                self.set("build", True)  # sent anyway: refused, and the file stays
                self.assertIn("Not turned on", self.page("build")["msg"])
                self.host.handle("__tick__", {})
                self.assertEqual((p.read_text(), self.asked("build"), self.on()), (body, 0, ["review"]))
                self.assertEqual(sum("not started" in str(c) for c in log.call_args_list), 1)  # not at every tick
                self.assertEqual((self.root / "build" / "desk.json").read_bytes(), self.before["build"])
        definition.save(self.root, "build", definition.starter("build", True))  # corrected: no restart needed
        self.host.handle("__tick__", {})
        self.assertEqual(self.on(), ["build", "review"])

    def test_a_full_definition_runs_the_desk_it_describes(self):
        templates = self.host.templates
        mine = {**definition.full(DESK, True, templates), "title": "My desk", "orchTitle": "My orchestrator"}
        definition.save(self.root, "build", mine)
        self.restart()
        w = self.host.workers["build"]
        self.assertEqual((w.desk.title, w.store.converted), ("My desk", True))
        self.assertIn("My orchestrator", w.orch.argv())
        self.set("build", False)
        self.assertEqual((self.definition("build"), self.page("build")["title"]), ({**mine, "enabled": False}, "My desk"))


class SideBySide(Desks):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.b, self.n = self.host.workers["build"], self.host.workers["notes"]

    def test_each_desk_has_its_own_orchestrator_store_and_instructions(self):
        self.assertEqual(self.b.store.path, self.root / "build" / "desk.json")
        self.assertEqual(self.n.store.path, self.root / "notes" / "desk.json")
        self.assertIsNot(self.b.orch, self.n.orch)
        argv_b, argv_n = self.b.orch.argv(), self.n.orch.argv()
        self.assertEqual(argv_b[argv_b.index("-t") + 1: argv_b.index("-t") + 4], ["Build orchestrator", "-g", "Build desk"])
        self.assertEqual(argv_n[argv_n.index("-t") + 1: argv_n.index("-t") + 4], ["Notes orchestrator", "-g", "Notes desk"])
        self.assertEqual(argv_b[argv_b.index("add") + 1], str(self.root / "build" / "orchestrator"))
        self.assertIn("plugin call dev.njbrake.desks notes.brief", self.n.orch.cmd("brief"))
        self.b.save_rules("Build rules.", "orchestrator", "edit", "")
        self.n.save_rules("Notes rules.", "orchestrator", "edit", "")
        self.settings = {"cap_build": 2, "cap_notes": 5}
        self.host.handle("plugin.settings.changed", {"revision": 2, "changed_keys": ["cap_build", "cap_notes"]})
        self.assertEqual((self.b.session_cap()[0], self.n.session_cap()[0]), (2, 5))
        self.assertEqual(len(self.b.store.data["rulesHistory"]), len(self.n.store.data["rulesHistory"]))
        self.b.event({"type": "intake", "key": "w1", "text": "x"})
        self.assertEqual([e["type"] for e in self.b.orch.take()["events"]], ["intake"])
        self.assertEqual(self.n.orch.take()["events"], [])

    def test_commands_and_page_actions_reach_their_own_desk(self):
        kb = self.put_card("build", "A build item")
        self.put_card("notes", "A note item")
        self.assertEqual(list(self.host.provider_call("provider.build.state", {})["items"][0].values())[0], kb)
        self.host.handle("focus", {"desk": "notes", "key": "w1", "origin": "dashboard"})
        self.assertEqual((self.b.store.data.get("focus"), self.n.store.data["focus"]), (None, "w1"))
        pages = {p["id"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"}
        self.assertEqual(pages, {"build", "notes"})  # each desk's payload under its own id; no Desks page
        self.host.handle("focus", {"key": "w2", "origin": "dashboard"})  # two desks on: which one? neither
        self.assertEqual((self.b.store.data.get("focus"), self.n.store.data["focus"]), (None, "w1"))

    def test_a_desk_command_reaches_the_desk_it_names_as_its_own_prefix_does(self):
        a = self.host.provider_call("provider.desk.item.put", {"desk": "build", "title": "By id"})
        b = self.host.provider_call("provider.build.item.put", {"title": "By prefix"})
        self.assertEqual((a["key"], b["key"], len(self.n.store.items)), ("w1", "w2", 0))
        self.assertEqual(self.host.provider_call("provider.desk.state", {"desk": "build", "key": "w2"})["item"]["title"], "By prefix")
        # a starter's own prefix takes no "desk", as before: it can't be aimed at another desk
        out = self.host.provider_call("provider.build.item.put", {"desk": "notes", "title": "x"})
        self.assertIn('build.item.put: no field "desk"', out["error"])
        self.assertEqual((len(self.b.store.items), len(self.n.store.items)), (2, 0))

    def test_a_desk_command_for_no_desk_or_one_that_is_off_is_refused(self):
        for params in ({}, {"desk": "nope"}, {"desk": ["build"]}, {"desk": None}, "build"):
            out = self.host.provider_call("provider.desk.item.put", params)
            self.assertFalse(out["ok"])
            self.assertIn('desk.item.put: "desk" is the desk it is for, one of build, notes, not', out["error"])
        self.choose("notes")
        self.assertEqual(self.host.provider_call("provider.desk.state", {"desk": "build"}),
                         self.host.provider_call("provider.build.state", {}))
        with self.assertRaises(LookupError):
            self.host.provider_call("provider.desk.nope", {"desk": "notes"})

    def test_the_home_pane_counts_across_desks_and_each_row_opens_its_desk(self):
        self.put_card("build", "A build item")
        self.put_card("notes", "A note item")
        pane = self.home_pane()
        self.assertEqual(pane["title"], "Desks")
        self.assertEqual(pane["blocks"][0], {"kind": "note", "text": "2 need you", "tone": "warn"})
        desks = [(b["label"], b["value"], b["href"]) for b in pane["blocks"] if b["kind"] == "row" and not b.get("prefix")]
        self.assertEqual(desks, [("Build desk", "1 needs you", "/plugins/dev.njbrake.desks/build"),
                                 ("Notes desk", "1 needs you", "/plugins/dev.njbrake.desks/notes")])
        rows = [b for b in pane["blocks"] if b.get("prefix")]
        self.assertEqual([(r["value"], r["href"]) for r in rows],
                         [("Build · Start", "/plugins/dev.njbrake.desks/build?link=w1"),
                          ("Notes · Start", "/plugins/dev.njbrake.desks/notes?link=w1")])
        self.assertFalse(any("/desk" == b.get("href", "").rsplit("/plugins/dev.njbrake.desks", 1)[-1][:5]
                             for b in pane["blocks"]))
        pause = pane["blocks"][-1]
        self.assertEqual((pause["label"], pause["params"]), ("Pause all", {"paused": True, "desk": "*"}))
        self.host.handle("desk.pause", {**pause["params"], "origin": "dashboard"})
        self.assertTrue(self.b.paused() and self.n.paused())
        self.assertEqual(self.home_pane()["blocks"][-1]["label"], "Resume all")

    def test_one_desk_on_keeps_its_own_count_row(self):
        self.choose("notes")
        self.put_card("notes", "A note item")
        head = self.home_pane()["blocks"][0]
        self.assertEqual((head["label"], head["href"]), ("1 needs you", "/plugins/dev.njbrake.desks/notes"))


class SharedLimits(Desks):
    def test_the_disk_floor_counts_every_desks_sessions(self):
        self.host.start()
        b, n = self.host.workers["build"], self.host.workers["notes"]
        b.store.data["sessions"]["S1"] = {"session": "S1", "key": "w1", "role": "work", "files": {}}
        n.store.data["trashed"]["S2"] = {"at": "2026-12-10T10:00:00Z", "key": "w1"}
        n.save()
        self.choose("build")  # notes off: its sessions still hold disk
        self.assertEqual(self.host.disk_sessions(), 2)
        floor, W.DISK_FLOOR_GB = W.DISK_FLOOR_GB, 40
        self.addCleanup(setattr, W, "DISK_FLOOR_GB", floor)
        self.host.disk_free_gb = lambda: 12.0
        with self.assertRaises(CommandError) as e:
            b.session_guard()
        self.assertIn("disk low, 12 GB free (the floor is 40 GB); 2 sessions across the desks hold disk", str(e.exception))
        b.push()
        self.assertEqual(self.page("build")["status"]["disk"], {"freeGB": 12, "floorGB": 40, "low": True})

    def test_one_github_client_for_every_desk(self):
        self.host.start()
        self.assertIs(self.host.workers["build"].gh, self.host.workers["notes"].gh)


if __name__ == "__main__":
    unittest.main()
