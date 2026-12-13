"""One plugin, several desks: which desks are on (one bool setting per desk, on by default), a
desk that is off (no orchestrator, its commands refuse, its page says so), two desks side by
side, the home pane's count across desks, the import of the Build desk's old data folder and
the shared disk floor."""
import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from desk_core import worker as W
from desk_core.desk import Refused
from desk_core.host import Host
from desks.build import DESK
from tests.helpers import REPO, FakeGh

# a second desk for the tests: the Build desk's kinds under another id and prefix, no effects
NOTES = replace(DESK, id="notes", title="Notes desk", prefix="notes", icon="note", orch_title="Notes orchestrator",
                group="Notes desk", effects=[], plans={}, extra={}, imports=(), about="A desk for the tests.")


class Desks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.legacy = Path(self.tmp.name) / "legacy"
        self.gh = FakeGh({"user": {"login": "alice"}, f"repos/{REPO}": {"permissions": {"admin": True}}})
        self.host = Host({"build": DESK, "notes": NOTES}, io.StringIO(), io.StringIO(), gh=self.gh,
                         root=self.root, legacy=self.legacy)
        self.settings = {}  # desk_<id> -> value; unset is on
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

    def choose(self, *ids):
        """The maintainer sets each desk's on switch in the plugin's settings."""
        self.settings = {f"desk_{d}": d in ids for d in ("build", "notes")}
        self.host.handle("plugin.settings.changed", {"revision": 2, "changed_keys": sorted(self.settings)})

    def put_card(self, did, title):
        w = self.host.workers[did]
        w.store.data["watch"] = [REPO]
        key = f"w{w.next_id()}"
        w.store.items[key] = {"key": key, "title": title, "stage": "start", "state": "open", "repo": REPO,
                              "card": {"kind": "start", "n": 1, "body": "Start it?"}, "updatedAt": "2026-12-10T10:00:00.000Z"}
        w.store.data["orch"]["order"].append(key)
        w.push()
        return key


class OnAndOff(Desks):
    def test_every_desk_is_on_by_default(self):
        self.host.start()
        self.assertEqual(self.on(), ["build", "notes"])
        self.assertEqual([p["key"] for m, p in self.calls if m == "config.get"][:2], ["desk_build", "desk_notes"])
        self.assertTrue(self.host.provider_call("provider.build.state", {})["ok"])
        self.assertTrue(self.host.provider_call("provider.notes.state", {})["ok"])
        self.assertNotIn("off", self.page("build"))

    def test_a_desk_set_off_has_no_orchestrator_and_its_commands_refuse(self):
        self.settings = {"desk_build": False}
        self.host.start()
        self.assertEqual(self.on(), ["notes"])
        self.assertEqual(self.page("build"), {"v": 1, "off": True, "title": "Build desk", "setting": "Build desk on"})
        out = self.host.provider_call("provider.build.state", {})
        self.assertEqual(out, {"ok": False, "error": "The Build desk is off: nothing done. Turn it on in the "
                                                     "plugin's settings (Build desk on)."})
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
                         [{"kind": "note", "text": "No desk is on: turn one on in the plugin's settings", "tone": "neutral"}])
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

    def test_only_our_keys_reread_the_desks(self):
        self.host.start()
        self.settings = {"desk_build": False}
        self.host.handle("plugin.settings.changed", {"revision": 2, "changed_keys": ["orchestrator_model"]})
        self.assertEqual(self.on(), ["build", "notes"])
        self.host.handle("plugin.settings.changed", {"revision": 3, "changed_keys": ["desk_build"]})
        self.assertEqual(self.on(), ["notes"])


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
        self.b.save_rules("Build rules.\n- Keep at most 2 work sessions at a time.", "orchestrator", "edit", "")
        self.n.save_rules("Notes rules.\n- Keep at most 5 work sessions at a time.", "orchestrator", "edit", "")
        self.assertEqual((self.b.session_cap(), self.n.session_cap()), (2, 5))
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


class Import(Desks):
    def old(self, store):
        d = self.legacy / "dev.njbrake.build-desk"
        (d / "orchestrator").mkdir(parents=True)
        (d / "desk.json").write_text(json.dumps(store))
        (d / "github-cache.json").write_text('{"v": 1}')
        return d

    def test_the_build_desks_old_folder_comes_over_once(self):
        old = self.old({"v": 1, "instructions": "", "items": {}, "nextId": 4,
                        "orch": {"session": "O9", "briefed": True, "old": [], "order": []}})
        self.listed = [{"id": "O9", "title": "Build orchestrator", "status": "Idle"}]
        self.host.start()
        store = json.loads((self.root / "build" / "desk.json").read_text())
        self.assertEqual((store["nextId"], store["orch"]["session"]), (4, "O9"))
        # the old orchestrator carries on, briefed again with the new commands
        sent = [p for m, p in self.calls if m == "sessions.message.send" and p.get("session_id") == "O9"]
        self.assertTrue(sent and "dev.njbrake.desks build.brief" in json.dumps(sent), sent)
        self.assertTrue((self.root / "build" / "github-cache.json").is_file())
        self.assertTrue((old / "desk.json").is_file())  # the old folder stays
        choice = json.loads((self.root / "desks.json").read_text())
        self.assertEqual(choice, {"v": 1, "imported": {"build": choice["imported"]["build"]}})
        self.assertEqual(choice["imported"]["build"]["from"], str(old))
        self.assertEqual(self.host.workers["build"].store.data["nextId"], 4)
        (old / "desk.json").write_text(json.dumps({"v": 1, "nextId": 99}))
        (self.root / "build" / "desk.json").unlink()  # even with its store gone, desks.json says it came over
        again = Host({"build": DESK, "notes": NOTES}, io.StringIO(), io.StringIO(), gh=self.gh, root=self.root,
                     legacy=self.legacy)
        again.call, again.disk_free_gb = self.host.call, self.host.disk_free_gb
        again.start()
        self.assertNotEqual(again.workers["build"].store.data.get("nextId"), 99)  # once only

    def test_a_desk_set_off_still_imports_and_keeps_it_for_later(self):
        self.old({"v": 1, "instructions": "Mine.\n- Keep at most 3 work sessions at a time.", "items": {}})
        self.settings = {"desk_build": False}
        self.host.start()
        self.assertEqual(self.on(), ["notes"])
        self.choose("build", "notes")
        self.assertIn("Mine.", self.host.workers["build"].instructions())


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
        with self.assertRaises(Refused) as e:
            b.session_guard()
        self.assertIn("disk low, 12 GB free (the floor is 40 GB); 2 sessions across the desks hold disk", str(e.exception))
        b.push()
        self.assertEqual(self.page("build")["status"]["disk"], {"freeGB": 12, "floorGB": 40, "low": True})

    def test_one_github_client_for_every_desk(self):
        self.host.start()
        self.assertIs(self.host.workers["build"].gh, self.host.workers["notes"].gh)


if __name__ == "__main__":
    unittest.main()
