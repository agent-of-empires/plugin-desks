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

from desk_core import commands, definition, roster
from desk_core import worker as W
from desk_core.errors import CommandError
from desk_core.host import Host
from desk_core.rpc import HostError, Transport
from desk_core.state import compact
from desk_core.store import Store
from desk_core.times import iso
from desks.build import DESK
from desks.review import DESK as REVIEW
from tests.helpers import REPO, FakeGh, page_of

FIX = Path(__file__).parent / "fixtures"

# a second desk for the tests: the Build desk under another id and prefix
NOTES = replace(DESK, id="notes", title="Notes desk", prefix="notes", icon="note", orch_title="Notes orchestrator",
                group="Notes desk", about="A desk for the tests.")


class Desks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.gh = FakeGh()
        self.host = Host({"build": DESK, "notes": NOTES}, io.StringIO(), io.StringIO(), gh=self.gh, root=self.root)
        self.chosen("build", "notes")
        self.settings = {}  # the plugin's settings
        self.calls = []
        self.listed = []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "config.get":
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
        definition.save(self.root, "build", definition.starter("build", False))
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
        for did in ("build", "notes"):
            definition.save(self.root, did, definition.starter(did, False))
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


class Prompt(Desks):
    """What says that a session is there goes ahead of the ticks, and a new desk does not wait behind the others."""

    def queued(self, q):
        return [q.get_nowait() for _ in range(q.qsize())]

    def serving(self, handle):
        """The host's jobs go to `handle`; returns what ends the threads that serve a queue beside them."""
        def h(method, params):
            if method == "__stop__":
                raise SystemExit  # ends its thread
            handle(method, params)
        serve, threads = self.host.serve_queue, []

        def serve_queue(q):
            threads.append((threading.current_thread(), q))
            serve(q)
        self.host.handle, self.host.serve_queue = h, serve_queue

        def stop():
            for _, q in threads:
                q.put(("__stop__", {}))
            for t, _ in threads:
                t.join(5)
                self.assertFalse(t.is_alive())
        return stop

    def test_statuses_and_aoe_results_do_not_wait_for_a_slow_job(self):
        seen, slow, free = [], threading.Event(), threading.Event()

        def handle(method, params):
            if method == "slow":
                slow.set()
                with self.host.lock.released():  # as a job does while gh or aoe answers
                    free.wait(10)
            elif method != "__start__":
                seen.append(method)

        def until(n):
            return next((True for _ in range(500) if len(seen) >= n or threading.Event().wait(0.01)), False)
        stop = self.serving(handle)
        self.host.t.reader = self.host.sender = self.host.maker = lambda: None
        with mock.patch("desk_core.host.TICK", 0), mock.patch("desk_core.host.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            main = threading.Thread(target=self.host.run, daemon=True)
            main.start()
            try:
                self.host.jobs.put(("slow", {}))
                self.assertTrue(slow.wait(5))
                self.host.spawn(["aoe"], lambda *res: None)
                self.assertTrue(until(1), "the aoe result waits behind the slow job")
                self.host.route("session.status.changed", {"session_id": "O1", "to": "Idle"})
                self.assertTrue(until(2), "the status waits behind the slow job")
                self.assertEqual(seen, ["__spawned__", "session.status.changed"])
            finally:
                free.set()
                self.host.jobs.put(("__eof__", {}))
                main.join(5)
                stop()

    def test_a_new_desk_s_first_read_holds_up_neither_the_other_jobs_nor_what_it_started(self):
        self.host.start()
        self.host.workers["build"].store.data["orch"]["session"] = "O1"
        self.host.workers["build"].save()
        self.listed = [{"id": "O1", "title": "Build orchestrator", "status": "Idle"}]
        self.host = Host(self.host.templates, io.StringIO(), io.StringIO(), gh=self.gh, root=self.root)
        self.host.call, self.host.disk_free_gb = self.host_call, lambda: 500.0
        self.host.threaded, self.host.main_thread = True, threading.get_ident()
        stuck, free, spawned, read = threading.Event(), threading.Event(), threading.Event(), []

        def handle(method, params):
            if method == "__spawned__":
                spawned.set()
            elif method == "__refresh__":
                read.append(params["desk"])
                stuck.set()
                with self.host.lock.released():  # as a read does while gh answers
                    free.wait(10)
        stop = self.serving(handle)
        with mock.patch("desk_core.host.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            try:
                self.host.start()
                self.host.started.set()
                threading.Thread(target=self.host.serve_queue, args=(self.host.quick,), daemon=True).start()
                self.assertTrue(stuck.wait(5), "the new desk is not read")
                self.host.spawn(["aoe"], lambda *res: None)
                self.assertTrue(spawned.wait(5), "the aoe result waits behind the first read")
                self.assertEqual(read, ["notes"])
                self.assertEqual([p["desk"] for m, p in self.queued(self.host.jobs) if m == "__refresh__"], ["build"])
            finally:
                free.set()
                stop()

    def test_no_tick_is_queued_while_one_is_still_pending(self):
        def ticks(n):
            self.host.t.closed = mock.Mock(wait=mock.Mock(side_effect=[False] * n + [True]))
            self.host.ticker()
            return self.host.jobs.qsize()
        self.host.handle = lambda method, params: None
        self.assertEqual(ticks(3), 1)
        self.host.job(*self.host.jobs.get_nowait())
        self.assertEqual(ticks(2), 1)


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
        for did, fixture in (("build", "build-store-23a20b7.json"), ("review", "review-store-23a20b7.json")):
            (self.root / did).mkdir(parents=True, exist_ok=True)
            shutil.copy(FIX / fixture, self.root / did / "desk.json")
            self.before[did] = (self.root / did / "desk.json").read_bytes()

    def test_adopting_turns_a_starter_on_and_never_touches_a_store(self):
        with mock.patch.object(Host, "apply"):  # no desk starts, which would save its store
            self.restart()
        for did, before in self.before.items():
            p = self.root / did / "desk.json"
            self.assertEqual((p.read_bytes(), self.definition(did)["enabled"]), (before, True))
            self.assertEqual(sorted(x.name for x in p.parent.iterdir()), ["definition.json", "desk.json"])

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
                self.assertEqual((p.read_text(), self.on()), (body, ["review"]))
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
        self.assertEqual(w.desk.title, "My desk")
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

    def test_the_homepage_has_a_row_per_desk_that_needs_the_maintainer(self):
        for w in (self.b, self.n):
            w.store.data.update({"instructions": "Rules."})
            w.store.items.clear()

        def rows():
            self.host.push_home()
            return [(r["label"], r["value"], r.get("sublabel"), r.get("value_tone", r.get("tone"))) for r in self.home_pane()["blocks"]]
        self.assertEqual(rows(), [("Nothing needs you", "Open desks", None, "neutral")])
        self.put_card("notes", "A note item")
        self.assertEqual(rows(), [("Notes desk", "1 needs you", None, "warn")])
        self.assertEqual(self.home_pane()["blocks"][0]["href"], "/plugins/agent-of-empires.desks/desks?link=notes")
        for status, paused, setup, want in (
                ("waiting", None, False, ("Build desk", "Its session shows a prompt", None, "warn")),
                ("blocked", None, False, ("Build desk", "Stopped", None, "warn")),
                ("idle", None, True, ("Build desk", "Failed", None, "warn")),
                ("idle", "2026-12-10T10:00:00Z", False, None)):  # paused, and nothing waits
            self.b.store.data["orch"]["status"], self.b.store.data["paused"] = status, paused
            self.b.store.data["instructions"] = "" if setup else "Rules."
            self.assertEqual(rows()[:-1], [want] if want else [], status)
        self.n.store.data["paused"] = "2026-12-10T10:00:00Z"
        self.assertEqual(rows(), [("Notes desk", "1 needs you", "Paused", "neutral")])
        self.n.store.data["orch"]["status"] = "blocked"
        self.assertEqual(rows(), [("Notes desk", "1 needs you", "Stopped, Paused", "warn")])
        self.choose()
        self.assertEqual(rows(), [("No desk is on", "Open desks", None, "neutral")])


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
        self.assertEqual([(r["value"], r.get("sublabel")) for r in self.home_pane()["blocks"]], [("Failed", None), ("1 needs you", "Stopped")])
        self.assertEqual([(r.get("state"), r.get("why")) for r in entry["desks"]["rows"]], [("setup", "The desk has no project to start sessions in."), ("stopped", "Its sign-in expired")])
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
            w.store.items[key] = {"key": key, "title": f"Ended {key}", "state": st, "closedAt": at, "result": "merged"}
        w.store.items["p"] = {"key": "p", "num": 7, "title": "Later", "state": "active", "stage": "working", "parked": True, "stageAt": before}
        w.push()
        self.assertEqual(self.entry()["progress"]["build"], {
            "rows": [{"key": "w0", "title": "Item 0", "status": "Working"},
                     {"key": "w1", "title": "Item 1", "status": "Working", "live": True},
                     {"key": "p", "num": 7, "title": "Later", "left": True, "status": "Left for now", "at": before}],
            "done": {"n": 1, "rows": [{"key": "d1", "title": "Ended d1", "result": "merged"}],
                     "titles": ["Ended d1"]}})  # what a page still open from before 0.20 reads
        row = self.entry()["desks"]["rows"][0]
        self.assertEqual([row[k] for k in ("way", "live", "left")], [2, 1, 1])
        self.choose("notes")  # a desk that is off has no lines
        self.assertNotIn("build", self.entry()["progress"])

    def test_a_desk_has_more_than_eight_items_on_the_overview_inside_its_limit(self):
        self.host.start()
        now = iso(datetime.now(timezone.utc))
        self.under_way("build", 14, stageAt=now)
        self.host.push_page()
        self.assertEqual(len(self.entry()["progress"]["build"]["rows"]), 14)
        self.under_way("build", 40, title="A title of some length " * 5, stageAt=now)
        self.host.push_page()
        progress = self.entry()["progress"]
        self.assertGreater(len(progress["build"]["rows"]), 14)
        self.assertLessEqual(compact(progress), 10 * 1024)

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
            self.under_way(did, 6, title="A title of some length " * 5, waits={"for": "what the item waits for " * 8, "since": iso(datetime.now(timezone.utc))})
        self.host.push_page()
        full = self.entry()
        self.assertEqual({len(x["rows"]) for x in full["progress"].values()} - {2, 3, 4, 5, 6}, set())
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
        self.assertTrue(all(r.get("at") for x in tight["progress"].values() for r in x["rows"]))  # the time is never what is cut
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
        self.assertEqual([b["label"] for b in sent["home-pane"]["blocks"]], [first.desk.title, last.desk.title])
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
        definition.save(self.root, "build", definition.starter("build", False))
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
