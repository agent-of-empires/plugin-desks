"""Host and store failures that must not wedge the worker or lose state: an unreadable store,
odd host errors, nothing to watch, a blocked orchestrator, and its session settings."""
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from desks.build import DESK
from desk_core import commands, config, places
from desk_core.config import Config, orch_settings
from desk_core.rpc import HostError
from desk_core.store import VERSION, Store
from desk_core.worker import Worker
from tests.helpers import FakeGh, REPO, an_aoe, aoe_add, page_of

ROOT = Path(__file__).resolve().parent.parent


class UnreadableStore(unittest.TestCase):
    def test_a_store_with_a_broken_part_or_from_before_the_first_release_starts(self):
        for text in ('{"items": null, "sessions": [], "orch": 3, "status": null}',
                     '{"version": "3", "orch": {"events": null, "old": {}}}',
                     '{"version": 1, "items": {"w1": {"key": "w1", "card": {"kind": "merge"}}}}'):  # from before 0.2.0
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "desk.json")
                with open(path, "w") as f:
                    f.write(text)
                s = Store(path)
                self.assertEqual((s.data["items"], s.data["sessions"]), ({}, {}), text)
                self.assertEqual((s.data["orch"]["events"], s.data["orch"]["old"]), ([], []), text)
                self.assertIsInstance(s.data["version"], int)
                Worker(DESK, io.StringIO(), io.StringIO(), gh=FakeGh(), store=s)  # does not raise
                kept = [n for n in os.listdir(d) if n.startswith("desk.json.unreadable-")]
                self.assertEqual(bool(kept), json.loads(text).get("version") == 1, text)

    def test_a_good_store_loads_as_it_was(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "desk.json")
            with open(path, "w") as f:
                json.dump({"version": VERSION, "cards": {"a": {"key": "a"}}, "watch": [REPO]}, f)
            s = Store(path)
            self.assertEqual((s.data["cards"], s.data["watch"]), ({"a": {"key": "a"}}, [REPO]))

    def test_a_store_with_what_the_desk_no_longer_keeps_loses_no_item(self):
        """Fields and events of 0.14: the contradictions, the approvals to merge, posted.json."""
        head, at = "a" * 40, "2026-12-14T10:00:00Z"
        about = {"at": at, "key": "w1", "pr": f"{REPO}#12", "head": head, "method": "squash"}
        old = {"version": VERSION, "instructions": "Rules.", "look": {"wrong": {"w1": ['"note" names #41, which merged after it was written']}},
               "orch": {"events": [{"type": "contradictions", "at": at, "items": [{"key": "w1", "what": ["x"]}]},
                                   {"type": "ready_to_merge", "run": "gh pr merge 12", **about},
                                   {"type": "approval_outdated", "newHead": "b" * 40, "own": True, **about},
                                   {"type": "session_file", "at": at, "session": "S1", "key": "w1", "file": "posted", "posted": []}]},
               "sessions": {"S1": {"session": "S1", "key": "w1", "role": "build", "state": "running", "lastStatus": "Idle", "statusAt": at,
                                   "files": {"posted": "1"}, "posted": ["https://github.com/acme/widgets/pull/12"]}},
               "items": {"w1": {"key": "w1", "title": "One", "stage": "working", "state": "active", "repo": REPO, "pr": 12, "session": "S1",
                                "note": "Waits for #41", "noteAt": at, "nowAt": at, "stageAt": at, "feed": [], "history": [],
                                "watch": {"pr": f"{REPO}#12", "state": "open", "head": head, "ci": "none", "ciStill": at, "endedAt": at},
                                "approvals": {f"{REPO}#12": {"head": head, "method": "squash", "admin": False, "at": at, "said": "chat", "told": True}}},
                         "w2": {"key": "w2", "title": "Two", "state": "open", "feed": [], "history": [],
                                "card": {"n": 1, "kind": "ask", "at": at, "body": "Merge?", "buttons": [{"label": "Yes"}]}}}}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "desk.json")
            with open(path, "w") as f:
                json.dump(old, f)
            w = Worker(DESK, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(path))
            w.call = lambda *a, **kw: {}
            self.assertEqual([it["key"] for it in commands.run(w, "build.state", {})["items"]], ["w1", "w2"])
            self.assertNotIn("approvals", commands.run(w, "build.state", {"key": "w1"})["item"])
            self.assertEqual(len(commands.run(w, "build.events", {})["events"]), 4)
            self.assertTrue(commands.run(w, "build.item.put", {"key": "w1", "note": "Installs it"})["ok"])
            w.push()
            w.save()
            kept = Store(path).data["items"]
        self.assertEqual((kept["w1"]["note"], kept["w1"]["pr"], kept["w2"]["card"]["body"]), ("Installs it", 12, "Merge?"))


