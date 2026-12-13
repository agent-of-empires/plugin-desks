"""The orchestrator as a terminal session: the desk creates it with the aoe CLI, types one-line
messages into it, keeps the events it reads with review.events, and replaces it when it fails,
goes, or its settings change. A store from the structured orchestrator migrates."""
import io
import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

from tests.review.compat import commands
from desk_core import orchestrator as O
from desk_core.config import Config
from desk_core.rpc import HostError
from desk_core.store import Store
from desks.review import legacy
from tests.review.compat import Worker, brief_text
from tests.review.helpers import REPO, FakeGh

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
        self.w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": REPO, "maintainer": "alice", "profile": "work", "desk_instructions": "Test desk rules.\n- Keep at most 3 work sessions at a time."})
        self.w.cfg["aoe"] = "/bin/aoe"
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
        self.w.spawn = lambda argv, done: (self.spawned.append(argv), done(*self.create))
        self.w.orch = self.w.make_orch()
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
        text = brief_text(self.w.cfg, "")
        self.assertIn("ask these plain questions one at a time", text)
        self.assertIn("Once they agree, and only then", text)
        self.assertNotIn("How the desk works", text)
        for name in ("review.review.start", "review.github.read"):
            self.assertIn("not set up yet", commands.run(self.w, name, {"repo": REPO, "kind": "pr", "num": 17})["error"])
        # the instructions saved: the full brief goes out once its turn ends
        self.status("Idle")
        self.calls.clear()
        commands.run(self.w, "review.instructions.put", {"text": "## What to watch\n- acme/widgets", "why": "Set up"})
        self.w.orch.nudge()
        (brief,) = self.sent()
        self.assertEqual(brief, "You are the review desk orchestrator. Run aoe -p work plugin call "
                                "dev.njbrake.desks review.brief --params '{}' and follow it.")

    def test_a_desk_with_instructions_gets_the_full_brief(self):
        self.w.orch.refresh()
        (first,) = self.sent()
        self.assertNotIn("not set up", first)
        text = brief_text(self.w.cfg, "")
        self.assertIn("How the desk works", text)
        self.assertIn("Test desk rules.\n- Keep at most 3 work sessions at a time.", text)
        self.assertNotIn("ask these plain questions", text)

    def test_the_brief_holds_style_and_media_as_guidance_not_code(self):
        text = brief_text(self.w.cfg, "")
        self.assertIn("check every text against the desk instructions' posting style", text)
        self.assertIn('"style" is the posting style the review\'s texts follow', text)
        self.assertIn('review.card.put {"key", "media": [<url> or {"url", "caption"}]}, at most 4', text)
        self.assertIn("Every word a card says about its item is yours", text)
        self.assertIn("Code writes no facts, summaries or advice there", text)
        self.assertIn('until you do, a card shows "No note yet"', text)
        self.assertIn("write what it bypasses and why in the body too", text)
        for gone in ("footer", "_Note:", "honestly", "150 words", "one line of facts", "a CI chip"):
            self.assertNotIn(gone, text, gone)

    def test_both_briefs_send_missing_features_to_the_plugins_issues_and_post_nothing(self):
        url = "https://github.com/agent-of-empires/plugin-desks/issues"
        full = brief_text(self.w.cfg, "")
        self.w.cfg["desk_instructions"] = ""
        setup = brief_text(self.w.cfg, "")
        self.assertNotIn("How the desk works", setup)
        for text in (full, setup):
            self.assertIn(url, text)
            self.assertIn("a short drafted issue they can paste", text)
            self.assertIn("Never post it yourself", text)


