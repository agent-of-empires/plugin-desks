"""One plugin, several desks: which desks are on (each desk's definition, its page's Turn on and Turn
off), the update from the on settings to definitions, a desk that is off (no orchestrator, its
commands refuse, its page says so) or held back by a damaged definition, two desks side by side, the
home pane's count across desks and the shared disk floor."""
import errno
import io
import json
import os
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
from tests.helpers import REPO, FakeGh, page_of, while_asked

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


class Unread(Desks):
    def test_a_desk_whose_file_cannot_be_read_waits_for_it_with_its_cards(self):
        self.host.start()
        self.put_card("build", "First")
        self.host.workers["build"].save()
        file, real = self.root / "build" / "desk.json", open
        was = file.read_bytes()

        def refused(path, *a, **kw):
            if Path(path) == file:
                raise PermissionError(13, "Permission denied")
            return real(path, *a, **kw)
        with mock.patch("desk_core.store.open", refused, create=True):
            self.restart()
            self.host.handle("__tick__", {})
            self.assertEqual(self.on(), ["notes"])
            why = self.page("build")["why"]
            self.assertIn("The desk's file can't be read right now (Permission denied).", why)
            self.assertIn(why, self.host.provider_call("provider.build.state", {})["error"])
        self.assertEqual((file.read_bytes(), [f.name for f in file.parent.iterdir() if "unreadable" in f.name]), (was, []))
        self.host.handle("__tick__", {})
        self.assertEqual([it["title"] for it in self.host.workers["build"].store.items.values()], ["First"])


    def test_a_desk_whose_file_is_damaged_waits_and_the_file_stays(self):
        self.host.start()
        file = self.root / "build" / "desk.json"
        for text in ('{"items": {"x"', "null", "[]", "[" * 100_000):
            file.write_text(text)
            self.restart()
            self.host.handle("__tick__", {})
            self.assertEqual(self.on(), ["notes"])
            self.assertEqual(self.page("build")["why"], f"The desk's file is damaged. Nothing in it was changed. The file: {file}")
            self.assertEqual((file.read_text(), [f.name for f in file.parent.iterdir() if "unreadable" in f.name]), (text, []))
        file.unlink()
        self.host.handle("__tick__", {})
        self.assertEqual(self.on(), ["build", "notes"])