class HostErrors(unittest.TestCase):
    def test_any_error_shape_is_a_host_error(self):
        for err in ("boom", 7, None, {"message": "m", "data": "x"}):
            e = HostError(err)
            self.assertIsNone(e.kind)
            self.assertTrue(str(e))


class CardVersions(unittest.TestCase):
    def test_two_changes_in_one_second_are_two_versions(self):
        from desk_core.worker import stamp
        got = [stamp() for _ in range(50)]
        self.assertEqual(len(set(got)), 50)
        self.assertEqual(got, sorted(got))
        self.assertRegex(got[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")


class NothingToWatch(unittest.TestCase):
    """No registered project: one line on the page, and no orchestrator
    session that could only watch nothing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.gh = FakeGh()
        self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "acme/widgets", "maintainer": "alice"})
        self.projects, self.calls = [], []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "projects.list":
                return {"projects": self.projects}
            if m == "sessions.list":
                return {"sessions": self.sessions}
            return {}
        self.sessions = []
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
        (page,) = [page_of(p["payload"]) for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "desks")]
        self.assertEqual(page["ctx"]["noProjects"], "No registered projects in this aoe profile")

    def test_a_folder_chosen_on_the_page_becomes_a_project_and_the_orchestrator_starts(self):
        repo = Path(self.tmp.name) / "widgets"
        (repo / ".git").mkdir(parents=True)
        self.sessions = [{"id": "a", "project_path": self.tmp.name}, {"id": "b", "project_path": "/w", "worktree": {"main_repo_path": str(repo)}}]
        ran = []

        def run_aoe(args, timeout=60):
            ran.append(args)
            self.projects = [{"name": "widgets", "path": str(repo)}]
            return 0, "", ""
        self.w.run_aoe = run_aoe
        self.w.store.data["instructions"] = None
        self.w.list_projects()
        self.w.orch.ensure()
        self.assertEqual(self.w.setup_step(), {"state": "failed", "reason": "The desk has no project to start sessions in.", "hint": "choose a folder",
                                               "project": True, "folders": [str(repo)]})
        for path, origin, said in ((str(repo), "token", "signed-in"), ("widgets", "dashboard", "whole path"), ("/no/such", "dashboard", "no folder")):
            self.w.handle("project.add", {"path": path, "origin": origin})
            self.assertIn(said, self.w.msgs["project"][0])
        self.assertEqual((ran, self.creates()), ([], []))
        self.w.handle("project.add", {"path": str(repo), "origin": "dashboard"})
        self.assertEqual(ran, [["project", "add", str(repo), "--scope", "global"]])
        self.assertEqual((len(self.creates()), "project" in self.w.msgs), (1, False))

    def test_a_folder_without_git_is_taken_with_a_note_that_goes_once_the_desk_is_set_up(self):
        def run_aoe(args, timeout=60):
            self.projects = [{"name": "scratch", "path": self.tmp.name}]
            return 0, "✓ Registered project 'scratch' [global]\n  Note: not a git repository; sessions open directly in this folder\n", ""
        self.w.run_aoe = run_aoe
        self.w.git_remote = lambda path, name: None
        self.w.store.data["instructions"] = None
        self.w.list_projects()
        self.w.handle("project.add", {"path": self.tmp.name, "origin": "dashboard"})
        note = f"{Path(self.tmp.name).name} is not a git repository: sessions work directly in the folder, without branches or a diff view."
        self.assertEqual((self.w.setup_step()["note"], len(self.creates())), (note, 1))
        self.assertIn(note, [r.get("text") for r in places.setup(self.w)[0]["rows"]])
        self.assertEqual(self.w.projects, [{"name": "scratch", "path": self.tmp.name, "repo": None, "git": False}])
        self.w.store.data["instructions"] = "Rules."
        self.assertIsNone(self.w.setup_step())

    def test_a_project_registered_in_aoe_meanwhile_starts_it_at_the_next_tick(self):
        self.w.list_projects()
        self.projects = [{"name": "widgets", "path": "/p"}]
        self.w.look_for_projects()
        self.assertEqual(len(self.creates()), 1)

    def test_a_registered_project_starts_the_orchestrator(self):
        self.projects = [{"name": "widgets", "path": "/p"}]
        self.w.list_projects()
        self.assertEqual(self.w.projects, [{"name": "widgets", "path": "/p", "repo": "acme/widgets"}])
        self.assertIsNone(self.w.no_projects)
        self.w.orch.refresh()
        self.assertEqual(len(self.creates()), 1)


class Blocked(unittest.TestCase):
    """Retry from the banner, and a plugin restart, each allow creates again."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "acme/widgets", "maintainer": "alice"})
        self.calls, self.spawned = [], []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            return {}
        self.w.call = call
        self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(0, "ID: S9", ""))
        self.w.orch = self.w.make_orch()
        self.w.projects_read = True
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO}]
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
        o = self.w.store.data["orch"]
        o["failure"] = {"code": "create_failed", "reason": "Error: ghp_FAKE", "hint": "x"}  # as an older version kept it
        self.w.start()
        self.assertEqual((o["blocked"], o["fails"], o["status"]), (None, 0, "starting"))
        self.assertNotIn("FAKE", self.w.store.path.read_text())


