import json
import unittest

from desk_core.rpc import HostError
from desk_core.worker import PLUGIN_ID, VOICE_REPLY_MAX
from tests.base import Case


class Voice(Case):
    def setUp(self):
        super().setUp()
        self.last_turn = None
        self.disposition = "sent"
        self.history_text = ""
        self.history_fails = False
        self.seq = 10
        self.pushes = 0
        self.w.push = self._push
        orig_aoe = self.w.run_aoe
        self.orig_aoe = orig_aoe

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m in self.refuse:
                raise self.refuse[m]
            if m == "sessions.last_turn.get":
                if self.last_turn is None:
                    raise HostError({"message": "no turn", "data": {"kind": "no_completed_turn"}})
                return self.last_turn
            if m == "sessions.message.send":
                return {"disposition": self.disposition, "revived": False}
            if m == "sessions.list":
                return {"sessions": self.listed}
            return {}

        self.w.call = call
        self.w.run_aoe = self.fake_voice_aoe
        data = self.w.store.data
        data["view"] = "acp"
        data["instructions"] = "rules"
        orch = data["orch"]
        orch["session"] = "O1"
        orch["settings"] = {"acp": True}
        orch["briefed"] = True
        self.w.orch_seen_status = "Idle"

    def _push(self):
        self.pushes += 1

    def fake_voice_aoe(self, args, timeout=60):
        if "status" in args and "acp" in args:
            return 0, json.dumps({"session_id": "O1", "highest_seq": self.seq}), ""
        if "history" in args and "acp" in args:
            if self.history_fails:
                return 1, "", "history unavailable"
            return 0, self.history_text, ""
        return self.orig_aoe(args, timeout)

    def frames(self, *events, start=11):
        return "\n".join(json.dumps({"session_id": "O1", "seq": start + i, "event": e}) for i, e in enumerate(events))

    def prompt(self, text="hello", **extra):
        return {"UserPromptSent": {"text": text, "origin_plugin": PLUGIN_ID, **extra}}

    def stopped(self, reason="prompt_complete"):
        return {"Stopped": {"reason": reason}}

    def send(self, text="hello", vid="v1", **extra):
        self.w.handle("voice.send", {"id": vid, "text": text, "origin": "dashboard", **extra})
        return self.w.voice_public()

    def test_sends_to_message_send_and_waits_for_its_own_turn(self):
        self.last_turn = {"turn_id": "t0", "text": "old", "mid_turn": False}
        out = self.send()
        self.assertEqual(out["phase"], "waiting")
        sent = [(m, p) for m, p in self.calls if m == "sessions.message.send"]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1]["session_id"], "O1")
        self.assertEqual(sent[0][1]["message"], "hello")
        self.assertTrue(sent[0][1]["idempotency_key"].startswith("desk-voice-"))

        # Another turn ends before our prompt reaches the history: do not read its reply.
        self.last_turn = {"turn_id": "t1", "text": "someone else's answer", "mid_turn": False}
        self.history_text = ""
        self.w.voice_on_status("Idle")
        self.assertEqual(self.w.voice_public()["phase"], "waiting")

        self.seq = 11
        self.history_text = self.frames(self.prompt())
        self.w.voice_on_status("Idle")
        self.assertEqual(self.w.voice_public()["phase"], "waiting")  # prompt seen, turn not stopped yet
        self.history_text = self.frames(self.prompt(), self.stopped())
        self.w.voice_on_status("Idle")
        self.assertEqual(self.w.voice_public(), {"id": "v1", "phase": "reply", "reply": "someone else's answer", "at": self.w.voice["at"]})

    def test_mid_turn_waits_and_empty_reply_is_still_a_reply(self):
        self.last_turn = {"turn_id": "t0", "text": "old", "mid_turn": False}
        self.send()
        self.history_text = self.frames(self.prompt(), self.stopped())
        self.last_turn = {"turn_id": "t1", "text": "partial", "mid_turn": True}
        self.w.voice_on_status("Idle")
        self.assertEqual(self.w.voice_public()["phase"], "waiting")
        self.last_turn = {"turn_id": "t1", "text": "", "mid_turn": False}
        self.w.voice_on_status("Idle")
        out = self.w.voice_public()
        self.assertEqual((out["phase"], out["reply"]), ("reply", ""))

    def test_queued_command_waits_when_history_is_unreadable(self):
        self.last_turn = {"turn_id": "t0", "text": "old", "mid_turn": False}
        self.disposition = "queued"
        self.send()
        self.history_fails = True
        self.last_turn = {"turn_id": "t1", "text": "turn ahead", "mid_turn": False}
        self.w.voice_on_status("Idle")
        self.assertEqual(self.w.voice_public()["phase"], "waiting")

        self.history_fails = False
        self.history_text = self.frames(self.prompt(), self.stopped())
        self.last_turn = {"turn_id": "t2", "text": "our answer", "mid_turn": False}
        self.w.voice_on_status("Idle")
        self.assertEqual(self.w.voice_public()["reply"], "our answer")

    def test_refusals(self):
        self.w.store.data["paused"] = "2026-12-10T12:00:00Z"
        self.assertIn("paused", self.send()["error"])
        self.w.store.data["paused"] = None

        self.w.store.data["instructions"] = ""
        self.assertIn("Set up", self.send()["error"])
        self.w.store.data["instructions"] = "rules"

        orch = self.w.store.data["orch"]
        orch["settings"] = {"acp": False}
        self.w.store.data["view"] = "terminal"
        self.assertIn("ACP", self.send()["error"])
        orch["settings"] = {"acp": True}
        self.w.store.data["view"] = "acp"

        orch["session"] = None
        self.assertIn("not running", self.send()["error"])
        orch["session"] = "O1"

        out = self.send(origin="token")
        self.assertIn("Refused", out["error"])
        out = self.send(text="x" * 4001, vid="v2")
        self.assertIn("Nothing was sent", out["error"])

    def test_host_send_error_becomes_voice_error(self):
        self.last_turn = {"turn_id": "t0", "text": "old", "mid_turn": False}
        self.refuse["sessions.message.send"] = HostError({"message": "session gone", "data": {"kind": "session_not_found"}})
        out = self.send()
        self.assertEqual(out["phase"], "error")
        self.assertIn("Could not send the command", out["error"])

    def test_status_error_session_change_and_end(self):
        self.last_turn = {"turn_id": "t0", "text": "old", "mid_turn": False}
        self.send()
        self.w.voice_on_status("Error")
        self.assertEqual(self.w.voice_public()["phase"], "error")
        self.assertEqual(self.w.voice_public()["id"], "v1")

        self.send(vid="v2")
        self.w.store.data["orch"]["session"] = "O2"
        self.w.voice_on_status("Idle")
        self.assertEqual(self.w.voice_public()["phase"], "error")
        self.assertIn("changed", self.w.voice_public()["error"])

        self.w.store.data["orch"]["session"] = "O1"
        self.send(vid="v3")
        self.w.handle("voice.end", {"desk": "build", "origin": "dashboard", "id": "v3"})
        self.assertIsNone(self.w.voice)
        self.last_turn = {"turn_id": "t1", "text": "late", "mid_turn": False}
        self.w.voice_on_status("Idle")
        self.assertIsNone(self.w.voice)

    def test_reply_is_capped(self):
        self.last_turn = {"turn_id": "t0", "text": "old", "mid_turn": False}
        self.send()
        self.history_text = self.frames(self.prompt(), self.stopped())
        self.last_turn = {"turn_id": "t1", "text": "y" * (VOICE_REPLY_MAX + 50), "mid_turn": False}
        self.w.voice_on_status("Idle")
        out = self.w.voice_public()
        self.assertEqual(len(out["reply"]), VOICE_REPLY_MAX)
        self.assertTrue(out["cut"])

    def test_nudge_waits_while_voice_is_pending(self):
        self.w.voice = {"id": "v1", "phase": "waiting", "session": "O1", "at": "now"}
        sent = lambda: len([1 for m, _ in self.calls if m == "sessions.message.send"])
        before = sent()
        self.w.orch.message = lambda: "Desk: go"
        self.w.orch.nudge()
        self.assertEqual(sent(), before)
        self.w.voice = None
        self.w.orch.nudge()
        self.assertEqual(sent(), before + 1)

    def test_auto_send_preference_and_payload(self):
        self.assertEqual(self.w.store.data.get("voiceAutoSend", True), True)
        self.w.handle("voice.auto", {"desk": "build", "origin": "dashboard", "autoSend": False})
        self.assertIs(self.w.store.data["voiceAutoSend"], False)
        self.w.handle("voice.auto", {"desk": "build", "origin": "dashboard", "autoSend": True})
        self.assertIs(self.w.store.data["voiceAutoSend"], True)
        self.last_turn = {"turn_id": "t0", "text": "old", "mid_turn": False}
        self.send()
        page = self.w.payload(60_000)
        self.assertEqual(page["orch"]["voice"]["phase"], "waiting")
        self.assertIs(page["ctx"]["voiceAutoSend"], True)


if __name__ == "__main__":
    unittest.main()
