"""Stall alerts: a session that stopped on a billing, quota or API error, read from the bottom of
its pane when it turns Idle, Waiting or Error and at each refresh; the orchestrator's own on the page."""
from desk_core.stall import scan
from tests.base import Case
from tests.helpers import page_of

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
