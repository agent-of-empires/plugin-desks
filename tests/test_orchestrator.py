"""The orchestrator as a terminal session: the desk creates it with the aoe CLI, types one-line
messages into it, keeps the events it reads with desk.events, and replaces it when it fails,
goes, or its settings change."""
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from desks.build import DESK
from desk_core import commands
from desk_core import orchestrator as O
from desk_core.config import Config, orch_settings
from desk_core.rpc import HostError
from desk_core.store import Store
from desk_core.worker import Worker
from tests.helpers import FakeGh, REPO, an_aoe, aoe_add

T0 = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t

    def tick(self, **kw):
        self.t += timedelta(**kw)


class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": REPO, "maintainer": "alice", "profile": "work", "desk_instructions": "Test desk rules."})
        self.w.cfg["aoe"] = "/no/such/aoe"
        self.w.last_refresh = time.time()
        self.calls, self.spawned, self.refuse = [], [], {}
        self.create = (0, "Created\n  ID: O1\n", "")

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "sessions.message.send" and self.refuse:
                raise HostError({"message": self.refuse["message"], "data": {"kind": self.refuse["kind"]}})
            if m == "sessions.list":
                return {"sessions": [{"id": self.o["session"], "status": "Idle"}] if self.o["session"] else []}
            return {}
        self.w.call = call
        self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(*aoe_add(argv, self.create)))
        self.w.run_aoe = lambda args, timeout=60: (0, '{"status": "running"}', "")  # its pane shows no prompt
        self.w.orch = self.w.make_orch()
        self.w.orch.claude_projects = Path(self.tmp.name) / "claude-projects"  # never the real ~/.claude
        self.clock = self.w.orch.clock = Clock()
        self.w.projects_read = True
        self.o = self.w.store.data["orch"]

    def sent(self):
        return [p["message"] for m, p in self.calls if m == "sessions.message.send"]

    def status(self, to):
        self.w.handle("session.status.changed", {"session_id": self.o["session"], "to": to})

    def started(self):
        """A session created, briefed and idle."""
        self.w.orch.refresh()
        self.status("Idle")
        self.calls.clear()


class SetUp(Desk):
    def test_a_desk_with_no_instructions_is_set_up_with_the_maintainer_first(self):
        self.w.store.data["instructions"] = None
        self.w.cfg["desk_instructions"] = ""
        self.w.orch.refresh()
        (first,) = self.sent()
        self.assertIn("the desk is not set up yet", first)
        text = O.brief_text(self.w.cfg, DESK, "")
        self.assertIn("ask these plain questions one at a time", text)
        self.assertIn("Once they agree, and only then", text)
        self.assertNotIn("How the desk works", text)
        for name, said in (("build.card.put", {"body": "x"}), ("build.session.plan", {"repo": REPO})):
            self.assertIn("not set up yet", commands.run(self.w, name, {"key": "w1", **said})["error"])
        # the instructions saved: the full brief goes out once its turn ends
        self.status("Idle")
        self.calls.clear()
        commands.run(self.w, "build.instructions.put", {"text": "## What to watch\n- acme/widgets", "why": "Set up"})
        self.w.orch.nudge()
        (brief,) = self.sent()
        self.assertEqual(brief, "You are the build desk orchestrator. Run aoe -p work plugin call "
                                "agent-of-empires.desks build.brief --params '{}' and follow it.")

    def test_a_desk_with_instructions_gets_the_full_brief(self):
        self.w.orch.refresh()
        (first,) = self.sent()
        self.assertNotIn("not set up", first)
        text = O.brief_text(self.w.cfg, DESK, "")
        self.assertIn("How the desk works", text)
        self.assertIn("Test desk rules.", text)
        self.assertNotIn("ask these plain questions", text)

    def test_the_brief_leaves_card_text_and_style_to_the_orchestrator(self):
        text = O.brief_text(self.w.cfg, DESK, "")
        self.assertIn("Code attaches no meaning to an option or a button", text)
        self.assertIn("the maintainer's own words (\"text\", verbatim)", text)
        for gone in ("footer", "_Note:", "hon" + "estly", "exa" + "ctly", "{P}", "{p}", "{{"):
            self.assertNotIn(gone, text, gone)

    def test_both_briefs_send_missing_features_to_the_plugins_issues_and_post_nothing(self):
        url = "https://github.com/agent-of-empires/plugin-desks/issues"
        full = O.brief_text(self.w.cfg, DESK, "")
        self.w.cfg["desk_instructions"] = ""
        setup = O.brief_text(self.w.cfg, DESK, "")
        self.assertNotIn("How the desk works", setup)
        for text in (full, setup):
            self.assertIn(url, text)
            self.assertIn("a short drafted issue they can paste", text)
            self.assertIn("Never post it yourself", text)


