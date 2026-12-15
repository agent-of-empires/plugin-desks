"""After a plugin update a running orchestrator gets a short note of what changed in its brief,
not the brief again; Fresh orchestrator hands the session over (or times out), archives it and
starts a new one with the full brief, as when the maintainer archives or removes it."""
from datetime import timedelta
from unittest import mock

from desk_core import changes, commands
from desk_core import orchestrator as O
from tests.test_orchestrator import Desk

class Desk(Desk):
    def started(self):
        super().started()
        self.clock.tick(minutes=1)  # past the gap after the brief: the next message may go


ENTRIES = [(1, "", None), (2, "- Two: {P}.state is smaller.", None), (3, "- Three: only the review desk.", ("review",)),
           (4, "- Four: {P}.orch.handover.", None)]


def upgraded(case, had):
    """A running session briefed on version `had`, and a plugin restart on the entries above."""
    case.started()
    case.o["briefVersion"] = had
    with mock.patch.object(changes, "CHANGES", ENTRIES), mock.patch.object(changes, "VERSION", 4):
        case.w.orch.upgrade()
        case.w.orch.nudge()


class Changelog(Desk):
    def test_a_running_session_gets_only_the_entries_since_its_version_for_its_desk(self):
        upgraded(self, 2)
        (msg,) = self.sent()
        self.assertIn("The desk plugin was updated", msg)
        self.assertIn("build.events", msg)
        self.assertNotIn("build.brief", msg)
        out = commands.run(self.w, "build.events", {})
        self.assertEqual(out["changes"], [{"version": 4, "text": "- Four: build.orch.handover."}])
        self.assertEqual(self.o["briefVersion"], 4)
        self.assertNotIn("changes", commands.run(self.w, "build.events", {}))

    def test_a_session_from_before_versions_counts_as_version_1(self):
        upgraded(self, None)
        out = commands.run(self.w, "build.events", {})
        self.assertEqual([c["version"] for c in out["changes"]], [2, 4])

    def test_the_note_is_typed_once(self):
        upgraded(self, 2)
        self.status("Idle")
        self.clock.tick(minutes=10)
        self.w.orch.nudge()
        self.assertEqual(len(self.sent()), 1)

    def test_a_session_on_the_current_version_hears_nothing(self):
        upgraded(self, 4)
        self.assertEqual(self.sent(), [])
        self.assertNotIn("changes", commands.run(self.w, "build.events", {}))

    def test_a_new_session_gets_the_whole_brief_and_no_changes(self):
        self.o["briefVersion"] = 1
        with mock.patch.object(changes, "CHANGES", ENTRIES), mock.patch.object(changes, "VERSION", 4):
            self.w.orch.upgrade()  # no session yet
            self.w.orch.refresh()
            (brief,) = self.sent()
            self.assertIn("build.brief", brief)
            commands.run(self.w, "build.brief", {})
            self.assertEqual(self.o["briefVersion"], 4)
            self.assertNotIn("changes", commands.run(self.w, "build.events", {}))

    def test_the_shipped_changelog_ends_at_the_version_a_brief_records(self):
        self.assertEqual(changes.VERSION, max(v for v, _, _ in changes.CHANGES))
        commands.run(self.w, "build.brief", {})
        self.assertEqual(self.o["briefVersion"], changes.VERSION)
        for _, text, _ in changes.CHANGES:
            self.assertLess(len(text.splitlines()), 8)

    def test_version_5_is_only_the_id_change(self):
        from desk_core.config import PLUGIN_ID
        from desk_core.orchestrator import RULES
        from desks.build import prompts as build_prompts
        from desks.review import prompts as review_prompts
        (raw,) = [t for v, t, _ in changes.CHANGES if v == 5]
        self.assertEqual(len(raw.splitlines()), 2)
        for banned in ("plugin call", "/plugins/", "--dev", "personal", "agent-of-empires.desks"):
            self.assertNotIn(banned, raw, banned)
        self.assertIn("dev.njbrake.desks", raw)
        self.assertEqual(RULES.count("{id}"), 1)
        for text in (build_prompts.RULES, build_prompts.SETUP, build_prompts.STARTER, build_prompts.WORK,
                     review_prompts.RULES, review_prompts.SETUP, review_prompts.STARTER, review_prompts.REVIEW):
            self.assertNotIn("dev.njbrake.desks", text)
            self.assertNotIn("agent-of-empires.desks", text)

        self.started()
        self.o["briefVersion"] = 4
        self.w.orch.upgrade()
        self.w.orch.nudge()
        (msg,) = self.sent()
        self.assertIn(PLUGIN_ID, msg)
        self.assertIn("build.events", msg)
        (note,) = commands.run(self.w, "build.events", {})["changes"]
        self.assertEqual(note["version"], 5)
        self.assertIn("build.brief", note["text"])
        self.assertIn("dev.njbrake.desks", note["text"])
        self.assertIn("not this plugin", note["text"])
        for banned in ("plugin call", "/plugins/", "--dev", "personal", PLUGIN_ID):
            self.assertNotIn(banned, note["text"], banned)
        self.assertNotIn("changes", commands.run(self.w, "build.events", {}))

        self.calls.clear()
        self.o["briefVersion"] = 5
        self.o["changes"] = []
        self.w.orch.upgrade()
        self.w.orch.nudge()
        self.assertEqual(self.sent(), [])
        self.assertNotIn("changes", commands.run(self.w, "build.events", {}))


