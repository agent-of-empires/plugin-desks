"""Pane transcripts for desk-terminal sessions: the desks tool's sessions get the cards and
answers as finished turns through sessions.transcript.append, and only those sessions do."""
import tomllib
import unittest
from pathlib import Path

from desk_core import commands, transcript
from desk_core.rpc import HostError
from tests import test_desks
from tests.base import CONTEXT, ask

ROOT = Path(__file__).resolve().parent.parent


class Manifest(unittest.TestCase):
    def test_the_desks_tool_declares_transcript_provide_at_api_47_or_later(self):
        m = tomllib.loads((ROOT / "aoe-plugin.toml").read_text())
        (agent,) = m["agent_integrations"]
        self.assertEqual(agent["tool"], "desks")
        self.assertGreaterEqual(m["api_version"], 47)
        self.assertIn("session.transcript.provide", m["capabilities"])


class Turns(unittest.TestCase):
    chosen, restart = test_desks.Desks.chosen, test_desks.Desks.restart

    def setUp(self):
        test_desks.Desks.setUp(self)
        self.host.start()
        self.listed = [{"id": "D1", "title": "Desks", "tool": "desks", "status": "Running"},
                       {"id": "O1", "title": "Build orchestrator", "tool": "omp", "status": "Idle"}]
        for w in self.host.workers.values():
            w.store.data["instructions"] = "Ask first."

    def appends(self):
        return [p for m, p in self.calls if m == "sessions.transcript.append"]

    def clear(self):
        self.calls.clear()

    def put(self, title="Add a thing", did="build", **p):
        p = {"body": "Start?", **p}
        out = commands.run(self.host.workers[did], f"{did}.card.put", {"title": title, **CONTEXT, **p})
        self.assertTrue(out.get("ok"), out)
        return out["key"]

    def test_a_card_is_one_agent_turn_with_its_body_questions_and_buttons(self):
        key = self.put("Release 1.29", body="All checks pass.", questions=[
            ask("Release", "Ship it?", "Yes", "No")])
        found = {t["turn_id"]: t for t in transcript.turns(self.host)}
        turn = found[f"desks:build:{key}:card1"]
        self.assertEqual([e["kind"] for e in turn["entries"]], ["agent"])
        text = turn["entries"][0]["text"]
        for part in ("Build desk", "Release 1.29", "All checks pass.", "Ship it?", "Yes", "No"):
            self.assertIn(part, text)

    def test_buttons_show_too_and_an_answer_is_a_user_turn(self):
        key = self.put("Push it", buttons=["Push", "Hold"], rec="Push")
        w = self.host.workers["build"]
        it = w.store.items[key]
        w.close_card(it, "answered", {"button": "Push", "at": "2026-12-10T12:05:00Z"})
        found = {t["turn_id"]: t for t in transcript.turns(self.host)}
        self.assertIn("Push", found[f"desks:build:{key}:card1"]["entries"][0]["text"])
        self.assertIn("(recommended)", found[f"desks:build:{key}:card1"]["entries"][0]["text"])
        answer = found[f"desks:build:{key}:card1:answer"]
        self.assertEqual([e["kind"] for e in answer["entries"]], ["user"])
        self.assertIn("Push it", answer["entries"][0]["text"])
        self.assertIn("Push", answer["entries"][0]["text"])

    def test_only_desk_terminal_sessions_are_fed_and_each_turn_once(self):
        key = self.put("Add a thing", body="Start?")
        self.clear()
        self.host.handle("__tick__", {})
        sent = self.appends()
        self.assertEqual([(p["session_id"], p["turn_id"]) for p in sent],
                         [("D1", f"desks:build:{key}:card1")])
        self.assertEqual(sent[0]["entries"][0]["kind"], "agent")
        self.clear()
        self.host.handle("__tick__", {})
        self.assertEqual(self.appends(), [])

    def test_an_answer_closed_into_history_goes_as_a_new_turn(self):
        key = self.put("Add a thing", buttons=["Go"])
        self.clear()
        self.host.handle("__tick__", {})
        self.clear()
        w = self.host.workers["build"]
        w.close_card(w.store.items[key], "answered", {"button": "Go", "at": "2026-12-10T12:05:00Z"})
        self.host.handle("__tick__", {})
        sent = self.appends()
        self.assertEqual([p["turn_id"] for p in sent], [f"desks:build:{key}:card1:answer"])
        self.assertEqual(sent[0]["entries"][0]["kind"], "user")

    def test_an_archived_desk_terminal_session_is_left_alone(self):
        self.put("Add a thing")
        self.listed = [{"id": "D1", "tool": "desks", "archived": True}]
        self.clear()
        self.host.handle("__tick__", {})
        self.assertEqual(self.appends(), [])

    def test_a_missing_grant_stops_appends_without_repeating_them_each_tick(self):
        self.put("Add a thing")
        calls = []

        def call(m, p=None, **kw):
            if m == "sessions.transcript.append":
                calls.append(p)
                raise HostError({"code": -32000, "message": "no grant", "data": {"kind": "capability_missing"}})
            return self.host_call(m, p, **kw)
        self.host.call = call
        self.host.handle("__tick__", {})
        self.assertEqual(len(calls), 1)
        self.host.handle("__tick__", {})
        self.assertEqual(len(calls), 1)

    def test_a_long_turn_id_is_short_enough_for_aoe(self):
        self.assertLessEqual(len(transcript.turn_id("desks:" + "x" * 400).encode()), 256)
