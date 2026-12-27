"""After a plugin update a running orchestrator gets a short note of what changed in its brief,
not the brief again; a session that replaces it gets the full brief."""
from unittest import mock

from desk_core import changes, commands
from desk_core.store import Store
from tests.test_orchestrator import Desk

class Desk(Desk):
    def started(self):
        super().started()
        self.clock.tick(minutes=1)  # past the gap after the brief: the next message may go


ENTRIES = [(1, "", None), (2, "- Two: {P}.state is smaller.", None), (3, "- Three: only the review desk.", ("review",)),
           (4, "- Four: {P}.view.set.", None)]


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
        self.assertEqual(out["changes"], [{"version": 4, "text": "- Four: build.view.set."}])
        self.assertEqual(self.o["briefVersion"], 4)
        self.assertNotIn("changes", commands.run(self.w, "build.events", {"ack": out["batch"]}))

    def test_a_session_still_in_setup_gets_them_too(self):
        self.w.store.data["instructions"] = None
        self.w.cfg["desk_instructions"] = ""
        upgraded(self, 2)
        (msg,) = self.sent()
        self.assertIn("The desk plugin was updated", msg)
        out = commands.run(self.w, "build.events", {})
        self.assertEqual(out["changes"], [{"version": 4, "text": "- Four: build.view.set."}])

    def test_unread_notes_survive_the_next_update(self):
        upgraded(self, 2)
        later = ENTRIES + [(5, "- Five.", None)]
        with mock.patch.object(changes, "CHANGES", later), mock.patch.object(changes, "VERSION", 5):
            self.w.orch.upgrade()
        out = commands.run(self.w, "build.events", {})
        self.assertEqual([c["version"] for c in out["changes"]], [4, 5])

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

    def test_an_orchestrator_on_the_old_brief_hears_of_paged_and_concise_state(self):
        told = next(c["text"] for c in changes.since(45, "build") if c["version"] == 46)
        for word in ("limit", "cursor", "concise", "capped", "no longer keeps the quoted text"):
            self.assertIn(word, told)


class Replaced(Desk):
    def test_archived_by_hand_a_new_session_starts_with_the_whole_brief(self):
        self.started()
        self.create = (0, "Created\n  ID: O2\n", "")
        self.w.handle("session.lifecycle.changed", {"session_id": "O1", "kind": "archived"})
        self.w.orch.ensure()
        self.assertEqual(self.o["session"], "O2")
        self.assertIn("build.brief", self.sent()[-1])

    def test_a_handover_under_way_at_the_update_is_dropped_and_the_session_carries_on(self):
        for state in ("asked", "told", "handed"):
            with self.subTest(state=state):
                self.setUp()
                self.started()
                self.o["briefVersion"] = 22
                self.o["fresh"] = {"state": state, "at": "2026-12-11T14:00:00Z", "toldAt": "2026-12-11T14:00:00Z", "from": "O1"}
                self.w.store.save()
                self.w.store.data = Store(self.w.store.path).data
                self.o = self.w.store.data["orch"]
                self.assertNotIn("fresh", self.o)
                self.w.orch = self.w.make_orch()
                self.w.orch.clock = self.clock
                self.w.orch.upgrade()
                self.w.orch.event({"type": "session_file", "key": "w1"})
                self.status("Idle")
                self.assertEqual(self.o["session"], "O1")
                self.assertIn("The desk plugin was updated", self.sent()[-1])
                out = commands.run(self.w, "build.events", {})
                self.assertEqual([e["type"] for e in out["events"]], ["session_file"])

    def test_a_replacement_under_way_at_the_update_still_starts(self):
        self.o["fresh"] = {"state": "starting", "at": "2026-12-11T14:00:00Z", "from": "O0"}
        self.w.store.save()
        self.w.store.data = Store(self.w.store.path).data
        self.o = self.w.store.data["orch"]
        self.w.orch = self.w.make_orch()
        self.w.orch.ensure()
        self.assertEqual(self.o["session"], "O1")
        self.assertIn("build.brief", self.sent()[-1])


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