class Create(Desk):
    def test_a_save_that_fails_does_not_keep_the_session_from_starting(self):
        with mock.patch.object(self.w.store, "save", side_effect=OSError(28, "No space left on device")):
            self.w.orch.refresh()
        self.assertEqual((len(self.spawned), self.o["session"], self.w.orch.creating), (1, "O1", False))

    def test_the_default_create_is_a_terminal_claude_in_the_desks_folder(self):
        self.w.orch.refresh()
        (argv,) = self.spawned
        self.assertEqual(argv, ["/no/such/aoe", "-p", "work", "add", self.w.orch.home, "-t", "Build orchestrator", "-g",
                                "Build desk", "--no-sandbox", "--tool", "claude", "--extra-args",
                                "--permission-mode auto", "-l"])
        self.assertEqual((self.o["session"], self.o["gen"], self.o["status"]), ("O1", 1, "thinking"))
        (brief,) = self.sent()
        self.assertEqual(brief, "You are the build desk orchestrator. Run aoe -p work plugin call "
                                "agent-of-empires.desks build.brief --params '{}' and follow it.")
        self.assertTrue(self.o["briefed"])

    def test_another_agent_gets_no_claude_flags(self):
        self.w.settings = {"orchestrator_agent": "codex", "orchestrator_model": "gpt-5"}
        self.assertEqual(self.w.orch.argv()[-6:], ["codex", "--model", "gpt-5", "--extra-args", "--model gpt-5", "-l"])

    def test_the_orchestrator_is_titled_by_its_desk(self):
        self.assertEqual(self.w.orch.title(), "Build orchestrator")

    def test_a_start_that_worked_leaves_no_log_of_the_ones_before(self):
        self.create = (1, "", "Error: no such profile: work")
        self.w.orch.refresh()
        self.assertEqual(len(self.o["log"]), 1)
        self.create = (0, "ID: O2", "")
        self.clock.tick(seconds=61)
        self.w.orch.ensure()
        self.w.orch.seen()  # it ran a desk command
        self.status("Idle")
        self.assertEqual((self.o["session"], self.o["failure"], self.o["log"]), ("O2", None, []))

    def test_a_failed_create_shows_why_and_a_second_blocks_until_retry(self):
        self.create = (1, "", "Error: daemon returned HTTP 400 Bad Request: Unknown tool: claud\n")
        self.w.orch.refresh()
        self.assertEqual((self.o["session"], self.o["status"], self.o["fails"]), (None, "unavailable", 1))
        self.assertEqual(self.o["failure"]["reason"], "The orchestrator's agent is not one that aoe knows.")
        self.w.orch.ensure()  # within the gap: no second try yet
        self.assertEqual(len(self.spawned), 1)
        self.clock.tick(seconds=61)
        self.w.orch.ensure()
        self.assertEqual((len(self.spawned), self.o["status"]), (2, "blocked"))
        self.clock.tick(hours=1)
        self.w.orch.ensure()
        self.assertEqual(len(self.spawned), 2)
        self.create = (0, "ID: O7", "")
        self.assertTrue(self.w.orch.retry())
        self.assertEqual((self.o["session"], self.o["blocked"]), ("O7", None))
        self.assertTrue(self.w.orch.public()["failure"])  # until the session works
        self.w.provider_call("provider.build.brief", {})
        self.status("Idle")
        self.assertIsNone(self.w.orch.public()["failure"])

    def test_a_superseded_numbered_create_spends_its_title_for_the_replacement(self):
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append((argv, done))
        self.w.orch.numbered = True
        self.o["gen"] = 2
        self.w.orch.ensure()
        (argv, done), = pending
        self.assertEqual(argv[argv.index("-t") + 1], "Build orchestrator 3")
        self.w.settings = {"orchestrator_agent": "codex"}
        def spawn(a, d):
            self.spawned.append(a)
            if "add" in a:
                title = a[a.index("-t") + 1]
                if title == "Build orchestrator 3":
                    d(1, "", "Error: a session titled 'Build orchestrator 3' already exists here\n")
                else:
                    d(0, "ID: O2", "")
            else:
                d(0, "", "")
        self.w.orch.spawn = spawn
        done(0, "ID: O1", "")
        self.assertEqual((self.o["session"], self.o["title"], self.o["gen"], self.o["fails"]),
                         ("O2", "Build orchestrator 4", 4, 0))

    def test_a_title_conflict_waits_for_resume_and_then_retries(self):
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append((argv, done))
        self.w.orch.ensure()
        (_, done), = pending
        self.w.store.data["paused"] = "2026-01-01T00:00:00Z"
        def spawn(a, d):
            self.spawned.append(a)
            d(0, "ID: O2", "")
        self.w.orch.spawn = spawn
        done(1, "", "Error: a session titled 'Build orchestrator' already exists here\nTip: use a different title\n")
        self.assertEqual(self.spawned, [])
        self.assertIsNone(self.o["lastCreate"])
        self.w.store.data["paused"] = None
        self.w.orch.ensure()
        self.assertEqual((self.o["session"], self.o["title"]), ("O2", "Build orchestrator 1"))
        self.assertEqual(self.spawned[0][self.spawned[0].index("-t") + 1], "Build orchestrator 1")

    def test_a_failed_archive_of_a_superseded_session_is_retried(self):
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append((argv, done))
        self.w.orch.ensure()
        (_, done), = pending
        self.w.settings = {"orchestrator_agent": "codex"}
        calls = []
        def spawn(a, d):
            calls.append(a)
            if "archive" in a:
                d(1, "", "Error: archive failed")
            elif "add" in a:
                d(0, "ID: O2", "")
            else:
                d(0, "", "")
        self.w.orch.spawn = spawn
        done(0, "ID: O1", "")
        self.assertEqual((self.o["session"], self.o["archiving"]), ("O2", ["O1"]))
        calls.clear()
        self.w.orch.spawn = lambda a, d: (calls.append(a), d(0, "", ""))
        self.w.orch.ensure()
        self.assertEqual(calls, [])
        self.clock.tick(seconds=61)
        self.w.orch.ensure()
        self.assertEqual(calls[0][-3:], ["session", "archive", "O1"])
        self.assertEqual(self.o["archiving"], [])

    def test_a_failed_archive_is_retried_while_the_desk_is_paused_or_blocked(self):
        self.o["archiving"] = ["O1"]
        self.o["blocked"] = {"code": "create_failed", "reason": "x", "at": "2026-12-11T15:00:00Z"}
        self.w.store.data["paused"] = "2026-12-11T14:00:00Z"
        archives = []
        self.w.orch.spawn = lambda argv, done: (archives.append(argv), done(0, "", ""))
        self.w.orch.ensure()
        self.assertEqual(archives[0][-3:], ["session", "archive", "O1"])
        self.assertEqual(self.o["archiving"], [])

    def test_a_settings_change_during_a_send_waits_for_that_turn(self):
        self.w.orch.refresh()
        self.status("Idle")
        self.calls.clear()
        self.spawned.clear()
        self.o.update({"pendingRefresh": True, "nudged": None})
        sent = []

        def call(m, p=None, **kw):
            if m == "sessions.message.send":
                sent.append(p["session_id"])
                self.w.set_orch_settings({"origin": "dashboard", "agent": "pi"})
            return {}

        self.w.orch.call = call
        self.w.orch.nudge()
        self.assertEqual((sent, self.o["session"]), (["O1"], "O1"))
        self.assertEqual([a for a in self.spawned if "add" in a], [])
        self.assertTrue(self.w.orch.assumed)
        self.create = (0, "ID: O2", "")
        self.status("Idle")
        adds = [a for a in self.spawned if "add" in a]
        self.assertEqual(len(adds), 1)
        self.assertEqual(adds[0][adds[0].index("--tool") + 1], "pi")
        self.assertEqual((self.o["session"], self.o["old"]), ("O2", ["O1"]))

    def test_a_title_an_earlier_session_holds_is_numbered_without_a_failure(self):
        answers = [(1, "", "Error: a session titled 'Build orchestrator' already exists here\nTip: use a different title or remove "
                             "the existing session first\n"), (0, "ID: O2", "")]
        self.w.orch.spawn = lambda argv, done: (self.spawned.append(argv), done(*answers.pop(0)))
        self.o["gen"] = 4
        self.w.orch.refresh()
        self.assertEqual([a[a.index("-t") + 1] for a in self.spawned], ["Build orchestrator", "Build orchestrator 5"])
        self.assertEqual((self.o["session"], self.o["title"], self.o["fails"]), ("O2", "Build orchestrator 5", 0))

    def test_nothing_aoe_printed_of_a_failed_create_is_kept_sent_or_logged(self):
        hook = "echo export GH_TOKEN=ghp_FAKE; echo error: open https://login.example/device?code=FAKE >&2; exit 3"
        aoe = (f"preparing\nError: daemon returned HTTP 400 Bad Request: on_create hook failed: Hook command failed with exit code 3: {hook}\n"
               "output:\nexport GH_TOKEN=ghp_FAKE\nerror: open https://login.example/device?code=FAKE\n")  # as aoe 1.31 prints it
        self.w.store.data["instructions"] = None
        for said, why in ((aoe, "An on_create hook of aoe failed."), ("error: ghp_FAKE\nlogin.example\n", "The session could not be created.")):
            self.create = (1, "", said)
            self.clock.tick(seconds=61)
            with mock.patch.object(O, "log") as log:
                self.w.orch.ensure()
            self.assertEqual((self.o["failure"]["reason"], self.w.setup_step()["reason"]), (why, why))
            self.assertIn("aoe logs", self.o["failure"]["hint"])
            seen = json.dumps([self.w.store.data, self.w.payload(60000), self.w.host.desk_row("build"), str(log.mock_calls), str(self.calls)], default=str)
            self.assertNotRegex(seen, "FAKE|login.example")
        # the log on the card has neither the command nor what an agent's pane shows
        self.o.update({"session": "O1", "settings": {"acp": True}})
        self.w.run_aoe = lambda args, timeout=60: (0, "[notice] Authentication required: open https://login.example/device?code=FAKE\n" if "history" in args else "", "")
        self.w.check_stall("O1", orch=True)
        step = self.w.setup_step()
        kept = "\n".join([step["reason"], *step["log"]])
        self.assertRegex(kept, r"(?s)^The orchestrator's agent is signed out\..*An on_create hook of aoe failed.*\(agent_auth\); 3 in a row$")
        self.assertNotRegex(json.dumps(self.w.payload(60000), default=str) + kept, "FAKE|login.example| add |--")
        # nor the reason, when the session stopped on an error with an address
        self.o.update({"status": "idle", "session": "O2", "blocked": None})
        self.w.store.data["orchStall"] = {"session": "O2", "kind": "error", "line": "API Error: 401 open https://login.example/device?code=FAKE", "at": "2026-12-11T15:00:00Z"}
        self.assertEqual(self.w.setup_step()["reason"], "API Error: 401 open …")

    def test_a_start_that_worked_says_how_long_it_took(self):
        self.w.store.data["instructions"], spawn = None, self.w.orch.spawn
        self.w.orch.spawn = lambda argv, done: (self.clock.tick(seconds=18), spawn(argv, done))
        self.w.orch.refresh()
        self.assertEqual((self.w.setup_step()["state"], self.w.setup_step()["took"]), ("ready", 18))

    def test_a_start_that_waited_says_no_time(self):
        def pause():
            for on in (True, False):
                self.w.handle("desk.pause", {"paused": on, "origin": "dashboard"})
                self.clock.tick(minutes=1)

        def prompt():
            self.refuse = {"kind": "agent_folder_not_trusted", "message": "trust?"}
            self.w.orch.nudge()
            self.refuse = {}
        self.w.store.data["instructions"], self.w.refresh = None, lambda force: None
        for wait in (pause, prompt, lambda: self.status("Waiting"), lambda: self.clock.tick(hours=9)):  # the last: the computer slept
            self.refuse = {"kind": "session_not_running", "message": "not yet"}
            self.o.update({"session": None, "lastCreate": None})
            self.w.orch.ensure()
            self.refuse = {}
            wait()
            self.clock.tick(seconds=5)
            self.w.orch.nudge()
            self.assertEqual((self.w.setup_step()["state"], self.w.setup_step().get("took")), ("ready", None))

    def test_a_line_aoe_printed_that_an_older_version_kept_is_gone_after_the_update(self):
        old = {"code": "create_failed", "reason": "Error: on_create hook failed: ghp_FAKE", "hint": "change the Orchestrator session settings", "log": ["ghp_FAKE"]}
        self.o.update({"status": "unavailable", "reason": f"create_failed: {old['reason']}", "fails": 1, "failure": old})
        self.w.orch.forget_output()
        self.assertNotIn("FAKE", json.dumps(self.w.store.data, default=str))
        self.assertEqual(self.w.orch.public()["failure"]["reason"], "The session could not be created.")

    def test_a_sign_in_hint_that_an_older_version_kept_is_the_new_one_after_the_update(self):
        self.o["failure"] = {"code": "agent_auth", "reason": "signed out", "hint": "sign in to the agent (claude auth login), then Retry"}
        self.w.orch.forget_output()
        self.assertEqual(self.w.orch.public()["failure"]["hint"], "sign in to the agent, then Retry")

    def test_output_without_an_id_is_a_failed_create(self):
        self.create = (0, "Created a session\n", "")
        self.w.orch.refresh()
        self.assertEqual(self.o["failure"]["code"], "create_failed")

    def test_a_failed_create_points_to_the_desks_own_agent_and_still_does_after_a_restart(self):
        for own, err, reason, hint in (
                ({"agent": "claud"}, "Unknown tool: claud", "The orchestrator's agent is not one that aoe knows.",
                 "choose another in the Agent field on this desk's page"),
                ({"agent": "pi", "model": "fast"}, "no space left", "The session could not be created.",
                 "run aoe logs -n 50 on the computer that runs aoe to see why, and check Agent and Model on this desk's page"),
                ({"agent": "claude"}, "Unknown tool: claude", "The orchestrator's agent is not one that aoe knows.",
                 "remove the desk and add it again with another agent")):  # not set up yet: its page has no Agent field
            with self.subTest(err=err, own=own):
                self.w.store.data["orchestrator"] = own
                self.w.cfg["desk_instructions"] = "" if own == {"agent": "claude"} else "Watch the releases."
                self.o.update({"lastCreate": None, "blocked": None, "fails": 0})
                self.create = (1, "", f"Error: {err}\n")
                self.w.orch.ensure()
                self.assertEqual((self.o["failure"]["reason"], self.o["failure"]["hint"]), (reason, hint))
                before = (dict(self.o["failure"]), self.o["reason"])
                self.w.orch.forget_output()
                self.assertEqual((self.o["failure"], self.o["reason"]), before)

    def test_no_projects_and_pause_create_nothing(self):
        self.w.no_projects = "No registered projects in this aoe profile"
        self.w.orch.refresh()
        self.assertEqual((self.spawned, self.o["status"]), ([], "no_projects"))
        self.w.no_projects = None
        self.w.store.data["paused"] = "2026-12-11T14:00:00Z"
        self.w.orch.refresh()
        self.assertEqual(self.spawned, [])
        self.w.store.data["paused"] = None
        self.w.orch.refresh()
        self.assertEqual(len(self.spawned), 1)

    def test_no_create_before_the_projects_are_listed(self):
        self.w.projects_read = False
        self.w.orch.ensure()
        self.assertEqual(self.spawned, [])

    def test_only_settings_that_start_another_session_replace_it(self):
        claude = {"orchestrator_agent": "claude", "orchestrator_model": " "}
        same = [({}, claude), (None, claude), (claude, {}), (None, {})]
        other = [({}, {"orchestrator_agent": "codex"}), (None, {"orchestrator_model": "opus"}), ({}, {"orchestrator_acp": True}),
                 ({"orchestrator_model": "opus"}, claude)]
        for want, pairs in (("O1", same), ("O2", other)):
            for old, new in pairs:
                with self.subTest(old=old, new=new):
                    self.o.update({"session": "O1", "settings": old and orch_settings(old)})  # None: from before the settings
                    self.create, self.w.orch.host_status = (0, "ID: O2", ""), "Idle"
                    self.w.settings = new
                    self.w.orch.ensure()
                    self.assertEqual(self.o["session"], want)

    def test_one_started_with_a_mode_or_folder_that_was_a_setting_is_replaced(self):
        for ran, want in (({"mode": "plan"}, "O2"), ({"dir": "/harness"}, "O2"), ({"mode": "auto", "dir": self.w.orch.home}, "O1"),
                          ({"mode": "bypassPermissions"}, "O1")):
            with self.subTest(ran=ran):
                self.o.update({"session": "O1", "settings": ran})
                self.create, self.w.orch.host_status, self.w.settings = (0, "ID: O2", ""), "Idle", {}
                self.w.orch.ensure()
                self.assertEqual(self.o["session"], want)
                self.w.orch.ensure()  # the new one stays
                self.assertEqual(self.o["session"], want)

    def test_acp_setting_replaces_an_idle_orchestrator(self):
        terminal = orch_settings({})
        self.o.update({"session": "O1", "settings": terminal})
        self.create, self.w.orch.host_status = (0, "ID: O2", ""), "Idle"
        self.w.settings = {"orchestrator_acp": False}  # off is the same as never saved
        self.w.orch.ensure()
        self.assertEqual(self.o["session"], "O1")
        self.w.settings = {"orchestrator_acp": True}
        self.w.orch.ensure()
        self.assertEqual((self.o["session"], self.o["settings"]), ("O2", {"acp": True}))
        self.assertIn("--agent", self.w.orch.argv())

    def test_a_create_in_flight_is_not_doubled(self):
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append(done)
        self.w.orch.ensure()
        self.w.orch.ensure()
        self.assertEqual(len(pending), 1)
        pending[0](0, "ID: O1", "")
        self.assertEqual(self.o["session"], "O1")

    def test_a_new_view_retries_a_blocked_create(self):
        self.create = (1, "", "Error: daemon returned HTTP 400 Bad Request: Unknown tool: claud\n")
        self.w.orch.refresh()
        self.clock.tick(seconds=61)
        self.w.orch.ensure()
        self.assertEqual(self.o["status"], "blocked")
        self.assertIn("the plugin's settings", self.o["blocked"]["hint"])
        self.create = (0, "ID: O7", "")
        self.w.call = lambda m, p=None, **kw: {"value": True} if m == "config.get" else {}
        self.w.settings_changed({"changed_keys": ["orchestrator_acp"]})
        self.assertEqual((self.o["session"], self.o["blocked"], self.o["settings"]), ("O7", None, {"acp": True}))

    def test_a_setting_changed_while_a_create_runs_archives_it_and_starts_the_new_target(self):
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append((argv, done))
        self.w.orch.ensure()
        self.w.settings = {"orchestrator_agent": "codex"}  # flips after the argv was built
        (argv, done), = pending
        self.assertEqual(argv[argv.index("--tool") + 1], "claude")
        def spawn(a, d):
            self.spawned.append(a)
            d(*((0, "ID: O2", "") if "add" in a else (0, "", "")))
        self.w.orch.spawn = spawn
        done(0, "ID: O1", "")
        self.assertEqual((self.o["session"], self.o["settings"], self.o["old"]), ("O2", {"agent": "codex"}, []))
        self.assertEqual(self.spawned[0][-3:], ["session", "archive", "O1"])
        self.assertEqual(self.spawned[1][self.spawned[1].index("--tool") + 1], "codex")
        self.assertEqual([p["session_id"] for m, p in self.calls if m == "sessions.message.send"], ["O2"])

    def test_a_failed_create_from_superseded_settings_does_not_count_or_wait(self):
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append((argv, done))
        self.o["fails"] = 2
        self.w.orch.ensure()
        self.w.settings = {"orchestrator_agent": "codex"}
        (_, done), = pending
        def spawn(a, d):
            self.spawned.append(a)
            d(*((0, "ID: O2", "") if "add" in a else (0, "", "")))
        self.w.orch.spawn = spawn
        done(1, "", "Error: unknown tool")
        self.assertEqual((self.o["session"], self.o["settings"], self.o["fails"], self.o["blocked"]), ("O2", {"agent": "codex"}, 2, None))
        self.assertIsNone(self.o["failure"])


