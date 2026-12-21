"""One plugin, several desks: which desks are on (each desk's definition, its page's Turn on and Turn
off), the update from the on settings to definitions, a desk that is off (no orchestrator, its
commands refuse, its page says so) or held back by a damaged definition, two desks side by side, the
home pane's count across desks and the shared disk floor."""
import io
import json
import random
import shutil
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from desk_core import commands, definition, roster, slots
from desk_core import worker as W
from desk_core.errors import CommandError
from desk_core.host import Host
from desk_core.rpc import HostError, Transport
from desk_core.state import compact
from desk_core.store import Store
from desk_core.times import iso
from desks.build import DESK
from desks.review import DESK as REVIEW
from tests.base import Case
from tests.helpers import REPO, FakeGh, page_of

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
        self.chosen("build", "notes")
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
        self.host.call = self.host_call = call
        self.host.disk_free_gb = lambda: 500.0
        self.spawned = []  # every aoe CLI run, never run for real
        p = mock.patch.object(W.Worker, "spawn", lambda w, argv, done: self.spawned.append(argv))
        p.start()
        self.addCleanup(p.stop)

    def restart(self):
        self.host = Host(self.host.templates, io.StringIO(), io.StringIO(), gh=self.gh, root=self.root)
        self.host.call, self.calls = self.host_call, []
        self.host.disk_free_gb = lambda: 500.0
        self.host.start()

    def chosen(self, *ids):
        """An install where the maintainer has these desks, none started yet."""
        for did in ids:
            (self.root / did).mkdir(parents=True, exist_ok=True)
        roster.save(self.root, ids)

    def on(self):
        return sorted(self.host.workers)

    def entry(self):
        """The page's entry as last sent to aoe."""
        return [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "desks")][-1]

    def look(self, page, did, **params):
        """An open page (a browser tab) shows this desk."""
        self.clicks = getattr(self, "clicks", 0) + 1
        self.host.handle("desk.open", {"desk": did, "by": f"{page}.{self.clicks}", **params})
        return self.entry()

    def shown(self):
        """What the page shows now."""
        return page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "desks")][-1])

    def page(self, did):
        """The page opened on a desk."""
        self.host.handle("desk.open", {"desk": did, "by": "tab.1"})
        return self.shown()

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
    def test_what_the_compile_line_left_is_cleared_at_start_and_other_waits_stay(self):
        self.host.start()
        w = self.host.workers["build"]
        for title, waits in (("Was on the line", {"for": "its turn to compile", "on": "people", "line": True, "since": iso(datetime.now(timezone.utc)), "old": True}),
                             ("Waits", {"for": "dana's review", "on": "people", "since": iso(datetime.now(timezone.utc))})):
            commands.run(w, "build.item.put", {"title": title})
            w.store.items[f"w{len(w.store.items)}"]["waits"] = waits
        w.store.data["sessions"]["S1"] = {"session": "S1", "key": "w1", "state": "running", "files": {}, "slot": {"seen": {}, "ask": {"request": "READY", "file": "state"}}}
        w.store.data["orch"]["events"].append({"type": "line_turn", "desk": "build", "key": "w1", "what": "Was on the line"})
        w.save()
        left = self.root / "compile-line.json"
        left.write_text('{"v": 1, "rows": [{"desk": "build", "key": "w1", "at": "2026-12-19T20:00:00Z"}]}')
        read = Store(w.store.path).data
        self.assertEqual([(it["waits"] or {}).get("for") for it in read["items"].values()], [None, "dana's review"])
        self.assertNotIn("slot", read["sessions"]["S1"])
        self.restart()
        w = self.host.workers["build"]
        self.assertFalse(left.exists())
        self.assertTrue(commands.run(w, "build.state", {})["ok"])
        self.assertTrue(commands.run(w, "build.events", {})["ok"])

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
        self.assertEqual(self.page("build")["turnOn"], True)
        self.assertEqual(self.entry()["bodies"]["build"], {"v": 1, "off": True, "id": "build", "title": "Build desk", "turnOn": True})
        desks = self.shown()["desks"]
        self.assertEqual([(r["id"], r.get("state")) for r in desks["rows"]], [("build", "off"), ("notes", None)])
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
        (row,) = self.home_pane()["blocks"]
        self.assertEqual((row["label"], row["href"]), ("No desk is on", "/plugins/agent-of-empires.desks/desks"))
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
        self.assertFalse(any(m == "ui.state.set" and p["slot"] == "page" for m, p in self.calls))  # off: nothing new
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


