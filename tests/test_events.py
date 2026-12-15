"""What the orchestrator reads with the events command: no answer or message is lost, however many
other events came after it."""
from desk_core.orchestrator import MAX_EVENTS
from tests.base import CONTEXT, Case


class Queue(Case):
    def file_event(self, i):
        self.w.event({"type": "session_file", "key": "w1", "session": "S1", "file": f"f{i}"})

    def test_an_answer_is_read_however_many_events_came_after_it(self):
        self.started()
        self.run_("card.put", key="w1", body="Merge?", buttons=["Merge", "No"])
        self.answer(button="Merge")
        for i in range(MAX_EVENTS + 10):
            self.file_event(i)
        self.assertEqual(sum(e["type"] == "answer" for e in self.w.store.data["orch"]["events"]), 1)  # still counted
        out = self.run_("events")
        self.assertEqual([(a["key"], a["button"]) for a in out["answers"]], [("w1", "Merge")])
        self.assertEqual(len(out["events"]), MAX_EVENTS)
        self.assertTrue(self.run_("card.put", key="w1", body="Next?", buttons=["Ok"])["ok"])

    def test_an_answer_whose_event_an_earlier_version_dropped_is_read(self):
        self.started()
        self.run_("card.put", key="w1", body="Merge?", buttons=["Merge"])
        self.answer(button="Merge")
        self.w.store.data["orch"]["events"] = []  # as the 50-event limit left a live desk
        self.assertEqual([a["key"] for a in self.run_("events")["answers"]], ["w1"])

    def test_answers_come_oldest_first(self):
        keys = [self.run_("card.put", title=t, body="b", buttons=["Go"], **CONTEXT)["key"] for t in ("a", "b", "c")]
        for i, k in enumerate((keys[2], keys[0], keys[1])):
            self.answer(k, button="Go")
            self.item(k)["answer"]["at"] = f"2026-12-15T10:00:0{i}Z"
        self.assertEqual([a["key"] for a in self.run_("events")["answers"]], [keys[2], keys[0], keys[1]])

    def test_messages_are_never_dropped(self):
        key = self.run_("item.put", title="t", **CONTEXT)["key"]
        for i in range(MAX_EVENTS + 10):
            self.message(f"m{i}", key=key)
            self.file_event(i)
        out = self.run_("events")
        self.assertEqual([m["text"] for m in out["messages"]], [f"m{i}" for i in range(MAX_EVENTS + 10)])
        self.assertEqual([e["file"] for e in out["events"]], [f"f{i}" for i in range(10, MAX_EVENTS + 10)])

    def test_only_a_sessions_latest_status_waits(self):
        for sid, st in (("S1", "Idle"), ("S2", "Idle"), ("S1", "Waiting"), ("S1", "Error")):
            self.w.event({"type": "session_status", "session": sid, "status": st})
        self.assertEqual([(e["session"], e["status"]) for e in self.run_("events")["events"]],
                         [("S2", "Idle"), ("S1", "Error")])