class ClaudeProjects(Desk):
    def test_it_follows_CLAUDE_CONFIG_DIR_when_set(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/cfg/claude"}):
            self.assertEqual(self.w.make_orch().claude_projects, Path("/cfg/claude/projects"))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual(self.w.make_orch().claude_projects, Path.home() / ".claude" / "projects")


class MigrateHome(Desk):
    """A desk from before 0.8.0 has the folder `orchestrator`: it is renamed, with Claude's memory, when a session is created."""
    def setUp(self):
        super().setUp()
        self.data, self.projects = Path(self.tmp.name).resolve(), self.w.orch.claude_projects  # resolved: Claude keys its memory by it
        self.old, self.new = self.data / "orchestrator", self.data / O.folder_name(DESK)
        self.old.mkdir()
        self.memory = self.projects / O.mangle(self.old)
        self.memory.mkdir(parents=True)
        (self.memory / "note.md").write_text("remembered")
        self.o["home"], self.w.orch.home = "orchestrator", str(self.old)

    def kept(self):
        self.assertEqual((self.o["home"], self.old.is_dir(), self.new.exists(), (self.memory / "note.md").is_file()),
                         ("orchestrator", True, False, True))

    def test_the_folder_and_its_memory_move_when_a_session_is_created(self):
        self.w.orch.refresh()
        self.assertEqual((self.o["home"], self.old.is_symlink(), self.new.is_dir()), (O.folder_name(DESK), True, True))
        self.assertEqual((self.projects / O.mangle(self.new) / "note.md").read_text(), "remembered")
        self.assertFalse(self.memory.exists())
        self.assertIn(str(self.new), self.spawned[0])
        self.assertEqual(json.loads(self.w.store.path.read_text())["orch"]["home"], O.folder_name(DESK))

    def test_the_mangled_name_keeps_letters_and_digits_only(self):
        self.assertEqual(O.mangle("/a/b_c.d e-f9"), "-a-b-c-d-e-f9")

    def test_a_symlink_at_the_old_path_keeps_an_old_session_working(self):
        self.w.orch.refresh()
        self.assertTrue(self.old.is_symlink())
        self.assertEqual((os.readlink(self.old), self.old.resolve()), (self.new.name, self.new.resolve()))
        self.assertEqual(self.o["home"], O.folder_name(DESK))

    def test_a_symlink_that_can_not_be_made_is_logged_and_the_rename_stands(self):
        with mock.patch.object(Path, "symlink_to", side_effect=OSError("denied")), mock.patch.object(O, "log") as log:
            self.w.orch.refresh()
        self.assertTrue([c for c in log.call_args_list if "no link left" in c.args[0]])
        self.assertEqual((self.o["home"], self.old.exists(), self.new.is_dir(), self.o["session"]), (O.folder_name(DESK), False, True, "O1"))
        self.assertTrue([n for n in self.o["notes"] if "may not find its folder" in n])

    def test_a_symlinked_data_dir_moves_the_memory_Claude_keyed_by_the_resolved_path(self):
        real = self.data / "real"
        real.mkdir()
        (self.old).rename(real / "orchestrator")
        shutil.rmtree(self.memory)
        link = self.data / "link"
        link.symlink_to(real, target_is_directory=True)
        keyed = self.projects / O.mangle(real.resolve() / "orchestrator")
        keyed.mkdir(parents=True)
        (keyed / "note.md").write_text("remembered")
        self.w.orch.home = str(link / "orchestrator")
        self.w.orch.refresh()
        self.assertEqual(self.o["home"], O.folder_name(DESK))
        self.assertEqual((self.projects / O.mangle(real.resolve() / O.folder_name(DESK)) / "note.md").read_text(), "remembered")
        self.assertFalse(keyed.exists())

    def test_a_symlinked_data_dir_falls_back_to_the_unresolved_memory(self):
        real = self.data / "real"
        real.mkdir()
        (self.old).rename(real / "orchestrator")
        link = self.data / "link"
        link.symlink_to(real, target_is_directory=True)
        unresolved = self.projects / O.mangle(link / "orchestrator")
        self.memory.rename(unresolved)
        self.w.orch.home = str(link / "orchestrator")
        self.w.orch.refresh()
        self.assertEqual((self.projects / O.mangle(real.resolve() / O.folder_name(DESK)) / "note.md").read_text(), "remembered")
        self.assertFalse(unresolved.exists())

    def test_a_folder_with_no_memory_moves_alone(self):
        (self.memory / "note.md").unlink()
        self.memory.rmdir()
        self.w.orch.refresh()
        self.assertEqual((self.o["home"], self.new.is_dir()), (O.folder_name(DESK), True))

    def test_nothing_moves_when_the_target_exists(self):
        self.new.mkdir()
        self.w.orch.refresh()
        self.assertEqual((self.o["home"], self.old.is_dir(), (self.memory / "note.md").is_file()), ("orchestrator", True, True))
        self.assertIn(str(self.old), self.spawned[0])

    def test_nothing_moves_when_the_target_memory_exists(self):
        (self.projects / O.mangle(self.new)).mkdir()
        with mock.patch.object(O, "log") as log:
            self.w.orch.refresh()
        self.kept()
        self.assertTrue([c for c in log.call_args_list if "exists already" in c.args[0]])
        self.assertIn(str(self.old), self.spawned[0])

    def test_the_link_is_made_even_when_the_save_fails(self):
        with mock.patch.object(self.w.orch, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.w.orch.refresh()
        self.assertEqual((self.old.is_symlink(), self.old.resolve(), os.readlink(self.old)), (True, self.new.resolve(), self.new.name))

    def test_a_folder_named_after_the_desk_is_left_alone(self):
        self.o["home"], self.w.orch.home = O.folder_name(DESK), str(self.new)
        self.new.mkdir()
        self.w.orch.refresh()
        self.assertEqual((self.o["home"], self.old.is_dir(), (self.memory / "note.md").is_file()), (O.folder_name(DESK), True, True))

    def test_a_failed_rename_keeps_the_old_home_and_creates_the_session_there(self):
        with mock.patch.object(Path, "rename", side_effect=OSError("denied")):
            self.w.orch.refresh()
        self.kept()
        self.assertEqual(self.o["session"], "O1")
        self.assertIn(str(self.old), self.spawned[0])

    def test_nothing_moves_while_a_retired_session_is_not_yet_removed(self):
        self.o["session"] = "S0"  # a session still using the old folder
        self.w.orch.retire("replaced")
        self.w.orch.refresh()  # creates the next one in the same pass
        self.assertEqual((self.o["old"], self.o["session"]), (["S0"], "O1"))
        self.kept()
        self.o["session"], self.o["old"] = None, []  # the maintainer removed the old session; the new one is gone too
        self.w.orch.refresh()
        self.assertEqual((self.o["home"], self.old.is_symlink(), self.new.is_dir()), (O.folder_name(DESK), True, True))

    def test_a_folder_that_can_not_be_put_back_is_logged_and_its_new_path_kept(self):
        real = Path.rename

        def rename(path, target):
            if path in (self.memory, self.new):
                raise OSError("denied")
            return real(path, target)
        with mock.patch.object(Path, "rename", autospec=True, side_effect=rename), \
                mock.patch.object(O, "log") as log:
            self.w.orch.refresh()
        self.assertTrue([c for c in log.call_args_list if "not kept" in c.args[0]])
        self.assertEqual((self.o["home"], self.new.is_dir(), self.old.is_symlink() and self.old.resolve() == self.new.resolve()),
                         (O.folder_name(DESK), True, True))
        self.assertIn(str(self.new), self.spawned[0])

    def test_a_memory_probe_that_fails_leaves_the_folder_where_it_was(self):
        real = Path.is_dir

        def is_dir(path):
            if path == self.memory:
                raise PermissionError("denied")
            return real(path)
        with mock.patch.object(Path, "is_dir", autospec=True, side_effect=is_dir):
            self.w.orch.refresh()
        self.kept()
        self.assertEqual(self.o["session"], "O1")

    def test_a_failed_memory_move_puts_the_folder_back(self):
        real = Path.rename

        def rename(path, target):
            if path == self.memory:
                raise OSError("denied")
            return real(path, target)
        with mock.patch.object(Path, "rename", autospec=True, side_effect=rename):
            self.w.orch.refresh()
        self.kept()
        self.assertEqual(self.o["session"], "O1")


class WhileAoeAdds(Desk):
    """What happens to the new session while `aoe add` runs, or beside a read of the sessions."""

    def setUp(self):
        super().setUp()
        self.ends = []
        self.w.orch.spawn = lambda argv, done: self.ends.append(done)  # it keeps the callable it was made with

    def status_of(self, sid, to):
        self.w.handle("session.status.changed", {"session_id": sid, "to": to})

    def added(self):
        self.w.handle("__spawned__", {"done": self.ends[0], "res": self.create})

    def test_an_idle_that_came_before_the_id_briefs_a_structured_session(self):
        self.w.settings = {"orchestrator_acp": True}
        self.w.orch.sleep = lambda s: None
        self.w.run_aoe = lambda args, timeout=60: (
            0, '{"seq": 1, "CurrentModeChanged": {"current_mode_id": "auto"}}' if "history" in args else "", "")
        self.w.orch.refresh()
        self.status_of("O1", "Idle")
        self.added()
        self.assertEqual((self.o["modeSet"], self.o["briefed"], len(self.sent())), (True, True, 1))
        self.assertEqual(self.w.early, {})

    def test_a_session_added_while_the_sessions_are_listed_is_not_taken_for_gone(self):
        self.w.orch.refresh()
        call = self.w.call

        def listing(m, p=None, **kw):
            if m == "sessions.list":
                self.added()
                return {"sessions": []}
            return call(m, p, **kw)
        self.w.call = listing
        self.w.sync_sessions()
        self.assertEqual(self.o["session"], "O1")


class Mode(Desk):
    """A structured claude orchestrator: aoe starts it in its own mode, so the desk sets auto and reads the history."""
    def setUp(self):
        super().setUp()
        self.aoe_calls, self.history = [], ""
        self.w.settings = {"orchestrator_acp": True}
        self.w.orch.sleep = lambda s: None

        def run(args, timeout=60):
            self.aoe_calls.append(list(args))
            return 0, self.history if "history" in args else "", ""
        self.w.run_aoe = run

    def idle(self):
        self.w.orch.refresh()
        self.status("Idle")

    def test_auto_in_the_history_after_set_option_keeps_the_session(self):
        self.history = ('{"seq": 1, "ConfigOptionsUpdated": {"config_options": [{"id": "mode", "current_value": "bypassPermissions"}]}}\n'
                        'not json\n{"seq": 2, "CurrentModeChanged": {"current_mode_id": "auto"}}\n')
        self.idle()
        self.assertEqual(self.aoe_calls[0], ["-p", "work", "acp", "set-option", "O1", "mode", "auto", "--no-autostart"])
        self.assertEqual((self.o["session"], self.o["failure"], self.o["fails"]), ("O1", None, 0))
        self.assertTrue(self.o["briefed"])
        self.status("Running")
        self.status("Idle")  # asked once only
        self.assertEqual(len([a for a in self.aoe_calls if "set-option" in a]), 1)

    def test_a_fresh_session_with_only_its_startup_frames_is_idle_so_it_is_set_to_auto_and_briefed(self):
        startup = [{"ConfigOptionsUpdated": {"config_options": []}}, {"ModesAvailable": {}}, {"AvailableCommandsUpdated": {}},
                   {"CurrentModeChanged": {"current_mode_id": "auto"}}]
        self.history = "\n".join(json.dumps({"seq": i + 1, "event": e}) for i, e in enumerate(startup))
        self.w.run_aoe = lambda args, timeout=60: (0, '{"highest_seq": 4}' if "status" in args else self.history if "history" in args else "", "")
        self.w.orch.refresh()
        self.assertEqual((self.o["session"], self.o["modeSet"], self.sent()), ("O1", False, []))
        self.w.sync_sessions()  # no Stopped frame in it, and no session.status.changed reached the desk: the sync reads the history
        self.assertEqual((self.o["modeSet"], self.o["briefed"], len(self.sent())), (True, True, 1))

    def test_a_fresh_session_with_a_long_startup_is_read_from_its_first_frame(self):
        startup = [{"ConfigOptionsUpdated": {"config_options": []}}, {"ModesAvailable": {}}] + [{"AvailableCommandsUpdated": {}}] * 97 + [{"CurrentModeChanged": {"current_mode_id": "auto"}}]
        self.history = "\n".join(json.dumps({"seq": i + 1, "event": e}) for i, e in enumerate(startup))

        def run(args, timeout=60):
            self.aoe_calls.append(list(args))
            return 0, '{"highest_seq": 100}' if "status" in args else self.history if "history" in args else "", ""
        self.w.run_aoe = run
        self.w.orch.refresh()
        self.w.sync_sessions()
        first = next(a for a in self.aoe_calls if "--since" in a)
        self.assertEqual(first[first.index("--since") + 1], "0")  # not 40, the last 60 frames
        self.assertEqual((self.o["modeSet"], self.o["briefed"], len(self.sent())), (True, True, 1))
        self.assertTrue([a for a in self.aoe_calls if "set-option" in a and "auto" in a])

    def test_a_history_that_grows_between_the_two_idle_reads_is_unknown_so_nothing_is_set_or_briefed(self):
        startup = [{"ConfigOptionsUpdated": {"config_options": []}}, {"ModesAvailable": {}},
                   {"CurrentModeChanged": {"current_mode_id": "bypassPermissions"}}]
        self.history = "\n".join(json.dumps({"seq": i + 1, "event": e}) for i, e in enumerate(startup))
        seqs = iter(range(4, 100))
        self.w.run_aoe = lambda args, timeout=60: (0, f'{{"highest_seq": {next(seqs)}}}' if "status" in args else self.history if "history" in args else "", "")
        self.w.orch.refresh()
        self.w.sync_sessions()
        self.assertEqual((self.o["session"], self.o["modeSet"], self.o["briefed"], self.sent()), ("O1", False, False, []))

    def test_a_history_read_while_another_session_takes_its_place_says_nothing_of_that_one(self):
        startup = [{"ConfigOptionsUpdated": {"config_options": []}}, {"CurrentModeChanged": {"current_mode_id": "auto"}}]
        self.history = "\n".join(json.dumps({"seq": i + 1, "event": e}) for i, e in enumerate(startup))
        self.w.orch.refresh()
        for nth in (1, 2):  # an Idle counts once a second read repeats it
            with self.subTest(nth):
                self.o["session"], reads = "O1", []

                def run(args, timeout=60):
                    if "history" in args:
                        reads.append(args)
                        if len(reads) == nth:
                            self.o["session"] = "N1"
                    return 0, '{"highest_seq": 2}' if "status" in args else self.history if "history" in args else "", ""
                self.w.run_aoe = run
                self.w.sync_sessions()
                self.assertEqual((self.o["session"], self.w.orch.host_status, self.o["modeSet"], self.sent()), ("N1", None, False, []))

    def test_the_view_is_the_one_aoe_opened_not_the_one_asked_for(self):
        self.w.settings = {}  # the terminal; but structured is aoe's own default view
        self.create = (0, "✓ Added session: Build orchestrator\n  ID:      O1\nStructured session lifecycle is managed by the Daemon.\n", "")
        self.history = '{"seq": 2, "CurrentModeChanged": {"current_mode_id": "auto"}}\n'
        self.w.orch.refresh()
        self.assertNotIn("--agent", self.spawned[0])
        self.assertEqual((self.w.orch_view(), self.o["modeSet"], self.sent()), ("acp", False, []))
        self.status("Idle")
        self.assertEqual((self.o["modeSet"], self.o["briefed"]), (True, True))
        self.assertIn("set-option", self.aoe_calls[0])
        self.assertFalse([a for a in self.aoe_calls if "capture" in a])  # it has no pane
        self.o["session"] = "O2"  # made in the terminal by a version before, which leaves "acp" as it is
        self.assertEqual(self.w.orch_view(), "terminal")
        self.o["settings"] = {"acp": True}  # and there in the structured view
        self.assertEqual(self.w.orch_view(), "acp")

    def test_one_asked_for_in_the_structured_view_is_in_the_terminal_when_aoe_opened_that(self):
        self.w.settings = {"orchestrator_acp": True}
        out = "  ID:      O1\n(session started without local attachment)\n"  # aoe 1.32.0 without the ACP adapter warns on stderr
        for flags, view, seen in ((("--structured-view", "--terminal-view"), "--structured-view", "terminal"), ((), "--agent", "acp")):
            with self.subTest(view):  # with --agent aoe does it or fails: no wording counts
                self.w.cfg["aoe"] = an_aoe(Path(self.tmp.name) / "aoe", *flags)
                self.o["session"] = self.o["lastCreate"] = None
                self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(0, out, ""))
                self.w.orch.spawn = self.w.spawn
                self.w.orch.refresh()
                self.assertIn(view, self.spawned[-1])
                self.assertEqual((self.w.orch_view(), self.o["modeSet"]), (seen, seen == "terminal"))
                self.assertIn("--permission-mode auto", self.spawned[-1])  # for the terminal, if it is that

    def test_the_hint_names_the_setting_that_put_it_in_the_structured_view(self):
        for settings, named in (({}, "acp.structured_view_agents in aoe's settings"), ({"orchestrator_acp": True}, "turn off the ACP view")):
            with self.subTest(settings):
                self.setUp()
                self.w.settings = settings
                self.create = (0, "ID: O1\nStructured session lifecycle is managed by the Daemon.\n", "")
                self.history = '{"seq": 2, "CurrentModeChanged": {"current_mode_id": "default"}}\n'
                self.idle()
                self.assertEqual(self.o["failure"]["code"], "mode_not_auto")
                self.assertIn(named, self.o["failure"]["hint"])

    def test_a_late_startup_frame_that_takes_the_mode_back_is_set_to_auto_again(self):
        frame = lambda mode: json.dumps({"seq": 1, "event": {"CurrentModeChanged": {"current_mode_id": mode}}})
        reads = iter([frame("auto"), frame("bypassPermissions"), frame("auto"), frame("auto")])

        def run(args, timeout=60):
            self.aoe_calls.append(list(args))
            return 0, next(reads) if "history" in args and "--role" not in args else "", ""  # not the stall notice's history
        self.w.run_aoe = run
        self.idle()
        self.assertEqual(len([a for a in self.aoe_calls if "set-option" in a]), 2)
        self.assertEqual((self.o["session"], self.o["modeSet"], self.o["failure"], self.o["briefed"]), ("O1", True, None, True))

    def test_a_session_retired_by_the_last_reapply_is_not_failed_again(self):
        frame = lambda mode: json.dumps({"seq": 1, "event": {"CurrentModeChanged": {"current_mode_id": mode}}})
        reads = iter([frame("auto"), frame("bypassPermissions"), frame("auto"), frame("bypassPermissions")])
        sets = []

        def run(args, timeout=60):
            self.aoe_calls.append(list(args))
            if "set-option" in args:
                sets.append(args)
                if len(sets) == 3:  # the last reapply: an Error event retires the session while the lock is free
                    self.o["session"] = None
            return 0, next(reads) if "history" in args and "--role" not in args else "", ""
        self.w.run_aoe = run
        self.idle()
        self.assertEqual((len(sets), self.o["failure"], self.o["fails"]), (3, None, 0))

    def test_a_mode_that_is_not_auto_retires_the_session(self):
        self.history = ('{"seq": 1, "CurrentModeChanged": {"current_mode_id": "auto"}}\n'
                        '{"seq": 2, "ConfigOptionsUpdated": {"config_options": [{"id": "mode", "current_value": "bypassPermissions"}]}}\n')
        self.idle()
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, ["O1"], 1))
        self.assertEqual(self.o["failure"]["code"], "mode_not_auto")
        self.assertIn("bypassPermissions", self.o["failure"]["reason"])
        self.assertEqual(self.sent(), [])  # no brief typed into it

    def test_no_mode_event_at_all_is_a_refusal_too(self):
        self.history = '{"seq": 1, "Stopped": {"reason": "end_turn"}}\n'
        self.idle()
        self.assertEqual((self.o["session"], self.o["failure"]["code"]), (None, "mode_not_auto"))
        self.assertEqual(len([a for a in self.aoe_calls if "history" in a]), O.MODE_READS)

    def test_a_status_and_a_nudge_during_the_check_brief_nothing_and_save_no_confirmation(self):
        self.history = '{"seq": 1, "CurrentModeChanged": {"current_mode_id": "auto"}}\n'
        seen = []

        def run(args, timeout=60):
            self.aoe_calls.append(list(args))
            if "history" in args and self.w.orch.checking:  # the mode check's reads, not the stall scan after the brief
                self.w.orch.on_status("Stopped")
                self.w.orch.nudge()
                self.w.store.save()
                seen.append((self.o["modeSet"], json.loads(self.w.store.path.read_text())["orch"]["modeSet"], self.sent()))
            return 0, self.history if "history" in args else "", ""
        self.w.run_aoe = run
        self.idle()
        self.assertEqual(seen, [(False, False, [])] * 2)  # auto counts once two reads in a row say so
        self.assertTrue(self.o["modeSet"])
        self.assertEqual(self.o["status"], "thinking")  # the confirming call went on to brief it
        self.assertEqual(len(self.sent()), 1)
        self.assertFalse(self.w.orch.checking)

    def test_a_failed_check_leaves_the_mode_unset_and_retires_it(self):
        self.history = '{"seq": 1, "CurrentModeChanged": {"current_mode_id": "bypassPermissions"}}\n'
        self.idle()
        self.assertIs(self.o["modeSet"], False)
        self.assertEqual((self.o["session"], self.o["old"]), (None, ["O1"]))
        self.assertFalse(self.w.orch.checking)

    def test_a_session_replaced_during_the_check_is_left_alone(self):
        def run(args, timeout=60):
            if "history" in args:
                self.w.orch.forget()
            return 0, "", ""
        self.w.run_aoe = run
        self.idle()
        self.assertEqual((self.o["old"], self.o["failure"]), ([], None))
        self.assertFalse(self.w.orch.checking)

    def test_the_terminal_view_sets_no_mode(self):
        self.w.settings = {}
        self.idle()
        self.assertEqual(self.o["session"], "O1")
        self.assertFalse([a for a in self.aoe_calls if "set-option" in a or "history" in a])


