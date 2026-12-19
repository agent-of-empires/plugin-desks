"""The compile line: one for all desks, its order and who may start, the events the clock brings, and the items' waits."""
import json
import unittest
from datetime import datetime, timedelta, timezone

from desk_core import commands, view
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
        self.assertIn("only to say", self.put("notes", "waiting", key="w1", desk="build")["error"])
        self.put("notes", "over", key="w1", desk="build")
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
