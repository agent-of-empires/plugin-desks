"""What the orchestrator reads with the events command: no answer is lost, however many
other events came after it, and whether or not the reply that held it arrived."""
import io
import json
import shutil
import time
from pathlib import Path
from unittest import mock

from desk_core import commands
from desk_core.orchestrator import MAX_EVENTS
from desk_core.store import Store
from desk_core.worker import Worker
from desks.build import DESK
from tests.base import CONTEXT, Case

FULL = OSError(28, "No space left on device")


class Queue(Case):
    def pr_event(self, i):
        self.w.event({"type": "github", "key": "w1", "pr": i})

    def test_an_answer_is_read_however_many_events_came_after_it(self):
        self.started()
        self.run_("card.put", key="w1", body="Merge?", buttons=["Merge", "No"])
        self.answer(button="Merge")
        for i in range(MAX_EVENTS + 10):
            self.pr_event(i)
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

    def test_the_oldest_events_make_room(self):
        for i in range(MAX_EVENTS + 10):
            self.pr_event(i)
        self.assertEqual([e["pr"] for e in self.run_("events")["events"]], list(range(10, MAX_EVENTS + 10)))

    def test_only_a_sessions_latest_status_waits(self):
        for sid, st in (("S1", "Idle"), ("S2", "Idle"), ("S1", "Waiting"), ("S1", "Error")):
            self.w.event({"type": "session_status", "session": sid, "status": st})
        self.assertEqual([(e["session"], e["status"]) for e in self.run_("events")["events"]],
                         [("S2", "Idle"), ("S1", "Error")])

    def test_what_is_told_once_is_never_dropped_to_make_room(self):
        once = ["due", "wait_old"]
        for kind in [*once, *["github"] * 60]:
            self.w.event({"type": kind})
        self.assertEqual([e["type"] for e in self.w.store.data["orch"]["events"]][:len(once)], once)
        for _ in range(60):
            for kind in once:
                self.w.event({"type": kind, "key": "w1", "session": "S1"})
        self.assertEqual(sum(e["type"] in once for e in self.w.orch.take()["events"]), 2 * len(once), "one for each thing they are about")

    def test_what_a_session_left_waits_until_it_is_read_once_for_each_file(self):
        left = [{"type": "session_file", "key": k, "session": s, "file": f} for k, s in (("w1", "S1"), ("w2", "S2")) for f in ("plan", "done")]
        left += [{"type": "session_closed", "key": k, "session": s} for k, s in (("w1", "S1"), ("w2", "S2"))]

        def write(times):
            for _ in range(times):
                for e in left:
                    self.w.event(e)
            for i in range(MAX_EVENTS + 10):
                self.pr_event(i)

        def told(out):
            return [{k: v for k, v in e.items() if k not in ("at", "again")} for e in out["events"] if e["type"] != "github"]
        write(10)
        self.assertEqual(told(self.run_("events")), left)
        for _ in range(3):  # the reply got lost, and they write on
            write(1)
            self.assertEqual(told(self.run_("events", ack=0)), left)
        self.assertEqual(len(self.w.store.data["orch"]["sent"]), len(left) + MAX_EVENTS)
        self.assertEqual(told(self.run_("events", ack=4)), [])

    def test_a_session_back_from_the_trash_is_not_told_as_closed(self):
        self.started()
        for read in ("nothing", "the closure", "the closure, and the reply got lost"):
            with self.subTest(read=read):
                self.w.orch.st.update(events=[], sent=[])
                self.w.on_lifecycle({"session_id": "S1", "kind": "trashed"})
                if read != "nothing":
                    self.assertIn("session_closed", [e["type"] for e in self.run_("events", ack=self.w.orch.st["batch"])["events"]])
                self.w.on_lifecycle({"session_id": "S1", "kind": "restored"})
                for i in range(MAX_EVENTS):
                    self.pr_event(i)
                ack = self.w.orch.st["batch"] - ("lost" in read)
                for _ in range(2):  # and a reply given again says the same
                    self.assertEqual([e["type"] for e in self.run_("events", ack=ack)["events"] if e["type"] != "github"], ["session_restored"])
        self.w.on_lifecycle({"session_id": "S1", "kind": "trashed"})
        self.assertEqual([e["type"] for e in self.run_("events", ack=0)["events"] if e["type"].startswith("session")], ["session_closed"])

    def test_two_writes_to_a_file_from_an_earlier_version_are_told_as_the_newest(self):
        def write(at, file="plan"):
            return {"type": "session_file", "key": "w1", "session": "S1", "file": file, "at": at}
        for sent, waiting, told in (([], [1, 2], (4, 2)), ([1, 2], [], (3, 2)), ([1], [2, 3], (4, 3))):
            with self.subTest(sent=sent, waiting=waiting):
                st = self.w.orch.st
                st.update(batch=3, events=[write(n) for n in waiting],
                          sent=[{"batch": 1 + n, "kind": "events", "entry": write(n)} for n in sent])
                for _ in range(2):
                    self.assertEqual([e["at"] for e in self.run_("events", ack=0)["events"]], [told[1]])
                self.assertEqual([(x["batch"], x["entry"]["at"]) for x in st["sent"]], [told])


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
        self.w.event({"type": "session_file", "session": "S1", "file": "plan"})
        self.w.orch.note("n")
        self.assertEqual(self.got(), (1, [("Go", False)]))
        for _ in range(3):  # each of these replies got lost: the orchestrator still has none
            out = self.run_("events", ack=0)
            self.assertEqual([a["again"] for k in ("answers", "events") for a in out[k]], [True, True])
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
        for bad in (2, -1, "x"):
            self.assertIn('the "batch" number', self.run_("events", ack=bad)["error"], bad)
        for bad in (True, 1.5, [1]):
            self.assertIn('"ack" is a number', self.run_("events", ack=bad)["error"], bad)
        self.assertEqual(self.got(ack="0"), (1, [("Go", True)]))

    def test_a_failed_save_loses_no_answer(self):
        self.ask("Go")
        with mock.patch.object(self.w.store, "save", side_effect=FULL):
            out = self.w.provider_call("provider.build.events", {})
        self.assertEqual((out["ok"], "answers" in out), (False, False))
        self.assertEqual(self.got(), (1, [("Go", False)]))  # as new: it was never handed out

    def test_an_unacknowledged_batch_survives_a_restart(self):
        self.ask("Go")
        self.w.provider_call("provider.build.events", {})
        w2 = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        out = commands.run(w2, "build.events", {})
        self.assertEqual([(a["card"], a["again"]) for a in out["answers"]], [(1, True)])

    def line(self, session="O1"):
        """The line typed to that session for one more event."""
        o = self.w.orch
        o.st.update({"session": session, "briefed": True, "settings": o.session_settings(), "nudged": None})
        o.host_status = "Idle"
        o.st["events"] = [{"type": "session_restored", "session": "S9"}]
        line = o.message()
        o.st["events"] = []
        self.assertIn("build.events --params '{}'.", line)  # it runs as it is
        self.assertNotIn("<", line)
        return line

    def test_the_line_it_is_sent_names_the_reply_it_may_acknowledge(self):
        self.assertNotIn("ack", self.line())
        self.ask("Go")
        batch, _ = self.got()
        self.assertTrue(self.line().endswith(f'If you read events reply {batch}, add "ack": {batch} to the params of the events command.'), self.line())
        self.got(ack=batch)
        self.assertNotIn("ack", self.line())

    def test_a_session_that_takes_over_is_asked_for_no_reply_and_gets_what_the_last_one_left(self):
        self.line()
        self.ask("Go")
        self.got()
        self.got()  # twice, and not acknowledged
        self.w.orch.forget()
        self.assertNotIn("ack", self.line("O2"))
        self.assertEqual(self.got(), (1, [("Go", True)]))

    def test_what_is_kept_for_an_orchestrator_that_never_acknowledges_is_bounded(self):
        for i in range(3 * MAX_EVENTS):
            self.w.event({"type": "github", "key": "w1", "pr": i})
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
        self.w.last_refresh = self.w.last_sync = time.time()
        self.w.relay_soon = lambda: None  # its turn comes after the disk is full
        self.run_("events")
        with mock.patch.object(self.w.store, "save", side_effect=FULL), mock.patch("desk_core.worker.log") as log:
            with mock.patch.object(self.w, "watch_files") as rest, mock.patch.object(self.w, "push") as push:
                self.w.tick()
                self.w.tick()
            self.assertEqual((self.told, rest.call_count, push.call_count), ([], 2, 2), "the tick goes on, and the page with it")
        self.assertEqual(sum("not saved" in c.args[0] for c in log.call_args_list), 1)
        self.w.tick()
        self.assertEqual((self.told, self.w.unsaved), ([("S1", "card-1")], ""))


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
        self.assertEqual(([a["button"] for a in out["answers"]], [(m["type"], m["text"]) for m in out["events"]], out["notes"]),
                         (["Merge"], [("message", "Hi")], ["n"]))
        out = commands.run(w, "build.events", {"ack": out["batch"]})
        self.assertEqual((out["answers"], out["events"], out["notes"]), ([], [], []))