class Status(Desk):
    def test_running_waiting_idle_and_stopped(self):
        self.started()
        self.status("Running")
        self.assertEqual(self.o["status"], "thinking")
        self.status("Waiting")
        self.assertEqual((self.o["status"], self.o["reason"]), ("waiting", O.WAITING))
        self.status("Stopped")
        self.assertEqual(self.o["status"], "idle")

    def test_an_error_retires_it_and_a_later_tick_creates_another(self):
        self.started()
        self.create = (0, "ID: O2", "")
        self.status("Error")
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, ["O1"], 1))
        self.clock.tick(seconds=61)
        self.w.tick()
        self.assertEqual(self.o["session"], "O2")

    def test_sessions_that_end_on_their_brief_stop_the_desk_after_two(self):
        self.w.provider_call("provider.build.state", {})  # a command of an earlier session is none of theirs
        for n in (1, 2):
            self.clock.tick(seconds=61)
            self.create = (0, f"ID: O{n}", "")
            self.w.orch.refresh()
            self.assertTrue(self.o["briefed"])  # typed into "Trust this folder?", whose "No, exit" the Enter picked
            self.status("Idle")
            self.assertEqual(self.o["fails"], n - 1)
            self.status("Error")
        self.assertEqual((self.o["status"], self.o["fails"], self.o["old"]), ("blocked", 2, ["O1", "O2"]))
        said = self.w.orch.public()["failure"]
        self.assertIn("ended before it read its brief", said["reason"])
        self.assertIn('open "Build orchestrator" in aoe', said["hint"])
        self.clock.tick(hours=1)
        self.w.tick()
        self.assertEqual(len(self.spawned), 2)

    def acp(self):
        """A structured orchestrator whose session aoe reports in auto mode."""
        self.w.settings = {"orchestrator_acp": True}
        auto = '{"seq": 1, "CurrentModeChanged": {"current_mode_id": "auto"}}\n'
        self.w.run_aoe = lambda args, timeout=60: (0, auto if "history" in args else "", "")

    def test_a_signed_out_acp_orchestrator_is_retired_failed_and_then_blocked(self):
        notice = "[notice] Agent startup error: Authentication required"
        self.w.settings = {"orchestrator_acp": True}
        auto = '{"seq": 1, "event": {"CurrentModeChanged": {"current_mode_id": "auto"}}}\n'

        def run(args, timeout=60):
            if "history" in args:
                if "--role" in args:
                    return 0, notice + "\n", ""
                if "--since" in args:
                    return 0, "", ""
                return 0, auto if "--json" in args else "[agent] hi\n" + notice + "\n", ""
            return 0, '{"highest_seq": 5}' if "status" in args else "", ""
        self.w.run_aoe = run
        self.w.orch.refresh()
        self.assertEqual(len(self.sent()), 0)
        self.status("Idle")  # the brief is typed, then the history shows the startup error
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual((self.o["session"], self.o["old"], self.o["briefed"], self.o["fails"]), (None, ["O1"], False, 1))
        self.assertEqual(self.o["failure"]["code"], "agent_auth")
        self.assertEqual(self.o["failure"]["reason"], "The orchestrator's agent is signed out.")
        self.assertEqual(self.o["failure"]["hint"], "sign in to the agent, then Retry")
        self.assertNotEqual(self.o["status"], "idle")
        self.create = (0, "ID: O2", "")
        self.clock.tick(seconds=61)
        self.w.tick()
        self.assertEqual(self.o["session"], "O2")
        self.status("Running")  # the worker looks at a change of status only
        self.status("Idle")
        self.assertEqual((self.o["session"], self.o["fails"], self.o["failure"]["code"]), (None, 2, "agent_auth"))
        self.assertEqual((self.o["status"], self.o["blocked"]["code"]), ("blocked", "agent_auth"))
        sent = len(self.sent())
        self.clock.tick(minutes=5)
        self.w.tick()
        self.assertEqual((self.o["session"], len(self.sent())), (None, sent))

    def test_a_sign_out_read_from_a_replaced_session_does_not_fail_the_new_one(self):
        self.acp()
        self.started()
        notice = "[notice] agent startup failed: Authentication required\n"

        def run(args, timeout=60):
            if "--role" in args:  # the lock is free here: a view change replaces the session
                self.w.orch.retire("The view changed.")
                self.o.update({"session": "O2", "briefed": True})
            return 0, "" if "--since" in args else notice, ""
        self.w.run_aoe = run
        self.w.check_stall("O1", orch=True)
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"], self.o["failure"]), ("O2", ["O1"], 0, None))

    def test_an_acp_error_after_the_brief_is_a_failed_prompt_and_keeps_the_session(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.status("Error")
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"], self.o["failure"]), ("O1", [], 0, None))
        self.assertEqual(self.o["status"], "unavailable")
        self.assertIn("stays usable", self.o["reason"])
        sent = len(self.sent())
        self.w.orch.event({"type": "x"}, urgent=True)
        self.clock.tick(seconds=O.ERROR_RETRY.seconds - 1)
        self.w.tick()
        self.assertEqual(len(self.sent()), sent)  # nothing is typed before ERROR_RETRY
        self.status("Idle")
        self.assertEqual((self.o["status"], self.o["session"]), ("idle", "O1"))

    def test_an_acp_error_that_lasts_ten_minutes_retires_it(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.create = (0, "ID: O2", "")
        self.status("Error")
        self.clock.tick(minutes=9)
        self.w.tick()
        self.assertEqual((self.o["session"], self.w.orch.host_status), ("O1", "Error"))  # kept, with a retry typed meanwhile
        self.clock.tick(minutes=2)
        self.w.tick()
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, ["O1"], 1))

    def test_an_acp_error_is_tried_with_a_message_after_the_retry_time_and_stays_error(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.status("Error")
        self.clock.tick(seconds=29)
        self.w.tick()
        self.assertEqual(self.sent(), [])
        self.clock.tick(seconds=2)
        self.w.tick()
        self.assertEqual(len(self.sent()), 1)
        self.assertIn(self.w.orch.events_cmd(), self.sent()[0])
        self.assertIn(self.w.orch.cmd("state"), self.sent()[0])
        self.assertEqual((self.w.orch.host_status, self.w.orch.assumed), ("Error", False))
        self.assertEqual(self.o["status"], "unavailable")  # the notice stays until aoe reports the session
        self.w.tick()
        self.assertEqual(len(self.sent()), 1)  # the next try waits ERROR_RETRY again
        self.status("Running")
        self.assertEqual(self.o["status"], "thinking")

    def test_the_retrying_notice_stays_after_the_recovery_text_until_aoe_reports_idle(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.status("Error")
        self.clock.tick(seconds=31)
        self.w.tick()
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual((self.o["status"], self.w.orch.host_status), ("unavailable", "Error"))
        self.assertTrue(self.o["nudged"])
        self.status("Idle")
        self.assertEqual(self.o["status"], "idle")

    def test_the_recovery_text_goes_once_per_retry_and_not_after_the_error(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.status("Error")
        self.clock.tick(seconds=31)
        self.w.tick()
        self.assertEqual(len(self.sent()), 1)
        self.clock.tick(seconds=29)
        self.w.tick()
        self.assertEqual(len(self.sent()), 1)  # before another ERROR_RETRY: none
        self.clock.tick(seconds=2)
        self.w.tick()
        self.assertEqual(len(self.sent()), 2)
        self.status("Idle")
        self.clock.tick(seconds=O.ERROR_RETRY.seconds * 2)
        self.w.tick()
        self.assertEqual(len(self.sent()), 2)  # the Error cleared: no recovery text

    def test_a_retried_acp_error_keeps_its_first_ten_minutes(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.create = (0, "ID: O2", "")
        self.status("Error")
        first = self.o["errorAt"]
        self.clock.tick(minutes=5)
        self.status("Running")
        self.status("Error")
        self.assertEqual(self.o["errorAt"], first)
        self.clock.tick(minutes=4, seconds=59)
        self.w.tick()
        self.assertEqual(self.o["session"], "O1")
        self.clock.tick(seconds=2)
        self.w.tick()
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, ["O1"], 1))

    def test_an_idle_after_a_retried_acp_error_clears_its_clock(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.status("Error")
        self.clock.tick(seconds=31)
        self.w.orch.event({"type": "x"}, urgent=True)
        self.w.tick()
        self.assertEqual(len(self.sent()), 1)
        self.status("Idle")
        self.assertIsNone(self.o["errorAt"])

    def test_a_terminal_error_retires_at_once_and_is_never_retried(self):
        self.started()
        self.o["briefed"] = True
        self.create = (0, "ID: O2", "")
        self.status("Error")
        self.assertIsNone(self.o["session"])

    def test_an_idle_between_acp_errors_restarts_the_ten_minutes(self):
        self.acp()
        self.started()
        self.o["briefed"] = True
        self.status("Error")
        self.clock.tick(minutes=9)
        self.status("Idle")
        self.clock.tick(minutes=9)
        self.status("Error")
        self.clock.tick(minutes=9)
        self.status("Error")
        self.assertEqual((self.o["session"], self.o["status"]), ("O1", "unavailable"))

    def test_an_acp_error_before_the_brief_retires_it(self):
        self.acp()
        self.started()
        self.o["briefed"] = False
        self.create = (0, "ID: O2", "")
        self.status("Error")
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, ["O1"], 1))

    def test_a_terminal_error_after_the_brief_still_retires_it(self):
        self.started()
        self.o["briefed"] = True
        self.create = (0, "ID: O2", "")
        self.status("Error")
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, ["O1"], 1))

    def restarted(self, history=None):
        """The worker's start read of the listing, which says Idle for the session: aoe's disk status."""
        self.started()
        self.aoe = []

        def run(args, timeout=60):
            self.aoe.append(list(args))
            if "status" in args and "acp" in args:
                return (0, '{"highest_seq": 100}', "") if history is not None else (1, "", "")
            return (0, history, "") if "history" in args else (0, "", "")
        self.w.run_aoe = run
        self.w.orch.host_status, self.w.orch_seen_status = None, None
        self.w.forget_gone_at_start()

    def test_a_restart_gives_a_structured_orchestrator_the_status_its_history_says_not_the_disks(self):
        self.acp()
        self.restarted(json.dumps({"seq": 99, "event": {"UserPromptSent": {"text": "go"}}}))
        self.assertEqual(self.w.orch.host_status, "Running")
        (hist,) = [a for a in self.aoe if "history" in a]
        self.assertEqual(hist[hist.index("--since") + 1], "40")

    def restarted_after_a_view_change(self, reads):
        """A structured orchestrator, the desk's view since changed to the terminal: the restart's reads of its history, one each."""
        self.acp()
        self.started()
        self.create = (0, "ID: O2", "")  # the restart's replacement
        self.w.settings = {}
        self.spawned.clear()
        self.w.orch.sleep = lambda s: self.napped.append(s)
        left = list(reads)

        def run(args, timeout=60):
            if "status" in args and "acp" in args:
                return 0, '{"highest_seq": 100}', ""
            return (0, left.pop(0), "") if "history" in args else (0, "", "")
        self.w.run_aoe = run
        self.w.orch.host_status, self.w.orch_seen_status = None, None
        self.w.forget_gone_at_start()
        self.assertEqual(left, [])

    STOPPED = json.dumps({"seq": 99, "event": {"Stopped": {"reason": "prompt_complete"}}})
    PROMPT = json.dumps({"seq": 100, "event": {"UserPromptSent": {"text": "go"}}})

    def test_a_restart_does_not_retire_a_structured_orchestrator_whose_idle_was_a_prompt_behind(self):
        self.napped = []
        self.restarted_after_a_view_change([self.STOPPED, self.STOPPED + "\n" + self.PROMPT])
        self.assertEqual((self.o["session"], self.o["old"], self.spawned, self.napped), ("O1", [], [], [1]))
        self.assertIsNone(self.w.orch.host_status)  # unknown, not idle: a later sync reads it again

    def test_a_restart_retires_a_structured_orchestrator_of_another_view_after_two_idle_reads(self):
        self.napped = []
        self.restarted_after_a_view_change([self.STOPPED, self.STOPPED])
        self.assertEqual((self.o["old"], self.o["session"]), (["O1"], "O2"))

    def test_a_restart_leaves_a_structured_orchestrator_unknown_when_aoe_can_not_be_read(self):
        self.acp()
        self.restarted()
        self.assertIsNone(self.w.orch.host_status)

    def test_a_restart_gives_a_terminal_orchestrator_the_listed_status(self):
        self.restarted()
        self.assertEqual(self.w.orch.host_status, "Idle")
        self.assertFalse([a for a in self.aoe if "history" in a])

    def test_a_removed_session_is_replaced_without_counting_as_a_failure(self):
        self.started()
        self.create = (0, "ID: O2", "")
        self.w.on_lifecycle({"session_id": "O1", "kind": "trashed"})
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, [], 0))
        self.w.tick()
        self.assertEqual(self.o["session"], "O2")

    def test_a_session_missing_from_the_listing_is_gone(self):
        self.started()
        self.w.host.listing.seen = {"mine"}
        self.w.call = lambda m, p=None, **kw: {"sessions": [{"id": "mine"}]} if m == "sessions.list" else {}
        self.w.sync_sessions()
        self.assertIsNone(self.o["session"])

    def test_a_command_it_runs_says_it_is_alive(self):
        self.w.orch.refresh()
        self.o["status"] = "starting"
        self.w.provider_call("provider.build.state", {})
        self.assertEqual(self.o["status"], "thinking")
        self.assertEqual(self.w.orch.public()["at"], self.o["seen"])