class Settings(unittest.TestCase):
    """The Orchestrator session settings: read with config.get at start and on
    plugin.settings.changed; a change replaces the session when it is next idle."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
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
        self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(*aoe_add(argv, (0, f"ID: O{len(self.spawned)}", ""))))
        self.w.orch = self.w.make_orch()
        self.w.projects_read = True
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO}]

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_at_start_and_used_on_the_create(self):
        self.values = {"orchestrator_agent": "claude", "orchestrator_model": "opus", "orchestrator_mode": "plan",
                       "orchestrator_dir": "/home/me/harness", "orchestrator_sandbox": True,
                       "orchestrator_title": "Desk brain"}  # the last four are no settings any more: what is saved is not read
        self.w.read_settings()
        self.w.orch.refresh()
        (argv,) = self.spawned
        self.assertEqual(argv[1:], ["add", self.w.orch.home, "-t", "Build orchestrator", "-g", "Build desk",
                                    "--no-sandbox", "--tool", "claude", "--model", "opus", "--extra-args", "--permission-mode auto --model opus", "-l"])

    def test_add_argv_structured_when_acp_setting_on(self):
        self.values = {"orchestrator_acp": True, "orchestrator_model": "opus"}
        self.w.read_settings()
        self.w.orch.refresh()
        (argv,) = self.spawned
        self.assertEqual(argv[1:], ["add", self.w.orch.home, "-t", "Build orchestrator", "-g", "Build desk",
                                    "--agent", "claude", "--no-sandbox", "--tool", "claude", "--model", "opus",
                                    "--extra-args", "--permission-mode auto --model opus", "-l"])
        self.assertEqual(self.w.view(), "acp")
        named = self.w.suggest_add("/p", "T", branch="b", opts={"tool": "codex"})
        self.assertIn("--agent codex --tool codex", named["aoe add"])
        self.assertNotIn("NAME", named["note"])
        open_ = self.w.suggest_add("/p", "T", branch="b")  # no agent chosen: aoe refuses the line until one stands there
        self.assertIn("--agent NAME --tool NAME", open_["aoe add"])
        self.assertIn("NAME stands for the agent", open_["note"])
        self.assertNotIn("--permission-mode", self.w.suggest_add("/p", "T", branch="b", opts={"tool": "claude"})["aoe add"])

    def test_the_view_is_the_setting_and_a_desk_s_own_from_before_is_only_kept(self):
        self.w.store.data["view"] = "acp"
        self.w.store.data["cap"] = {"n": 2, "line": "", "at": "t"}
        self.w.store.save()
        self.assertEqual(Store(self.w.store.path).data["view"], "acp")  # for a return to the version before
        self.w.read_settings()
        self.assertEqual(self.w.view(), "terminal")
        self.assertNotIn("--agent", self.w.suggest_add("/p", "T")["aoe add"])
        self.values = {"orchestrator_acp": True}
        self.w.read_settings()
        self.assertEqual(self.w.view(), "acp")
        self.assertIn("--agent", self.w.suggest_add("/p", "T")["aoe add"])

    def test_a_view_change_replaces_only_an_idle_orchestrator(self):
        self.w.read_settings()
        self.w.orch.refresh()
        self.w.handle("session.status.changed", {"session_id": "O1", "to": "Running"})
        self.values = {"orchestrator_acp": True}
        self.w.handle("plugin.settings.changed", {"revision": 2, "changed_keys": ["orchestrator_acp"]})
        self.assertEqual(len(self.spawned), 1)  # it is working: the change waits
        self.w.handle("session.status.changed", {"session_id": "O1", "to": "Idle"})
        self.w.orch.ensure()
        self.assertEqual(len(self.spawned), 2)
        self.assertIn("--agent", self.spawned[1])
        self.assertEqual(self.w.orch_view(), "acp")

    def test_add_argv_default_stays_terminal(self):
        for acp in (None, False, "", "true"):  # only a real true turns it on
            with self.subTest(acp=acp):
                self.values = {"orchestrator_acp": acp}
                self.w.read_settings()
                self.assertEqual(self.w.view(), "terminal")
                self.assertNotIn("--agent", self.w.suggest_add("/p", "T")["aoe add"])
        from desk_core.orchestrator import add_argv
        self.assertEqual(orch_settings({"orchestrator_acp": False}), {})
        for s in ({}, {"acp": True}):
            self.assertFalse({"--terminal-view", "--structured-view"} & set(add_argv(self.w.cfg, s, "/h", "T", "G", False)))

    def test_a_plan_names_the_asked_aoe_by_the_path_that_an_update_keeps(self):
        root = Path(self.tmp.name)
        for d in ("1", "2", "other", "bin", "none"):
            (root / d).mkdir()
        daemon, link = an_aoe(root / "1" / "aoe", "--structured-view", "--terminal-view"), root / "bin" / "aoe"
        an_aoe(root / "other" / "aoe", "--agent <AGENT>")
        link.symlink_to(daemon)
        for path, named in (("other", daemon), ("none", daemon), ("bin", str(link))):  # the link, not the folder of its version
            with self.subTest(path), mock.patch.dict(os.environ, {"PATH": str(root / path)}), \
                    mock.patch("desk_core.config.parent_args", return_value=[daemon, "serve"]):
                self.w.cfg["aoe"] = config.aoe_bin(env={})
                self.assertEqual(shlex.split(self.w.suggest_add("/p", "T")["aoe add"])[:2], [named, "add"])
                self.assertTrue(self.w.view_flags())
        link.unlink()
        link.symlink_to(an_aoe(root / "2" / "aoe", "--agent <AGENT>"))  # updated, and the old version deleted
        os.remove(daemon)
        self.assertFalse(self.w.view_flags())

    def test_the_view_flags_go_to_an_aoe_that_has_them_also_when_it_is_updated_meanwhile(self):
        aoe = Path(self.tmp.name) / "aoe"
        self.w.cfg["aoe"] = an_aoe(aoe, "--structured-view", "--terminal-view", "--agent <AGENT>")
        for acp, view in ((False, "--terminal-view"), (True, "--structured-view")):
            self.values = {"orchestrator_acp": acp}
            self.w.read_settings()
            self.assertIn(view, self.w.orch.argv())
            line = self.w.suggest_add("/p", "T", opts={"tool": "open-code"}, flags=self.w.view_flags())
            self.assertIn(f"{view} --tool open-code", line["aoe add"])  # a second name of opencode, which --agent doesn't know
            self.assertNotIn("NAME", str(self.w.suggest_add("/p", "T", flags=self.w.view_flags())))  # aoe's own default agent
            self.assertNotIn("--agent", [*self.w.orch.argv(), *line["aoe add"].split()])
        before = self.w.orch.runs({"acp": True})
        an_aoe(aoe, "--agent <AGENT>")
        self.assertIn("--agent", self.w.orch.argv())
        self.assertIn("--agent codex --tool codex", self.w.suggest_add("/p", "T", opts={"tool": "codex"})["aoe add"])
        self.assertEqual(self.w.orch.runs({"acp": True}), before)  # no orchestrator is replaced for it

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
        self.w.handle("plugin.settings.changed", {"revision": 3, "changed_keys": ["orchestrator_model"]})
        self.values["orchestrator_dir"] = "/h"  # a setting the desk no longer has
        self.w.handle("plugin.settings.changed", {"revision": 4, "changed_keys": ["orchestrator_dir"]})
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

    def test_per_desk_overrides_resolve_over_global_settings(self):
        from desk_core.config import orch_effective, orch_overrides
        glob = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big", "orchestrator_acp": True}
        self.assertEqual(orch_effective(glob, {}), {"agent": "omp", "model": "omp-big", "acp": True})
        self.assertEqual(orch_effective(glob, {"agent": "pi", "model": "aoe-free"}), {"agent": "pi", "model": "aoe-free", "acp": True})
        self.assertEqual(orch_effective(glob, {"agent": "pi"}), {"agent": "pi", "acp": True})
        self.assertEqual(orch_effective(glob, {"model": "small"}), {"agent": "omp", "model": "small", "acp": True})
        self.assertEqual(orch_effective({}, {"agent": "pi"}), {"agent": "pi"})
        self.assertEqual(orch_overrides({"agent": " pi ", "model": " ", "other": "x"}), {"agent": "pi"})

    def test_a_per_desk_override_is_stored_used_and_cleared(self):
        self.values = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big"}
        self.w.read_settings()
        self.w.orch.refresh()
        first = self.spawned[0]
        self.assertEqual(first[first.index("--tool") + 1], "omp")
        self.w.orch.host_status = "Idle"
        self.w.handle("orch.set", {"origin": "dashboard", "agent": " pi ", "model": " aoe-free "})
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi", "model": "aoe-free"})
        self.assertEqual(self.w.orch_session_settings(), {"agent": "pi", "model": "aoe-free"})
        second = self.spawned[1]
        self.assertEqual(second[second.index("--tool") + 1], "pi")
        self.assertIn("--model aoe-free", second)
        self.w.orch.host_status = "Idle"
        self.w.handle("orch.set", {"origin": "dashboard", "agent": "", "model": ""})
        self.assertEqual(self.w.store.data["orchestrator"], {})
        self.assertEqual(self.w.orch_session_settings(), {"agent": "omp", "model": "omp-big"})

    def test_a_desk_agent_does_not_inherit_the_global_model(self):
        self.values = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big"}
        self.w.read_settings()
        self.w.orch.refresh()
        self.w.orch.host_status = "Idle"
        self.w.handle("orch.set", {"origin": "dashboard", "agent": "pi"})
        self.assertEqual(self.w.orch_session_settings(), {"agent": "pi"})
        argv = self.spawned[1]
        self.assertEqual(argv[argv.index("--tool") + 1], "pi")
        self.assertNotIn("--model", argv)

    def test_a_global_change_leaves_a_desk_that_overrides_it_alone(self):
        self.values = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big"}
        self.w.read_settings()
        self.w.orch.refresh()
        self.w.orch.host_status = "Idle"
        self.w.handle("orch.set", {"origin": "dashboard", "agent": "pi", "model": "aoe-free"})
        self.assertEqual(len(self.spawned), 2)
        self.w.orch.host_status = "Idle"
        self.values.update({"orchestrator_agent": "codex", "orchestrator_model": "gpt-5"})
        pages = lambda: [page_of(p["payload"]) for m, p in self.calls
                         if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "desks")]
        before = len(pages())
        self.w.handle("plugin.settings.changed", {"revision": 2, "changed_keys": ["orchestrator_agent", "orchestrator_model"]})
        self.assertEqual(len(self.spawned), 2)
        self.assertEqual(self.w.orch_session_settings(), {"agent": "pi", "model": "aoe-free"})
        self.assertGreater(len(pages()), before)
        page = pages()[-1]
        self.assertEqual(page["ctx"]["orchSession"]["global"], {"agent": "codex", "model": "gpt-5"})
        self.assertEqual(page["ctx"]["orchSession"]["now"], {"agent": "pi", "model": "aoe-free"})

    def test_orch_set_refuses_a_non_dashboard_click_and_bad_values(self):
        self.w.handle("orch.set", {"origin": "token", "agent": "pi", "model": "aoe-free"})
        self.assertEqual(self.w.store.data["orchestrator"], {})
        for bad in ({"model": "two words"}, {"agent": "a\tb"}, {"agent": "-x"}, {"model": "-x"}, {"agent": "x" * 81}, {"agent": 5}):
            with self.subTest(bad=bad):
                self.w.msgs.clear()
                self.w.handle("orch.set", {"origin": "dashboard", **bad})
                self.assertEqual(self.w.store.data["orchestrator"], {})
                self.assertIn("orch", self.w.msgs)
        self.w.handle("orch.set", {"origin": "dashboard", "agent": " my pi "})  # a custom agent of aoe can have a space
        argv = self.w.orch.argv()
        self.assertEqual((self.w.store.data["orchestrator"], argv[argv.index("--tool") + 1]), ({"agent": "my pi"}, "my pi"))
        self.w.handle("orch.set", {"origin": "dashboard", "agent": "pi"})
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi"})
        self.assertNotIn("orch", self.w.msgs)
        self.w.msgs.clear()
        self.w.handle("orch.set", {"origin": "dashboard", "model": "fast", "base": {"agent": ""}})
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi"})
        self.assertIn("changed since you saw", self.w.msgs["orch"][0])
        self.w.msgs.clear()
        self.w.handle("orch.set", {"origin": "dashboard", "model": "fast", "base": {"agent": "pi"}})
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi", "model": "fast"})
        self.assertNotIn("orch", self.w.msgs)

    def test_a_save_while_aoe_is_creating_archives_the_older_launch_and_starts_the_saved_target(self):
        self.values = {"orchestrator_agent": "omp"}
        self.w.read_settings()
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append((argv, done))
        self.w.orch.refresh()
        ((argv, done),) = pending
        self.assertEqual(argv[argv.index("--tool") + 1], "omp")
        self.w.handle("orch.set", {"origin": "dashboard", "agent": "pi", "model": "aoe-free", "base": {}})
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi", "model": "aoe-free"})
        self.assertEqual(len(pending), 1)
        def spawn(a, d):
            self.spawned.append(a)
            d(*((0, "ID: O2", "") if "add" in a else (0, "", "")))
        self.w.orch.spawn = spawn
        done(0, "ID: O1", "")
        o = self.w.store.data["orch"]
        self.assertEqual((o["session"], o["settings"], o["old"]), ("O2", {"agent": "pi", "model": "aoe-free"}, []))
        self.assertEqual(self.spawned[0][-3:], ["session", "archive", "O1"])
        self.assertEqual(self.spawned[1][self.spawned[1].index("--tool") + 1], "pi")
        self.assertEqual([p["session_id"] for m, p in self.calls if m == "sessions.message.send"], ["O2"])

    def test_payload_reports_the_running_session_and_the_saved_target(self):
        self.values = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big"}
        self.w.read_settings()
        self.w.store.data["orchestrator"] = {"agent": "pi", "model": "aoe-free"}
        self.w.store.data["orch"].update({"session": "O1", "settings": {"agent": "omp", "model": "omp-big"}})
        got = self.w.payload(60_000)["ctx"]["orchSession"]
        self.assertEqual(got, {"own": {"agent": "pi", "model": "aoe-free"},
                               "global": {"agent": "omp", "model": "omp-big"},
                               "running": True,
                               "now": {"agent": "omp", "model": "omp-big"},
                               "target": {"agent": "pi", "model": "aoe-free"}})
        self.w.store.data["orch"].update({"session": None, "settings": {}})
        got = self.w.payload(60_000)["ctx"]["orchSession"]
        self.assertFalse(got["running"])
        self.assertIsNone(got["now"])
        self.assertEqual(got["target"], {"agent": "pi", "model": "aoe-free"})


class AoeDir(unittest.TestCase):
    def test_it_is_the_folder_aoe_started_the_worker_from(self):
        xdg, old = ".config/agent-of-empires", ".agent-of-empires"
        for name, uses, full, empty in (("only XDG, as on Linux", xdg, [], []), ("only the old one", old, [], []),
                                        ("an empty XDG one beside it", old, [], [xdg]),
                                        ("both full, XDG chosen", xdg, [old], []), ("both full, the old one kept", old, [xdg], [])):
            with self.subTest(name), tempfile.TemporaryDirectory() as home:
                for d in (uses, *full, *empty):
                    (Path(home) / d).mkdir(parents=True)
                for d in (uses, *full):
                    (Path(home) / d / "config.toml").touch()
                plugin = Path(home) / uses / "plugins" / "agent-of-empires.desks"
                shutil.copytree(ROOT / "desk_core", plugin / "desk_core", ignore=shutil.ignore_patterns("__pycache__"))
                env = {**{k: v for k, v in os.environ.items() if k != "DESK_AOE_DIR"}, "HOME": home,
                       "XDG_CONFIG_HOME": f"{home}/.config", "PYTHONPATH": str(plugin)}
                got = subprocess.run([sys.executable, "-P", "-s", "-c", "from desk_core.config import aoe_app_dir as d; print(d())"],
                                     cwd=plugin, env=env, capture_output=True, text=True, timeout=20)
                self.assertEqual(got.stdout.strip(), str(Path(home) / uses), got.stderr)


if __name__ == "__main__":
    unittest.main()