class OldMessages(Case):
    """tests/fixtures/desk-4d2ae31.json, written by the worker at 4d2ae31: w1 has a message its
    orchestrator was given and did not acknowledge (batch 1), then one still queued."""
    GIVEN, QUEUED = "Use the v2 parser.", "And add a test."

    def setUp(self):
        super().setUp()
        self.path = self.tmp.name + "/live.json"
        shutil.copy(Path(__file__).parent / "fixtures" / "desk-4d2ae31.json", self.path)

    def start(self):
        w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.path))
        w.call = lambda m, p=None, **kw: {}
        w.refresh = w.forget_gone_at_start = lambda **kw: None
        w.start()
        return w

    def got(self, w, **p):
        out = w.provider_call("provider.build.events", p)  # as aoe calls it: the store is saved
        self.assertTrue(out["ok"], out)
        self.assertNotIn("messages", out)
        return out["batch"], [(e["key"], e["text"], e.get("again", False)) for e in out["events"] if e["type"] == "message"]

    def test_a_reply_that_arrived_is_not_given_again_and_the_queued_one_comes_once(self):
        w = self.start()
        w.orch.host_status = "Idle"
        self.assertIn('"ack"', w.orch.message())  # it is told to read them
        self.assertEqual(self.got(w, ack=1), (2, [("w1", self.QUEUED, False)]))
        self.assertEqual(self.got(self.start(), ack=2), (2, []))

    def test_a_reply_that_got_lost_is_given_again(self):
        for p in ({}, {"ack": 0}):  # no ack, or the one before
            with self.subTest(p):
                self.setUp()
                self.start()  # the plugin restarts once more before it reads them
                w = self.start()
                self.assertEqual(self.got(w, **p), (2, [("w1", self.GIVEN, True), ("w1", self.QUEUED, False)]))
                self.assertEqual(self.got(w, ack=2), (2, []))

    def test_no_number_of_events_pushes_one_out(self):
        w = self.start()
        for _ in range(2):
            for i in range(MAX_EVENTS + 10):
                w.event({"type": "session_file", "key": "w1", "session": "S1", "file": f"f{i}"})
            _, texts = self.got(w, ack=0)
            self.assertEqual([t for _, t, _ in texts], [self.GIVEN, self.QUEUED])
