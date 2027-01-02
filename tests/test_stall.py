"""Stall alerts: a session that stopped on a billing, quota or API error, read from the bottom of
its pane when it turns Idle, Waiting or Error and at each refresh; the orchestrator's own on the page."""
import io
import json
import unittest

from desk_core.rpc import HostError
from desk_core.stall import acp_status, scan, scan_acp, scan_rate_limit
from desk_core.store import Store
from desk_core.worker import Worker
from desks.build import DESK
from tests.base import Case
from tests.helpers import FakeGh, page_of

QUOTA_PANE = """● Pushed build/w1-add-a-thing.

  ⎿  API Error: 429 {"type":"error","error":{"type":"rate_limit_error","message":"This request would exceed your rate limit"}}

╭──────────────────────────────────╮
│ >                                │
╰──────────────────────────────────╯
"""
SUBSCRIPTION = "  ⎿  You can't use your Claude subscription with this tool right now.\n> \n"
OVERLOADED = '  ⎿  API Error: 529 {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}\n> \n'


class Scan(Case):
    def test_quota_and_api_errors_at_the_bottom_of_the_pane(self):
        self.assertEqual(scan(QUOTA_PANE)["kind"], "quota")
        self.assertTrue(scan(QUOTA_PANE)["line"].startswith("API Error: 429"))
        self.assertEqual(scan(SUBSCRIPTION), {"kind": "quota", "line": "You can't use your Claude subscription with this tool right now."})
        self.assertEqual(scan("Claude AI usage limit reached|1734000000\n> ")["kind"], "quota")
        self.assertEqual(scan("You've hit your limit · resets 3pm (UTC)")["kind"], "quota")
        self.assertEqual(scan("Credit balance is too low")["kind"], "quota")
        self.assertEqual(scan(OVERLOADED)["kind"], "error")
        self.assertEqual(scan("■ stream disconnected before completion: error sending request")["kind"], "error")

    def test_ordinary_work_and_an_error_scrolled_past_are_no_stall(self):
        self.assertIsNone(scan("● I added rate limit handling to the watch and its tests.\n> "))
        self.assertIsNone(scan("Done: the PR is open.\n> \n"))
        self.assertIsNone(scan(OVERLOADED + "".join(f"line {i}\n" for i in range(20))))
        self.assertIsNone(scan(""))


    def test_the_limits_claude_names_by_their_window(self):
        for notice in ("You've hit your session limit · resets 3pm (Europe/Berlin)", "You’ve hit your weekly limit ∙ resets Oct 3",
                       "You've hit your weekly Opus limit · resets Mon", "5-hour limit reached ∙ resets 3pm",
                       "You've hit your usage limit. Try again in 3 days 4 hours.", "You're out of extra usage · resets 3pm"):
            for pane in (f"● Running the tests.\n\n  ⎿  {notice}\n     /upgrade to increase your usage limit.\n\n✻ Worked for 3s\n\n"
                         "────────\n❯ \n────────\n  ⏵⏵ auto mode on (shift+tab to cycle)\n",
                         f"● {notice}\n> \n", f"■ {notice}\n\n› \n", f"  {notice}\n"):
                hit = scan(pane) or {}
                self.assertEqual((hit.get("kind"), notice in hit.get("line", "")), ("quota", True), pane)

    def test_an_agent_writing_about_limits_and_errors_is_no_stall(self):
        for said in ("I added a retry for when the rate limit is exceeded.", "Done: the page now shows “Overloaded” when the API is busy.",
                     "Fixed: ECONNRESET is now retried, 14 tests pass.", "Approaching usage limit · resets at 7pm",
                     "You've used 90% of your session limit · resets 3pm", "You've hit your limit on retries; trying another approach.",
                     "You've hit your context limit", "No usage limit reached", "Rate limit reached is now a state of its own.",
                     "Connection error handling is in watch.py.", "API Error messages are read from the pane.",
                     "Stall alerts now know “You've hit your session limit” and the weekly and 5-hour limits."):
            self.assertIsNone(scan(f"● {said}\n\n────────\n❯ \n"), said)
            self.assertIsNone(scan(f"{said}\n> \n"), said)
        # the notice on a line of its own, in what it wrote or in a file it read
        self.assertIsNone(scan("● The stall check now knows these:\n\n  You've hit your session limit · resets 3pm\n"
                               "  5-hour limit reached ∙ resets 3pm\n\n  Both are in the tests.\n\n❯ \n"))
        self.assertIsNone(scan("● Read(notes.md)\n  ⎿  Claude's notices\n     You've hit your session limit · resets 3pm\n❯ \n"))
        # and one it went past
        self.assertIsNone(scan("  ⎿  You've hit your session limit · resets 3pm\n\n❯ go on\n\n● Back to it: all tests pass.\n\n❯ \n"))