class Create(Desk):
    def test_the_default_create_is_a_terminal_claude_in_the_desks_folder(self):
        self.w.orch.refresh()
        (argv,) = self.spawned
        self.assertEqual(argv, ["/bin/aoe", "-p", "work", "add", self.w.orch.home, "-t", "Review orchestrator", "-g",
                                "Review desk", "--terminal-view", "--tool", "claude", "--extra-args",
                                "--permission-mode auto", "-l"])
        self.assertEqual((self.o["session"], self.o["gen"], self.o["status"]), ("O1", 1, "thinking"))
        (brief,) = self.sent()
        self.assertEqual(brief, "You are the review desk orchestrator. Run aoe -p work plugin call "
                                "dev.njbrake.desks review.brief --params '{}' and follow it.")
        self.assertTrue(self.o["briefed"])

    def test_another_agent_gets_no_claude_flags(self):
        self.w.settings = {"orchestrator_agent": "codex", "orchestrator_model": "gpt-5"}
        self.assertEqual(self.w.orch.argv()[-4:], ["codex", "--extra-args", "--model gpt-5", "-l"])

    def test_the_title_is_the_desks(self):
        """Each orchestrator is titled by its desk; the old plugin's title setting is gone."""
        self.assertEqual(self.w.orch.title(), "Review orchestrator")

    def test_a_failed_create_shows_why_and_a_second_blocks_until_retry(self):
        self.create = (1, "", "Error: unknown tool 'claud'\n")
        self.w.orch.refresh()
        self.assertEqual((self.o["session"], self.o["status"], self.o["fails"]), (None, "unavailable", 1))
        self.assertEqual(self.o["failure"]["reason"], "Error: unknown tool 'claud'")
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
        self.status("Idle")
        self.assertIsNone(self.w.orch.public()["failure"])

    def test_a_title_an_earlier_session_holds_is_numbered_without_a_failure(self):
        answers = [(1, "", "Error: a session titled 'Review orchestrator' already exists here\nTip: use a different title or remove "
                             "the existing session first\n"), (0, "ID: O2", "")]
        self.w.orch.spawn = lambda argv, done: (self.spawned.append(argv), done(*answers.pop(0)))
        self.o["gen"] = 4
        self.w.orch.refresh()
        self.assertEqual([a[a.index("-t") + 1] for a in self.spawned], ["Review orchestrator", "Review orchestrator 5"])
        self.assertEqual((self.o["session"], self.o["title"], self.o["fails"]), ("O2", "Review orchestrator 5", 0))

    def test_the_reason_is_aoes_error_line(self):
        self.create = (1, "", "Error: folder /nope does not exist\nTip: pick another folder\n")
        self.w.orch.refresh()
        self.assertEqual(self.o["failure"]["reason"], "Error: folder /nope does not exist")

    def test_output_without_an_id_is_a_failed_create(self):
        self.create = (0, "Created a session\n", "")
        self.w.orch.refresh()
        self.assertEqual(self.o["failure"]["code"], "create_failed")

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

    def test_a_create_in_flight_is_not_doubled(self):
        pending = []
        self.w.orch.spawn = lambda argv, done: pending.append(done)
        self.w.orch.ensure()
        self.w.orch.ensure()
        self.assertEqual(len(pending), 1)
        pending[0](0, "ID: O1", "")
        self.assertEqual(self.o["session"], "O1")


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

    def test_a_removed_session_is_replaced_without_counting_as_a_failure(self):
        self.started()
        self.create = (0, "ID: O2", "")
        self.w.on_lifecycle({"session_id": "O1", "kind": "trashed"})
        self.assertEqual((self.o["session"], self.o["old"], self.o["fails"]), (None, [], 0))
        self.w.tick()
        self.assertEqual(self.o["session"], "O2")

    def test_a_session_missing_from_the_listing_is_gone(self):
        self.started()
        self.w.call = lambda m, p=None, **kw: {"sessions": []} if m == "sessions.list" else {}
        self.w.sync_sessions()
        self.assertIsNone(self.o["session"])

    def test_a_command_it_runs_says_it_is_alive(self):
        self.w.orch.refresh()
        self.o["status"] = "starting"
        self.w.provider_call("provider.review.state", {})
        self.assertEqual(self.o["status"], "thinking")
        self.assertEqual(self.w.orch.public()["at"], self.o["seen"])