EV = "Run aoe -p work plugin call agent-of-empires.desks build.events --params '{}'."


class Messages(Desk):
    def test_events_within_the_window_go_in_one_message(self):
        self.started()
        self.clock.tick(minutes=1)
        for e in ({"type": "review_status", "status": "Idle", "session": "S1"}, {"type": "followup", "key": f"{REPO}#2"},
                  {"type": "review_again", "key": f"{REPO}#3"}):
            self.w.orch.event(e)
            self.status("Idle")
            self.w.tick()
        self.assertEqual(self.sent(), [])  # the brief went less than 5 minutes ago
        self.clock.tick(minutes=4)
        self.w.tick()
        (msg,) = self.sent()
        self.assertEqual(msg, f"Desk: 3 events. {EV}")
        self.assertEqual(self.o["status"], "thinking")
        self.status("Idle")
        self.clock.tick(minutes=10)
        self.w.tick()
        self.assertEqual(len(self.sent()), 1)  # told about everything already

    def test_an_answer_wakes_it_at_once_and_takes_the_waiting_events_along(self):
        self.started()
        self.clock.tick(minutes=1)
        self.w.orch.event({"type": "session_status", "status": "Idle", "session": "S1"})
        self.assertEqual(self.sent(), [])
        self.w.orch.event({"type": "answer", "key": "w3", "card": 1})
        (msg,) = self.sent()
        self.assertEqual(msg, f"Desk: 1 answer, 1 event. {EV}")
        # a second one, with the first line's turn still on: once, after the gap between two messages
        self.w.orch.event({"type": "answer", "key": "w4", "card": 2})
        self.assertEqual(len(self.sent()), 1)
        self.clock.tick(seconds=31)
        self.w.last_sync = time.time()  # no listing yet: Running is still the desk's own assumption
        self.w.tick()
        self.assertTrue(self.w.orch.held())
        self.assertEqual(self.sent()[1:], [f"Desk: 2 answers, 1 event. {EV}"])
        self.clock.tick(seconds=31)
        self.w.tick()
        self.status("Idle")
        self.assertEqual(len(self.sent()), 2)
        self.assertNotIn("now", json.dumps(self.w.orch.take()))

    def test_an_urgent_notice_wakes_it_at_once(self):
        self.started()
        self.clock.tick(minutes=1)
        self.w.orch.event({"type": "notice", "why": "the maintainer must answer"}, urgent=True)
        self.assertEqual(self.sent(), [f"Desk: 1 event. {EV}"])

    def test_nothing_is_lost_across_a_restart(self):
        self.started()
        self.clock.tick(minutes=1)
        self.w.orch.event({"type": "followup", "key": f"{REPO}#2"})
        self.w.orch.event({"type": "review_again", "key": f"{REPO}#3"})
        self.assertEqual(self.sent(), [])
        self.w.save()
        # a new worker on the same store: the events, and the window, are where they were
        w2 = Worker(DESK, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        w2.cfg, w2.call, w2.spawn, w2.projects_read = self.w.cfg, self.w.call, self.w.spawn, True
        w2.run_aoe = self.w.run_aoe
        w2.last_refresh = time.time()
        w2.orch = w2.make_orch()
        w2.orch.clock = self.clock
        w2.orch.on_status("Idle")
        self.assertEqual(self.sent(), [])
        self.clock.tick(minutes=4)
        w2.tick()
        self.assertEqual(self.sent(), [f"Desk: 2 events. {EV}"])
        self.assertEqual([e["type"] for e in w2.orch.take()["events"]], ["followup", "review_again"])

    def test_a_turn_too_short_for_a_status_event_is_caught_by_a_sooner_listing(self):
        self.started()
        self.clock.tick(minutes=5)
        self.w.orch.event({"type": "set_aside", "key": f"{REPO}#4"})
        self.clock.tick(minutes=5)
        self.w.orch.event({"type": "bring_back", "key": f"{REPO}#5"})  # it finished, but aoe never said Running
        self.assertEqual(len(self.sent()), 1)
        self.assertTrue(self.w.orch.held())
        self.w.last_sync = time.time() - 20
        self.w.tick()
        self.assertEqual(len(self.sent()), 2)
        self.assertIn("Desk: 2 events", self.sent()[-1])

    def test_no_message_while_it_works(self):
        self.started()
        self.status("Running")
        self.w.orch.event({"type": "set_aside", "key": f"{REPO}#4"})
        self.w.orch.refresh()
        self.assertEqual(self.sent(), [])
        self.assertTrue(self.w.orch.public()["queued"])

    def test_a_refresh_names_the_time_and_any_waiting_events(self):
        self.started()
        self.clock.tick(minutes=15)
        self.w.orch.event({"type": "bring_back", "key": f"{REPO}#4"}, wake=False)
        self.w.orch.refresh()
        (msg,) = self.sent()
        at = self.clock().astimezone().strftime("%H:%M")
        self.assertTrue(msg.startswith(f"Desk refresh {at}: look for new work"), msg)
        self.assertIn("build.state", msg)
        self.assertIn(f"Desk: 1 event. {EV}", msg)
        self.assertFalse(self.o["pendingRefresh"])

    def test_a_refresh_waits_for_the_window_too(self):
        self.started()
        self.clock.tick(minutes=2)
        self.w.orch.refresh()
        self.assertEqual(self.sent(), [])
        self.assertTrue(self.o["pendingRefresh"])
        self.clock.tick(minutes=3)
        self.w.tick()
        self.assertTrue(self.sent()[-1].startswith("Desk refresh"))

    def test_a_prompt_in_its_terminal_shows_as_waiting(self):
        self.started()
        self.clock.tick(minutes=5)
        self.refuse = {"kind": "agent_bypass_not_accepted", "message": "accept Bypass Permissions"}
        self.w.orch.refresh()
        self.assertEqual(self.o["status"], "waiting")
        self.assertIn("agent_bypass_not_accepted", self.o["reason"])
        self.assertTrue(self.o["pendingRefresh"])  # sent once it can be

    def test_unsent_text_in_its_box_holds_the_message_and_says_so(self):
        self.started()
        self.clock.tick(minutes=1)
        self.refuse = {"kind": "input_line_busy", "message": "the input line has text"}
        self.w.orch.event({"type": "answer", "key": "w3", "card": 1})
        self.assertEqual((self.o["status"], self.o["reason"]),
                         ("unsent", "Your unsent text in the orchestrator is holding the desk's messages. Send it or clear it."))
        self.w.tick()  # still there: still held
        self.assertEqual(self.w.orch.public()["status"], "unsent")
        self.refuse = {}
        self.calls.clear()
        self.w.tick()  # sent or cleared: the next tick sends it
        self.assertEqual(self.sent(), [f"Desk: 1 answer. {EV}"])
        self.assertEqual(self.o["status"], "thinking")

    def test_unsent_text_holds_nothing_once_nothing_waits(self):
        self.started()
        self.clock.tick(minutes=1)
        self.refuse = {"kind": "input_line_busy", "message": "the input line has text"}
        self.w.orch.event({"type": "answer", "key": "w3", "card": 1})
        self.assertEqual(self.o["status"], "unsent")
        self.o["events"] = []  # Undo
        self.w.tick()
        self.assertEqual((self.o["status"], self.o["reason"]), ("idle", ""))

    def test_a_prompt_is_not_said_to_wait_once_aoe_shows_none(self):
        self.started()
        self.clock.tick(minutes=1)
        self.refuse = {"kind": "agent_waiting", "message": "a prompt"}
        self.w.orch.event({"type": "answer", "key": "w3", "card": 1})
        self.assertEqual(self.o["status"], "waiting")
        self.o["events"] = []  # Undo: nothing to send that would show the prompt is gone
        self.w.tick()
        self.assertEqual((self.o["status"], self.o["reason"]), ("idle", ""))
        self.status("Waiting")
        self.w.tick()
        self.assertEqual(self.o["status"], "waiting")  # aoe does show one

    def test_a_gone_session_on_send_is_dropped(self):
        self.started()
        self.clock.tick(minutes=5)
        self.refuse = {"kind": "session_not_found", "message": "session not found"}
        self.w.orch.refresh()
        self.assertEqual(self.o["session"], "O1")  # aoe still lists it
        self.w.host.listing.seen, call = {"mine"}, self.w.call
        self.w.call = lambda m, p=None, **kw: {"sessions": [{"id": "mine"}]} if m == "sessions.list" else call(m, p, **kw)
        self.w.orch.refresh()
        self.assertIsNone(self.o["session"])

    def test_a_brief_not_typed_yet_is_sent_again(self):
        self.refuse = {"kind": "session_transient", "message": "starting"}
        self.w.orch.refresh()
        self.assertFalse(self.o["briefed"])
        self.refuse = {}
        self.status("Idle")
        self.assertIn("build.brief", self.sent()[-1])
        self.assertTrue(self.o["briefed"])

    def test_pause_sends_nothing(self):
        self.started()
        self.w.store.data["paused"] = "2026-12-11T14:00:00Z"
        self.clock.tick(minutes=1)
        self.w.orch.event({"type": "set_aside", "key": f"{REPO}#4"})
        self.w.orch.refresh()
        self.assertEqual(self.sent(), [])


class Commands(Desk):
    def test_the_brief_is_a_file_with_the_rules_instructions_and_memory(self):
        self.o["memory"] = "Alice wants short notes."
        self.w.cfg["desk_instructions"] = "## What to watch\n- PRs requesting alice."
        out = commands.run(self.w, "build.brief", {})
        self.assertTrue(out["ok"])
        with open(out["file"]) as f:
            text = f.read()
        for needle in ("GitHub user alice", "pass `-p work` to every desk command", "PRs requesting alice",
                       "Alice wants short notes.", "How the Build desk works", "build.session.plan", "build.view.set",
                       "aoe -p work plugin call agent-of-empires.desks build.events --params '{}'"):
            self.assertIn(needle, text)
        self.assertNotIn("{p}", text)
        self.assertEqual(out["bytes"], len(text.encode()))
        self.assertTrue(self.o["briefed"])

    def test_events_come_once_when_acknowledged_with_notes_apart(self):
        self.w.orch.event({"type": "session_status", "session": "S1", "status": "Idle"}, wake=False)
        self.w.orch.note("aoe -p work list: daemon down")
        out = commands.run(self.w, "build.events", {})
        self.assertEqual([e["type"] for e in out["events"]], ["session_status"])
        self.assertEqual(out["notes"], ["aoe -p work list: daemon down"])
        again = commands.run(self.w, "build.events", {"ack": out["batch"]})
        self.assertEqual((again["events"], again["answers"], again["notes"]), ([], [], []))
        self.assertNotIn("instructions", again)

    def test_view_set_order_and_memory(self):
        self.w.store.items["w4"] = {"key": "w4", "stage": "build", "state": "active"}
        out = commands.run(self.w, "build.view.set", {"order": ["w4", "w9", "w4"], "memory": "é" * (O.MEMORY_LIMIT // 2)})
        self.assertEqual((out["ok"], self.o["order"], len(out["warnings"])), (True, ["w4"], 1))
        self.assertEqual(len(self.o["memory"].encode()), O.MEMORY_LIMIT)
        kept = self.o["memory"]
        out = commands.run(self.w, "build.view.set", {"order": [], "memory": kept + "x"})
        self.assertIn("nothing changed", out["error"])
        self.assertEqual((self.o["memory"], self.o["order"]), (kept, ["w4"]))
        self.assertFalse(commands.run(self.w, "build.view.set", {})["ok"])
        self.assertFalse(commands.run(self.w, "build.view.set", {"order": "x"})["ok"])

    def test_state_says_what_it_needs_to_decide(self):
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO}]
        self.w.orch.event({"type": "session_status", "session": "S1", "status": "Idle"}, wake=False)
        st = commands.run(self.w, "build.state", {})
        self.assertEqual((st["projects"][0]["repo"], st["pending"]), (REPO, 1))
        for k in ("order", "sessionsCounted", "items", "sessions", "disk", "purge"):
            self.assertIn(k, st)
        self.assertNotIn("feed", st)


class NeverRan(Desk):
    """An orchestrator from before --no-sandbox that never ran a desk command: aoe doesn't say whether it is sandboxed."""

    def setUp(self):
        super().setUp()
        self.pane = "claude\n> "
        self.w.run_aoe = lambda args, timeout=60: (0, self.pane, "") if "capture" in args else (1, "", "")
        self.started()
        self.o["onHost"] = None  # made by the version before
        self.create = (0, "Created\n  ID: O2\n", "")

    def later(self, minutes=11):
        """The desk's tick, that much later."""
        self.clock.tick(minutes=minutes)
        self.w.orch.ensure()
        return self.o["session"]

    def test_it_is_replaced_once_and_the_new_one_has_the_memory_and_the_events(self):
        self.o["memory"] = "Alice likes short cards."
        self.w.event({"type": "question", "key": "w1", "text": "Why?"}, wake=None)
        self.assertEqual(self.later(9), "O1")
        self.assertEqual(self.later(2), "O2")
        self.assertIn("--no-sandbox", self.spawned[-1])
        self.assertEqual((self.o["old"], self.o["onHost"], self.o["fails"], self.o["blocked"]), (["O1"], "O2", 0, None))
        self.assertFalse(any("rm" in argv or "archive" in argv for argv in self.spawned))
        self.assertIn("Alice likes short cards.", O.brief_text(self.w.cfg, DESK, self.o["memory"]))
        out = commands.run(self.w, "build.events", {})
        self.assertEqual([e["text"] for e in out["events"] if e["type"] == "question"], ["Why?"])
        self.assertIn("never ran a desk command", out["notes"][0])

    def test_the_new_one_is_never_replaced_for_it(self):
        self.later()
        self.status("Idle")
        for _ in range(5):
            self.assertEqual(self.later(60), "O2")
        self.assertEqual(len(self.spawned), 2)

    def test_the_desks_own_lines_do_not_put_it_off(self):
        self.clock.tick(minutes=6)
        self.w.event({"type": "question", "key": "w1"}, urgent=True)
        self.status("Running")
        self.assertEqual(self.later(6), "O1")  # not in a turn
        self.status("Idle")
        self.assertEqual(self.o["session"], "O2")

    def test_it_is_kept_while_something_else_can_be_why(self):
        def worked():
            commands.run(self.w, "build.state", {})
            self.w.orch.seen()

        def unread(args, timeout=60):
            return 1, "", "no pane"
        for why, change in (("it ran a command", worked),
                            ("paused", lambda: self.w.store.data.update(paused="2026-01-01T00:00:00Z")),
                            ("no brief yet", lambda: self.o.update(briefed=False)),
                            ("a prompt", lambda: self.status("Waiting")),
                            ("quota", lambda: setattr(self, "pane", "Claude AI usage limit reached|1734000000\n> ")),
                            ("signed out", lambda: setattr(self, "pane", "Not logged in · Please run /login\n> ")),
                            ("Codex signed out", lambda: setattr(self, "pane", "  1. Sign in with ChatGPT\n")),
                            ("pane not read", lambda: setattr(self.w, "run_aoe", unread)),
                            ("nothing in the pane", lambda: setattr(self, "pane", "")),
                            ("nothing to watch", lambda: setattr(self.w, "no_projects", "No projects"))):
            with self.subTest(why=why):
                self.setUp()
                change()
                self.assertEqual(self.later(), "O1")
                self.assertEqual(len(self.spawned), 1)

    def structured(self):
        """O1 in the structured view; its history, to add frames to. None: aoe can't read it."""
        self.o.update(settings={"acp": True}, acp={"O1": True})
        self.w.settings = {"orchestrator_acp": True}
        self.history = []

        def aoe(args, timeout=60):
            if self.history is None:
                return 1, "", "unread"
            if "status" in args:
                return 0, json.dumps({"highest_seq": len(self.history)}), ""
            since = int(args[args.index("--since") + 1]) if "--since" in args else None
            return 0, "" if since is None else "\n".join(
                json.dumps({"seq": n, "event": e}) for n, e in enumerate(self.history, 1) if n > since), ""
        self.w.run_aoe = aoe
        self.w.orch_seen_status = None

    def test_a_structured_one_is_kept_while_its_quota_stops_turn_after_turn(self):
        self.structured()
        turn = [{"UserPromptSent": {}}, {"RateLimit": {"info": {"status": "rejected", "kind": "five_hour"}}}, {"Stopped": {"reason": "rate_limited"}}]
        self.history += turn
        self.status("Running")
        self.status("Idle")
        self.assertEqual(self.later(), "O1")
        self.clock.tick(minutes=11)
        self.status("Running")  # on a line of the desk's
        self.history += turn
        self.status("Idle")
        self.assertEqual(self.o["session"], "O1")
        self.history = None
        self.assertEqual(self.later(), "O1")
        self.history = [{"UserPromptSent": {}}, {"Stopped": {"reason": "end_turn"}}]
        self.w.store.data["acpSaid"].clear()
        self.assertEqual(self.later(), "O2")

    def test_the_ten_minutes_start_again_after_what_held_it_up(self):
        for why, held, over in (("a sign-in", lambda: setattr(self, "pane", "Not logged in · Please run /login"), lambda: setattr(self, "pane", "> ")),
                                ("a prompt", lambda: self.status("Waiting"), lambda: self.status("Idle")),
                                ("the brief", lambda: (self.o.update(briefed=False), self.clock.tick(minutes=60), self.w.orch.nudge()),
                                 lambda: self.status("Idle"))):
            with self.subTest(why=why):
                self.setUp()
                held()
                self.assertEqual(self.later(), "O1")
                over()
                self.assertEqual(self.later(9), "O1")
                self.assertEqual(self.later(2), "O2")

    def test_when_an_old_store_does_not_say_when_it_began_a_command_ever_keeps_it(self):
        self.o.update(genStarted=None, seen="2026-01-01T00:00:00Z")
        self.assertEqual(self.later(), "O1")
        self.o["seen"] = None
        self.assertEqual(self.later(1), "O2")

    def test_what_changes_during_the_look_counts(self):
        def replaced():
            self.o["session"] = "O9"

        def off():
            self.w.host.workers.pop(self.w.desk.id)
        for change, left in ((replaced, "O9"), (off, "O1"), (self.w.orch.seen, "O1")):
            with self.subTest(change=change.__name__):
                self.setUp()
                self.w.run_aoe = lambda args, timeout=60: (change() if change.__name__ != "seen" else self.w.orch.seen(), (0, "> ", ""))[1]
                self.assertEqual(self.later(), left)
                self.assertEqual((len(self.spawned), self.o["old"]), (1, []))


class StoreState(unittest.TestCase):
    def test_a_terminal_store_loads_unchanged(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        s = Store(tmp.name + "/d.json")
        s.data["orch"].update({"session": "O3", "gen": 3, "memory": "m"})
        s.save()
        o = Store(tmp.name + "/d.json").data["orch"]
        self.assertEqual((o["session"], o["gen"], o["memory"], o["old"]), ("O3", 3, "m", []))


if __name__ == "__main__":
    unittest.main()