class Late(Desks):
    """`aoe add` ends after its desk was turned off."""

    def setUp(self):
        super().setUp()
        self.host.start()
        self.w = self.host.workers["build"]
        self.run = []  # what the host itself runs: (argv, done)
        self.host.spawn = lambda argv, done, worker=None: self.run.append((argv, done))
        self.w.orch.creating = True

    def ended(self, worker, out="Created a session\n  ID: orch-9\n", code=0):
        self.host.handle("__spawned__", {"done": worker.orch.created, "res": (code, out, ""), "worker": worker})

    def test_the_session_it_made_is_archived_and_no_store_changes(self):
        self.set("build", False)
        before = (self.root / "build" / "desk.json").read_bytes()
        self.ended(self.w)
        ((argv, done),) = self.run
        self.assertEqual(argv[-3:], ["session", "archive", "orch-9"])
        done(1, "", "no such session")  # only said in the log
        self.assertEqual((self.root / "build" / "desk.json").read_bytes(), before)

    def test_turned_on_again_the_new_worker_makes_its_own(self):
        self.set("build", False)
        self.set("build", True)
        again = self.host.workers["build"]
        self.ended(self.w)
        self.assertEqual([a[-1] for a, _ in self.run], ["orch-9"])
        self.assertIsNone(again.store.data["orch"]["session"])
        again.orch.ran = again.orch.session_settings()  # what its own create would have started with
        self.ended(again, "ID: orch-10")
        self.assertEqual((again.store.data["orch"]["session"], len(self.run)), ("orch-10", 1))

    def test_a_create_that_failed_leaves_nothing_to_archive(self):
        self.set("build", False)
        self.ended(self.w, "", 1)
        self.assertEqual(self.run, [])