EV = "Run aoe -p work plugin call dev.njbrake.desks review.events --params '{}'."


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

    def test_a_decision_wakes_it_at_once_and_takes_the_waiting_events_along(self):
        self.started()
        self.clock.tick(minutes=1)
        self.w.orch.event({"type": "undone", "key": f"{REPO}#1"}, wake=False)
        self.w.orch.event({"type": "review_status", "status": "Idle", "session": "S1"})
        self.assertEqual(self.sent(), [])
        self.w.orch.event({"type": "decided", "key": f"{REPO}#3", "action": "approve"})
        (msg,) = self.sent()
        self.assertEqual(msg, f"Desk: 2 events, 1 decision. {EV}")
        # another decision while it works waits for it to be idle, then goes at once
        self.w.orch.event({"type": "decided", "key": f"{REPO}#4", "action": "merge"})
        self.assertEqual(len(self.sent()), 1)
        self.clock.tick(seconds=31)
        self.status("Idle")
        self.assertEqual(self.sent()[-1], f"Desk: 2 events, 2 decisions. {EV}")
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
        w2 = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        w2.cfg, w2.call, w2.spawn, w2.projects_read = self.w.cfg, self.w.call, self.w.spawn, True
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
        self.assertIn("review.state", msg)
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

    def test_a_gone_session_on_send_is_dropped(self):
        self.started()
        self.clock.tick(minutes=5)
        self.refuse = {"kind": "session_not_found", "message": "session not found"}
        self.w.orch.refresh()
        self.assertIsNone(self.o["session"])

    def test_a_brief_not_typed_yet_is_sent_again(self):
        self.refuse = {"kind": "session_transient", "message": "starting"}
        self.w.orch.refresh()
        self.assertFalse(self.o["briefed"])
        self.refuse = {}
        self.status("Idle")
        self.assertIn("review.brief", self.sent()[-1])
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
        out = commands.run(self.w, "review.brief", {})
        self.assertTrue(out["ok"])
        with open(out["file"]) as f:
            text = f.read()
        for needle in ("GitHub user alice", "pass `-p work` to every desk command", "PRs requesting alice",
                       "Alice wants short notes.", "Finding work", "gh search prs", "review.view.set",
                       "aoe -p work plugin call dev.njbrake.desks review.events --params '{}'"):
            self.assertIn(needle, text)
        self.assertNotIn("{p}", text)
        self.assertEqual(out["bytes"], len(text.encode()))
        self.assertTrue(self.o["briefed"])

    def test_events_are_read_once_with_notes_and_decisions_apart(self):
        self.w.orch.event({"type": "set_aside", "key": f"{REPO}#4"}, wake=False)
        self.w.orch.event({"type": "decided", "key": f"{REPO}#5", "action": "merge"}, wake=False)
        self.w.orch.note("GitHub read failed: acme/widgets: 502")
        out = commands.run(self.w, "review.events", {})
        self.assertEqual([e["type"] for e in out["events"]], ["set_aside"])
        self.assertEqual([e["type"] for e in out["decisions"]], ["decided"])
        self.assertEqual(out["notes"], ["GitHub read failed: acme/widgets: 502"])
        again = commands.run(self.w, "review.events", {})
        self.assertEqual((again["events"], again["decisions"], again["notes"]), ([], [], []))
        self.assertNotIn("instructions", again)

    def test_view_set_order_skips_and_memory(self):
        self.w.store.items[f"{REPO}#4"] = {"key": f"{REPO}#4", "kind": "pr", "num": 4, "state": "open"}
        out = commands.run(self.w, "review.view.set", {
            "order": [f"{REPO}#4", f"{REPO}#9", f"{REPO}#4"],
            "skips": [{"repo": REPO, "kind": "pr", "num": 7, "reason": "Rule 2: a bot PR nobody asked me about at all today"},
                      {"repo": "nope", "kind": "pr", "num": 1}],
            "memory": "x" * (O.MEMORY_LIMIT + 10)})
        self.assertTrue(out["ok"])
        self.assertEqual(self.o["order"], [f"{REPO}#4"])
        self.assertEqual(self.w.store.data["skips"], [{"repo": REPO, "kind": "pr", "num": 7,
                                       "reason": "A bot PR nobody asked me about at all today"}])
        self.assertEqual(len(self.o["memory"]), O.MEMORY_LIMIT)
        self.assertEqual(len(out["warnings"]), 3)
        self.assertFalse(commands.run(self.w, "review.view.set", {})["ok"])
        self.assertFalse(commands.run(self.w, "review.view.set", {"order": "x"})["ok"])

    def test_state_says_what_it_needs_to_decide(self):
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO, "permission": "admin"}]
        self.w.store.data["watch"] = [REPO]
        self.w.orch.event({"type": "set_aside", "key": f"{REPO}#4"}, wake=False)
        st = commands.run(self.w, "review.state", {})
        self.assertEqual((st["projects"][0]["repo"], st["watch"], st["pending"]), (REPO, [REPO], 1))
        for k in ("factCards", "order", "skips", "sessionsCounted", "cards", "sessions"):
            self.assertIn(k, st)


LEGACY = {
    "version": 3, "watch": [REPO], "instructions": "## What to watch\n- my rule", "rulesHistory": [{"id": 1, "text": "x"}],
    "orch": {"session": "OLD1", "gen": 11, "genStarted": "2026-12-10T00:00:00Z", "busy": True, "turns": 40,
             "lastText": "a big snapshot", "lastTurnId": "t9", "pendingRefresh": True, "candidates": [[REPO, "pr", 1]],
             "attempt": None, "scratch": True, "settings": {}, "title": "Orchestrator", "memory": "keep this",
             "events": [{"type": "review_status", "session": "S1", "status": "Idle", "at": "2026-12-11T10:00:00Z"}],
             "notes": ["a note"], "old": ["OLD0"], "oldWhy": {"OLD0": "earlier"}, "resent": False, "retried": False,
             "view": {"summary": "s", "order": [f"{REPO}#1"], "cards": {f"{REPO}#1": {"section": "needs_you", "body": "b"}},
                      "skips": [], "remove": [], "at": None}},
}


class Migration(unittest.TestCase):
    def test_a_structured_orchestrator_store_loads_and_hands_over(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = tmp.name + "/d.json"
        with open(path, "w") as f:
            json.dump(legacy.convert({**LEGACY, "cards": {f"{REPO}#1": {"key": f"{REPO}#1", "kind": "pr", "num": 1}}}), f)
        o = Store(path).data["orch"]
        self.assertEqual(set(o), set(O.empty_state()) | {"view"})
        self.assertTrue(o["terminal"])
        self.assertIsNone(o["session"])  # a new Review orchestrator
        self.assertEqual(o["old"], ["OLD0"])  # the old desk's earlier sessions, still to purge
        self.assertEqual((o["memory"], o["gen"], o["events"][0]["session"]), ("keep this", 11, "S1"))
        self.assertEqual(o["view"]["cards"][f"{REPO}#1"]["body"], "b")
        # its last session is the maintainer's to remove at the cutover, never the new orchestrator's
        self.assertIn("OLD1", o["notes"][-1])
        self.assertNotIn("OLD1", o["old"])
        d = Store(path).data
        self.assertEqual((d["instructions"], d["rulesHistory"]), (LEGACY["instructions"], LEGACY["rulesHistory"]))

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
