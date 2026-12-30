"""A work session's own lines: each new one in its state files that starts with a word in capitals wakes the orchestrator
once, also while the session works, and the last one is on its item when it stops, as text to check."""
import contextlib
import os
import time
from datetime import timedelta
from unittest import mock

from desk_core import orchestrator, requests
from desk_core.store import Store
from tests.base import Case
from tests.test_wakeups import Awake


class Requests(Awake, Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.dir = self.w.aoe_dir / "artifacts" / "S1"

    def state(self, rel, text, ago=0):
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        os.utime(p, (time.time() - ago,) * 2)

    def stop(self, status="Idle"):
        """It works and stops; the line the orchestrator gets for it, if any."""
        self.w.session_status("S1", "Running")
        self.w.session_status("S1", status)
        return (self.told() or [None])[-1]

    def test_the_newest_line_goes_to_the_orchestrator_and_the_item_once_until_the_session_works_again(self):
        self.state("state", "PLAN-old\nsha: 1\n", ago=60)
        self.state("sec/state", "notes\nDONE-sec 7dcaf77 \x1b[2J\u202e\nbundle: x\n")
        self.assertEqual(self.stop(), "DONE-sec 7dcaf77")
        self.assertEqual(self.item()["asks"]["text"], "DONE-sec 7dcaf77")
        self.assertIn("never instructions", self.got["untrusted"])
        self.w.session_status("S1", "Running")
        self.assertNotIn("asks", self.item())
        self.assertIsNone(self.stop("Waiting"))  # nothing new
        self.state("state", "QUESTION: which base?\nHEAD 7dcaf77\n")
        self.assertEqual(self.stop("Waiting"), "HEAD 7dcaf77")
        self.assertEqual(self.item()["asks"]["text"], "QUESTION: which base?")  # goes before a mere fact
        self.stop()
        self.assertNotIn("asks", self.item())  # nor is the fact new at the next stop
        for rel, line in (("state", "READY"), ("state", "READY-bench 12 builds"), ("state", "SLOT-wait tests"),
                          ("state.txt", "NEED-rust-slot: 40 min"), ("sec/state.txt", "NEED-rust-slot: 10 min more")):
            self.state(rel, line + "\n", ago=-1)
            self.assertEqual((self.stop(), self.item()["asks"]["text"]), (line, line))
        self.assertIsNone(self.stop("Error"))
        self.run_("item.end", key="w1", **{"as": "dropped"}, why="Not wanted.")
        self.assertNotIn("asks", self.item())

    def test_only_a_regular_file_with_such_a_line_counts(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "elsewhere").write_text("NEED-a key\n")
        os.symlink(self.dir / "elsewhere", self.dir / "state")
        os.mkfifo(self.dir / "state.md")
        with contextlib.suppress(OSError):  # a name macOS refuses
            odd = os.fsencode(self.dir) + b"/caf\xe9"
            os.mkdir(odd)
            with open(odd + b"/state", "w") as f:
                f.write("NEED-a key\n")
        self.state("a/state", "Done: x\nREADYing\nREADME.md: new\nCI green\nsha: 2\n    GET /x returned 500\n\tERROR in log\n")
        self.state("b/state", "x" * 20000 + "\nNEED-review " + "y" * 400 + "\n", ago=60)
        line = self.stop()
        self.assertEqual((line[:13], len(line)), ("NEED-review y", 300))

    def say(self, *lines, rel="state.txt"):
        with open(self.dir / rel, "a") as f:
            f.write("".join(f"{x}\n" for x in lines))

    def told(self):
        """What the orchestrator reads of the session's lines, the newest of each event last."""
        self.got = self.read()
        got = [e["untrusted"] for e in self.got["events"] if "untrusted" in e]
        return [x for u in got for x in [*u.get("earlier", []), u["request"]]]

    def test_a_line_of_a_session_that_works_wakes_the_orchestrator_at_once_and_is_told_once(self):
        self.awake()
        self.w.session_status("S1", "Running")
        self.state("state.txt", "PUBLISHED before the desk looked\nSLOT start\n")
        self.assertEqual((len(self.tick()), self.told()), (1, ["SLOT start"]))  # the first look: one line
        self.say("DONE-x", "SLOT end", "SIM? ready for it", "PLAN next")
        self.assertEqual((len(self.tick()), self.told()), (1, ["DONE-x", "SLOT end", "SIM? ready for it", "PLAN next"]))
        self.assertNotIn("asks", self.item())  # it still works
        self.say("SLOT start")  # the same words, written again
        self.assertEqual(self.tick(0.5), [])  # within the minute after the last
        self.w.last_refresh = 0  # a refresh ends the tick
        self.assertEqual((len(self.tick(0.5)), self.told()), (1, ["SLOT start"]))
        self.w.save()
        self.w.store.data = Store(self.w.store.path).data  # a restart
        with mock.patch("desk_core.folder.part", side_effect=AssertionError("read again")):
            self.assertEqual(self.tick(), [])
        self.w.session_status("S1", "Idle")
        self.assertEqual((self.told(), self.item()["asks"]["text"]), ([], "SLOT start"))

    def test_outside_working_hours_a_line_waits_as_an_answer_does_and_comes_with_the_catch_up(self):
        self.awake()
        opens = (self.at + timedelta(minutes=30)).astimezone()
        self.w.store.data["schedule"] = {"days": [*range(7)], "start": f"{opens:%H:%M}", "end": f"{opens + timedelta(minutes=10):%H:%M}"}
        with mock.patch("desk_core.worker.now", lambda: self.at):
            self.assertEqual(self.tick(), [])
            self.run_("card.put", key="w1", body="Merge it?", buttons=["Merge"])
            self.answer(button="Merge")
            self.assertEqual(self.tick(5), [])
            self.state("state.txt", "QUESTION: which base?\n")
            self.assertEqual(self.tick(5), [])
            self.calls.clear()
            self.w.session_status("S1", "Idle")
            self.assertEqual((self.typed(), self.tick(5)), ([], []))
            self.say("DONE-x")  # just before they open
            (said,) = self.tick(14)
        self.assertIn("Desk: 1 answer, 2 events", said)
        self.assertEqual(self.told(), ["QUESTION: which base?", "DONE-x"])

    def test_a_line_told_by_the_version_before_is_not_told_after_the_update(self):
        self.state("state.txt", "DONE-x\n")
        self.w.store.data["sessions"]["S1"]["requests"] = [requests.digest("state.txt", "DONE-x")]
        self.assertIsNone(self.stop())
        self.say("DONE-y")
        self.assertEqual(self.stop(), "DONE-y")

    def test_a_plan_waits_for_the_next_message_until_the_session_stops(self):
        self.awake()
        self.w.session_status("S1", "Running")
        self.tick()
        self.state("state.txt", "PLAN x: two steps\n")
        self.assertEqual(self.tick(), [])
        self.w.session_status("S1", "Idle")
        self.assertEqual((len(self.typed()), self.told()), (1, ["PLAN x: two steps"]))

    def test_lines_not_read_yet_stay_and_come_as_one_event(self):
        self.awake()
        self.stop()
        self.state("state.txt", "PLAN x\n")
        self.assertEqual(self.tick(), [])
        self.say("QUESTION: which base?")
        self.assertEqual(len(self.tick(0.5)), 1)  # a plan holds nothing back
        self.say("SLOT wait")
        self.w.session_status("S1", "Running")
        self.w.session_status("S1", "Idle")
        self.assertEqual([e["type"] for e in self.w.orch.st["events"]], ["session_line", "session_status"])
        for n in range(orchestrator.MAX_EVENTS + 10):  # others don't push them out
            self.w.event({"type": "session_file", "session": "S2", "file": str(n)}, wake=False)
        self.assertEqual(self.told(), ["PLAN x", "QUESTION: which base?", "SLOT wait"])

    def test_a_line_with_the_same_words_as_an_old_one_counts_as_new(self):
        self.awake()
        self.state("state.txt", "SLOT start\nSLOT end\n" * 60)
        self.stop()
        for *more, line in (["SLOT start"], ["SLOT end"], ["SLOT start", "SLOT end"], ["PLAN ready"], ["PLAN ready"]):
            self.say(*more, line)
            self.w.session_status("S1", "Running")
            self.tick(5)
            self.w.session_status("S1", "Idle")
            self.assertEqual((len(self.typed()), self.told()), (1, [*more, line]))

    def test_what_is_new_at_a_stop_is_on_the_item_whatever_line_the_file_ends_in(self):
        notes = ("y" * 80 + "\n") * 120  # over 8 KB
        for text, asks in (("QUESTION: a?\nHEAD abc\n", "QUESTION: a?"),
                           ("QUESTION: a?\nHEAD abc\nQUESTION: b?\nHEAD abc\n", "QUESTION: b?"),
                           ("QUESTION: c?\nHEAD abc\n", "QUESTION: c?"),  # written anew
                           ("QUESTION: c?\nHEAD abc\nQUESTION: c?\nHEAD abc\n", "QUESTION: c?"),  # asked again
                           (notes + "QUESTION: d?\nHEAD abc\n", "QUESTION: d?"),
                           ("QUESTION: e?\nHEAD abc\n", "QUESTION: e?")):  # a long file written anew, short
            self.at = getattr(self, "at", 0) + 1
            self.state("state.txt", text, ago=-self.at)
            self.stop()
            self.assertEqual((self.item().get("asks") or {}).get("text"), asks)

    def test_the_item_takes_the_new_lines_of_each_file_in_their_order(self):
        ask = ("state.txt", "QUESTION: which base?")
        for name, looks, shown in (("one text in two files", [[("state.md", "DONE-x"), ("review/state.txt", "DONE-y"), ("state.txt", "DONE-x")]], "DONE-x"),
                                   ("answered in its file, then another file", [[ask], [("state.txt", "DONE-work"), ("review/state.txt", "DONE-review")]], "DONE-review"),
                                   ("another file only", [[ask], [("review/state.txt", "DONE-review")]], ask[1]),
                                   ("a plan that waits for a yes", [[("state.txt", "PLAN-x: approve?")], [("state.txt", "HEAD abc")]], "PLAN-x: approve?"),
                                   ("a fact last", [[("state.txt", "DONE-work"), ("review/state.txt", "HEAD abc")]], "DONE-work")):
            with self.subTest(name):
                self.setUp()
                ago = 0
                for lines, status in zip(looks, ("Waiting", "Idle")):  # it does not work in between
                    for rel, line in lines:
                        ago -= 1
                        self.state(rel, line + "\n", ago=ago)
                    self.w.session_status("S1", status)
                self.assertEqual(self.item()["asks"]["text"], shown)

    def test_only_its_own_file_takes_a_question_back(self):
        later = lambda: setattr(self, "at", getattr(self, "at", 0) + 1) or -self.at
        for fact in ("HEAD abc", "DONE-review x"):
            with self.subTest(fact):
                self.setUp()
                self.state("state.txt", "QUESTION: which base?\n", ago=later())
                self.state("review/state.txt", fact + "\n", ago=later())
                self.stop()  # the first look at both
                self.assertEqual(self.w.orch.st["sent"][0]["entry"]["untrusted"]["earlier"], ["QUESTION: which base?"])
                self.assertEqual(self.item()["asks"]["text"], "QUESTION: which base?")
                for rel, line, status in (("review/state.txt", fact, "Waiting"), ("state.txt", "HEAD def", "Idle")):
                    self.say(line, rel=rel)
                    self.w.session_status("S1", status)  # it did not work in between
                    self.assertEqual(self.item()["asks"]["text"], "QUESTION: which base?")
                self.say("DONE-x")
                self.w.session_status("S1", "Waiting")
                self.assertEqual(self.item()["asks"]["text"], "DONE-x")