class Adopt(Desks):
    """The first start on the version that has definitions, over what an install has."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.root)
        self.host.templates = {"build": DESK, "review": REVIEW}
        self.before = {}
        for did, fixture in (("build", "build-store-v1.json"), ("review", "review-store-23a20b7.json")):
            (self.root / did).mkdir(parents=True, exist_ok=True)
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
        self.assertEqual(argv_b[argv_b.index("add") + 1], str(self.root / "build" / "Build desk"))
        self.assertTrue((self.root / "build" / "Build desk").is_dir())
        self.assertIn("plugin call agent-of-empires.desks notes.brief", self.n.orch.cmd("brief"))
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

    def box(self, did):
        title = self.host.workers[did].desk.title
        return next(b for b in self.home_pane()["blocks"] if b.get("title") == title)

    def told(self, did):
        """What its box says in words, without aoe's missing projects."""
        return [c.get("detail") or c.get("text") for c in self.box(did)["children"] if c["kind"] in ("callout", "note")][1:]

    def button(self, did, label):
        """The button as aoe sends its click."""
        blocks = [x for b in self.box(did)["children"] for x in b.get("children", [])]
        b = next(x for x in blocks if x.get("label") == label)
        return b["method"], {**b["params"], "origin": "dashboard"}

    def test_the_homepage_has_a_box_per_desk(self):
        self.put_card("build", "A build item")
        it = self.b.store.items["w1"]
        it["card"].update({"body": "Two things.\n\n- one\n- two", "at": iso(datetime.now(timezone.utc) - timedelta(minutes=70))})
        self.n.store.items["w9"] = {"key": "w9", "title": "Sort the list", "state": "active", "stage": "Start", "note": "Step 2 of 3."}
        self.b.push()
        pane = self.home_pane()
        self.assertEqual([b.get("title") or b["label"] for b in pane["blocks"]], ["Build desk", "Notes desk", "Pause all"])
        build, notes = self.box("build"), self.box("notes")
        self.assertEqual((build["badges"][0]["text"], notes["badges"][0]["text"]), ("1 needs you", "Nothing needs you"))
        row = build["children"][1]  # a list is read on the desk
        self.assertEqual((row["label"], row["value"], row["href"]), ("A build item", "1h", "/plugins/agent-of-empires.desks/desks?link=build.w1"))
        way = notes["children"][1]
        self.assertEqual((way["title"], way["value"], way["collapsed"]), ("In progress", "1", False))
        self.assertEqual((way["children"][0]["label"], way["children"][0]["sublabel"]), ("Sort the list", "Step 2 of 3."))
        pause = pane["blocks"][-1]
        self.host.handle("desk.pause", {**pause["params"], "origin": "dashboard"})
        self.assertTrue(self.b.paused() and self.n.paused())
        self.assertEqual(self.home_pane()["blocks"][-1]["label"], "Resume all")

    def test_a_short_card_is_answered_on_the_homepage_and_taken_back_there(self):
        self.put_card("notes", "A note item")
        click = self.button("notes", "Start")
        self.assertIn("/plugins/agent-of-empires.desks/desks?link=notes.w1", [c.get("href") for c in self.box("notes")["children"]])
        self.host.handle(*click)
        it = self.n.store.items["w1"]
        self.assertEqual((it["state"], it["answer"]["button"]), ("answered", "Start"))
        self.assertEqual(self.told("notes")[0], "Sent: Start")
        self.host.handle(*self.button("notes", "Undo"))
        self.assertEqual((it["state"], it["answer"]), ("open", None))
        self.host.handle(*click)
        self.n.provider_call("provider.notes.events", {})  # held: the orchestrator does not get it yet
        self.assertIn("Undo", json.dumps(self.home_pane()))
        Case.hold_ends(self.n)
        self.n.provider_call("provider.notes.events", {})  # the orchestrator reads it: no Undo any more
        self.n.push()
        self.assertNotIn("Undo", json.dumps(self.home_pane()))

    def test_a_click_on_the_homepage_that_is_refused_says_why_there(self):
        self.put_card("notes", "A note item")
        method, params = self.button("notes", "Start")
        self.host.handle(method, {**params, "origin": "token"})
        self.assertIn("signed-in", self.told("notes")[0])
        self.n.store.items["w1"]["card"]["n"] = 2  # the orchestrator replaced it meanwhile
        self.host.handle(method, params)
        self.assertIn("the card changed", self.told("notes")[0])
        self.assertIsNone(self.n.store.items["w1"].get("answer"))
        self.host.handle(*self.button("notes", "Start"))
        self.assertEqual(self.told("notes")[0], "Sent: Start")

    def test_the_homepage_answers_only_a_card_it_shows_whole(self):
        self.put_card("notes", "A note item")
        it = self.n.store.items["w1"]
        it.update({"repo": REPO, "pr": 5, "watch": {"pr": f"{REPO}#5", "state": "open", "ci": "success"}})
        card, read = it["card"], dict(it["watch"])
        for on, card_is, watch_is in (
                (True, {}, {}), (True, {"body": "Its **checks** pass. Merge it?"}, {}),
                (False, {"body": "x" * 281}, {}), (False, {"body": "See [the plan](https://x.test/p)."}, {}),
                (False, {"body": "1. one\n2. two"}, {}), (False, {"outdated": True}, {}), (False, {"media": [{}]}, {}),
                (False, {"replies": [{"i": 1, "body": "Thanks"}]}, {}), (False, {}, {"ci": "failure"}), (False, {}, {"conflict": True})):
            it.update({"card": {**card, **card_is}, "watch": {**read, **watch_is}})
            self.assertEqual(slots.whole_text(it) is not None, on, (card_is, watch_is))


