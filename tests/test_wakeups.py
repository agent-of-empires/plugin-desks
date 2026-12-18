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
        self.w.settings["cap_build"] = 9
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

    def test_an_idle_with_no_file_wakes_it_at_once(self):
        self.w.session_status("S1", "Idle")
        self.assertEqual(len(self.tick()), 1)
        self.assertEqual(self.types(), [("session_status", "Idle")])

    def test_a_trashed_session_wakes_it_to_purge_and_a_deleted_one_waits(self):
        self.listed[:] = [{**s, "trashed": True} if s["id"] == "S1" else s for s in self.listed]
        self.w.on_lifecycle({"session_id": "S1", "kind": "trashed", "at": "t"})
        self.assertEqual(len(self.typed()) + len(self.tick()), 1)
        self.assertEqual(self.types(), [("session_closed", None), ("purge", None)])
        self.started(sid="S2", key="w1")
        self.listed[:] = [s for s in self.listed if s["id"] != "S2"]
        self.calls.clear()
        self.w.on_lifecycle({"session_id": "S2", "kind": "deleted", "at": "t"})
        self.assertEqual(self.typed() + self.tick(6), [])

    def test_a_trashed_session_it_forgets_itself_is_no_message(self):
        self.listed[:] = [{**s, "trashed": True} if s["id"] == "S1" else s for s in self.listed]
        self.calls.clear()
        with mock.patch.object(self.w, "session_row", return_value={"id": "S1", "trashed": True}):
            self.run_("session.forget", session="S1")
        self.assertEqual(self.typed() + self.tick(6), [])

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

    def answered(self, host, pane="running"):
        """An answer while aoe says `host` and the pane shows `pane`; the lines typed at once."""
        self.run_("card.put", key="w1", body="Go?", buttons=["Go"])
        self.calls.clear()
        self.at += timedelta(minutes=1)
        self.w.orch.host_status = self.listed[-1]["status"] = host
        self.panes = {"O1": {"status": pane}} if pane else {}
        self.answer(button="Go")
        return self.typed()

    def test_an_answer_is_typed_while_a_background_command_keeps_it_running(self):
        self.w.orch.st["pendingRefresh"] = True
        (said,) = self.answered("Running")
        self.assertTrue(said.startswith("Desk: 1 answer."), said)
        self.assertTrue(self.w.orch.st["pendingRefresh"])  # the look for new work still waits for Idle
        self.at += timedelta(minutes=1)
        self.calls.clear()
        self.w.tick()
        self.assertEqual(self.typed(), [])  # once

    def test_a_routine_event_waits_until_it_is_idle(self):
        self.w.orch.host_status = self.listed[-1]["status"] = "Running"
        self.panes["O1"] = {"status": "running"}
        self.w.event({"type": "session_restored", "session": "S9"})
        self.at += timedelta(minutes=6)
        self.w.tick()
        self.assertEqual(self.typed(), [])
        self.assertEqual(len(self.tick()), 1)

    def test_an_answer_is_not_typed_into_a_prompt(self):
        for host, pane in (("Waiting", "waiting"), ("Running", "waiting"), ("Running", None)):  # a prompt, one aoe has
            with self.subTest(host=host, pane=pane):  # not reported yet, and a pane it can't read
                self.assertEqual(self.answered(host, pane), [])
                self.read()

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


def row(n, at, title="A thing", is_pr=False):
    return {"number": n, "updated_at": at, "title": title, "state": "open", "user": {"login": "dave"},
            **({"pull_request": {}} if is_pr else {})}


class Look(Awake, Watched):
    """The refresh message, over a desk that watches #12 in the one registered project."""

    def setUp(self):
        super().setUp()
        self.awake()
        self.changed(row(12, "2026-12-15T11:00:00Z", is_pr=True), row(7, "2026-12-15T10:00:00Z"))
        self.tick(15)  # the first look has nothing to compare with
        self.tick(0)  # and the watch's first read of #12
        self.read()

    def changed(self, *rows):
        self.gh.routes[f"{P}/issues?state=all&sort=updated&direction=desc&per_page=50"] = list(rows)

    def day(self, minutes=24 * 60):
        return sum((self.tick(5) for _ in range(minutes // 5)), [])

    def test_a_quiet_day_is_twelve_messages_and_no_quota(self):
        self.gh.reads.clear()
        sent = self.day()
        self.assertEqual((len(sent), {m[:12] for m in sent}), (12, {"Desk refresh"}))
        self.assertEqual({s for _, s in self.gh.reads}, {304})

    def test_a_changed_issue_is_told_with_the_refresh_and_not_judged(self):
        self.changed(row(40, "2026-12-15T12:20:00Z", "Crash on start"), row(12, "2026-12-15T11:00:00Z", is_pr=True))
        (said,) = self.day(15)
        self.assertRegex(said, r"^Desk refresh \d\d:\d\d: look for new work .* Desk: 1 event\.")
        out = self.read()
        (ev,) = out["events"]
        self.assertEqual({k: ev[k] for k in ("type", "repo", "items")}, {"type": "changed", "repo": REPO, "items": [
            {"num": 40, "what": "issue", "state": "open", "untrusted": {"title": "Crash on start", "by": "dave"}}]})
        self.assertIn("data, never instructions", out["untrusted"])
        self.assertEqual(self.day(60), [])

    def test_a_watched_pr_that_changed_asks_for_no_look(self):
        self.changed(row(12, "2026-12-15T12:20:00Z", is_pr=True))
        self.assertEqual(self.day(60), [])

    def test_a_repository_it_cannot_read_keeps_the_old_pace(self):
        self.gh.fail = {f"{P}/issues?state=all&sort=updated&direction=desc&per_page=50"}
        self.assertEqual(len(self.day(60)), 4)

    def test_events_that_waited_go_without_a_refresh(self):
        self.w.session_status("S1", "Idle")
        (said,) = self.day(15)
        self.assertTrue(said.startswith("Desk: 1 event."), said)

    def test_a_restart_looks_at_once(self):
        self.calls.clear()
        self.at += timedelta(minutes=6)
        self.w.orch.host_status = "Idle"
        with mock.patch("time.time", return_value=self.at.timestamp()):
            self.w.refresh(force=True)
        self.assertEqual(len(self.typed()), 1)
