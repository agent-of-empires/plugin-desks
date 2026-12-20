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
        for rel, line in (("state", "READY"), ("state", "READY-bench 12 builds"), ("state", "SLOT-wait tests"),
                          ("state.txt", "NEED-rust-slot: 40 min"), ("sec/state.txt", "NEED-rust-slot: 10 min more")):
            self.state(rel, line + "\n", ago=-1)
            self.assertEqual(self.turn("Running", "Idle")["untrusted"]["request"], line)
        self.assertNotIn("untrusted", self.turn("Error"))
        self.run_("item.end", key="w1", **{"as": "dropped"}, why="Not wanted.")
        self.assertNotIn("asks", self.item())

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
