"""The compile line: one for all desks, its order and who may start, the events the clock brings, and the items' waits."""
import json
import os
import time
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest import mock

from desk_core import commands, definition, view
from tests import test_desks

BASE, GO = "abc1234def", "the maintainer, card 3"


class CompileLine(unittest.TestCase):
    chosen, restart = test_desks.Desks.chosen, test_desks.Desks.restart

    def setUp(self):
        test_desks.Desks.setUp(self)
        self.host.start()
        self.now = datetime.now(timezone.utc)
        for did in ("build", "notes"):
            self.cmd(did, "item.put", title=f"Item of {did}")
            self.host.workers[did].orch.take()

    def cmd(self, did, name, **p):
        out = commands.run(self.host.workers[did], f"{did}.{name}", p)
        self.host.workers[did].save()  # as the host does after a command
        return out

    def put(self, did="build", to="waiting", **p):
        return self.cmd(did, "line.put", **{"as": to, **p})

    def names(self):
        pub = self.host.line.public() or {"now": [], "next": []}
        return [r["what"] for r in pub["now"]], [r["what"] for r in pub["next"]]

    def after(self, **kw):
        """The events of the tick so much later."""
        before = {d: len(w.store.data["orch"]["events"]) for d, w in self.host.workers.items()}
        self.host.line.tick(self.now + timedelta(**kw))
        return [(d, e["type"]) for d, w in self.host.workers.items() for e in w.store.data["orch"]["events"][before[d]:]]

    def test_one_big_build_runs_small_ones_beside_it_and_the_order_holds_for_all_desks(self):
        self.put(key="w1", minutes=40, go=GO, base=BASE)
        self.put("notes", key="w1", minutes=20, go=GO)
        self.put(what="Release on the host", minutes=30, go=GO)
        self.assertIn("is before it", self.put("notes", "running", key="w1")["error"])
        self.assertTrue(self.put(to="running", key="w1")["ok"])
        self.assertIn("Item of build (", self.put("notes", "running", key="w1", place=1)["error"])
        self.assertTrue(self.put("notes", "running", what="One crate", small=True, minutes=5, go=GO)["ok"])
        self.put(what="Release on the host", place=1)
        self.assertEqual(self.names(), (["Item of build", "One crate"], ["Release on the host", "Item of notes"]))
        self.assertIn("only to say", self.put("notes", "waiting", key="w1", ofDesk="build")["error"])
        self.put("notes", "over", key="w1", ofDesk="build")
        self.assertTrue(self.put(to="running", what="Release on the host")["ok"])
        self.restart()
        self.assertEqual(self.names(), (["One crate", "Release on the host"], ["Item of notes"]))

    def test_commands_while_it_wakes_a_desk_change_the_line_and_all_is_told_first(self):
        self.put(key="w1", what="One", small=True, minutes=5, go=GO)
        self.put("notes", key="w1", what="Two", minutes=9, go=GO)
        told, build = [], self.host.workers["build"].orch

        def wake():  # its message gives up the lock
            told.append([e["what"] for w in self.host.workers.values() for e in w.store.data["orch"]["events"]])
            self.put("notes", "over", key="w1")
        build.wake = wake
        self.after()
        self.assertEqual((told, self.names()), ([["One", "Two"]], ([], ["One"])))
        self.restart()
        self.assertEqual((self.names(), self.after(minutes=1)), (([], ["One"]), []))

    def says(self, text, sid="S1", grow=False):
        """The session's state file changes, and the worker looks: the events of it."""
        w = self.host.workers["build"]
        w.aoe_dir = self.root / "aoe"
        w.store.data["sessions"].setdefault(sid, {"session": sid, "key": "w1", "state": "running", "files": {}})
        p = w.aoe_dir / "artifacts" / sid / "state"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a" if grow else "w") as f:
            f.write(text)
        self.wrote = getattr(self, "wrote", 0) + 1
        os.utime(p, (time.time() + self.wrote,) * 2)
        return self.looks()

    def looks(self):
        w = self.host.workers["build"]
        w.orch.take()
        w.read_asks()
        return [e for e in w.store.data["orch"]["events"] if e["type"] == "line_ask"]

    def test_a_build_that_runs_leaves_the_line_only_when_it_is_over(self):
        self.put(to="running", key="w1", minutes=40, go=GO)
        self.assertIn('send "over" first', self.put(key="w1", minutes=15)["error"])
        self.put("notes", key="w1", minutes=20, go=GO)
        del self.host.workers["build"], self.host.registry["build"]
        self.assertEqual(self.after(minutes=1), [], "its desk was removed, it still runs")
        self.assertIn("runs until", self.put("notes", "running", key="w1")["error"])
        self.assertTrue(self.put("notes", "over", key="w1", ofDesk="build")["ok"])
        self.assertEqual(self.after(minutes=2), [("notes", "line_turn")])

    def test_a_row_that_waits_is_taken_off_by_its_own_desk_only(self):
        self.put("notes", key="w1")
        self.assertIn("only its own desk", self.put(to="over", key="w1", ofDesk="notes")["error"])
        self.assertEqual(self.names()[1], ["Item of notes"])

    def test_another_session_of_an_item_on_the_line_is_told_with_where_its_build_goes(self):
        self.says("SLOT-request one\n")
        self.put(to="running", key="w1", minutes=40, go=GO)
        self.assertEqual(self.says("Compile slot: crate 1 of 9\n"), [], "the session that builds")
        (ev,) = self.says("SLOT-request measure it\n", "S2")
        self.assertEqual((ev["session"], ev["onLine"]), ("S2", "running"))
        self.assertIn('as a "what"', ev["hint"])
        self.assertEqual(self.looks(), [])

    def test_what_a_session_asks_while_its_build_runs_is_told_once_that_is_over(self):
        for words in (("SLOT-request one\n", "SLOT-done\n", "SLOT-request two\n"), ("READY\n", "READY\n")):
            with self.subTest(words):
                self.assertEqual(len(self.says(words[0])), 1)
                self.put(to="running", key="w1", minutes=40, go=GO)
                self.assertEqual([self.says(x) for x in words[1:]], [[]] * (len(words) - 1))
                self.put(to="over", key="w1")
                self.assertEqual([e["untrusted"]["request"] + "\n" for e in self.looks()], [words[-1]])
                self.put(to="over", key="w1")
        self.says("READY\n")
        self.put(to="running", key="w1", minutes=40, go=GO)
        self.assertEqual(self.says("half of it\n", grow=True), [])
        self.put(to="over", key="w1")
        self.assertEqual(self.looks(), [], "its file only grew")

    def asked(self, *a, **kw):
        return [e["untrusted"]["request"] for e in self.says(*a, **kw)]

    def test_an_ask_ends_with_a_file_that_no_longer_says_it_and_the_next_is_told(self):
        self.assertEqual(len(self.asked("READY for review, Rust tests pass\n")), 1)
        for _ in range(3):  # one that comes and goes is told every half an hour at most
            self.assertEqual((self.asked("Working on the docs\n"), self.host.line.asks()), ([], []))
            self.assertEqual(self.asked("SLOT-request one\n"), [])
        with mock.patch("desk_core.worker.time.time", return_value=time.time() + 31 * 60):
            self.assertEqual([e["untrusted"]["request"] for e in self.looks()], ["SLOT-request one"])
        self.put(to="running", key="w1", minutes=40, go=GO)
        self.assertEqual(self.asked("Compile slot: crate 20 of 500\n") + self.asked("DONE-1 pushed\n"), [])
        self.put(to="over", key="w1")
        self.assertEqual(self.looks(), [])
        self.assertEqual(self.asked("SLOT-request two\n"), ["SLOT-request two"])

    def test_an_open_ask_with_other_words_is_told_again_after_half_an_hour(self):
        self.assertEqual(len(self.asked("waiting for a compile slot, 1\n")), 1)
        self.assertEqual(self.asked("waiting for a compile slot, 2\n"), [])
        later = time.time() + 31 * 60
        with mock.patch("desk_core.worker.time.time", return_value=later):
            self.assertEqual([e["untrusted"]["request"] for e in self.looks()], ["waiting for a compile slot, 2"])
            self.assertEqual(self.looks(), [])

    def test_a_build_put_on_the_line_before_its_session_is_that_sessions(self):
        self.put(key="w1", minutes=40, go=GO)
        self.assertEqual(self.asked("SLOT-request one\n"), [])
        self.restart()
        self.put(to="running", key="w1")
        self.put(to="over", key="w1")
        self.assertEqual((self.looks(), self.host.line.asks()), ([], []))
        self.assertEqual(self.asked("SLOT-request two\n"), ["SLOT-request two"])

    def test_a_build_of_no_item_takes_the_ask_of_the_session_it_names(self):
        for named in ({"session": "S2"}, {}):  # {}: forgotten; its next ask is told all the same
            with self.subTest(named):
                self.says("SLOT-request one\n")
                self.put(to="running", key="w1", minutes=40, go=GO)
                self.assertEqual(self.asked("SLOT-request bench\n", "S2"), ["SLOT-request bench"])
                self.put(what="Bench", minutes=5, go=GO, **named)
                self.put(to="over", key="w1")
                self.put(to="over", what="Bench")
                self.assertEqual((self.looks(), len(self.host.line.asks())), ([], 0 if named else 1))
                self.assertEqual(self.asked("SLOT-request bench again\n", "S2"), ["SLOT-request bench again"])
                self.put(to="over", key="w1")
        self.put(what="Bench", session="S2")
        self.says("SLOT-request two\n")
        self.assertIn("for session S2: name this one in other words", self.put(what="Bench", session="S1")["error"])
        self.assertEqual([s["session"] for _, s in self.host.line.asks()], ["S1"], "its ask stands")
        self.assertIn("not one of this desk's", self.put(what="Bench", session="S7")["error"])

    def test_a_desk_of_the_maintainers_own_ends_the_build_of_a_removed_one(self):
        notes = self.host.workers["notes"]
        notes.desk = self.host.registry["notes"] = replace(notes.desk, prefix=definition.SHARED)
        notes.handlers, notes.commands, self.host.by_prefix = commands.handlers(notes.desk), notes.desk.commands(), {}
        self.put(to="running", key="w1", minutes=40, go=GO)
        del self.host.workers["build"], self.host.registry["build"]
        self.host.provider_call("provider.desk.line.put", {"desk": "notes", "as": "waiting", "key": "w1"})
        self.after(minutes=51)
        self.assertIn('"ofDesk": "build"', notes.store.data["orch"]["events"][-1]["hint"])
        out = self.host.provider_call("provider.desk.line.put", {"desk": "notes", "as": "over", "key": "w1", "ofDesk": "build"})
        self.assertEqual((out["ok"], self.names()), (True, ([], ["Item of notes"])))

    def test_a_build_nobody_asked_for_is_the_first_sessions_that_asks(self):
        self.says("START\n")
        self.put(key="w1")
        self.assertNotIn("session", self.host.line.rows[0])
        self.says("SLOT-request tests\n", "S2")
        self.assertEqual(self.host.line.rows[0]["session"], "S2")

    def test_an_ask_kept_by_an_earlier_version_is_told(self):
        self.says("START\n")
        self.host.workers["build"].store.data["sessions"]["S1"]["slot"]["ask"] = {"request": "READY", "file": "state", "at": "2026-12-14T09:00:00Z", "told": True}
        self.assertEqual(len(self.looks()), 1)

    def test_two_that_ask_for_one_item_take_turns(self):
        self.says("READY\n"), self.says("READY\n", "S2")
        self.assertEqual([r["session"] for r in self.host.line.public()["asks"]], ["S1", "S2"])
        self.put(key="w1")
        self.put(to="over", key="w1")
        self.assertEqual([s["session"] for _, s in self.host.line.asks()], ["S2"])

    def test_one_past_its_time_is_told_when_somebody_hears_it_and_to_its_own_desk_when_it_resumes(self):
        build = self.host.workers["build"].store.data
        self.put(to="running", key="w1", minutes=40, go=GO)
        build["paused"] = "2026-12-14T00:00:00Z"
        self.assertEqual(self.after(minutes=51), [])
        self.put("notes", key="w1")
        self.assertEqual(self.after(minutes=52) + self.after(minutes=53), [("notes", "line_over_time")])
        build["paused"] = None
        self.assertEqual(self.after(minutes=54) + self.after(minutes=55), [("build", "line_over_time")])
        del self.host.workers["build"], self.host.registry["build"]
        self.host.workers["notes"].store.data["orch"]["events"].clear()  # a queued one is replaced
        self.assertEqual(self.after(minutes=56) + self.after(minutes=57), [("notes", "line_over_time")], "the desk that heard is gone")

    def test_what_is_left_out_is_counted(self):
        for i in range(8):
            self.put(what=f"Build {i}")
        s = self.host.workers["build"].store
        for i in range(7):
            s.data["sessions"][f"s{i}"] = {"session": f"s{i}", "key": "w1", "state": "running", "slot": {"seen": {}, "ask": {"request": "READY", "file": "state", "at": "2026-12-14T09:00:00Z"}}}
        self.assertEqual(self.host.line.public()["more"], 3)
        self.assertEqual(view.compile_line(self.host)[0]["rows"][-1]["text"], "+3 more")

    def test_a_running_build_says_how_long_and_who_allowed_it(self):
        for p, why in (({}, "minutes and go"), ({"minutes": 10}, "go: "), ({"minutes": 0, "go": GO}, "1 to"), ({"minutes": 9, "go": GO, "base": "main"}, "base: ")):
            self.assertIn(why, self.put(to="running", key="w1", **p)["error"])
        self.assertIsNone(self.host.line.public())

    def test_the_clock_calls_the_next_reminds_once_and_asks_about_one_past_its_time(self):
        self.put(to="running", key="w1", minutes=40, go=GO)
        self.put("notes", key="w1", minutes=20)
        self.assertEqual(self.after(minutes=45), [])
        self.assertEqual(self.after(minutes=51) + self.after(minutes=60), [("build", "line_over_time")])
        self.put(to="over", key="w1")
        self.assertEqual(self.after(minutes=0), [("notes", "line_turn")])
        self.assertEqual(self.host.workers["notes"].store.data["orch"]["events"][-1]["go"], "nobody yet")
        self.assertEqual(self.after(minutes=29), [])
        self.assertEqual(self.after(minutes=31) + self.after(minutes=90), [("notes", "line_idle")])
        waits = self.host.workers["notes"].store.items["w1"]["waits"]
        self.assertEqual((waits["for"], waits["old"]), ("its turn to compile", True))
        self.assertEqual(self.names()[0], [], "the desk started nothing")

    def test_a_row_kept_back_or_of_a_paused_desk_lets_the_next_go(self):
        self.put(key="w1", after=(self.now + timedelta(hours=5)).isoformat())
        self.put(what="Paused", minutes=5)
        self.put("notes", key="w1", minutes=5, go=GO)
        self.host.workers["build"].store.data["paused"] = "2026-12-14T00:00:00Z"
        self.assertEqual(self.after(minutes=1), [("notes", "line_turn")])
        self.assertTrue(self.put("notes", "running", key="w1")["ok"])

    def test_an_item_that_ends_leaves_the_line_and_a_wait_of_its_own_stays(self):
        self.put("notes", key="w1")
        self.cmd("build", "item.put", key="w1", waits={"for": "dana's review"})
        self.put(key="w1")
        self.assertEqual(self.host.workers["build"].store.items["w1"]["waits"]["for"], "dana's review")
        self.cmd("notes", "item.end", key="w1", **{"as": "done", "why": "Merged."})
        self.after(minutes=1)
        self.assertEqual(self.names(), ([], ["Item of build"]))

    def test_a_file_that_can_not_be_read_is_set_aside(self):
        self.put(key="w1")
        for text in ("{", json.dumps({"rows": [{"desk": "build"}]}), "[]"):
            (self.root / "compile-line.json").write_text(text)
            self.restart()
            self.assertEqual(self.names(), ([], []))

    def test_the_terminal_view_lists_it(self):
        self.put(to="running", key="w1", minutes=40, go=GO, base=BASE)
        self.put("notes", key="w1", minutes=20)
        section = next(x for x in view.listed(self.host) if x["title"] == "Compile line")
        self.assertEqual([r["text"] for r in section["rows"]], ["Item of build", "1 Item of notes"])
        self.assertIn(GO, section["rows"][0]["aside"])


if __name__ == "__main__":
    unittest.main()
