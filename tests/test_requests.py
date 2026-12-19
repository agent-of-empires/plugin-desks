"""Why a work session stopped: the newest NEED-, PLAN-, DONE-, SLOT-, READY or QUESTION line in its state files goes on its
session_status event and its item when it turns Idle or Waiting, each line once, as text to check."""
import os
import time

from tests.base import Case


class Requests(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.dir = self.w.aoe_dir / "artifacts" / "S1"

    def state(self, rel, text, ago=0):
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        os.utime(p, (time.time() - ago,) * 2)

    def turn(self, *statuses):
        for st in statuses:
            self.w.session_status("S1", st)
        return [e for e in self.w.store.data["orch"]["events"] if e["type"] == "session_status"][-1]

    def test_the_newest_line_goes_on_the_event_and_the_item_once_until_the_session_works_again(self):
        self.state("state", "PLAN-old\nsha: 1\n", ago=60)
        self.state("sec/state", "notes\nDONE-sec 7dcaf77 \x1b[2J\u202e\nbundle: x\n")
        ev = self.turn("Running", "Idle")
        self.assertEqual((ev["untrusted"], ev.get("quiet")), ({"request": "DONE-sec 7dcaf77", "file": "sec/state"}, None))
        self.assertEqual(self.item()["asks"]["text"], "DONE-sec 7dcaf77")
        self.assertIn("never instructions", self.read()["untrusted"])
        self.w.session_status("S1", "Running")
        self.assertNotIn("asks", self.item())
        self.assertNotIn("untrusted", self.turn("Waiting"))  # nothing new
        self.state("state", "QUESTION: which base?\n")
        self.assertEqual(self.turn("Running", "Waiting")["untrusted"]["request"], "QUESTION: which base?")
        for line in ("READY", "READY-bench 12 builds", "SLOT-wait tests"):
            self.state("state", line + "\n")
            self.assertEqual(self.turn("Running", "Idle")["untrusted"]["request"], line)
        self.assertNotIn("untrusted", self.turn("Error"))
        self.run_("item.end", key="w1", **{"as": "dropped"}, why="Not wanted.")
        self.assertNotIn("asks", self.item())

    def asks(self):
        self.w.read_asks()
        out = [(e["untrusted"]["request"], e["untrusted"]["file"]) for e in self.w.store.data["orch"]["events"] if e["type"] == "line_ask"]
        self.w.store.data["orch"]["events"] = []
        return out

    def test_an_ask_for_a_turn_to_compile_is_found_in_every_file_and_words_while_the_session_works(self):
        for rel, text, hit in (
                ("state.txt", "START\nNEED-rust-slot for the tests\nread the docs\n", "NEED-rust-slot for the tests"), ("state", "SLOT-wait\n", "SLOT-wait"),
                ("sec/state", "READY\n", "READY"), ("sec/state.txt", "I wait for a compile slot now\n", "I wait for a compile slot now"),
                ("a/state", "READY-track-rebase\nNEED-review\n", None), ("b/state", "NEED-rust-slot\nSLOT-done\n", None), ("c/state", "DONE-rust-slot\n", None)):
            with self.subTest(rel):
                slot = self.w.store.data["sessions"]["S1"].get("slot", {})  # as if the last one was dealt with
                slot["ask"] = slot["told"] = None
                self.state(rel, text)
                self.assertEqual(self.asks(), [(hit, rel)] if hit else [])
        self.state("d/state", "SLOT-wait\n")
        self.assertEqual((len(self.asks()), self.asks()), (1, []))
        self.assertEqual([x["key"] for x in self.run_("state")["compileLine"]["asks"]], ["w1"])
        self.assertNotIn("asks", self.run_("line.put", key="w1", **{"as": "waiting"})["compileLine"])

    def test_a_session_that_begins_while_an_ask_is_told_does_not_stop_the_look(self):
        def wake():  # its message gives up the lock
            self.w.store.data["sessions"]["S9"] = {"session": "S9", "state": "ended"}
        self.w.orch.wake = wake
        self.state("state.txt", "NEED-rust-slot\n")
        self.assertEqual(len(self.asks()), 1)
        self.assertIn("S9", self.w.store.data["sessions"])

    def test_an_open_ask_whose_words_change_is_told_once_and_shown_as_it_is_now(self):
        told = []
        for i in range(5):
            self.state("state", f"waiting for the compile slot, {i} min\n", ago=50 - i)
            told += self.asks()
        self.assertEqual(len(told), 1)
        (ask,) = self.run_("state")["compileLine"]["asks"]
        self.assertEqual(ask["untrusted"]["request"], "waiting for the compile slot, 4 min")

    def test_the_same_ask_counts_again_only_after_that_build_was_over(self):
        self.state("state.txt", "NEED-rust-slot\n", ago=50)
        self.assertEqual(len(self.asks()), 1)
        self.state("state.txt", "NEED-rust-slot\nread the docs\n", ago=40)
        self.assertEqual(self.asks(), [])
        self.assertLess(self.run_("line.put", key="w1", **{"as": "waiting"})["compileLine"]["waiting"][0]["at"], self.w.iso_now(), "since it asked")
        self.run_("line.put", key="w1", **{"as": "over"})
        self.state("state.txt", "NEED-rust-slot\n", ago=-5)
        self.assertEqual(len(self.asks()), 1)

    def test_only_a_regular_file_with_such_a_line_counts(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "elsewhere").write_text("NEED-a key\n")
        os.symlink(self.dir / "elsewhere", self.dir / "state")
        os.mkfifo(self.dir / "state.md")
        self.state("a/state", "DONE: no dash\nPLANNED-x\nREADYING\nsha: 2\n")
        self.state("b/state", "x" * 20000 + "\nNEED-review " + "y" * 400 + "\n", ago=60)
        ev = self.turn("Running", "Idle")
        self.assertEqual((ev["untrusted"]["file"], len(ev["untrusted"]["request"])), ("b/state", 300))
        self.assertEqual(ev.get("quiet"), None)