class OnePage(Desks):
    """One page entry and 64 KiB of state for every desk."""

    def many(self, n):
        self.host.templates = {f"d{i}": replace(NOTES, id=f"d{i}", prefix=f"d{i}", title=f"Desk é {i} with a long name")
                               for i in range(n)}
        self.host.by_prefix = {d: d for d in self.host.templates}
        self.chosen(*self.host.templates)

    def test_it_has_every_desk_and_the_list_says_which_needs_the_maintainer(self):
        self.host.start()
        for w in self.host.workers.values():
            w.save_rules("Rules.", "orchestrator", "setup", "")
        self.put_card("build", "A build item")
        self.put_card("notes", "A note item")
        self.assertEqual((self.entry()["viewed"], list(self.entry()["bodies"])), ([], ["build", "notes"]))
        self.assertEqual(self.shown()["desks"], {"rows": [
            {"id": "build", "title": "Build desk", "icon": "hammer", "need": 1},
            {"id": "notes", "title": "Notes desk", "icon": "note", "need": 1}], "from": 0, "total": 2, "cards": 2, "need": 2})
        page = self.page("notes")
        self.assertEqual((page["desk"]["id"], page["acks"], page["items"][0]["title"]), ("notes", {"tab.1": "notes"}, "A note item"))
        self.calls.clear()
        self.host.workers["build"].push()  # nothing changed on a desk no page shows
        self.assertFalse([1 for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"])
        self.put_card("build", "Another")  # its tab changed
        self.assertEqual(self.shown()["desks"]["rows"][0]["need"], 2)

    def test_two_pages_on_two_desks_both_get_every_change(self):
        self.host.start()
        self.look("phone", "notes")
        self.assertEqual(self.look("laptop", "build")["viewed"], ["build", "notes"])
        for did, title in (("notes", "A note item"), ("build", "A build item"), ("notes", "Another note")):
            self.put_card(did, title)
            self.assertIn(title, [it["title"] for it in page_of(self.entry(), did)["items"]])
        self.look("laptop", "manage")  # one goes on to another desk: the other page's stays
        self.assertEqual(self.entry()["viewed"], ["manage", "notes"])
        for i in range(20):  # pages closed long ago are forgotten, the token of a click is found for a while
            self.look(f"old{i}", "build")
        self.assertEqual((len(self.host.pages), len(self.entry()["acks"])), (8, 8))
        later = time.time() + 700
        with mock.patch("desk_core.host.time.time", lambda: later):
            self.assertEqual(self.host.viewed(), [])  # nobody said lately that a desk is open

    def test_with_pages_on_the_overview_alone_every_desk_stays_up_to_date(self):
        self.host.start()
        self.calls.clear()
        for w in self.host.workers.values():
            w.store.data["listLayout"] = {"listWidth": 333}
            w.push()
            self.assertEqual(page_of(self.entry(), w.desk.id)["ctx"]["layout"], {"listWidth": 333})

    def test_the_other_desks_come_along_so_that_a_page_has_them_at_once(self):
        self.host.start()
        self.put_card("notes", "A note item")
        self.assertEqual(page_of(self.look("tab", "build"), "notes")["items"][0]["title"], "A note item")

    def heavy(self, did, word, n=90):
        items = self.host.workers[did].store.items
        for i in range(n):
            items[f"w{i}"] = {"key": f"w{i}", "title": f"{word} {i} " + "long title " * 15, "note": "a note on it " * 20, "state": "open"}

    def test_desks_that_do_not_fit_as_they_are_go_packed_and_nothing_is_cut(self):
        self.host.start()
        self.heavy("build", "Build")
        self.heavy("notes", "Note")
        self.look("phone", "notes")
        entry = self.look("laptop", "build")
        self.assertLess(len(json.dumps(entry)), 64 * 1024)
        self.assertGreater(sum(len(json.dumps(page_of(entry, d))) for d in ("build", "notes")), 64 * 1024)
        for did in ("build", "notes"):
            self.assertIn("z", entry["bodies"][did])
            page = page_of(entry, did)
            self.assertEqual((len(page["items"]), page["omitted"]), (90, 0))
            self.assertTrue(page["items"][89]["note"].endswith("a note on it "))

    def test_the_last_lines_give_way_before_a_desk_does(self):
        self.host.start()
        rand = random.Random(1)
        noise = lambda n: "".join(rand.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=n))
        made = {did: {"v": 1, "desk": {"id": did}, "noise": noise(30_000), "latest": [{"text": noise(8_000)}]} for did in self.host.workers}
        for did, w in self.host.workers.items():
            p = mock.patch.object(w, "payload", lambda room, did=did: made[did])
            p.start()
            self.addCleanup(p.stop)
        self.host.built.clear()
        entry = self.look("laptop", "build")
        self.assertEqual(sorted(entry["bodies"]), ["build", "notes"])
        self.assertNotIn("latest", page_of(entry, "build"))

    def test_desks_too_large_even_packed_take_turns(self):
        self.host.start()
        noise = lambda did: {"v": 1, "desk": {"id": did}, "noise": "".join(random.Random(did).choices("abcdefghijklmnopqrstuvwxyz0123456789", k=50_000))}
        for did, w in self.host.workers.items():
            p = mock.patch.object(w, "payload", lambda room, did=did: noise(did))
            p.start()
            self.addCleanup(p.stop)
        self.look("phone", "notes")
        self.assertEqual(list(self.look("laptop", "build")["bodies"]), ["build"])
        entry = self.look("phone", "notes")  # its desk is not there: the page asks again
        self.assertEqual((list(entry["bodies"]), entry["viewed"]), (["notes"], ["notes", "build"]))

    def test_a_picture_takes_the_room_of_the_desks_no_page_shows_and_they_come_back(self):
        self.host.start()
        self.heavy("notes", "Note")
        self.assertEqual(set(self.look("tab", "build")["bodies"]), {"build", "notes"})
        rev = self.entry()["rev"]
        big = random.Random(1).randbytes(60_000)
        with mock.patch.object(self.host.pieces, "find", lambda did, fid: big):
            self.host.route("media.want", {"desk": "build", "page": "p1", "id": "f1", "at": 0})
            entry = self.entry()
            self.assertEqual((list(entry["bodies"]), entry["rev"]), (["build"], rev))  # the page has that state already
            self.assertGreater(len(entry["piece"]["b"]), 40_000)
            self.assertLess(compact(entry), 64 * 1024)
            self.host.workers["build"].push()  # the state goes on meanwhile, with the piece
            self.assertEqual((self.entry()["piece"]["id"], self.entry()["rev"]), ("f1", rev + 1))
            self.host.route("media.stop", {"desk": "build", "page": "p1"})
        self.assertEqual((set(self.entry()["bodies"]), "piece" in self.entry()), ({"build", "notes"}, False))

    def test_a_full_desk_makes_room_for_a_picture_while_a_page_fetches_one(self):
        self.host.start()
        self.heavy("build", "Build", 90)
        self.look("tab", "build")
        was = compact(self.entry())
        with mock.patch.object(self.host.pieces, "reserve", lambda did: 12 * 1024):
            self.host.workers["build"].push()
        self.assertLess(compact(self.entry()), was)
        self.assertEqual(len(page_of(self.entry(), "build")["items"]), 90)

    def test_a_page_on_a_desk_there_is_none_of_is_led_to_the_overview(self):
        self.host.start()
        self.assertEqual(self.look("a", "nope")["acks"], {"a.1": "all"})
        for by in (None, 7, "", "x" * 41):
            self.host.handle("desk.open", {"desk": "notes", "by": by})
        self.assertEqual(self.entry()["viewed"], [])

    def set_up(self):
        for w in self.host.workers.values():
            w.store.data["instructions"] = "Rules."

    def test_what_waits_on_every_desk_is_one_list_the_longest_waiting_first(self):
        self.host.start()
        self.set_up()
        for did, title, at, more in (
                ("build", "Second", "2026-12-10T12:00:00Z", {"card": {"questions": [{"id": "q1", "text": "Push it?"}]}}),
                ("notes", "First", "2026-12-10T09:00:00Z", {"note": "A draft is ready"}),
                ("build", "Third", "2026-12-10T13:00:00Z", {"num": 17, "card": {"body": "<p>**Merge** it now</p>\nor later"}})):
            it = self.host.workers[did].store.items[self.put_card(did, title)]
            it.update({**more, "card": {**it["card"], **more.get("card", {}), "at": at}})
        self.host.push_page()
        rows = self.entry()["waiting"]
        self.assertEqual([(r["desk"], r["title"], r["ask"]) for r in rows],
                         [("notes", "First", "A draft is ready"), ("build", "Second", "Push it?"), ("build", "Third", "Merge it now")])
        self.assertEqual(rows[2], {"desk": "build", "key": "w2", "title": "Third", "num": 17, "repo": REPO,
                                   "at": "2026-12-10T13:00:00Z", "ask": "Merge it now"})
        self.choose("build")  # a desk that is off asks for nothing
        self.assertEqual({r["desk"] for r in self.entry()["waiting"]}, {"build"})

    def test_no_waiting_card_is_missing_when_the_desks_do_not_fit(self):
        self.host.start()
        self.set_up()
        for did, n in (("build", 40), ("notes", 40)):
            self.heavy(did, did, n)
        entry = self.look("tab", "build")
        self.assertEqual((len(entry["waiting"]), entry["desks"]["cards"]), (80, 80))
        self.assertLess(len(json.dumps(entry)), 64 * 1024)
        self.heavy("build", "build", 400)  # more than anyone reads: as many as fit, and the count says the rest
        entry = self.look("tab", "build")
        self.assertTrue(80 < len(entry["waiting"]) < entry["desks"]["cards"] == 440)
        self.assertLess(len(json.dumps(entry)), 64 * 1024)

    def test_a_desk_that_stopped_or_is_not_set_up_waits_too(self):
        self.host.start()
        b, w = self.host.workers["build"], self.host.workers["notes"]
        self.put_card("build", "A build item")  # not set up: it asks for that alone
        p = mock.patch.object(b, "setting_up", lambda: True)
        p.start()
        self.addCleanup(p.stop)
        self.put_card("notes", "A note item")
        w.store.data["orch"].update({"status": "blocked", "failure": {"code": "auth", "reason": "Its sign-in expired"}})
        w.push()
        entry = self.entry()
        self.assertEqual((entry["desks"]["cards"], entry["desks"]["need"], entry["aoe"]), (1, 3, {"count": 3, "label": "3 need you"}))
        setup, stopped = self.home_pane()["blocks"][:2]
        self.assertEqual(setup["badges"][0]["text"], "Not set up")
        self.assertIn("stopped: Retry", stopped["children"][0]["text"])
        self.assertEqual([(r.get("state"), r.get("why")) for r in entry["desks"]["rows"]], [("setup", None), ("stopped", "Its sign-in expired")])
        self.choose()
        self.assertEqual(self.entry()["aoe"], {"count": 0, "label": "Nothing needs you"})

    def test_the_list_says_what_is_under_way(self):
        self.host.start()
        w = self.host.workers["notes"]
        for i, (st, more) in enumerate([("active", {}), ("answered", {}), ("active", {"parked": True}), ("done", {}), ("open", {})]):
            w.store.items[f"w{i}"] = {"key": f"w{i}", "title": f"Item {i}", "state": st, **more}
        w.push()
        row = self.entry()["desks"]["rows"][1]
        self.assertEqual((row["way"], row["first"], row.get("late")), (2, "Item 0", None))
        for it in w.under_way():
            it["due"] = {"what": "Starts", "at": "2026-12-14T09:00:00Z", "late": True}
        self.assertEqual(self.host.desk_row("notes")["late"], 2)

    def test_an_item_in_a_waiting_or_queued_stage_is_not_under_way(self):
        self.host.start()
        w = self.host.workers["build"]
        w.store.items.clear()
        for i, (st, stage) in enumerate([("active", "Waiting"), ("active", "queued"), ("active", "build"), ("answered", "waiting")]):
            w.store.items[f"w{i}"] = {"key": f"w{i}", "title": f"Item {i}", "state": st, "stage": stage}
        self.assertEqual([it["key"] for it in w.under_way()], ["w2", "w3"])

    def under_way(self, did, n, **more):
        items = self.host.workers[did].store.items
        for i in range(n):
            items[f"w{i}"] = {"key": f"w{i}", "title": f"Item {i}", "state": "active", "stage": "working", "note": f"Note {i}", **more}

    def test_the_overview_has_a_line_for_each_item_in_progress_and_what_is_done_today(self):
        self.host.start()
        w = self.host.workers["build"]
        w.store.items.clear()
        self.under_way("build", 2)
        w.store.data["sessions"] = {"s1": {"session": "s1", "key": "w1", "lastStatus": "Running"}, "s0": {"session": "s0", "key": "w0", "lastStatus": "Idle"}}
        today, before = iso(datetime.now(timezone.utc)), iso(datetime.now(timezone.utc) - timedelta(days=2))
        for key, st, at in (("d1", "done", today), ("d2", "done", before), ("d3", "dropped", today)):
            w.store.items[key] = {"key": key, "title": f"Ended {key}", "state": st, "closedAt": at}
        w.push()
        self.assertEqual(self.entry()["progress"]["build"], {
            "rows": [{"key": "w0", "title": "Item 0", "note": "Note 0", "stage": "Working"},
                     {"key": "w1", "title": "Item 1", "note": "Note 1", "stage": "Working", "live": True}],
            "done": {"n": 1, "titles": ["Ended d1"]}})
        self.choose("notes")  # a desk that is off has no lines
        self.assertNotIn("build", self.entry()["progress"])

    def test_a_session_that_starts_or_stops_working_is_on_the_overview_at_once(self):
        self.host.start()
        self.under_way("notes", 1)
        w = self.host.workers["notes"]
        w.store.data["sessions"]["s1"] = {"session": "s1", "key": "w0", "lastStatus": "Idle"}
        self.look("tab", "build")  # the open page shows another desk
        live = lambda: self.entry()["progress"]["notes"]["rows"][0].get("live", False)
        for status, want in (("Running", True), ("Waiting", False)):
            w.session_status("s1", status)
            self.assertEqual((live(), w.session_lines()[0].get("live", False)), (want, want))

    def test_the_progress_is_shortened_before_a_desk_goes_without_its_body(self):
        self.many(12)
        self.host.start()
        for did in self.host.workers:
            self.under_way(did, 6, title="A title of some length " * 5, note="what the item waits for " * 8)
        self.host.push_page()
        full = self.entry()
        self.assertEqual({len(x["rows"]) for x in full["progress"].values()} - {2, 3, 4, 5, 6}, set())
        self.assertIn("note", full["progress"]["d0"]["rows"][0])
        self.assertEqual(len(full["bodies"]), 12)
        # two heavy desks leave less than the fullest lines need
        noise = {did: {"v": 1, "desk": {"id": did}, "noise": "".join(random.Random(did).choices("abcdefghijklmnopqrstuvwxyz0123456789", k=31_000 if i < 2 else 10))}
                 for i, did in enumerate(self.host.workers)}
        for did, w in self.host.workers.items():
            p = mock.patch.object(w, "payload", lambda left, did=did: noise[did])
            p.start()
            self.addCleanup(p.stop)
        self.host.built.clear()
        self.host.push_page()
        tight = self.entry()
        self.assertEqual(set(tight["bodies"]), set(full["bodies"]))
        self.assertLess(len(json.dumps(tight["progress"])), len(json.dumps(full["progress"])))
        self.assertEqual(set(tight["progress"]), set(full["progress"]))  # each still has its first
        self.assertLess(compact(tight), 64 * 1024)

    def test_an_open_desk_keeps_its_whole_body_beside_the_progress(self):
        self.host.start()
        self.under_way("notes", 8, note="what the item waits for " * 8)
        self.heavy("build", "Build", 50)
        body = page_of(self.look("tab", "build"), "build")
        self.assertEqual([x["note"] for x in body["items"]], ["a note on it " * 20] * 50)
        self.assertTrue(self.entry()["progress"]["notes"]["rows"])

    def test_the_list_says_in_a_word_what_else_a_desk_waits_for(self):
        self.host.start()
        w = self.host.workers["notes"]
        row = lambda: self.page("build")["desks"]["rows"][1]
        state = lambda: row().get("state")
        with mock.patch.object(w, "setting_up", lambda: True):
            self.assertEqual(state(), "setup")
        for status, paused, word in (("blocked", None, "stopped"), ("waiting", None, "waits"), ("thinking", None, "busy"), ("idle", "2026-12-10T10:00:00Z", "paused"),
                                     ("idle", None, None)):
            w.store.data["orch"]["status"], w.store.data["paused"] = status, paused
            self.assertEqual(state(), word)
        w.store.data["orch"]["status"], w.store.data["paused"] = "waiting", "2026-12-10T10:00:00Z"
        self.assertEqual((state(), row().get("paused")), ("waits", True))  # the page may not have the desk's body

    def test_the_payload_and_the_home_pane_hold_however_many_desks_there_are(self):
        self.many(300)
        self.host.start()
        first, last = self.host.workers["d0"], self.host.workers["d299"]
        for w in self.host.workers.values():
            w.store.data["instructions"] = "Rules."
        last.store.data["orch"]["status"] = "blocked"
        first.store.data["instructions"] = "é" * 16000  # 32 KB of instructions open on the page
        first.focus({"key": "instructions"})
        for i in range(200):
            first.store.items[f"w{i}"] = {"key": f"w{i}", "title": "x" * 200, "note": "y" * 300, "state": "open"}
        self.calls.clear()
        first.push()
        sent = {p["slot"]: p["payload"] for m, p in self.calls if m == "ui.state.set"}
        for slot, payload in sent.items():
            self.assertLess(len(json.dumps(payload, ensure_ascii=False).encode()), 64 * 1024, slot)
        desks = sent["page"]["desks"]
        self.assertEqual((desks["from"], desks["total"], desks["need"]), (0, 300, 201))
        self.assertTrue(20 < len(desks["rows"]) < 300)
        labels = [b.get("title") or b.get("label") for b in sent["home-pane"]["blocks"]]
        self.assertIn(last.desk.title, labels)  # stopped: shown before the ones that are fine
        self.assertIn("+288 more desks", labels)
        seen = []
        while len(seen) < 300:  # the rest of the list, a part at a time
            self.host.handle("desk.list", {"from": len(seen)})
            part = self.shown()["desks"]
            self.assertEqual(part["from"], len(seen))
            seen += [r["id"] for r in part["rows"]]
        self.assertEqual(seen, [f"d{i}" for i in range(300)])
        for bad in (-5, 10 ** 9, "x", None, True):
            self.host.handle("desk.list", {"from": bad})
            self.assertTrue(self.shown()["desks"]["rows"])

    def test_a_page_the_host_refused_is_sent_again(self):
        self.settings = {"desk_build": False}
        self.host.start()
        self.page("build")
        call = self.host.call

        def refuse(m, p=None, **kw):
            if m == "ui.state.set":
                raise HostError({"message": "busy"})
            return call(m, p, **kw)
        self.host.call = refuse
        self.host.handle("desk.open", {"desk": "notes"})
        self.host.call = call
        self.assertEqual(self.page("notes")["desk"]["id"], "notes")


class Sender(Desks):
    """The thread that sends the page: one thing that can't go never stops what comes after it."""

    def setUp(self):
        super().setUp()
        self.host.start()
        self.sent = []
        self.host.threaded = True
        p = mock.patch("desk_core.host.time.sleep")
        p.start()
        self.addCleanup(p.stop)
        self.fails = []  # what the next calls raise

        def call(m, p=None, **kw):
            if self.fails:
                raise self.fails.pop(0)
            self.sent.append(p["payload"])
        self.host.call = call

    def until(self, what):
        return next((True for _ in range(500) if what() or threading.Event().wait(0.01)), False)

    def test_it_goes_on_after_any_failure(self):
        self.fails = [ValueError("x"), HostError("no")]
        step, broken = self.host.pieces.step, [KeyError("y")]

        def once():
            if broken:
                raise broken.pop()
            return step()
        self.host.pieces.step = once
        threading.Thread(target=self.host.sender, daemon=True).start()
        for n in range(2):
            self.host.page_last = {"v": n}
            self.host.send_state("page", "desks", {"v": n, "bodies": {}})
            self.assertTrue(self.until(lambda: not self.host.page_last))  # the next push sends it again, changed or not
        self.host.send_state("page", "desks", {"v": 2, "bodies": {}})
        self.assertTrue(self.until(lambda: [x["v"] for x in self.sent] == [2]))

    def test_half_a_character_goes_as_a_question_mark(self):
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        Transport(io.StringIO(), out, None).send({"title": "half \ud800 é 👍"})
        self.assertEqual(json.loads(out.buffer.getvalue()), {"title": "half ? é 👍"})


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