class Stall(Case):
    def test_a_session_that_turns_idle_on_a_quota_error_is_an_event_once(self):
        self.started()
        self.w.orch.take()
        self.panes["S1"] = QUOTA_PANE
        self.w.session_status("S1", "Idle")
        evs = self.w.store.data["orch"]["events"]
        (ev,) = [e for e in evs if e["type"] == "session_stalled"]
        self.assertEqual((ev["key"], ev["session"], ev["stall"], ev.get("now")), ("w1", "S1", "quota", True))
        self.assertEqual(ev["capture"], "aoe session capture S1 -n 40 --strip-ansi")
        self.assertIn(["session", "capture", "S1", "-n", "30", "--strip-ansi"], self.aoe_calls)
        self.w.orch.take()
        self.w.refresh(force=True)  # the same line at the refresh: told already
        self.assertEqual([e for e in self.w.store.data["orch"]["events"] if e["type"] == "session_stalled"], [])
        # working again clears it; the same error later is told again
        self.w.session_status("S1", "Running")
        self.assertNotIn("stall", self.w.store.data["sessions"]["S1"])
        self.w.session_status("S1", "Waiting")
        self.assertEqual(len([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]), 1)

    def test_a_session_in_another_profile_is_captured_there_and_a_clean_pane_raises_nothing(self):
        self.started(profile="aoe")
        self.w.orch.take()
        self.panes["S1"] = "All done.\n> "
        self.w.session_status("S1", "Idle")
        self.assertIn(["-p", "aoe", "session", "capture", "S1", "-n", "30", "--strip-ansi"], self.aoe_calls)
        self.assertEqual([e["type"] for e in self.w.orch.take()["events"]], ["session_status"])
        self.panes["S1"] = OVERLOADED
        self.aoe_status["S1"] = "idle"
        self.w.refresh(force=True)  # still Idle: the refresh reads it again
        (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]
        self.assertEqual((ev["stall"], ev["capture"]), ("error", "aoe -p aoe session capture S1 -n 40 --strip-ansi"))

    def test_a_capture_that_fails_raises_nothing(self):
        self.started()
        self.w.orch.take()
        self.w.session_status("S1", "Error", {"error": "pane died"})
        self.assertEqual([e["type"] for e in self.w.orch.take()["events"]], ["session_status"])

    def test_the_orchestrators_own_stall_shows_on_the_page_and_clears_when_it_runs(self):
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "status": "idle"})
        self.panes["O1"] = SUBSCRIPTION
        self.w.orch_status("Idle")
        self.assertEqual(self.w.store.data["orchStall"]["kind"], "quota")
        self.assertNotIn("session_stalled", [e["type"] for e in o["events"]])  # it would not read it
        self.assertEqual(self.w.store.data["orchStall"]["session"], "O1")
        self.w.orch_status("Idle")  # no transition: not read again
        self.assertEqual(sum(1 for a in self.aoe_calls if "capture" in a), 1)
        self.w.orch_status("Running")
        self.assertIsNone(self.w.store.data["orchStall"])

    def test_the_page_payload_leaves_out_an_error_stall_while_a_failed_prompt_is_retried(self):
        sent = []
        self.w.host.send_state = lambda slot, sid, payload: slot == "page" and sent.append(page_of(payload))
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "status": "unavailable", "settings": {"acp": True}})
        self.w.orch.host_status = "Error"
        for kind, shown in (("error", False), ("quota", True)):
            self.w.store.data["orchStall"] = {"session": "O1", "kind": kind, "line": "x", "at": "2026-12-18T10:00:00Z"}
            self.w.push()
            self.assertEqual("stall" in sent[-1]["orch"], shown, kind)
        self.w.orch.host_status = "Idle"  # the retry is over: the error stall shows again
        self.w.store.data["orchStall"]["kind"] = "error"
        self.w.push()
        self.assertEqual(sent[-1]["orch"]["stall"]["kind"], "error")

    def test_the_page_payload_carries_the_orchestrators_stall(self):
        sent = []
        self.w.host.send_state = lambda slot, sid, payload: slot == "page" and sent.append(page_of(payload))
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "status": "idle"})
        self.panes["O1"] = SUBSCRIPTION
        self.w.orch_status("Idle")
        self.w.push()
        self.assertEqual(sent[-1]["orch"]["stall"]["kind"], "quota")
        self.assertIn("Claude subscription", sent[-1]["orch"]["stall"]["line"])
        o["session"] = "O2"  # a new session: the old one's stall is not shown
        self.w.push()
        self.assertNotIn("stall", sent[-1]["orch"])


NOTICE = "[notice] error: API Error: 529 overloaded_error"
# the shapes `aoe acp history --role notice` prints for a failed prompt
NOTICES = (
    ("error", NOTICE),
    ("error", "[notice] prompt failed: the agent rejected the prompt: Internal error: API Error: Can't reach the API server (ENOTFOUND)"),
    ("quota", "[notice] prompt failed: the agent rejected the prompt: You've hit your limit \u00b7 resets 5pm"),
)
RATE_LIMIT = ('{"session_id":"S1","seq":20,"event":{"RateLimit":{"info":{"status":"usage limit reached",'
              '"resets_at":"2026-12-20T18:00:00Z","kind":"five_hour"}}}}\n'
              '{"session_id":"S1","seq":21,"event":{"Stopped":{"reason":"rate_limited"}}}')
STATUS = '{"session_id": "S1", "highest_seq": 14, "lowest_seq": 1}'
NO_EVENTS = '{"session_id": "S1", "highest_seq": 0, "lowest_seq": 0}'


