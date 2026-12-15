"""What the orchestrator reads with the events command: no answer or message is lost, however many
other events came after it, and whether or not the reply that held it arrived."""
import io
import json
import time

from desk_core import commands
from desk_core.orchestrator import MAX_EVENTS
from desk_core.store import Store
from desk_core.worker import Worker
from desks.build import DESK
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


class Batches(Case):
    """A reply can get lost on its way: what it held stays until the orchestrator acknowledges it."""

    def setUp(self):
        super().setUp()
        self.key = self.run_("item.put", title="t", **CONTEXT)["key"]

    def ask(self, button, **kw):
        self.assertTrue(self.run_("card.put", key=self.key, body="b", buttons=["Go", "No"], **kw)["ok"])
        self.assertEqual(self.answer(self.key, button=button), "")

    def got(self, **p):
        out = self.run_("events", **p)
        return out["batch"], [(a["button"], a.get("again", False)) for a in out["answers"]]

    def test_a_batch_comes_again_until_it_is_acknowledged(self):
        self.ask("Go")
        self.message("m", key=self.key)
        self.w.orch.note("n")
        self.assertEqual(self.got(), (1, [("Go", False)]))
        for _ in range(3):  # each of these replies got lost: the orchestrator still has none
            out = self.run_("events", ack=0)
            self.assertEqual([a["again"] for k in ("answers", "messages") for a in out[k]], [True, True])
            self.assertEqual((out["batch"], out["notes"]), (1, ["(again) n"]))
        self.assertEqual(self.got(ack=1), (1, []))
        self.assertEqual(self.w.store.data["orch"]["sent"], [])

    def test_an_ack_clears_what_that_batch_held_and_no_more(self):
        self.ask("Go")
        self.got()
        self.ask("No")
        self.assertEqual(self.got(ack=1), (2, [("No", False)]))  # lost
        self.assertEqual(self.got(ack=1), (2, [("No", True)]))
        self.assertEqual(self.got(ack=2), (2, []))

    def test_a_call_without_ack_gets_everything_and_repeats_it_once(self):
        self.ask("Go")
        self.assertEqual(self.got(), (1, [("Go", False)]))
        self.ask("No")
        self.assertEqual(self.got(), (2, [("Go", True), ("No", False)]))
        self.assertEqual(self.got(), (2, [("No", True)]))
        self.assertEqual(self.got(), (2, []))

    def test_an_ack_that_is_not_a_batch_it_was_given_clears_nothing(self):
        self.ask("Go")
        self.got()
        for bad in (2, -1, "x", True, 1.5, [1]):
            self.assertIn('the "batch" number', self.run_("events", ack=bad)["error"], bad)
        self.assertEqual(self.got(ack="0"), (1, [("Go", True)]))

    def test_a_failed_save_loses_no_answer(self):
        self.ask("Go")
        real, self.w.store.save = self.w.store.save, lambda: (_ for _ in ()).throw(OSError(28, "No space left"))
        with self.assertRaises(OSError):
            self.w.provider_call("provider.build.events", {})
        self.w.store.save = real
        self.assertEqual(self.got(), (1, [("Go", True)]))

    def test_an_unacknowledged_batch_survives_a_restart(self):
        self.ask("Go")
        self.w.provider_call("provider.build.events", {})
        w2 = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        out = commands.run(w2, "build.events", {})
        self.assertEqual([(a["card"], a["again"]) for a in out["answers"]], [(1, True)])

    def test_the_line_it_is_sent_names_the_ack_once_there_is_a_batch(self):
        self.assertIn("--params '{}'", self.w.orch.events_cmd())
        self.ask("Go")
        batch, _ = self.got()
        self.assertIn('--params \'{"ack": <the batch of your last events reply>}\'', self.w.orch.events_cmd())
        self.got(ack=batch)
        self.assertIn("--params '{}'", self.w.orch.events_cmd())

    def test_what_is_kept_for_an_orchestrator_that_never_acknowledges_is_bounded(self):
        for i in range(3 * MAX_EVENTS):
            self.w.event({"type": "session_file", "session": "S1", "file": f"f{i}"})
            self.run_("events", ack=0)
        self.assertEqual(len(self.w.store.data["orch"]["sent"]), MAX_EVENTS)


