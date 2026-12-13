"""Host and store failures that must not wedge the worker or lose state: an unreadable store,
odd host errors, nothing to watch, a blocked orchestrator, and its session settings."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from review_desk.config import Config
from review_desk.rpc import HostError
from review_desk.store import VERSION, Store
from review_desk.worker import Worker
from tests.helpers import REPO, FakeGh


class UnreadableStore(unittest.TestCase):
    def test_a_store_that_does_not_parse_is_set_aside_and_the_worker_starts(self):
        for text in ('{"cards": {"x"', "null", "[]", '"s"', '{"cards": null, "workers": [], "orch": 3, "status": null}',
                     '{"version": "3", "orch": {"events": null, "old": {}}}'):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "desk.json")
                with open(path, "w") as f:
                    f.write(text)
                s = Store(path)
                self.assertEqual((s.data["cards"], s.data["workers"]), ({}, {}), text)
                self.assertEqual((s.data["orch"]["events"], s.data["orch"]["old"]), ([], []), text)
                self.assertIsInstance(s.data["version"], int)
                Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=s)  # does not raise
                kept = [n for n in os.listdir(d) if n.startswith("desk.json.unreadable-")]
                parses = True
                try:
                    parsed = json.loads(text)
                except ValueError:
                    parses = False
                self.assertEqual(bool(kept), not parses or not isinstance(parsed, dict), text)

    def test_a_good_store_loads_as_it_was(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "desk.json")
            with open(path, "w") as f:
                json.dump({"version": VERSION, "cards": {"a": {"key": "a"}}, "watch": [REPO]}, f)
            s = Store(path)
            self.assertEqual((s.data["cards"], s.data["watch"]), ({"a": {"key": "a"}}, [REPO]))


class HostErrors(unittest.TestCase):
    def test_any_error_shape_is_a_host_error(self):
        for err in ("boom", 7, None, {"message": "m", "data": "x"}):
            e = HostError(err)
            self.assertIsNone(e.kind)
            self.assertTrue(str(e))


class CardVersions(unittest.TestCase):
    def test_two_changes_in_one_second_are_two_versions(self):
        from review_desk.worker import stamp
        got = [stamp() for _ in range(50)]
        self.assertEqual(len(set(got)), 50)
        self.assertEqual(got, sorted(got))
        self.assertRegex(got[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")


class NothingToWatch(unittest.TestCase):
    """No registered project, or none whose GitHub repo gh can read: one line on the page and
    the home pane, and no orchestrator session that could only watch nothing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.gh = FakeGh()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "acme/widgets", "maintainer": "alice"})
        self.projects, self.calls = [], []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "projects.list":
                return {"projects": self.projects}
            return {}
        self.w.call = call
        self.w.git_remote = lambda path, name: "https://github.com/acme/widgets.git" if name == "origin" else None
        self.spawned = []
        self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(0, "ID: S1", ""))
        self.w.orch = self.w.make_orch()
        self.w.projects_read = True

    def tearDown(self):
        self.tmp.cleanup()

    def creates(self):
        return self.spawned

    def test_no_registered_project(self):
        self.w.list_projects()
        self.assertEqual(self.w.no_projects, "No registered projects in this aoe profile")
        self.w.orch.refresh()
        self.assertEqual(self.creates(), [])
        o = self.w.orch.public()
        self.assertEqual((o["status"], o["reason"]), ("no_projects", "No registered projects in this aoe profile"))
        self.w.push()
        (page,) = [p for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"]
        self.assertEqual(page["payload"]["ctx"]["noProjects"], "No registered projects in this aoe profile")

    def test_projects_whose_repo_gh_cannot_read(self):
        self.projects = [{"name": "widgets", "path": "/p"}]  # gh says nothing about acme/widgets
        self.w.list_projects()
        self.assertIn("your gh login can read", self.w.no_projects)
        self.w.orch.refresh()
        self.assertEqual(self.creates(), [])

    def test_a_readable_project_starts_the_orchestrator(self):
        self.projects = [{"name": "widgets", "path": "/p"}]
        self.gh["repos/acme/widgets"] = {"permissions": {"admin": True}}
        self.w.list_projects()
        self.assertIsNone(self.w.no_projects)
        self.w.orch.refresh()
        self.assertEqual(len(self.creates()), 1)


class Blocked(unittest.TestCase):
    """Retry from the banner, and a plugin restart, each allow creates again."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "acme/widgets", "maintainer": "alice"})
        self.calls, self.spawned = [], []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            return {}
        self.w.call = call
        self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(0, "ID: S9", ""))
        self.w.orch = self.w.make_orch()
        self.w.projects_read = True
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO, "permission": "admin"}]
        self.w.store.data["orch"].update({"blocked": {"code": "create_failed", "reason": "x", "hint": ""},
                                          "status": "blocked", "reason": "x", "fails": 2})

    def tearDown(self):
        self.tmp.cleanup()

    def creates(self):
        return self.spawned

    def test_retry_needs_a_signed_in_click_and_creates_again(self):
        self.w.handle("orch.retry", {"origin": "token"})
        self.assertEqual(self.creates(), [])
        self.assertIn("signed-in", self.w.msgs["retry"][0])
        self.w.handle("orch.retry", {"origin": "dashboard"})
        self.assertEqual(len(self.creates()), 1)
        self.assertEqual(self.w.store.data["orch"]["session"], "S9")

    def test_a_restart_clears_the_block(self):
        self.w.start = Worker.start.__get__(self.w)
        self.w.identify = lambda: None
        self.w.refresh = lambda force: None
        self.w.start()
        o = self.w.store.data["orch"]
        self.assertEqual((o["blocked"], o["fails"], o["status"]), (None, 0, "starting"))


class Settings(unittest.TestCase):
    """The Orchestrator session settings: read with config.get at start and on
    plugin.settings.changed; a change replaces the session when it is next idle."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "acme/widgets", "maintainer": "alice"})
        self.values, self.calls, self.refuse_get, self.spawned = {}, [], False, []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "config.get":
                if self.refuse_get:
                    raise HostError({"code": -32603, "message": "config unavailable", "data": {"kind": "internal"}})
                return {"value": self.values.get(p["key"]), "scope": "global", "revision": 1}
            return {}
        self.w.call = call
        self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(0, f"ID: O{len(self.spawned)}", ""))
        self.w.orch = self.w.make_orch()
        self.w.projects_read = True
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO, "permission": "admin"}]

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_at_start_and_used_on_the_create(self):
        self.values = {"orchestrator_agent": "claude", "orchestrator_model": "opus", "orchestrator_mode": "plan",
                       "orchestrator_dir": "/home/me/harness", "orchestrator_sandbox": True,  # removed: ignored
                       "orchestrator_title": "Desk brain"}
        self.w.read_settings()
        self.w.orch.refresh()
        (argv,) = self.spawned
        self.assertEqual(argv[1:], ["add", "/home/me/harness", "-t", "Desk brain", "-g", "Review desk", "--terminal-view",
                                    "--tool", "claude", "--extra-args", "--permission-mode plan --model opus", "-l"])

    def test_a_change_event_rereads_and_replaces_the_idle_session(self):
        self.w.read_settings()
        self.w.orch.refresh()
        self.w.handle("session.status.changed", {"session_id": "O1", "to": "Running"})
        self.values["orchestrator_model"] = "opus"
        self.w.handle("plugin.settings.changed", {"revision": 2, "changed_keys": ["orchestrator_model"]})
        self.assertEqual(len(self.spawned), 1)  # it is working: the change waits
        self.w.handle("session.status.changed", {"session_id": "O1", "to": "Idle"})
        self.w.orch.ensure()
        self.assertEqual(len(self.spawned), 2)
        self.assertIn("--model opus", self.spawned[1][-2])
        o = self.w.store.data["orch"]
        self.assertEqual((o["session"], o["old"]), ("O2", ["O1"]))

    def test_other_keys_unchanged_values_and_titles_replace_nothing(self):
        self.w.read_settings()
        self.w.orch.refresh()
        self.w.handle("session.status.changed", {"session_id": "O1", "to": "Idle"})
        self.w.handle("plugin.settings.changed", {"revision": 2, "changed_keys": ["something_else"]})
        self.w.handle("plugin.settings.changed", {"revision": 3, "changed_keys": ["orchestrator_mode"]})
        self.values["orchestrator_sandbox"] = True  # a setting the desk no longer has
        self.w.handle("plugin.settings.changed", {"revision": 4, "changed_keys": ["orchestrator_sandbox"]})
        self.values["orchestrator_title"] = "New name"
        self.w.handle("plugin.settings.changed", {"revision": 5, "changed_keys": ["orchestrator_title"]})
        self.w.orch.ensure()
        self.assertEqual(len(self.spawned), 1)

    def test_a_refused_read_keeps_the_last_value(self):
        self.values["orchestrator_model"] = "big-2"
        self.w.read_settings()
        self.refuse_get = True
        self.w.read_settings()
        self.assertEqual(self.w.settings["orchestrator_model"], "big-2")

    def test_the_legacy_import_reads_only_the_old_keys(self):
        self.values = {"orchestrator_model": "big-2", "desk_instructions": "be brief"}
        self.w.store.data["instructions"] = None
        self.w.import_legacy()
        keys = [p["key"] for m, p in self.calls if m == "config.get"]
        self.assertEqual(set(keys) & {"orchestrator_agent", "orchestrator_model", "orchestrator_mode",
                                      "orchestrator_dir", "orchestrator_sandbox"}, set())
        self.assertEqual(self.w.store.data["instructions"], "be brief")
        self.w.read_settings()
        self.assertEqual(self.w.settings["orchestrator_model"], "big-2")



class AoeDir(unittest.TestCase):
    """aoe 1.28's data folder, which holds each session's artifact folder."""

    def test_linux_uses_xdg_and_macos_falls_back_to_the_legacy_folder(self):
        from review_desk.config import aoe_app_dir
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(aoe_app_dir({}, home, macos=False), Path(home) / ".config" / "agent-of-empires")
            self.assertEqual(aoe_app_dir({"XDG_CONFIG_HOME": "/x"}, home, macos=False), Path("/x/agent-of-empires"))
            self.assertEqual(aoe_app_dir({}, home, macos=True), Path(home) / ".agent-of-empires")
            (Path(home) / ".config" / "agent-of-empires").mkdir(parents=True)
            self.assertEqual(aoe_app_dir({}, home, macos=True), Path(home) / ".config" / "agent-of-empires")
            self.assertEqual(aoe_app_dir({"REVIEW_DESK_AOE_DIR": "/t"}, home, macos=True), Path("/t"))

if __name__ == "__main__":
    unittest.main()