class AcpStall(Case):
    """A structured work session has no pane: its transcript is read through aoe acp, and any failure of that is no stall."""

    def acp(self, status=0, notices=NOTICE, recent="[agent] working\n" + NOTICE + "\n", history_code=0, status_out=STATUS, frames=""):
        calls = self.aoe_calls

        def run(args, timeout=60):
            calls.append(list(args))
            if "acp" in args and "status" in args:
                return status, status_out, ""
            if "history" in args:
                if "--json" in args and "--since" in args:  # aoe's --since is exclusive
                    since = int(args[args.index("--since") + 1])
                    return history_code, "\n".join(f for f in frames.split("\n") if '"seq":' not in f or int(f.split('"seq":')[1].split(",")[0]) > since), ""
                return history_code, frames if "--json" in args else notices if "--role" in args else recent, ""
            return Case.fake_aoe(self, args, timeout)
        self.w.run_aoe = run

    def history_calls(self):
        return [a for a in self.aoe_calls if "history" in a]

    def test_an_acp_session_is_read_from_its_history_and_never_captured(self):
        self.started()
        self.w.orch.take()
        self.acp()
        self.w.session_status("S1", "Idle")
        (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]
        self.assertEqual((ev["stall"], ev["capture"]), ("error", "aoe acp history S1 --last 20"))
        self.assertTrue(self.history_calls())
        self.assertFalse(any("capture" in a for a in self.aoe_calls), self.aoe_calls)

    def test_a_start_reads_what_became_of_a_session_while_the_desk_was_away(self):
        self.started()
        self.acp()
        s, call = self.w.store.data["sessions"]["S1"], self.w.call
        shown = [{"session_id": "other", "status": "Running"}, {"session_id": "S1", "status": "Idle"}]
        works = [{"session_id": "S1", "status": "Running"}]
        for held, answer, view, now, told in (
                ("Running", shown, 0, "Idle", ["Idle"]),
                ("Idle", shown, 0, "Idle", []),
                ("Idle", works, 0, "Running", ["Running"]),
                ("Running", works, 0, "Running", []),
                (None, works, 0, "Running", []),
                ("Running", HostError({"message": "no"}), 0, "Running", []),
                ("Running", shown, 1, "Running", [])):  # a terminal session: the listing says it
            with self.subTest(held=held, answer=answer, view=view):
                def fake(m, p=None, **kw):
                    if m != "sessions.status.list":
                        return call(m, p, **kw)
                    if isinstance(answer, HostError):
                        raise answer
                    return {"at": "2026-12-15T12:00:00Z", "sessions": answer}
                self.w.call = fake
                self.acp(status=view)
                self.w.acp_known.clear()
                s.update({"acp": False, "lastStatus": held})
                self.w.orch.take()
                self.w.start()
                self.assertEqual((s["lastStatus"], [e["status"] for e in self.w.orch.take()["events"] if e["type"] == "session_status"]), (now, told))

    def test_a_status_event_older_than_the_read_at_the_start_changes_nothing(self):
        self.started()
        self.acp()
        s, item = self.w.store.data["sessions"]["S1"], self.item()
        s["lastStatus"], stage = "Idle", item["stage"]
        self.w.call = lambda m, p=None, **kw: {"at": "2026-12-15T12:00:00.5+00:00", "sessions": [{"session_id": "S1", "status": "Running"}]}
        self.w.read_statuses()
        for at, to, now in (("2026-12-15T12:00:00.123456789+00:00", "Idle", "Running"), ("2026-12-15T12:00:00.500+00:00", "Idle", "Running"),
                            ("2026-12-15T12:00:01Z", "Waiting", "Waiting")):
            self.w.handle("session.status.changed", {"session_id": "S1", "to": to, "at": at})
            self.assertEqual(s["lastStatus"], now)
        self.assertEqual([e["status"] for e in self.w.orch.take()["events"] if e["type"] == "session_status"], ["Waiting"])
        self.assertEqual(item["stage"], stage)

    def test_a_session_left_behind_while_the_start_reads_stays_stopped(self):
        self.started()
        self.acp()
        s, run = self.w.store.data["sessions"]["S1"], self.w.run_aoe
        s["lastStatus"] = "Running"

        def left(args, timeout=60):  # new orchestrators are started while aoe is asked for its view
            self.w.host.listing.away.add("S1")
            self.w.session_status("S1", "Stopped")
            return run(args, timeout)
        self.w.run_aoe = left
        self.w.call = lambda m, p=None, **kw: {"at": "2026-12-15T12:00:00Z", "sessions": [{"session_id": "S1", "status": "Running"}]}
        self.w.read_statuses()
        self.assertEqual(s["lastStatus"], "Stopped")

    def test_the_listing_tells_the_status_of_a_structured_session_in_another_profile(self):
        self.aoe["other"] = [{"id": "S1", "title": "t", "tool": "claude"}]
        self.started(profile="other")
        self.acp()
        s = self.w.store.data["sessions"]["S1"]
        s["acp"] = self.w.acp_known[("other", "S1")] = True
        self.aoe_status["S1"] = "running"
        self.w.start()
        self.assertEqual(s["lastStatus"], "Running")
        self.w.orch.take()
        self.aoe_status["S1"] = "idle"  # aoe sends no event for it
        self.w.sync_sessions()
        self.w.sync_sessions()
        self.assertEqual([e["status"] for e in self.w.orch.take()["events"] if e["type"] == "session_status"], ["Idle"])

    def test_one_that_went_on_while_the_desk_was_off_is_told_once(self):
        """Each look of the desk after a start: (aoe's status, its answer on the view: structured, terminal or none, the events)."""
        R, I, W, S = "Running", "Idle", "Waiting", "Stopped"
        cases = [("other", known, held, looks) for known in (False, True) for held, looks in (
            (I, ((R, "acp", [R]), (R, "acp", []), (I, "acp", [I]), (R, "acp", []))),  # the last is a turn like any other
            (W, ((R, "acp", [R]),)), (S, ((R, "acp", [R]),)), ("Error", ((R, "acp", [R]),)),
            (None, ((R, "acp", []), (R, "acp", []))), (R, ((R, "acp", []), (I, "acp", [I]))),
            (I, ((I, "acp", []), (R, "acp", []))), (I, ((W, "acp", [W]), (R, "acp", []))), (I, ((S, "acp", [S]), (R, "acp", []))))]
        cases += [("other", False, I, looks) for looks in (
            ((I, "none", []), (R, "acp", [])), ((R, "none", []), (R, "none", []), (R, "acp", [R]), (R, "acp", [])),
            ((R, "none", []), (I, "acp", [I]), (R, "acp", [])), ((R, "terminal", []), (R, "acp", [])))]
        cases += [(None, known, held, looks) for known in (False, True) for held, looks in (
            (I, ((R, "acp", [R]),)), (W, ((R, "acp", [R]),)), (S, ((R, "acp", [R]),)), (None, ((R, "acp", []),)), (R, ((R, "acp", []),)),
            (I, ((I, "acp", []),)), (R, ((I, "acp", [I]),)), (R, ((W, "acp", [W]),)), (R, ((S, "acp", [S]),)))]
        cases += [(None, False, I, ((R, view, None),)) for view in ("none", "terminal")]  # not read: it keeps its status
        for profile, known, held, looks in cases:
            with self.subTest(profile=profile, known=known, held=held, looks=looks):
                self.setUp()
                self.aoe["other"] = []
                self.started(profile=profile)
                s = self.w.store.data["sessions"]["S1"]
                s.update({"lastStatus": held, **({"acp": True} if known else {})})
                for shown, view, events in looks:
                    self.acp(status=int(view == "none"), status_out=STATUS if view == "acp" else '{"highest_seq": 0}')
                    self.aoe_status["S1"] = shown.lower()
                    self.w.call = lambda m, p=None, **kw: {"at": "2026-12-15T12:00:00Z", "sessions": [{"session_id": "S1", "status": shown}]}
                    self.w.sync_sessions() if profile else self.w.read_statuses()
                    told = [e["status"] for e in self.w.orch.take()["events"] if e["type"] == "session_status"]
                    self.assertEqual((s["lastStatus"], told), (held, []) if events is None else (shown, events))

    def test_the_row_read_at_the_start_is_the_first_look(self):
        for held, first, events in (("Idle", "Idle", []), ("Idle", "Running", ["Running"]), ("Idle", "Waiting", ["Waiting"]),
                                    ("Running", "Idle", ["Idle"])):  # each runs at the first sync
            with self.subTest(held=held, first=first):
                self.setUp()
                self.aoe["other"] = []
                self.started(profile="other")
                self.acp()
                s = self.w.store.data["sessions"]["S1"]
                s["lastStatus"], self.aoe_status["S1"] = held, first.lower()
                s["resumed"] = held == "Running"  # not told before the restart
                self.w.read_statuses = lambda: self.aoe_status.update(S1="running")  # between the start's listing and the first sync
                self.w.start()
                self.assertEqual((s["lastStatus"], [e["status"] for e in self.w.orch.take()["events"] if e["type"] == "session_status"]), ("Running", events))

    def test_one_that_went_on_is_told_once_also_when_the_worker_restarts_before_aoe_says_its_view(self):
        self.aoe["other"] = []
        self.started(profile="other")
        self.w.store.data["sessions"]["S1"]["lastStatus"] = "Idle"
        self.aoe_status["S1"] = "running"
        told = []
        for probe in (1, 1, 0, 0):  # it fails, and fails again after a restart
            self.acp(status=probe)
            self.w.sync_sessions()
            told.append([e["status"] for e in self.w.orch.take()["events"] if e["type"] == "session_status"])
            self.w = self.rebuilt()
        self.assertEqual(told, [[], [], ["Running"], []])

    def test_a_stored_status_never_replaces_a_structured_sessions_live_one(self):
        self.started()
        self.listed[0]["status"] = "Idle"
        s = self.w.store.data["sessions"]["S1"]
        s.update(acp=True, lastStatus="Running", profile="main")  # the plugin's own, which aoe can't confirm now
        self.w.cfg["profile"], run = "", self.w.run_aoe
        self.w.run_aoe = lambda args, timeout=60: (1, "", "no") if args[:2] == ["profile", "list"] or "main" in args else run(args, timeout)
        self.w.sync_sessions()
        self.assertTrue(self.w.foreign("main"))
        self.assertEqual(s["lastStatus"], "Running")

    def test_the_view_is_asked_once_for_each_session(self):
        self.started()
        self.acp()
        self.w.session_status("S1", "Idle")
        self.w.session_status("S1", "Waiting")
        # the view is probed once; the quota read asks for its bound at each check, with no frame raised yet
        self.assertEqual(len([a for a in self.aoe_calls if "status" in a and "acp" in a]), 3)

    def test_a_failing_acp_call_is_no_stall_and_no_crash(self):
        self.started()
        self.w.orch.take()
        for kw in ({"history_code": 1}, {"notices": "", "recent": ""}, {"notices": "\x00 garbled {{", "recent": "other"}):
            self.acp(**kw)
            self.w.acp_known.clear()
            self.aoe_calls.clear()
            self.w.session_status("S1", "Running")  # the status has to change, or the worker does not look
            self.w.session_status("S1", "Idle")
            self.assertTrue(self.history_calls(), kw)  # the call happened
            self.assertEqual([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"], [], kw)
            self.assertNotIn("stall", self.w.store.data["sessions"]["S1"])
        self.assertFalse(any("capture" in a for a in self.aoe_calls), self.aoe_calls)

    def test_a_failed_quota_read_keeps_the_notice_scan(self):
        self.started()
        self.w.orch.take()
        for kw in ({"frames": "not json"}, {"status_out": "not json"}):  # the first read also caches the view
            self.acp(**kw)
            self.w.session_status("S1", "Running")
            self.w.session_status("S1", "Idle")
            (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]
            self.assertEqual(ev["stall"], "error", kw)
            self.w.store.data["sessions"]["S1"].pop("stall", None)
            self.w.acp_said.clear()

    def test_a_session_that_acp_does_not_know_is_captured_as_before(self):
        self.started()
        self.w.orch.take()
        self.acp(status=1)
        self.panes["S1"] = QUOTA_PANE
        self.w.session_status("S1", "Idle")
        (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]
        self.assertEqual(ev["capture"], "aoe session capture S1 -n 40 --strip-ansi")
        self.assertFalse(self.history_calls())

    def test_a_notice_still_in_the_history_after_a_recovery_is_not_raised_again(self):
        self.started()
        self.w.orch.take()
        self.acp()
        self.w.session_status("S1", "Idle")
        self.assertEqual(len([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]), 1)
        self.w.session_status("S1", "Running")  # it recovered and did a short turn
        self.assertNotIn("stall", self.w.store.data["sessions"]["S1"])
        self.w.session_status("S1", "Idle")
        self.assertEqual([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"], [])
        w2 = self.rebuilt()  # a restart after the recovery: the old notice is still in the history
        w2.check_stall("S1")
        self.assertEqual([e for e in w2.orch.take()["events"] if e["type"] == "session_stalled"], [])
        self.assertNotIn("stall", w2.store.data["sessions"]["S1"])
        # a second failure with the same text is a notice further on in the history: raised again
        self.acp(notices=NOTICE + "\n" + NOTICE, recent="[agent] retrying\n" + NOTICE + "\n")
        self.w.session_status("S1", "Running")
        self.w.session_status("S1", "Idle")
        self.assertEqual(len([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]), 1)
        self.w.session_status("S1", "Running")
        self.w.session_status("S1", "Idle")  # and that one, still in the window, is not raised twice
        self.assertEqual([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"], [])

    def test_a_failed_history_read_keeps_what_was_raised(self):
        self.started()
        self.w.orch.take()
        self.acp()
        self.w.session_status("S1", "Idle")
        self.acp(history_code=1)
        self.w.session_status("S1", "Waiting")
        self.assertIn("stall", self.w.store.data["sessions"]["S1"])
        self.acp()
        self.w.session_status("S1", "Idle")
        self.assertEqual(len([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]), 1)
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "status": "idle", "settings": {"acp": True}})
        self.w.settings["orchestrator_acp"] = True  # ensure() retires a session started with other settings
        self.acp()
        self.w.orch_status("Idle")
        shown = self.w.store.data["orchStall"]
        self.acp(history_code=1)
        self.w.orch_status("Waiting")
        self.assertEqual(self.w.store.data["orchStall"], shown)

    def test_an_acp_orchestrators_stall_is_read_from_its_history_and_never_captured(self):
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "status": "idle", "settings": {"acp": True}})
        self.w.settings["orchestrator_acp"] = True  # ensure() retires a session started with other settings
        self.acp()
        self.w.orch_status("Idle")
        self.assertEqual(self.w.store.data["orchStall"]["session"], "O1")
        self.assertEqual(self.w.store.data["orchStall"]["kind"], "error")
        self.assertNotIn("session_stalled", [e["type"] for e in o["events"]])
        self.assertTrue([a for a in self.history_calls() if "O1" in a])
        self.w.orch_status("Idle")  # no transition: not read again
        n = len(self.history_calls())
        self.w.orch_status("Running")
        self.assertIsNone(self.w.store.data["orchStall"])
        self.w.orch_status("Idle")  # the old notice still in the history: not shown again
        self.assertIsNone(self.w.store.data["orchStall"])
        self.assertGreater(len(self.history_calls()), n)
        self.assertFalse(any("capture" in a for a in self.aoe_calls), self.aoe_calls)

    def rebuilt(self):
        """A new worker on the same store, as after a restart."""
        self.w.save()
        w2 = Worker(DESK, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        for k in ("cfg", "call", "projects", "aoe_dir", "disk_free_gb", "run_aoe"):
            setattr(w2, k, getattr(self.w, k))
        w2.orch = w2.make_orch()
        return w2

    def test_a_restarted_worker_does_not_raise_a_notice_again(self):
        self.started()
        self.acp()
        self.w.session_status("S1", "Idle")
        self.w.orch.take()
        w2 = self.rebuilt()
        self.assertEqual(w2.acp_said, self.w.acp_said)
        self.assertTrue(w2.acp_said)
        w2.refresh(force=True)
        self.assertEqual([e for e in w2.orch.take()["events"] if e["type"] == "session_stalled"], [])
        self.assertIn("stall", w2.store.data["sessions"]["S1"])

    def test_a_restarted_worker_does_not_show_an_orchestrators_notice_again_after_a_recovery(self):
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "status": "idle", "settings": {"acp": True}})
        self.w.settings["orchestrator_acp"] = True  # ensure() retires a session started with other settings
        self.acp()
        self.w.orch_status("Idle")
        self.w.orch_status("Running")
        self.assertIsNone(self.w.store.data["orchStall"])
        w2 = self.rebuilt()
        w2.orch_seen_status = "Idle"
        w2.check_stall("O1", orch=True)
        self.assertIsNone(w2.store.data["orchStall"])

    def test_a_restarted_worker_does_not_show_an_orchestrators_notice_again(self):
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "status": "idle", "settings": {"acp": True}})
        self.w.settings["orchestrator_acp"] = True  # ensure() retires a session started with other settings
        self.acp()
        self.w.orch_status("Idle")
        first = dict(self.w.store.data["orchStall"])
        w2 = self.rebuilt()
        w2.orch_seen_status = "Idle"
        w2.check_stall("O1", orch=True)
        self.assertEqual(w2.store.data["orchStall"], first)
        self.assertEqual(w2.store.data["orchStall"]["at"], first["at"])

    def test_the_listed_status_of_a_structured_session_is_not_its_live_status(self):
        # sessions.list reads the disk, where aoe never stores a structured session's live status
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "settings": {"acp": True}})
        self.w.orch.on_status("Running")
        self.w.orch_seen_status = "Running"
        self.listed.append({"id": "O1", "status": "Idle"})
        self.w.sync_sessions()
        self.assertEqual((o["status"], self.w.orch.host_status, self.w.orch_seen_status), ("thinking", "Running", "Running"))

    def acp_orch(self):
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "briefed": True, "settings": {"acp": True}})
        self.w.settings["orchestrator_acp"] = True  # ensure() retires a session started with other settings
        self.listed.append({"id": "O1", "status": "Idle"})
        return o

    def test_a_structured_orchestrators_status_unread_at_start_is_read_at_a_later_sync(self):
        o = self.acp_orch()
        self.w.orch.sleep = lambda s: None
        self.acp(status=1)
        self.w.forget_gone_at_start()
        self.assertIsNone(self.w.orch.host_status)
        self.acp(notices="", recent="", frames=frames({"UserPromptSent": {"text": "go"}}, {"Stopped": {"reason": "prompt_complete"}}))
        self.w.sync_sessions()
        self.assertEqual((self.w.orch.host_status, o["status"]), ("Idle", "idle"))

    def test_a_structured_orchestrators_status_that_stays_unread_is_tried_once_per_sync(self):
        self.acp_orch()
        self.acp(status=1)
        for _ in range(3):
            self.w.sync_sessions()
        self.assertIsNone(self.w.orch.host_status)
        self.assertEqual(len([a for a in self.aoe_calls if "acp" in a and "status" in a]), 3)

    def test_a_known_structured_work_session_keeps_its_stall_through_a_sync(self):
        self.started()
        self.acp()
        self.w.session_status("S1", "Idle")
        self.assertIn("stall", self.w.store.data["sessions"]["S1"])
        self.listed[0]["status"] = "Running"
        self.w.sync_sessions()
        self.assertIn("stall", self.w.store.data["sessions"]["S1"])
        self.assertEqual(self.w.store.data["sessions"]["S1"]["lastStatus"], "Idle")

    def test_a_structured_session_known_from_its_record_ignores_a_stale_listed_status_after_a_restart(self):
        self.started()
        self.acp(notices="", recent="")  # no stall, so the record holds no position either
        self.w.session_status("S1", "Idle")
        self.assertEqual(self.w.store.data["sessions"]["S1"].get("stall"), None)
        self.assertTrue(self.w.store.data["sessions"]["S1"]["acp"])
        w2 = self.rebuilt()
        self.assertEqual(w2.acp_known, {})
        self.listed[0]["status"] = "Running"
        w2.sync_sessions()
        self.assertEqual(w2.store.data["sessions"]["S1"]["lastStatus"], "Idle")

    def test_a_structured_session_known_from_its_record_is_read_from_its_history_when_the_probe_fails(self):
        self.started()
        self.acp(status=1, status_out="")  # the probe can not answer
        rec = self.w.store.data["sessions"]["S1"]
        rec["acp"] = True
        rec["stall"] = {"kind": "error", "line": "API Error: 529 overloaded_error", "pos": 1, "at": "2026-12-20T10:00:00Z"}
        w2 = self.rebuilt()
        self.aoe_calls.clear()
        w2.session_status("S1", "Idle")
        self.assertFalse(any("capture" in a for a in self.aoe_calls), self.aoe_calls)
        self.assertTrue(self.history_calls())
        self.assertIn("stall", w2.store.data["sessions"]["S1"])

    def test_a_record_without_the_flag_takes_the_listed_status(self):
        self.started()
        self.w.session_status("S1", "Idle")
        self.assertNotIn("acp", self.w.store.data["sessions"]["S1"])
        self.listed[0]["status"] = "Running"
        w2 = self.rebuilt()
        w2.sync_sessions()
        self.assertEqual(w2.store.data["sessions"]["S1"]["lastStatus"], "Running")

    def test_a_terminal_session_still_takes_the_listed_status(self):
        self.started()
        self.w.session_status("S1", "Idle")
        self.listed[0]["status"] = "Running"
        self.w.sync_sessions()
        self.assertEqual(self.w.store.data["sessions"]["S1"]["lastStatus"], "Running")

    def since_of(self):
        """The --since each quota read of the history asked for."""
        return [a[a.index("--since") + 1] for a in self.aoe_calls if "--since" in a]

    def test_a_rate_limit_frame_raises_a_quota_stall_that_the_notice_read_never_lists(self):
        self.started()
        self.w.orch.take()
        self.acp(notices="", recent="", frames=RATE_LIMIT)
        self.w.session_status("S1", "Idle")
        (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]
        self.assertEqual((ev["stall"], ev["line"]), ("quota", "usage limit reached (five_hour); resets 2026-12-20T18:00:00Z"))
        self.assertEqual(self.w.store.data["sessions"]["S1"]["stall"]["rl"], 20)
        self.assertEqual(self.since_of(), ["0"])  # highest_seq 14, less 40, is none

    def test_a_rate_limit_frame_the_session_resumed_from_is_no_stall(self):
        self.started()
        self.w.orch.take()
        resumed = '{"session_id":"S1","seq":22,"event":{"RateLimitAutoResumed":{}}}\n'
        self.acp(notices="", recent="", frames=RATE_LIMIT + "\n" + resumed)
        self.w.session_status("S1", "Idle")
        self.assertEqual([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"], [])
        self.assertNotIn("stall", self.w.store.data["sessions"]["S1"])
        self.assertIsNone(scan_rate_limit(RATE_LIMIT + "\n" + resumed))
        later = RATE_LIMIT.replace('"seq":20', '"seq":23')  # a newer stop after the resume counts again
        self.assertEqual(scan_rate_limit(RATE_LIMIT + "\n" + resumed + "\n" + later)["rl"], 23)

    def test_the_same_old_rate_limit_frame_is_not_raised_twice(self):
        self.started()
        self.acp(notices="", recent="", frames=RATE_LIMIT)
        self.w.session_status("S1", "Idle")
        self.w.orch.take()
        # a restarted worker has the marker from the stored stall, and does not raise it again
        w2 = self.rebuilt()
        w2.refresh(force=True)
        self.assertEqual([e for e in w2.orch.take()["events"] if e["type"] == "session_stalled"], [])
        self.w.session_status("S1", "Running")
        self.w.session_status("S1", "Idle")  # the frame is still in the history
        self.assertEqual([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"], [])
        self.assertEqual(self.since_of(), ["0", "19", "19"])  # each later read starts just before the raised frame, which is exclusive

    def test_a_raised_quota_stall_is_kept_while_its_frame_is_the_latest_and_cleared_by_a_resume(self):
        self.started()
        self.w.orch.take()
        self.acp(notices="", recent="", frames=RATE_LIMIT)
        self.w.session_status("S1", "Idle")
        self.assertEqual(self.w.store.data["sessions"]["S1"]["stall"]["rl"], 20)
        self.w.check_stall("S1")  # the frame is the latest still: the quota stop goes on
        self.assertEqual(self.w.store.data["sessions"]["S1"]["stall"]["rl"], 20)
        self.assertEqual(len([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]), 1)
        self.acp(notices="", recent="", frames=RATE_LIMIT + "\n" + '{"session_id":"S1","seq":22,"event":{"RateLimitAutoResumed":{}}}')
        self.w.check_stall("S1")
        self.assertNotIn("stall", self.w.store.data["sessions"]["S1"])

    def test_a_garbled_history_line_is_a_failed_read_that_keeps_what_was_raised(self):
        self.started()
        self.w.orch.take()
        self.acp(notices="", recent="", frames=RATE_LIMIT)
        self.w.session_status("S1", "Idle")
        self.acp(notices="", recent="", frames=RATE_LIMIT + "\n{{ garbled")
        self.w.session_status("S1", "Waiting")
        self.assertEqual(self.w.acp_stall("S1", ""), False)
        self.assertEqual(self.w.store.data["sessions"]["S1"]["stall"]["rl"], 20)
        self.assertEqual(len([e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]), 1)
        with self.assertRaises(ValueError):
            scan_rate_limit("{{ garbled")
        self.assertIsNone(scan_rate_limit('{"seq": 1, "event": "odd"}\n[1]\n\n'))

    def test_a_terminal_session_that_exits_zero_with_no_events_is_not_acp(self):
        self.started()
        self.w.orch.take()
        self.acp(status_out=NO_EVENTS)
        self.panes["S1"] = QUOTA_PANE
        self.w.session_status("S1", "Idle")
        (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "session_stalled"]
        self.assertEqual(ev["capture"], "aoe session capture S1 -n 40 --strip-ansi")
        self.assertFalse(self.history_calls())
        self.assertEqual(self.w.acp_known, {})

    def test_a_probe_that_fails_or_says_nothing_is_asked_again(self):
        self.started()
        self.w.orch.take()
        self.panes["S1"] = "All done.\n> "
        for kw in ({"status": 1, "status_out": ""}, {"status_out": "garbled"}, {"status_out": NO_EVENTS}):
            self.acp(**kw)
            self.w.session_status("S1", "Idle")
            self.w.session_status("S1", "Waiting")
        self.assertEqual(self.w.acp_known, {})
        self.assertEqual(len([a for a in self.aoe_calls if "status" in a and "acp" in a]), 6)
        self.acp()  # it has events now: it is one, and kept
        self.w.session_status("S1", "Idle")
        self.assertEqual(list(self.w.acp_known.values()), [True])

    def test_every_attached_session_gets_the_pane_capture_and_the_history_lines_with_its_profile(self):
        for view in ("structured", "terminal"):
            self.setUp()
            self.acp(**({} if view == "structured" else {"status_out": NO_EVENTS}))
            _plan, out = self.started(profile="other")
            self.assertEqual((out["capture"], out["history"], "approve" in out),
                             ("aoe -p other session capture S1 -n 40 --strip-ansi", "aoe -p other acp history S1 --last 20", False), view)

    def test_scan_acp_reads_a_signed_out_agent_as_an_auth_stall(self):
        n = "[notice] Agent startup error: Authentication required"
        self.assertEqual(scan_acp(n, "[agent] x\n" + n), {"kind": "auth", "line": "Agent startup error: Authentication required", "pos": 1})
        self.assertIsNone(scan_acp(n, "[agent] moved on\n"))

    def test_scan_acp_wants_a_fresh_notice_of_the_known_kinds(self):
        self.assertEqual(scan_acp(NOTICE, "x\n" + NOTICE)["kind"], "error")
        for kind, n in NOTICES:
            self.assertEqual(scan_acp(n, "[agent] x\n" + n)["kind"], kind, n)
        self.assertIsNone(scan_acp(NOTICE, "[agent] moved on\n"))  # not among the recent entries
        for n in ("[notice] session started", "[notice] info: Stop says: 1 checkpoint saved",
                  '[notice] warning: MCP server "x" failed to start: Its tools are unavailable in this session.',
                  "[notice] prompt failed: the agent rejected the prompt: Internal error: Claude ended the turn without returning results"):
            self.assertIsNone(scan_acp(n, n), n)  # a lifecycle notice that is no error is no stall
        # the agent spoke or ran a tool after the notice: it went past it
        for after in ("[agent] I fixed it", "[tool] ls"):
            self.assertIsNone(scan_acp(NOTICE, f"[agent] hi\n{NOTICE}\n{after}\n  more"), after)
        self.assertEqual(scan_acp(NOTICE, f"{NOTICE}\n[notice] info: x\n")["kind"], "error")  # another notice is no going past
        self.assertEqual(scan_acp(NOTICE, f"[tool] ls\n{NOTICE}\n")["kind"], "error")  # before it
        both = "[notice] session started\n" + NOTICE + "\n  more of it\n[notice] session started"
        self.assertEqual(scan_acp(both, both)["pos"], 2)  # the second notice of the history
        self.assertIsNone(scan_acp(None, None))


def frames(*events):
    """A history as `aoe acp history --json` prints it: one frame per line."""
    return "\n".join(json.dumps({"session_id": "S1", "seq": i + 1, "event": e}) for i, e in enumerate(events))


class AcpStatus(unittest.TestCase):
    """A structured session's status from the tail of its history, since aoe keeps no live one on disk."""
    PROMPT, TURN, CHUNK = {"UserPromptSent": {"text": "go"}}, {"TurnStarted": {"generation": 1, "ordinal": 2}}, {"AgentMessageChunk": {"text": "x"}}

    def stop(self, reason="prompt_complete"):
        return {"Stopped": {"reason": reason}}

    def test_a_prompt_or_turn_after_the_last_stop_is_running(self):
        self.assertEqual(acp_status(frames(self.PROMPT, self.TURN, self.CHUNK)), "Running")
        self.assertEqual(acp_status(frames(self.PROMPT, self.stop(), self.TURN, self.CHUNK, {"UsageUpdated": {}})), "Running")

    def test_a_stop_with_nothing_newer_is_idle_whatever_its_reason(self):
        for reason in ("prompt_complete", "user_stopped", "idle_auto_stop", "cancelled"):
            self.assertEqual(acp_status(frames(self.PROMPT, self.TURN, self.CHUNK, self.stop(reason), {"UsageUpdated": {}})), "Idle", reason)

    def test_a_failed_prompt_is_error_until_a_new_one(self):
        fail = [self.PROMPT, {"PromptRuntimeError": {"message": "API Error"}}, {"PromptRejected": {"reason": "prompt_failed"}}]
        self.assertEqual(acp_status(frames(*fail)), "Error")
        self.assertEqual(acp_status(frames(*fail, self.stop("prompt_rejected"))), "Error")
        self.assertEqual(acp_status(frames(*fail, self.stop("prompt_rejected"), self.stop("idle_auto_stop"))), "Error")
        self.assertEqual(acp_status(frames(self.PROMPT, self.stop("prompt_rejected"))), "Error")
        self.assertEqual(acp_status(frames(*fail, self.stop("prompt_rejected"), self.PROMPT)), "Running")
        self.assertEqual(acp_status(frames(*fail, self.stop("prompt_rejected"), self.PROMPT, self.stop())), "Idle")

    def test_an_unanswered_request_is_waiting(self):
        ask = {"ApprovalRequested": {"approval": {"nonce": "n1", "tool_call": {}}}}
        ask2 = {"ElicitationRequested": {"elicitation": {"nonce": "n2", "message": "?"}}}
        self.assertEqual(acp_status(frames(self.PROMPT, self.TURN, ask)), "Waiting")
        self.assertEqual(acp_status(frames(self.PROMPT, self.TURN, ask2, self.CHUNK)), "Waiting")
        self.assertEqual(acp_status(frames(self.PROMPT, self.TURN, ask, {"ApprovalResolved": {"nonce": "n2"}})), "Waiting")

    def test_an_answered_request_is_not_waiting(self):
        ask = {"ApprovalRequested": {"approval": {"nonce": "n1", "tool_call": {}}}}
        done = {"ElicitationResolved": {"nonce": "n9", "outcome": "Accepted"}}  # one the tail did not start with
        self.assertEqual(acp_status(frames(done, self.PROMPT, self.TURN, ask, {"ApprovalResolved": {"nonce": "n1", "decision": "Allow"}})), "Running")
        self.assertEqual(acp_status(frames(self.PROMPT, ask, self.stop("cancelled"))), "Idle")  # a stop ends what it asked

    def test_a_startup_error_as_the_latest_frame_says_nothing(self):
        boom = {"AgentStartupError": {"message": "agent transport closed"}}
        self.assertIsNone(acp_status(frames(self.PROMPT, self.stop(), boom)))
        self.assertEqual(acp_status(frames(boom, self.PROMPT)), "Running")
        self.assertIsNone(acp_status(""))
        self.assertIsNone(acp_status(frames(self.CHUNK)))

    def test_a_fresh_session_with_only_its_startup_frames_is_idle_when_the_whole_history_was_read(self):
        startup = ({"ConfigOptionsUpdated": {"config_options": []}}, {"ModesAvailable": {}}, {"AvailableCommandsUpdated": {}})
        for frame in startup:
            history = frames({"AuthStatusUpdated": {}}, frame, {"CurrentModeChanged": {"current_mode_id": "auto"}})
            self.assertEqual(acp_status(history, whole=True), "Idle")
            self.assertIsNone(acp_status(history))  # a tail may start inside a turn

    def test_startup_frames_do_not_make_a_session_idle_that_has_begun_a_turn(self):
        config = {"ConfigOptionsUpdated": {"config_options": []}}
        self.assertEqual(acp_status(frames(config, self.PROMPT), whole=True), "Running")
        self.assertEqual(acp_status(frames(config, self.TURN), whole=True), "Running")
        self.assertIsNone(acp_status(frames(config, self.CHUNK)))  # a tail from the middle of a turn
        self.assertEqual(acp_status(frames(config, {"PromptRejected": {}}), whole=True), "Error")
        self.assertEqual(acp_status(frames(config, {"ApprovalRequested": {"approval": {"nonce": "n1"}}}), whole=True), "Waiting")
        self.assertIsNone(acp_status(frames(config, {"AgentStartupError": {"message": "boom"}}), whole=True))

    def test_a_line_that_is_not_json_raises(self):
        with self.assertRaises(ValueError):
            acp_status(frames(self.PROMPT) + "\n{{ garbled")
