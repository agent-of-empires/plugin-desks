"""Promises and waits: the events, and the late and old marks. The notification is in test_phone.py."""
import unittest
from datetime import datetime, timedelta, timezone

from desk_core import due
from desk_core.state import build
from desk_core.times import iso
from tests.base import Case


def at(**kw):
    return iso(datetime.now(timezone.utc) + timedelta(**kw))


class Due(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.events()

    def after(self, **kw):
        due.tick(self.w, datetime.now(timezone.utc) + timedelta(**kw))
        return [(e["type"], e["key"]) for e in self.events()["events"]]

    def put(self, **kw):
        return self.run_("item.put", key="w1", **kw)

    def test_a_promise_wakes_the_orchestrator_then_is_late_until_it_is_answered(self):
        self.put(due={"what": "Starts", "at": at(hours=1)})
        self.assertEqual(self.after(minutes=59), [])
        self.assertEqual(self.after(minutes=61), [("due", "w1")])
        self.assertNotIn("late", self.item()["due"])
        self.assertEqual(self.after(minutes=71), [])
        row = build(self.w.store.data, "w1")["focus"]
        self.assertEqual((row["group"], row["due"]["late"]), ("late", True))
        self.put(due={"what": "Starts", "at": at(hours=2)})
        self.assertNotEqual(build(self.w.store.data, "w1")["focus"]["group"], "late")
        self.put(due={})
        self.assertNotIn("due", build(self.w.store.data, "w1")["focus"])

    def test_a_wait_gets_old_by_what_it_is_on_and_keeps_its_start(self):
        for on, fresh, old in (("people", 23, 25), ("checks", 1, 3)):
            self.put(waits={"for": f"the {on}", "on": on})
            since = self.item()["waits"]["since"]
            self.assertEqual(self.after(hours=fresh), [], on)
            self.assertEqual(self.after(hours=old), [("wait_old", "w1")], on)
            self.put(waits={"for": f"the {on}", "on": on})
            self.assertEqual((self.item()["waits"]["since"], self.after(hours=old + 1)), (since, []), on)

    def test_items_put_while_it_is_woken_neither_stop_the_tick_nor_are_told_of(self):
        self.put(due={"what": "Starts", "at": at(hours=1)}, waits={"for": "dana's review"})
        self.run_("item.put", title="The cache", due={"what": "Ends", "at": at(hours=1)})
        at_wake = []

        def wake():  # its message gives up the lock: commands run meanwhile
            at_wake.append([e["type"] for e in self.w.orch.st["events"]])
            self.put(waits={})
            self.run_("item.put", title="Another")
        self.w.orch.wake = wake
        self.assertEqual(self.after(hours=25), [("due", "w1"), ("wait_old", "w1"), ("due", "w2")])
        self.assertEqual(at_wake, [["due", "wait_old", "due"]])

    def test_its_event_has_the_time_that_was_promised(self):
        by = at(hours=1)
        self.put(due={"what": "Starts", "at": by})
        due.tick(self.w, datetime.now(timezone.utc) + timedelta(hours=2))
        (e,) = self.events()["events"]
        self.assertEqual(e["by"], by)

    def test_what_is_no_time_or_wait_is_refused_and_changes_nothing(self):
        for kw, why in (({"due": {"what": "Starts", "at": "22:00"}}, "a time with its zone"), ({"due": {"what": "Starts", "at": "2020-01-01T00:00:00Z"}}, "has passed"),
                        ({"due": {"at": at(hours=1)}}, "due.what"), ({"due": {"when": "now"}}, 'no field "when"'),
                        ({"waits": {"for": "x", "on": "line"}}, "people or checks"), ({"waits": {"for": "x", "since": at(hours=1)}}, "still to come")):
            self.assertIn(why, self.put(note="New", **kw)["error"])
        self.assertNotEqual(self.item().get("note"), "New")


if __name__ == "__main__":
    unittest.main()