class OffAndOn(Desks):
    """The Build desk turned off, and mostly on again, while something of it still waits for aoe or GitHub."""

    def setUp(self):
        super().setUp()
        self.host.start()
        self.old = self.host.workers["build"]
        self.old.aoe_dir = Path(self.tmp.name) / "aoe"
        self.old.store.data["instructions"] = "- Ask."
        self.run_(self.old, "item.put", title="First")
        self.listed = [{"id": "S1", "title": "x", "status": "Running"}]

    def run_(self, w, name, **p):
        return w.provider_call(f"provider.build.{name}", p)

    def during(self, method, then):
        """`then`, once, while aoe is asked for `method`."""
        call, left = self.host_call, [then]

        def slow(m, p=None, **kw):
            out = call(m, p, **kw)
            if m == method and left:
                left.pop()()
            return out
        self.host.call = slow

    def on_disk(self):
        return json.loads((self.root / "build" / "desk.json").read_text())

    def again(self):
        self.set("build", False)
        self.set("build", True)
        return self.host.workers["build"]

    def test_the_cards_and_answers_of_the_new_worker_and_the_late_result_of_the_old_are_all_kept(self):
        def meanwhile():
            new = self.again()
            self.run_(new, "item.put", title="Second")
            self.assertTrue(self.run_(new, "card.put", key="w2", body="Go?", buttons=["Yes", "No"])["ok"])
            new.handle("answer", {"key": "w2", "card": 1, "button": "Yes", "origin": "dashboard"})
            self.page("build")
        self.during("sessions.list", meanwhile)
        self.assertTrue(self.run_(self.old, "session.attach", key="w1", session="S1")["ok"])
        self.assertEqual({it["title"]: it.get("session") for it in self.shown()["items"]}["First"], "S1")
        for tick in (False, True):
            if tick:
                self.host.handle("__tick__", {})
            got = self.on_disk()
            self.assertEqual((got["items"]["w2"]["answer"]["button"], got["items"]["w1"]["session"], list(got["sessions"])), ("Yes", "S1", ["S1"]))

    def test_an_answer_on_its_way_is_sent_once(self):
        self.run_(self.old, "session.attach", key="w1", session="S1")
        self.old.store.data["relays"].append({"session": "S1", "key": "w1", "card": 1, "text": "Yes."})
        self.during("sessions.message.send", self.again)
        for _ in range(2):
            self.host.handle("__relay__", {"desk": "build"})
        self.assertEqual([p["session_id"] for m, p in self.calls if m == "sessions.message.send"].count("S1"), 1)

    def test_it_is_sent_once_also_when_the_desk_does_not_start_again_at_first(self):
        self.run_(self.old, "session.attach", key="w1", session="S1")
        self.old.store.data["relays"].append({"session": "S1", "key": "w1", "card": 1, "text": "Yes."})
        self.old.save()

        def meanwhile():
            self.set("build", False)
            with mock.patch.object(W.Worker, "start", side_effect=OSError("disk full")):
                self.set("build", True)
        self.during("sessions.message.send", meanwhile)
        self.host.handle("__relay__", {"desk": "build"})
        self.assertNotIn("build", self.host.workers)
        self.host.handle("__tick__", {})
        self.assertEqual((self.host.workers["build"].store.data["relays"], self.on_disk()["relays"]), ([], []))
        self.assertEqual([p["session_id"] for m, p in self.calls if m == "sessions.message.send"].count("S1"), 1)

    def test_a_desk_that_cannot_be_made_again_at_first_goes_on_with_its_store(self):
        self.set("build", False)
        with mock.patch.object(W.Worker, "__init__", side_effect=OSError(24, "Too many open files")):
            self.set("build", True)
        self.assertIn("Too many open files", self.host.held["build"])
        self.host.handle("__tick__", {})
        self.assertIs(self.host.workers["build"].store, self.old.store)

    def test_a_start_that_fails_late_leaves_the_worker_that_came_after_it(self):
        start, new = W.Worker.start, []

        def slow(w):
            if not new:
                new.append(None)
                new[0] = self.again()
                raise OSError("disk full")
            start(w)
        self.set("build", False)
        with mock.patch.object(W.Worker, "start", slow):
            self.set("build", True)
        self.assertIs(self.host.workers["build"], new[0])
        self.assertTrue(self.run_(new[0], "item.put", title="Second")["ok"])

    def test_a_late_message_that_found_no_session_leaves_the_new_orchestrator(self):
        orch = self.old.store.data["orch"]
        orch.update(session="O1", briefed=False, blocked=None)
        self.old.orch.creating = False

        def call(m, p=None, **kw):
            if m != "sessions.message.send":
                return self.host_call(m, p, **kw)
            self.host.call = self.host_call
            self.listed.append({"id": "O2", "title": "o", "status": "Running"})
            orch.update(session="O2", status="idle")
            self.again()
            raise HostError({"code": -32000, "message": "no", "data": {"kind": "session_not_found"}})
        self.host.call = call
        self.old.orch.nudge()
        self.assertIsNot(self.host.workers["build"], self.old)
        self.assertEqual(orch["session"], "O2")

    def test_a_session_attached_while_the_desk_starts_is_kept(self):
        self.set("build", False)
        self.listed, now = [], self.listed

        def attached():
            self.listed = now
            self.assertTrue(self.run_(self.old, "session.attach", key="w1", session="S1")["ok"])
        self.during("sessions.list", attached)
        self.set("build", True)
        self.assertEqual(list(self.on_disk()["sessions"]), ["S1"])

    def test_a_store_changed_by_hand_meanwhile_counts_and_the_late_command_is_refused(self):
        def meanwhile():
            self.set("build", False)
            data = self.on_disk()
            data["items"]["w1"]["title"] = "By hand"
            (self.root / "build" / "desk.json").write_text(json.dumps(data))
            self.set("build", True)
        self.during("sessions.list", meanwhile)
        out = self.run_(self.old, "session.attach", key="w1", session="S1")
        self.assertIn("run it again", out["error"])
        self.assertEqual((self.on_disk()["items"]["w1"]["title"], self.on_disk()["sessions"]), ("By hand", {}))

    def test_a_removed_desk_gets_no_folder_from_a_late_command(self):
        def meanwhile():
            self.set("build", False)
            self.host.handle("desk.remove", {"desk": "build", "origin": "dashboard"})
        self.during("sessions.list", meanwhile)
        with mock.patch.object(self.host, "spawn"):
            self.assertFalse(self.run_(self.old, "session.attach", key="w1", session="S1")["ok"])
        self.assertFalse((self.root / "build" / "desk.json").exists())

    def test_the_old_worker_begins_nothing_more(self):
        ran, order = [], list(self.host.workers.values())
        for w in order:
            w.tick = lambda w=w: ran.append(w) or self.choose()  # the first one's tick lets both be turned off
        self.host.handle("__tick__", {})
        self.assertEqual(ran, order[:1])
        self.old.store.data["orch"].update(session=None, blocked=None)
        self.old.orch.creating, self.old.orch.nothing_to_watch, self.spawned[:] = False, lambda: None, []
        self.old.orch.ensure()
        self.assertEqual(self.spawned, [])

    def test_a_program_that_outlived_aoe_writes_over_nothing(self):
        self.restart()
        self.run_(self.host.workers["build"], "item.put", title="By the next program")
        self.old.t.closed.set()
        self.old.save()
        self.assertEqual([it["title"] for it in self.on_disk()["items"].values()], ["First", "By the next program"])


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

    def test_a_desk_turned_on_again_learns_the_status_of_its_structured_sessions(self):
        self.host.start()
        w, call = self.host.workers["build"], self.host.call
        w.store.data["sessions"]["S1"] = {"session": "S1", "key": "w1", "acp": True, "lastStatus": "Running"}
        w.save()
        self.listed = [{"id": "S1", "title": "w1", "status": "Running"}]
        live = {"at": "2026-12-15T12:00:00Z", "sessions": [{"session_id": "S1", "status": "Idle"}]}
        self.host.call = lambda m, p=None, **kw: live if m == "sessions.status.list" else call(m, p, **kw)
        self.set("build", False)
        self.set("build", True)
        w = self.host.workers["build"]
        w.sync_sessions()
        self.assertEqual(w.store.data["sessions"]["S1"]["lastStatus"], "Idle")
        self.assertEqual([e["status"] for e in w.orch.take()["events"] if e["type"] == "session_status"], ["Idle"])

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
    """What says that a session is there goes ahead of the ticks, and no tick is queued behind another."""

    def queued(self):
        return [self.host.jobs.get_nowait() for _ in range(self.host.jobs.qsize())]

    def test_what_says_that_a_session_is_there_goes_ahead_of_queued_ticks_in_arrival_order(self):
        self.host.threaded = True
        self.host.jobs.put(("__tick__", {}))
        self.host.route("session.lifecycle.changed", {"session_id": "O1", "kind": "restored"})
        self.host.route("session.status.changed", {"session_id": "O1", "to": "Idle"})
        with mock.patch.object(threading.Thread, "start", threading.Thread.run), \
                mock.patch("desk_core.host.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            self.host.spawn(["aoe"], lambda *res: None)
        self.assertEqual([m for m, _ in self.queued()],
                         ["session.lifecycle.changed", "session.status.changed", "__spawned__", "__tick__"])

    def test_a_new_desk_s_first_read_is_a_job_ahead_of_queued_ticks(self):
        self.host.threaded, self.host.main_thread = True, threading.get_ident()
        self.host.jobs.put(("__tick__", {}))
        self.host.start()
        jobs = self.queued()
        self.assertEqual([p["desk"] for m, p in jobs if m == "__refresh__"], ["build", "notes"])
        self.assertEqual(jobs[-1][0], "__tick__")

    def test_no_tick_is_queued_while_one_is_still_pending(self):
        def ticks(n):
            self.host.t.closed = mock.Mock(wait=mock.Mock(side_effect=[False] * n + [True]))
            self.host.ticker()
            return self.host.jobs.qsize()
        self.host.handle = lambda method, params: None
        self.assertEqual(ticks(3), 1)
        self.host.job(*self.host.jobs.get_nowait())
        self.assertEqual(ticks(2), 1)


class Asked(Desks):
    """aoe is asked for its view flags with the state lock given up: what changed meanwhile counts."""

    def setUp(self):
        super().setUp()
        self.host.start()
        self.w = self.host.workers["build"]
        self.w.orch.nothing_to_watch, self.w.orch.creating = lambda: None, False

    def started(self, do):
        self.spawned.clear()
        with self.host.lock, while_asked(self.host.lock, do) as asked:
            self.w.orch.ensure()
        self.assertEqual(asked, [True])
        return len(self.spawned)

    def test_an_orchestrator_starts_once_and_not_after_a_pause_or_turn_off_meanwhile(self):
        data = self.w.store.data
        self.assertEqual(self.started(lambda: data.update(paused="2026-01-01T00:00:00Z")), 0)
        data["paused"] = None
        self.assertEqual(self.started(self.w.orch.ensure), 1)
        self.assertIn("--terminal-view", self.spawned[0])
        self.w.orch.creating = False
        self.assertEqual(self.started(lambda: self.host.workers.pop("build")), 0)

    def test_a_plan_is_refused_after_a_turn_off_or_pause_meanwhile_and_writes_no_brief(self):
        self.w.store.data["instructions"] = "Test rules."
        for do, why in ((lambda: self.w.store.data.update(paused="2026-01-01T00:00:00Z"), "paused"),
                        (lambda: self.host.workers.pop("build"), "off")):
            with self.subTest(why), while_asked(self.host.lock, do) as asked:
                out = self.w.provider_call("provider.build.session.plan", {"key": self.key(), "role": "work", "project": self.tmp.name})
                self.assertEqual(asked, [True])
                self.assertIn(why, out["error"])
                self.assertEqual(list(self.w.store.path.parent.glob("briefs/*")), [])
            self.w.store.data["paused"] = None

    def test_a_plan_is_refused_when_the_desk_can_t_be_saved_any_more_since_aoe_was_asked(self):
        self.w.store.data["instructions"] = "Test rules."
        plan = {"key": self.key(), "role": "work", "project": self.tmp.name}
        with mock.patch.object(self.w.store, "save") as save:
            def fails():
                save.side_effect = OSError(errno.EIO, "I/O error")
                self.w.save()
            with while_asked(self.host.lock, fails) as asked:
                out = self.w.provider_call("provider.build.session.plan", plan)
        self.assertEqual((asked, out["ok"]), ([True], False))
        self.assertIn('a "room" event says', out["error"])
        self.assertEqual(list(self.w.store.path.parent.glob("briefs/*")), [])
        self.assertTrue(self.w.orch.st["refused"])  # so that the event comes

    def key(self):
        return self.w.provider_call("provider.build.item.put", {"title": "Look", "stage": "researching"})["key"]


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
            self.assertEqual(self.home_pane()["href"], "/plugins/agent-of-empires.desks/desks")  # the title opens All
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
        self.assertEqual((entry["desks"]["cards"], entry["desks"]["need"], entry["aoe"]), (1, 3, {"count": 3, "label": "3 need you", "sessions": []}))
        self.assertEqual([(r["value"], r.get("sublabel")) for r in self.home_pane()["blocks"]], [("Failed", None), ("1 needs you", "Stopped")])
        self.assertEqual([(r.get("state"), r.get("why")) for r in entry["desks"]["rows"]], [("setup", "The desk has no project to start sessions in."), ("stopped", "Its sign-in expired")])
        self.choose()
        self.assertEqual(self.entry()["aoe"], {"count": 0, "label": "Nothing needs you", "sessions": []})

    def test_aoe_hears_which_sessions_the_count_speaks_for(self):
        self.host.start()
        self.set_up()
        w = self.host.workers["build"]
        w.store.data["orch"].update({"session": "O1", "old": ["O0"]})
        self.host.designer.designs.append({"n": 1, "title": "Triage", "state": "working", "session": "D1"})
        items = w.store.items
        items["job"], items["asked"] = ({"key": k, "title": k, "state": "active"} for k in ("job", "asked"))
        for sid, key in (("S1", "job"), ("S2", "asked"), ("S3", "job")):
            w.store.data["sessions"][sid] = {"session": sid, "key": key, "files": {}, "lastStatus": "Idle", "archived": sid == "S3"}
        w.push()
        named = lambda: self.entry()["aoe"]["sessions"]
        self.assertEqual((self.entry()["aoe"]["count"], named()), (0, ["O1", "O0", "S1", "S2", "D1"]))
        self.host.handle("session.status.changed", {"session_id": "S2", "to": "Waiting"})
        self.assertEqual(named(), ["O1", "O0", "S1", "D1"])  # its own question, with no card: aoe counts it
        items["asked"].update({"state": "open", "card": {"n": 1, "body": "Which one?", "buttons": [{"label": "A"}]}})
        w.push()
        self.assertEqual((self.entry()["aoe"]["count"], named()), (1, ["O1", "O0", "S1", "S2", "D1"]))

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
            "rows": [{"key": "w0", "title": "Item 0", "status": "Note 0"},
                     {"key": "w1", "title": "Item 1", "status": "Session working", "live": True},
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
        first.store.data["orch"]["old"] = [f"{i:016x}" for i in range(2000)]
        first.push()
        sent = {p["slot"]: p["payload"] for m, p in self.calls if m == "ui.state.set"}
        self.assertTrue(300 < len(sent["page"]["aoe"]["sessions"]) < 2000)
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


class Schedule(Desks):
    """Working hours: paused outside them, one catch-up at the start, and a Resume hold until the next start."""

    def setUp(self):
        super().setUp()
        self.host.start()
        self.w = self.host.workers["build"]

    def at(self, local):
        """The worker's clock at this local wall time (naive), whatever timezone the tests run in."""
        return mock.patch("desk_core.worker.now", lambda: local.astimezone().astimezone(timezone.utc))

    def hours(self, local, days, start, end):
        with self.at(local):
            self.w.set_schedule({"days": days, "start": start, "end": end, "origin": "dashboard"})

    def test_a_desk_pauses_outside_its_working_hours(self):
        day = datetime(2026, 6, 10).weekday()
        self.hours(datetime(2026, 6, 10, 8, 59), [day], "09:00", "17:00")
        with self.at(datetime(2026, 6, 10, 8, 59)):
            self.assertFalse(self.w.in_schedule_window())
            self.assertTrue(self.w.paused())
            self.assertEqual(self.w.schedule_paused_until(), iso(datetime(2026, 6, 10, 9, 0).astimezone()))
        with self.at(datetime(2026, 6, 10, 9, 0)):
            self.assertTrue(self.w.in_schedule_window())
            self.assertIsNone(self.w.paused())
            self.assertIsNone(self.w.schedule_paused_until())

    def test_the_window_opening_gives_one_catch_up_refresh(self):
        day = datetime(2026, 6, 10).weekday()
        self.hours(datetime(2026, 6, 10, 8, 59), [day], "09:00", "17:00")
        with self.at(datetime(2026, 6, 10, 8, 59)):
            self.assertTrue(self.w.paused())
            self.w._last_paused = self.w.paused()  # as the last tick left it
        with self.at(datetime(2026, 6, 10, 9, 0)), mock.patch.object(self.w, "refresh") as refresh, \
                mock.patch.object(self.w, "sync_sessions"), mock.patch.object(self.w, "look_for_projects"):
            self.w.last_refresh = time.time()
            self.w.tick()
            self.assertEqual(refresh.call_args_list, [mock.call(force=True)])
        with self.at(datetime(2026, 6, 10, 9, 1)), mock.patch.object(self.w, "refresh") as refresh, \
                mock.patch.object(self.w, "sync_sessions"), mock.patch.object(self.w, "look_for_projects"):
            self.w.last_refresh, self.w.last_sync = time.time(), time.time()
            self.w.tick()
            refresh.assert_not_called()

    def test_unchanged_hours_saved_after_the_window_opens_still_catch_up(self):
        day = datetime(2026, 6, 10).weekday()
        sched = {"days": [day], "start": "09:00", "end": "17:00", "origin": "dashboard"}
        with self.at(datetime(2026, 6, 10, 8, 59)):
            self.w.set_schedule(sched)
            self.assertTrue(self.w.paused())
            self.assertTrue(self.w._last_paused)
        with self.at(datetime(2026, 6, 10, 9, 1)), mock.patch.object(self.w, "refresh") as refresh:
            self.w.set_schedule(sched)  # the same hours: the pending opening is kept for the tick
            refresh.assert_not_called()
            self.assertTrue(self.w._last_paused)
        with self.at(datetime(2026, 6, 10, 9, 1)), mock.patch.object(self.w, "refresh") as refresh, \
                mock.patch.object(self.w, "sync_sessions"), mock.patch.object(self.w, "look_for_projects"):
            self.w.tick()
            self.assertEqual(refresh.call_args_list, [mock.call(force=True)])

    def test_resume_during_off_hours_holds_until_the_next_start(self):
        day = datetime(2026, 6, 10).weekday()
        self.hours(datetime(2026, 6, 10, 20, 0), [day], "09:00", "17:00")
        with self.at(datetime(2026, 6, 10, 20, 0)), mock.patch.object(self.w, "refresh") as refresh:
            self.w.set_paused({"paused": False, "origin": "dashboard"})
            refresh.assert_called_once_with(force=True)
            self.assertIsNone(self.w.paused())
            self.assertIsNone(self.w.schedule_paused_until())
            self.assertEqual(self.w.store.data["scheduleHoldUntil"], iso(datetime(2026, 6, 17, 9, 0).astimezone()))
        with self.at(datetime(2026, 6, 17, 8, 59)):  # still held just before the next window starts
            self.assertIsNone(self.w.paused())
        with self.at(datetime(2026, 6, 17, 17, 1)):  # the next window's end pauses it again
            self.assertTrue(self.w.paused())
            self.assertEqual(self.w.schedule_paused_until(), iso(datetime(2026, 6, 24, 9, 0).astimezone()))

    def test_a_weekly_window_skipped_by_a_daylight_saving_gap_finds_the_next_week(self):
        if not hasattr(time, "tzset"):
            self.skipTest("needs to switch the local timezone")
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()

        def restore():
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()
        self.addCleanup(restore)
        # Sunday 02:10-02:30: March 14 2027's window is inside the spring-forward gap
        with self.at(datetime(2027, 3, 8, 10, 0)):
            self.w.set_schedule({"days": [6], "start": "02:10", "end": "02:30", "origin": "dashboard"})
            self.assertFalse(self.w.in_schedule_window())
            expected = iso(datetime(2027, 3, 21, 2, 10).astimezone())
            self.assertEqual(self.w.schedule_paused_until(), expected)
            self.assertEqual(self.w.paused(), expected)

    def test_a_weekday_that_is_not_an_ascii_digit_is_refused_with_a_message(self):
        with self.at(datetime(2026, 6, 10, 8, 59)):
            self.w.set_schedule({"days": "mon,²", "start": "09:00", "end": "17:00", "origin": "dashboard"})
            self.assertIsNone(self.w.store.data["schedule"])
            self.assertIn("days must be a non-empty list of weekdays", self.w.msgs["schedule"][0])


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
