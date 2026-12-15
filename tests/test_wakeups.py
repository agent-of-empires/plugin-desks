"""What wakes the orchestrator and when: an event that says nothing useful on its own waits for a message
that something else causes, or for the next look for new work."""
from datetime import datetime, timedelta, timezone
from unittest import mock

from tests.base import Case
from tests.helpers import REPO
from tests.test_github_watch import Watched, comment, pr, review

P = f"repos/{REPO}"


class Awake:
    """An orchestrator that is Idle and briefed, on a clock the test moves; what is typed to it."""

    def awake(self):
        self.at = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        o = self.w.orch
        o.clock = lambda: self.at
        o.st.update({"session": "O1", "briefed": True, "settings": o.session_settings(), "nudged": None, "events": []})
        self.listed.append({"id": "O1", "title": "o", "tool": "claude", "status": "Idle"})
        self.w.store.data["instructions"] = "At most 9 sessions."
        self.w.projects_read = True
        self.w.last_refresh = self.at.timestamp()
        self.calls.clear()

    def tick(self, minutes=1):
        """The worker's tick that many minutes on; the lines typed to the orchestrator in it."""
        self.at += timedelta(minutes=minutes)
        self.w.orch.host_status, self.w.orch_seen_status = "Idle", "Idle"
        self.calls.clear()
        with mock.patch("time.time", return_value=self.at.timestamp()):
            self.w.tick()
        return self.typed()

    def typed(self):
        return [p["message"] for m, p in self.calls if m == "sessions.message.send" and p["session_id"] == "O1"]


class Quiet(Awake, Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.awake()

    def types(self):
        return [(e["type"], e.get("status")) for e in self.read()["events"]]

    def test_an_idle_after_a_result_file_only_rides_along(self):
        self.write_file("plan", {"summary": "s"})
        self.w.session_status("S1", "Idle")
        self.assertEqual(len(self.tick()), 1)  # the file
        self.read()
        self.w.session_status("S1", "Running")
        self.write_file("plan", {"summary": "again"})
        self.w.watch_files()
        self.read()
        self.w.session_status("S1", "Idle")
        self.assertEqual([self.tick(6), self.tick(6)], [[], []])
        self.w.event({"type": "session_restored", "session": "S9"})
        self.assertIn("Desk: 2 events", self.typed()[0])
        self.assertEqual(self.types(), [("session_status", "Idle"), ("session_restored", None)])

    def test_an_idle_with_no_file_waits_for_the_next_look_at_most(self):
        self.w.session_status("S1", "Idle")
        self.assertEqual(self.tick(6), [])
        self.assertEqual(len(self.tick(9)), 1)
        self.assertEqual(self.types(), [("session_status", "Idle")])

    def test_a_session_it_purged_and_forgot_itself_is_no_event(self):
        self.listed[:] = [s for s in self.listed if s["id"] != "S1"]
        self.w.on_lifecycle({"session_id": "S1", "kind": "deleted", "at": "t"})
        self.run_("session.forget", session="S1")
        self.assertEqual(self.tick(6), [])
        self.assertEqual(self.types(), [])
        self.started(sid="S2", key="w1")
        self.listed[:] = [s for s in self.listed if s["id"] != "S2"]
        self.run_("session.forget", session="S2")
        self.assertEqual(self.types(), [])

    def test_a_question_an_error_and_an_answer_still_wake_it_at_once(self):
        self.write_file("question", {"questions": []})
        self.assertEqual(len(self.tick()), 1)
        self.read()
        self.w.session_status("S1", "Error")
        self.assertEqual(len(self.tick(6)), 1)
        self.read()
        self.run_("card.put", key="w1", body="Go?", buttons=["Go"])
        self.calls.clear()
        self.at += timedelta(minutes=1)
        self.w.orch.host_status = "Idle"
        self.answer(button="Go")
        self.assertIn("Desk: 1 answer", self.typed()[0])


class QuietGithub(Awake, Watched):
    def setUp(self):
        super().setUp()
        self.awake()
        self.tick(6)
        self.read()

    def test_bot_comments_wait_and_a_bots_change_request_does_not(self):
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [comment(9, "coderabbit[bot]", "Summary")]
        self.assertEqual(self.tick(6), [])
        self.assertEqual(len(self.tick(6)), 1)  # 15 minutes are up: the look for new work takes it along
        (ev,) = [e for e in self.read()["events"] if e["type"] == "github"]
        self.assertTrue(ev["new"][0]["bot"])
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [review(2, "coderabbit[bot]", "CHANGES_REQUESTED")]
        self.assertEqual(len(self.tick(6)), 1)

    def test_a_push_wakes_it_only_when_it_left_a_card_behind(self):
        self.gh.routes[f"{P}/pulls/12"] = pr(head="h2")
        self.assertEqual(self.tick(6), [])
        self.assertEqual([e["new"][0]["what"] for e in self.read()["events"]], ["pushed"])
        self.run_("card.put", key="w1", body="Merge?", buttons=["Merge"])
        self.item()["card"]["head"] = "h2"
        self.gh.routes[f"{P}/pulls/12"] = pr(head="h3")
        self.w.last_refresh = self.at.timestamp()
        self.assertEqual(len(self.tick(6)), 1)

    def test_a_persons_comment_still_wakes_it_in_the_next_batch(self):
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [comment(9, "coderabbit[bot]", "Summary"), comment(10, "dave", "Hi")]
        self.assertEqual(len(self.tick(6)), 1)