class RelayAfterTheReply(Case):
    """The answer goes into its card's session once the orchestrator has its reply."""

    def setUp(self):
        super().setUp()
        self.started()
        self.run_("card.put", key="w1", body="b", buttons=["Go"], session="S1")
        self.answer(button="Go")
        self.told = []
        self.w.tell = lambda sid, text, tag: self.told.append((sid, tag))

    def test_a_relay_waits_for_the_reply(self):
        self.w.threaded = True
        self.w.started.set()
        out = self.w.provider_call("provider.build.events", {})
        self.assertEqual(([a["button"] for a in out["answers"]], self.told), (["Go"], []))
        jobs = [self.w.jobs.get_nowait() for _ in range(self.w.jobs.qsize())]
        self.w.threaded = False
        self.assertIn(("__relay__", {"desk": "build"}), jobs)
        self.w.host.handle("__relay__", {"desk": "build"})
        self.assertEqual((self.told, self.w.store.data["relays"]), ([("S1", "card-1")], []))

    def test_one_a_restart_left_waiting_goes_at_the_next_tick(self):
        self.w.relay_soon = lambda: None  # the worker stopped here
        self.w.provider_call("provider.build.events", {})
        self.assertEqual(len(Store(self.tmp.name + "/d.json").data["relays"]), 1)
        self.w.last_refresh = self.w.last_sync = time.time()
        self.w.tick()
        self.w.tick()
        self.assertEqual(self.told, [("S1", "card-1")])

    def test_nothing_goes_to_the_session_before_the_read_is_saved(self):
        real, self.w.store.save = self.w.store.save, lambda: (_ for _ in ()).throw(OSError(28, "No space left"))
        with self.assertRaises(OSError):
            self.run_("events")
        self.assertEqual(self.told, [])
        self.w.store.save = real
        self.w.relay()
        self.assertEqual(self.told, [("S1", "card-1")])


# what a desk at 1fd8dee keeps: no batch, sent or relays
BEFORE = {"version": 2, "nextId": 3, "instructions": "Keep at most 3 work sessions at a time.", "items": {
    "w1": {"key": "w1", "title": "a", "state": "answered", "history": [], "feed": [],
           "card": {"n": 4, "at": "2026-12-15T09:00:00Z", "body": "Merge?", "buttons": [{"label": "Merge"}]},
           "answer": {"n": 4, "at": "2026-12-15T10:00:00Z", "button": "Merge"}}},
    "orch": {"session": "O1", "gen": 2, "briefed": True, "briefVersion": 6, "turns": 9, "notes": ["n"], "events": [
        {"type": "message", "key": "w1", "title": "a", "text": "Hi", "at": "2026-12-15T09:30:00Z", "now": True, "told": True},
        {"type": "answer", "key": "w1", "card": 4, "at": "2026-12-15T10:00:00Z", "now": True}]}}


class Update(Case):
    def test_a_live_desk_keeps_its_queue_and_its_running_orchestrator(self):
        path = self.tmp.name + "/before.json"
        with open(path, "w") as f:
            json.dump(BEFORE, f)
        w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(path))
        w.orch.upgrade()
        w.orch.host_status = "Idle"
        self.assertIn("build.events --params '{}'", w.orch.message())
        out = commands.run(w, "build.events", {})  # as its brief of version 6 says
        self.assertEqual(([a["button"] for a in out["answers"]], [m["text"] for m in out["messages"]], out["notes"]),
                         (["Merge"], ["Hi"], ["n"]))
        (note,) = out["changes"]
        self.assertIn('build.events {"ack": the "batch" of your last events reply}', note["text"])
        out = commands.run(w, "build.events", {"ack": out["batch"]})
        self.assertEqual((out["answers"], out["messages"], out["notes"]), ([], [], []))