class Fresh(Desk):
    def fresh(self, origin="dashboard"):
        self.w.handle("orch.fresh", {"origin": origin})

    def archived(self):
        return [a for a in self.spawned if "archive" in a]

    def test_the_button_needs_a_signed_in_click(self):
        self.started()
        self.fresh(origin="token")
        self.assertIsNone(self.o["fresh"])
        self.assertIn("signed-in", self.w.msgs["fresh"][0])
        self.assertEqual(self.sent(), [])

    def test_it_hands_over_then_a_new_session_starts_with_the_whole_brief(self):
        self.started()
        self.o["memory"] = "old"
        self.fresh()
        (ask,) = self.sent()
        self.assertIn("build.orch.handover", ask)
        self.assertIn("build.view.set", ask)
        self.assertEqual(self.w.orch.public()["fresh"]["state"], "handover")
        # an answer while it hands over waits for the new session
        self.w.orch.event({"type": "answer", "key": "w1", "card": 1})
        self.assertEqual(len(self.sent()), 1)
        self.assertTrue(self.w.provider_call("provider.build.view.set", {"memory": "saved for the next one"})["ok"])
        self.assertTrue(self.w.provider_call("provider.build.orch.handover", {})["ok"])
        self.assertEqual(self.archived(), [])  # its turn is still running
        self.create = (0, "Created\n  ID: O2\n", "")
        self.status("Idle")
        self.assertEqual(self.archived(), [["/bin/aoe", "-p", "work", "session", "archive", "O1"]])
        self.assertEqual(self.o["session"], "O2")
        self.assertEqual(self.w.orch.public()["fresh"]["state"], "starting")
        self.assertIn("build.brief", self.sent()[-1])
        self.assertEqual(self.o["old"], [])
        out = self.w.provider_call("provider.build.brief", {})
        with open(out["file"]) as f:
            self.assertIn("saved for the next one", f.read())
        self.assertIsNone(self.w.orch.public()["fresh"])
        self.assertEqual([e["type"] for e in self.o["events"]], ["answer"])  # for the new session to read

    def test_a_session_that_does_not_hand_over_is_archived_after_the_wait(self):
        self.started()
        self.fresh()
        self.status("Running")
        self.clock.tick(seconds=O.HANDOVER_WAIT.total_seconds() - 1)
        self.w.orch.ensure()
        self.assertEqual(self.archived(), [])
        self.clock.tick(seconds=2)
        self.create = (0, "Created\n  ID: O2\n", "")
        self.w.orch.ensure()
        self.assertEqual(len(self.archived()), 1)
        self.assertEqual(self.o["session"], "O2")

    def test_archived_by_hand_a_new_session_starts_with_the_whole_brief(self):
        for asked in (False, True):
            with self.subTest(asked=asked):
                self.setUp()
                self.started()
                if asked:
                    self.fresh()
                self.create = (0, "Created\n  ID: O2\n", "")
                self.w.handle("session.lifecycle.changed", {"session_id": "O1", "kind": "archived"})
                self.assertEqual(self.archived(), [])  # the maintainer did it
                self.w.orch.ensure()
                self.assertEqual(self.o["session"], "O2")
                self.assertIn("build.brief", self.sent()[-1])
                if asked:
                    self.assertEqual(self.w.orch.public()["fresh"]["state"], "starting")

    def test_removed_by_hand_while_it_hands_over(self):
        self.started()
        self.fresh()
        self.create = (0, "Created\n  ID: O2\n", "")
        self.w.handle("session.lifecycle.changed", {"session_id": "O1", "kind": "deleted"})
        self.w.orch.ensure()
        self.assertEqual(self.o["session"], "O2")
        self.assertEqual(self.archived(), [])

    def test_a_failed_archive_lists_the_old_session_for_removal(self):
        self.started()
        self.fresh()
        self.w.provider_call("provider.build.orch.handover", {})

        def spawn(argv, done):
            self.spawned.append(argv)
            done(*((1, "", "Error: daemon down") if "archive" in argv else (0, "Created\n  ID: O2\n", "")))
        self.w.orch.spawn = spawn
        self.status("Idle")
        self.assertEqual(self.o["old"], ["O1"])
        self.assertEqual(self.o["session"], "O2")

    def test_handover_unasked_is_refused_and_a_second_click_waits(self):
        self.started()
        out = self.w.provider_call("provider.build.orch.handover", {})
        self.assertFalse(out["ok"])
        self.assertIn("no handover was asked", out["error"])
        self.fresh()
        self.fresh()
        self.assertIn("on its way already", self.w.msgs["fresh"][0])
        self.assertEqual(len(self.sent()), 1)

    def test_paused_or_with_no_session_it_says_why(self):
        self.fresh()
        self.assertIn("no orchestrator session", self.w.msgs["fresh"][0])
        self.started()
        self.w.store.data["paused"] = "2026-12-11T15:00:00Z"
        self.fresh()
        self.assertIn("Resume the desk first", self.w.msgs["fresh"][0])
        self.assertIsNone(self.o["fresh"])


