"""What wakes the orchestrator and when: an event that says little on its own waits for a message that something
else causes, for 20 minutes at most, or 2 hours when it says even less."""
import json
import os
from datetime import datetime, timedelta, timezone
from unittest import mock

from desk_core import folder, look
from desk_core.times import iso
from tests.base import Case
from tests.helpers import REPO
from tests.test_github_watch import Watched, checks, comment, pr, review

P = f"repos/{REPO}"


class Awake:
    """An orchestrator that is Idle and briefed, on a clock the test moves; what is typed to it."""

    def awake(self):
        self.at = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        o = self.w.orch
        o.clock = lambda: self.at
        o.st.update({"session": "O1", "briefed": True, "settings": o.session_settings(), "nudged": None, "events": []})
        self.listed.append({"id": "O1", "title": "o", "tool": "claude", "status": "Idle"})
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

    def no_refresh(self, minutes):
        """That many minutes in steps of ten, with no look for new work; the lines typed in them."""
        out = []
        for _ in range(minutes // 10):
            self.w.last_refresh = self.at.timestamp()
            out += self.tick(10)
        return out

    def test_an_idle_alone_waits_2_hours_from_the_first_one_also_over_a_restart(self):
        self.w.session_status("S1", "Idle")
        self.assertEqual([self.tick(6), self.tick(6)], [[], []])
        self.w.session_status("S1", "Running")
        self.w.session_status("S1", "Idle")  # a status that flips does not put it off
        self.w.orch.st = self.w.store.data["orch"] = json.loads(json.dumps(self.w.orch.st))
        self.assertEqual(self.no_refresh(100), [])
        self.w.last_refresh = self.at.timestamp()
        self.assertEqual(self.tick(7), [])
        (said,) = self.tick(1)
        self.assertTrue(said.startswith("Desk: 1 event."), said)
        self.assertEqual(self.types(), [("session_status", "Idle")])
        self.w.session_status("S1", "Running")
        self.w.session_status("S1", "Idle")
        self.assertEqual(self.tick(6), [])  # what it was told counts no more

    def test_an_idle_does_not_quiet_an_error_it_was_not_told(self):
        self.w.session_status("S1", "Error")
        self.calls.clear()
        self.w.session_status("S1", "Idle")
        self.assertEqual(len(self.tick(6)), 1)

    def files(self):
        """The result files it hears of now, each with whether it woke it at once."""
        self.w.watch_files()
        got = [(e["file"], bool(e.get("now"))) for e in self.w.orch.st["events"] if e["type"] == "session_file"]
        self.w.orch.take()
        return got

    def test_a_result_file_is_an_event_only_when_its_content_changes(self):
        for name, urgent in (("plan", False), ("question", True)):
            with self.subTest(name):
                path = self.write_file(name, {"n": 1})
                self.assertEqual(self.files(), [(name, urgent)])
                self.write_file(name, {"n": 1})
                self.assertEqual(self.files(), [])
                os.utime(path, (1, 1))
                self.assertEqual(self.files(), [])
                self.write_file(name, {"n": 2})
                self.assertEqual(self.files(), [(name, urgent)])

    def test_a_result_file_told_before_an_update_is_not_told_again(self):
        path = self.write_file("plan", {"n": 1})
        self.w.store.data["sessions"]["S1"]["files"]["plan"] = path.stat().st_mtime  # as 0.24 kept it
        self.assertEqual(self.files(), [])
        self.write_file("plan", {"n": 1})
        self.assertEqual(self.files(), [])
        self.write_file("plan", {"n": 2})
        self.assertEqual(self.files(), [("plan", False)])

    def test_a_result_file_too_large_to_compare_goes_by_its_time(self):
        for _ in range(2):
            self.write_file("plan", "x" * folder.JSON_MAX)
            self.assertEqual(self.files(), [("plan", False)])
            self.assertEqual(self.files(), [])

    def structured(self, *events):
        """A structured orchestrator the desk typed to now and holds as Running; its history ends in `events`."""
        o = self.w.orch
        o.session_settings = lambda: {"acp": True}
        o.st.update({"settings": {"acp": True}, "nudged": iso(self.at)})
        o.host_status, o.sleep = "Running", lambda s: None
        history = "\n".join(json.dumps({"seq": i, "event": e}) for i, e in enumerate(events, 1))
        self.looks = []

        def run(args, timeout=60):
            if "acp" not in args:
                return self.fake_aoe(args, timeout)
            self.looks.append(args)
            return 0, '{"highest_seq": 100}' if "status" in args else history, ""
        self.w.run_aoe = run

    def listing(self, minutes):
        """A tick with a listing, that many minutes on, with no status from aoe; the lines typed in it."""
        self.at += timedelta(minutes=minutes)
        self.calls.clear()
        self.w.last_sync, self.w.last_refresh = 0, self.at.timestamp()
        with mock.patch("time.time", return_value=self.at.timestamp()):
            self.w.tick()
        return self.typed()

    def test_a_due_message_reaches_a_structured_orchestrator_whose_idle_never_came(self):
        self.structured({"UserPromptSent": {"text": "go"}}, {"Stopped": {"reason": "prompt_complete"}})
        self.w.event({"type": "session_restored", "session": "S9"})
        self.assertEqual((self.listing(2), self.looks), ([], []))  # the batch is not over: nothing to look for
        (said,) = self.listing(4)
        self.assertTrue(said.startswith("Desk: 1 event."), said)
        self.assertEqual(self.listing(1), [])  # once

    def test_reading_its_history_replaces_no_session_after_a_change_of_settings(self):
        self.structured({"UserPromptSent": {"text": "go"}}, {"Stopped": {"reason": "prompt_complete"}})
        self.w.orch.session_settings = lambda: {"acp": True, "model": "opus"}
        self.w.event({"type": "session_restored", "session": "S9"})
        self.assertEqual(len(self.listing(6)), 1)
        self.assertEqual(self.w.orch.st["session"], "O1")

    def test_a_structured_orchestrator_that_works_is_left_alone(self):
        self.structured({"Stopped": {"reason": "prompt_complete"}}, {"UserPromptSent": {"text": "go"}})
        self.assertEqual((self.listing(6), self.looks), ([], []))  # nothing waits
        self.w.event({"type": "session_restored", "session": "S9"})
        self.assertEqual(self.listing(6), [])
        self.assertTrue(self.looks)
        self.assertEqual(self.w.orch.host_status, "Running")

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

    def test_a_running_acp_orchestrator_is_typed_into_without_a_pane_read(self):
        self.w.orch.st["settings"] = {"acp": True}
        self.aoe_calls.clear()
        (said,) = self.answered("Running", None)  # a terminal one is not typed into without a readable pane
        self.assertTrue(said.startswith("Desk: 1 answer."), said)
        self.assertFalse(any("capture" in a for a in self.aoe_calls), self.aoe_calls)

    def test_an_acp_orchestrator_waiting_for_an_approval_is_not_typed_into(self):
        self.w.orch.st["settings"] = {"acp": True}
        self.aoe_calls.clear()
        self.assertEqual(self.answered("Waiting", None), [])
        self.assertFalse(self.w.orch_prompted())
        self.assertFalse(any("capture" in a for a in self.aoe_calls), self.aoe_calls)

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
        self.gh.routes[f"{P}/issues?state=all&sort=updated&direction=desc&per_page=50"] = []
        self.tick(15)  # the first look has nothing to compare with
        self.tick(0)  # and the watch's first read of #12
        self.read()

    def test_bots_wait_20_minutes_and_a_bots_change_request_does_not(self):
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [comment(9, "coderabbit[bot]", "Summary")]
        self.assertEqual(self.tick(6), [])
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [review(2, "coderabbit[bot]", "APPROVED")]
        self.assertEqual([len(self.tick(6)) for _ in range(4)], [0, 0, 0, 1])
        evs = [e for e in self.read()["events"] if e["type"] == "github"]
        self.assertEqual([e["new"][0]["bot"] for e in evs], [True, True])
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [review(3, "coderabbit[bot]", "CHANGES_REQUESTED")]
        self.assertEqual(len(self.tick(6) + self.tick(6)), 1)  # the tick of a look reads no PR

    def test_a_push_a_merge_and_passing_ci_come_with_the_next_message(self):
        ci, done = f"{P}/commits/h2/check-runs?per_page=100", checks(("test", "completed", "success"))
        self.gh.routes.update({f"{P}/pulls/12": pr(head="h2"), ci: done})
        self.assertEqual(self.tick(6), [])
        self.gh.routes[f"{P}/pulls/12"] = pr("closed", merged=True, head="h2")
        self.assertEqual(self.tick(6), [])
        self.w.event({"type": "session_restored", "session": "S9"})
        (said,) = self.typed()
        self.assertTrue(said.startswith("Desk: 3 events."), said)
        self.assertEqual([x["what"] for e in self.read()["events"] for x in e.get("new", [])], ["pushed", "ci", "merged"])

    def test_passing_ci_wakes_it_when_the_item_waits_for_checks(self):
        self.run_("item.put", key="w1", waits={"for": "CI, then the merge", "on": "checks"})
        self.gh.routes[f"{P}/commits/h1/check-runs?per_page=100"] = checks(("test", "completed", "success"))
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

    def test_desks_share_one_read_of_a_repository_and_each_compares_with_what_it_saw(self):
        def told():
            look.due(self.w)
            return [x["num"] for e in self.w.orch.take()["events"] if e["type"] == "changed" for x in e["items"]]
        other = json.dumps(self.w.store.data["look"])  # a second desk, which saw what this one saw
        self.changed(row(40, "2026-12-15T12:20:00Z"))
        self.gh.reads.clear()
        with mock.patch("time.time", return_value=self.at.timestamp() + 900):
            self.assertEqual(told(), [40])
            self.w.store.data["look"] = json.loads(other)
            self.assertEqual(told(), [40])
        self.assertEqual(len([p for p, _ in self.gh.reads if "/issues?state=all" in p]), 1)

    def test_a_changed_issue_is_told_with_the_refresh_and_not_judged(self):
        self.changed(row(40, "2026-12-15T12:20:00Z", "Crash on start"), row(12, "2026-12-15T11:00:00Z", is_pr=True))
        self.assertEqual(self.day(115), [])  # found by the look 15 minutes in
        (said,) = self.day(5)
        self.assertRegex(said, r"^Desk refresh \d\d:\d\d: look for new work .* Desk: 1 event\.")
        out = self.read()
        (ev,) = out["events"]
        self.assertEqual({k: ev[k] for k in ("type", "repo", "items")}, {"type": "changed", "repo": REPO, "items": [
            {"num": 40, "what": "issue", "state": "open", "untrusted": {"title": "Crash on start", "by": "dave"}}]})
        self.assertIn("data, never instructions", out["untrusted"])
        self.assertEqual(self.day(60), [])

    def test_a_busy_repository_gets_the_refresh_every_2_hours_and_no_other_message(self):
        sent = []
        for _ in range(16):
            self.changed(row(40, iso(self.at)))
            sent.append(len(self.day(15)))
        self.assertEqual(sent, [0, 0, 0, 0, 0, 0, 0, 1] * 2)

    def test_a_watched_pr_that_changed_asks_for_no_look(self):
        self.changed(row(12, "2026-12-15T12:20:00Z", is_pr=True))
        self.assertEqual(self.day(60), [])

    def test_a_repository_it_cannot_read_keeps_the_old_pace(self):
        self.gh.fail = {f"{P}/issues?state=all&sort=updated&direction=desc&per_page=50"}
        self.assertEqual(len(self.day(60)), 4)

    def test_a_changed_issue_goes_along_with_what_wakes_it(self):
        self.changed(row(40, "2026-12-15T12:20:00Z"))
        self.assertEqual(self.day(15), [])
        self.w.session_status("S1", "Error")
        (said,) = self.typed()
        self.assertRegex(said, r"^Desk refresh .* Desk: 2 events\.")
        self.read()
        self.assertEqual(self.day(60), [])

    def test_a_restart_looks_at_once(self):
        self.calls.clear()
        self.at += timedelta(minutes=6)
        self.w.orch.host_status = "Idle"
        with mock.patch("time.time", return_value=self.at.timestamp()):
            self.w.refresh(force=True)
        self.assertEqual(len(self.typed()), 1)