class PageState(Desk):
    def test_the_page_sees_handing_over_then_starting_then_nothing(self):
        pushed = []
        self.w.send_state = lambda slot, sid, payload: pushed.append(payload)
        self.started()
        self.w.handle("orch.fresh", {"origin": "dashboard"})
        self.assertEqual(pushed[-1]["orch"]["fresh"]["state"], "handover")
        self.w.provider_call("provider.build.orch.handover", {})
        self.assertEqual(pushed[-1]["orch"]["fresh"]["state"], "handover")
        self.create = (0, "Created\n  ID: O2\n", "")
        self.status("Idle")
        self.assertEqual(pushed[-1]["orch"]["fresh"]["state"], "starting")
        self.w.provider_call("provider.build.brief", {})
        self.assertIsNone(pushed[-1]["orch"]["fresh"])


class Restart(Desk):
    def test_the_worker_start_sends_the_note_not_the_brief(self):
        from desk_core.worker import Worker
        self.started()
        self.o["briefVersion"] = 1
        self.w.start = Worker.start.__get__(self.w)
        self.w.identify = lambda: None
        self.w.refresh = lambda force: None
        self.w.start()
        self.w.orch.nudge()
        self.assertIn("The desk plugin was updated", self.sent()[-1])
        self.assertEqual(self.o["briefVersion"], changes.VERSION)
        self.assertTrue(commands.run(self.w, "build.events", {})["changes"])
