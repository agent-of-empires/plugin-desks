"""Notifications about new cards: the switch of each desk, what one says and opens, and one that counts for many."""
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from desk_core import commands, due, phone
from desk_core.rpc import HostError
from desk_core.times import iso
from tests import test_desks
from tests.base import CONTEXT, ask


class Notifications(unittest.TestCase):
    chosen, restart = test_desks.Desks.chosen, test_desks.Desks.restart
    entry, look = test_desks.Desks.entry, test_desks.Desks.look

    def setUp(self):
        test_desks.Desks.setUp(self)
        self.reply = {"seq": 1, "push": "queued"}
        host_call = self.host.call

        def call(m, p=None, **kw):
            out = host_call(m, p, **kw)
            if m == "ui.notify":
                if isinstance(self.reply, Exception):
                    raise self.reply
                return self.reply
            return out
        self.host.call = self.host_call = call
        self.clock = 1000.0
        clock = mock.patch.object(phone.time, "monotonic", lambda: self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.host.start()
        for w in self.host.workers.values():
            w.store.data["instructions"] = "Ask first."
        self.switch("build")

    def switch(self, did, on=True, origin="dashboard"):
        self.host.handle("notify.set", {"desk": did, "on": on, "origin": origin})

    def put(self, title="Add a thing", did="build", **p):
        p = {"title": title, **CONTEXT, **p} if "key" not in p else p
        out = commands.run(self.host.workers[did], f"{did}.card.put", {"body": "Start?", **p})
        self.assertTrue(out.get("ok"), out)
        return out["key"]

    def after(self, seconds):
        self.clock += seconds
        self.host.phone.tell()

    def told(self):
        out = [p for m, p in self.calls if m == "ui.notify"]
        self.calls.clear()
        for p in out:
            self.assertRegex(p["push"]["tag"], r"^[A-Za-z0-9._~-]{1,128}$")
        return out

    def titles(self):
        return [p["title"] for p in self.told()]

    def test_a_desk_tells_nothing_until_its_switch_is_on(self):
        self.put(did="notes")
        self.assertEqual(self.told(), [])
        self.switch("notes", origin="token")
        self.put(did="notes")
        self.assertEqual(self.told(), [])
        self.switch("notes")
        self.put("Read this", did="notes")
        self.assertEqual(self.titles(), ["Read this"])
        self.switch("notes", on=False)
        self.put(did="notes")
        self.assertEqual(self.told(), [])

    def test_the_switch_survives_a_restart_and_the_page_shows_it(self):
        self.restart()
        shown = {did: self.look("p", did)["bodies"][did]["ctx"]["notify"] for did in ("build", "notes")}
        self.assertEqual(shown, {"build": True, "notes": False})

    def test_a_card_is_told_with_its_question_and_opens_itself(self):
        key = self.put("Release 1.29", body="All checks pass.", questions=[
            ask("Release", "Ship **1.29** [now](https://example.com)?", "Yes", "No"), ask("Notes", "Which notes?", "A", "B")])
        link = f"build.{key}"
        self.assertEqual(self.told(), [{"title": "Release 1.29", "body": "Ship 1.29 now? (and 1 more question)",
                                        "link": {"page": "desks", "value": link}, "push": {"tag": link}, "toast": False}])
        self.put(key=key, body="It moved. Ship it anyway?")
        (again,) = self.told()
        self.assertEqual((again["body"], again["push"]), ("Ship it anyway?", {"tag": link}))

    def test_only_a_card_is_told_not_a_change_to_its_item(self):
        key = self.put()
        self.told()
        for name, p in (("item.put", {"key": key, "note": "Waits"}), ("item.update", {"key": key, "text": "Done"}),
                        ("card.drop", {"key": key}), ("item.put", {"title": "No card", **CONTEXT})):
            self.assertTrue(commands.run(self.host.workers["build"], f"build.{name}", p).get("ok"), name)
        self.after(3600)
        self.assertEqual(self.told(), [])

    def test_past_a_few_one_counts_them_all(self):
        self.switch("notes")
        for i in range(1, 9):
            self.put(f"Card {i}", did="notes" if i == 8 else "build")
        self.assertEqual(self.titles(), ["Card 1", "Card 2", "Card 3"])
        self.after(phone.GATHER - 1)
        self.assertEqual(self.told(), [])
        self.after(1)
        self.assertEqual(self.told(), [{"title": "8 cards need you", "body": "New: Card 4; Card 5; and 3 more",
                                        "link": {"page": "desks", "value": "all"}, "push": {"tag": "cards"}, "toast": False}])
        self.after(phone.WINDOW)
        self.assertEqual(self.told(), [])

    def test_a_card_that_waited_alone_gets_its_own(self):
        for i in range(1, 7):
            self.put(f"Card {i}", buttons=["Yes", "No"])
        self.told()
        commands.run(self.host.workers["build"], "build.card.drop", {"key": "w4"})
        self.host.handle("answer", {"desk": "build", "key": "w5", "card": 1, "button": "Yes", "origin": "dashboard"})
        self.after(phone.GATHER)
        self.assertEqual(self.titles(), ["Card 6"])

    def test_the_tick_tells_what_was_gathered(self):
        for i in range(1, 6):
            self.put(f"Card {i}")
        self.told()
        self.clock += phone.GATHER
        self.host.handle("__tick__", {})
        self.assertEqual(self.titles(), ["5 cards need you"])

    def test_however_many_come_aoes_cap_is_never_reached(self):
        at = []
        for _ in range(120):  # a card every 20 seconds for 40 minutes
            self.put()
            at += [self.clock] * len(self.told())
            self.after(20)
            at += [self.clock] * len(self.told())
        self.assertGreater(len(at), 10)
        self.assertLessEqual(max(sum(t <= x < t + 600 for x in at) for t in at), 10)

    def test_an_answer_to_a_question_is_told_at_once_within_its_own_share_of_the_cap(self):
        w = self.host.workers["build"]
        key = self.put("Add a thing", buttons=["Go"])
        self.told()
        run = lambda name, **p: commands.run(w, f"build.{name}", p)
        for i in range(phone.ANSWERS + 1):  # the last one past its share
            w.ask({"key": key, "card": 1, "text": f"Question {i}?", "origin": "dashboard"})
            self.assertEqual(run("item.update", key=key, card=1, text=f"**Answer** {i}.")["answered"], f"Question {i}?")
        link = f"build.{key}"
        self.assertEqual(self.told(), [{"title": "Answer: Add a thing", "body": f"Answer {i}.", "link": {"page": "desks", "value": link},
                                        "push": {"tag": f"answer-{link}"}, "toast": False} for i in range(phone.ANSWERS)])
        run("item.update", key=key, card=1, text="Progress, no answer.")
        self.clock += phone.WINDOW
        w.ask({"key": key, "card": 1, "text": "Again?", "origin": "dashboard"})
        run("item.update", key=key, card=1, text="Yes.")
        self.assertEqual(self.titles(), ["Answer: Add a thing"])
        self.switch("build", on=False)
        w.ask({"key": key, "card": 1, "text": "Off?", "origin": "dashboard"})
        run("item.update", key=key, card=1, text="Still answered on the page.")
        self.assertEqual(self.told(), [])

    def test_a_desk_switched_off_meanwhile_is_left_out(self):
        for i in range(1, 6):
            self.put(f"Card {i}")
        self.told()
        self.switch("build", on=False)
        self.after(phone.WINDOW)
        self.assertEqual(self.told(), [])

    def test_the_page_says_when_aoe_cannot_reach_a_phone(self):
        def says():
            return self.look("p", "build")["bodies"]["build"]["ctx"].get("noPhone")
        self.assertIsNone(says())
        self.reply = {"seq": 1}  # an aoe before plugin API 51
        self.put()
        self.assertTrue(says())
        self.reply = {"seq": 2, "push": "rate_limited"}
        self.put()
        self.assertIsNone(says())

    def promise(self, title, did="build"):
        """An item whose promise is an hour late."""
        w, now = self.host.workers[did], datetime.now(timezone.utc)
        at = {"what": "Starts", "at": iso(now + timedelta(hours=1))}
        out = commands.run(w, f"{did}.item.put", {"title": title, "due": at})
        due.tick(w, now + timedelta(hours=2))
        return out["key"]

    def test_push_tags_for_a_long_key_fit_the_rule_and_stay_distinct(self):
        w, now = self.host.workers["build"], datetime.now(timezone.utc)
        keys = []
        for c in "abc":
            short = self.put("Long")
            it = w.store.items.pop(short)
            it["key"] = key = "k" * 121 + c
            w.store.items[key] = it
            keys.append(key)
        self.told()  # the cards told under the short keys
        for i, key in enumerate(keys[:2]):
            w.ask({"key": key, "card": 1, "text": f"Q{i}?", "origin": "dashboard"})
            commands.run(w, "build.item.update", {"key": key, "card": 1, "text": "Done."})
        commands.run(w, "build.item.put", {"key": keys[2], "title": "Long",
                                           "due": {"what": "Starts", "at": iso(now + timedelta(hours=1))}})
        due.tick(w, now + timedelta(hours=2))
        self.after(phone.WINDOW + 30)  # past the answers' share of the cap, so the late one goes too
        tags = [p["push"]["tag"] for p in self.told()]
        self.assertEqual(len(tags), 3)
        self.assertEqual(len(set(tags)), len(tags))
        self.assertTrue(all(t.startswith(("answer-", "late-")) for t in tags))

    def test_a_late_promise_is_told_once_also_after_a_restart(self):
        key = self.promise("Benchmark the build")
        self.after(30)
        (one,) = self.told()
        self.assertEqual((one["title"], one["link"]["value"]), ("Late: Benchmark the build", f"build.{key}"))
        self.assertTrue(one["body"].startswith("Promised: Starts by "))
        self.assertTrue(type(self.host.workers["build"].store)(self.host.workers["build"].store.path).items[key]["due"]["phoned"], "saved")
        self.restart()
        self.after(3600)
        self.assertEqual(self.told(), [])

    def test_several_late_ones_share_one_and_one_aoe_refuses_goes_later(self):
        self.promise("One"), self.promise("Two")
        self.reply = {"push": "rate_limited"}
        self.after(30)
        self.assertEqual(self.titles(), ["2 promises are late"])
        self.reply = {"push": "queued"}
        self.after(700)
        self.assertEqual([(x["title"], x["body"]) for x in self.told()], [("2 promises are late", "One; Two")])

    def test_a_switch_that_is_off_never_tells_a_late_one_and_a_paused_desk_waits(self):
        self.promise("Off", "notes")
        self.after(30)
        self.switch("notes")
        self.host.workers["build"].store.data["paused"] = "2026-12-14T00:00:00Z"
        self.promise("Paused")
        self.after(30)
        self.assertEqual(self.told(), [])
        self.host.workers["build"].store.data["paused"] = None
        self.after(30)
        self.assertEqual(self.titles(), ["Late: Paused"])

    def test_one_aoe_refuses_goes_later_and_one_that_may_have_gone_does_not(self):
        for error, again in (({"code": -32000, "message": "no"}, ["Late: One"]), ({"code": -32603, "message": "timed out", "data": {"kind": "timeout"}}, []),
                             ({"code": -32006, "message": "host closed"}, [])):
            key, self.reply = self.promise("One"), HostError(error)
            self.after(700)
            self.told()
            self.reply = {"push": "queued"}
            self.after(700)
            self.assertEqual(self.titles(), again, error)
            self.host.workers["build"].store.items.pop(key)

    def test_an_item_that_0_6_0_ended_with_its_promise_is_not_told(self):
        self.host.workers["build"].store.items[self.promise("One")]["state"] = "done"
        self.after(30)
        self.assertEqual(self.told(), [])

    def test_no_room_still_uses_up_those_of_a_desk_that_is_off(self):
        self.host.phone.room = lambda: False
        self.promise("On"), self.promise("Off", "notes")
        self.after(30)
        self.switch("notes")
        del self.host.phone.room
        self.after(30)
        self.assertEqual(self.titles(), ["Late: On"])

    def test_promises_changed_while_a_refused_one_goes_are_left_alone(self):
        keys = [self.promise(x) for x in ("One", "Two", "Three")]
        w, call = self.host.workers["build"], self.host_call

        def meanwhile(m, p=None, **kw):
            if m == "ui.notify":  # the lock is free while aoe answers
                commands.run(w, "build.item.put", {"key": keys[0], "due": {}})
                commands.run(w, "build.item.put", {"key": keys[1], "due": {"what": "Ends", "at": iso(datetime.now(timezone.utc) + timedelta(hours=9))}})
            return call(m, p, **kw)
        self.reply, self.host.call = {"push": "rate_limited"}, meanwhile
        self.after(30)
        self.reply, self.host.call = {"push": "queued"}, call
        self.after(700)
        self.assertEqual(self.titles(), ["3 promises are late", "Late: Three"])

    def test_a_refusal_leaves_the_card_alone(self):
        self.reply = HostError({"code": -32000, "message": "no"})
        key = self.put()
        self.assertEqual(self.host.workers["build"].store.items[key]["state"], "open")


class Batches(unittest.TestCase):
    """An interval: everything waits for the next mark on the clock."""
    chosen, restart, entry, look = (getattr(Notifications, n) for n in ("chosen", "restart", "entry", "look"))
    switch, put, told, titles, promise = (getattr(Notifications, n) for n in ("switch", "put", "told", "titles", "promise"))

    def setUp(self):
        self.zone("UTC")
        self.addCleanup(self.zone, os.environ.get("TZ"))
        Notifications.setUp(self)
        self.switch("notes")
        self.wall = 0.0
        clock = mock.patch.object(phone.time, "time", lambda: self.wall)
        clock.start()
        self.addCleanup(clock.stop)
        self.at("10:10")

    def zone(self, name):
        os.environ.pop("TZ", None)
        if name:
            os.environ["TZ"] = name
        time.tzset()

    def at(self, hhmm):
        self.tick(hhmm)
        return self.titles()

    def tick(self, hhmm):
        """The tick at this time of the day, on the computer's clock."""
        h, m = map(int, hhmm.split(":"))
        now = datetime(2026, 12, 23, h, m, 5).timestamp()
        self.clock += max(now - self.wall, 0) if self.wall else 0
        self.wall = now
        self.host.phone.tell()

    def every(self, minutes, did="manage", origin="dashboard"):
        self.host.handle("notify.every", {"desk": did, "every": minutes, "origin": origin})

    def test_all_that_comes_waits_for_the_mark_and_goes_as_one(self):
        self.every(30)
        for i in range(1, 5):
            self.put(f"Card {i}", did="notes" if i == 4 else "build", buttons=["Yes"])
        w = self.host.workers["build"]
        w.ask({"key": "w2", "card": 1, "text": "Why?", "origin": "dashboard"})
        commands.run(w, "build.item.update", {"key": "w2", "card": 1, "text": "Because."})
        self.promise("Benchmark")
        self.host.handle("answer", {"desk": "build", "key": "w1", "card": 1, "button": "Yes", "origin": "dashboard"})
        self.assertEqual(self.at("10:29"), [])
        self.tick("10:30")
        self.assertEqual(self.told(), [{"title": "3 cards need you", "body": "New: Card 2; Card 3; and 1 more. Also 1 late promise",
                                        "link": {"page": "desks", "value": "all"}, "push": {"tag": "cards"}, "toast": False}])
        self.assertEqual([self.at("10:31"), self.at("11:00")], [[], []])  # nothing new since

    def test_one_thing_alone_opens_itself(self):
        self.every(30)
        key = self.put("Release 1.29")
        self.tick("10:30")
        (one,) = self.told()
        self.assertEqual((one["title"], one["body"], one["link"]["value"]), ("Release 1.29", "Start?", f"build.{key}"))
        w = self.host.workers["build"]
        w.ask({"key": key, "card": 1, "text": "Why?", "origin": "dashboard"})
        commands.run(w, "build.item.update", {"key": key, "card": 1, "text": "**Because**."})
        self.assertEqual(self.titles(), [])
        self.assertEqual(self.at("11:00"), ["Answer: Release 1.29"])

    def test_a_change_to_the_instructions_waits_for_the_mark_also_after_an_undo(self):
        self.every(30)
        put = lambda text: commands.run(self.host.workers["build"], "build.instructions.put", {"text": text, "why": "Is docs/ enough?"})["key"]
        press = lambda m, **p: self.host.handle(m, {"desk": "build", "key": key, "origin": "dashboard", **p})
        key = put("Ask first. Merge docs.")
        press("answer", card=1, button="Approve", diff=True)
        self.assertEqual(self.at("10:30"), [])  # answered before the mark
        press("undo")
        key = put("Ask first. Merge docs/.")
        press("answer", card=2, button="Approve", diff=True)
        press("undo")
        self.assertEqual(self.at("10:59"), [])
        self.tick("11:00")
        self.assertEqual([(x["title"], x["body"], x["link"]["value"]) for x in self.told()],
                         [("Change to the desk instructions", "Is docs/ enough?", f"build.{key}")])

    def test_a_restart_loses_nothing_and_tells_nothing_twice(self):
        self.every(60)
        self.put("One"), self.put("Two")
        self.restart()
        self.assertEqual(self.host.phone.all, 60)
        self.assertEqual(self.at("10:40"), [])
        self.restart()  # the mark passes while the plugin is down
        self.assertEqual(self.at("11:20"), ["2 cards need you"])
        self.restart()
        self.assertEqual(self.at("12:00"), [])

    def test_a_desk_has_its_own_interval_or_the_shared_one(self):
        self.every(30)
        self.every(120, "notes")
        self.put("Now"), self.put("Soon"), self.put("Later", did="notes")
        self.assertEqual(self.at("10:30"), ["2 cards need you"])  # the one that waits for its own batch is not counted
        self.put("Next")
        self.assertEqual(self.at("11:00"), ["Next"])
        self.put("Last")
        self.assertEqual(self.at("12:00"), ["5 cards need you"])  # both desks in one
        self.every(None, "notes")
        self.put("Shared", did="notes")
        self.assertEqual(self.at("12:30"), ["Shared"])
        self.every(0, "notes", origin="token")
        self.assertIsNone(self.host.workers["notes"].store.data["every"])

    def test_a_new_interval_while_cards_wait(self):
        self.every(120)
        self.put("One")
        self.assertEqual(self.at("10:40"), [])
        self.every(30)
        self.assertEqual(self.titles(), [])  # 10:30 was before the change
        self.assertEqual(self.at("11:00"), ["One"])
        self.put("Two")
        self.at("11:03")
        self.every(0)
        self.assertEqual(self.titles(), ["Two"])
        for i in range(5):
            self.put(f"Card {i}")
        self.told()
        self.every(30)  # those gathered for a minute wait too
        self.assertEqual(self.at("11:10"), [])
        self.assertEqual(self.at("11:30"), ["7 cards need you"])

    def test_the_switch_wins_and_a_paused_desk_keeps_its_late_ones(self):
        self.every(30)
        self.put("Off", did="notes")
        self.switch("notes", on=False)
        self.promise("Late one")
        self.at("10:20")
        self.switch("notes")
        self.host.workers["build"].store.data["paused"] = "2026-12-23T10:21:00Z"
        self.put("On a paused desk")
        self.assertEqual(self.at("10:30"), ["On a paused desk"])
        self.at("10:39")
        self.host.workers["build"].store.data["paused"] = None
        self.assertEqual(self.at("10:40"), [])
        self.assertEqual(self.at("11:00"), ["Late: Late one"])

    def test_one_that_aoe_refuses_goes_again_and_the_cap_holds(self):
        self.every(30)
        self.put("One"), self.put("Two")
        self.reply = {"push": "rate_limited"}
        self.assertEqual(self.at("10:30"), ["2 cards need you"])
        self.reply = {"push": "queued"}
        self.assertEqual([self.at("10:31"), self.at("10:33"), self.at("10:36")], [[], ["2 cards need you"], []])

    def test_cards_answered_by_their_label_are_left_out_unless_taken_back(self):
        self.every(30)
        cards = [[did, self.put(title, did=did, buttons=["Merge"], labels=["docs"]), 1] for title, did in (("One", "build"), ("Two", "notes"))]
        self.put("Other")
        press = lambda by: self.host.handle("answer", {"desk": "all", "label": "docs", "by": by, "cards": cards, "button": "Merge", "origin": "dashboard"})
        press("p1")
        self.assertEqual(self.at("10:30"), ["Other"])
        self.host.handle("undo", {"desk": "all", "at": "p1", "origin": "dashboard"})
        cards[:] = [[did, self.put(f"Next {did}", did=did, buttons=["Merge"], labels=["docs"]), 1] for did in ("build", "notes")]
        press("p2")
        self.host.handle("undo", {"desk": "all", "at": "p2", "origin": "dashboard"})
        self.assertEqual(self.at("11:00"), ["5 cards need you"])

    def test_an_answer_goes_until_its_card_was_answered(self):
        w, keys = self.host.workers["build"], [self.put(f"Card {i}", buttons=["Yes"]) for i in range(1, 4)]
        self.tick("10:15")
        self.told()
        self.every(30)
        for key in keys:
            w.ask({"key": key, "card": 1, "text": "Why?", "origin": "dashboard"})
            commands.run(w, "build.item.update", {"key": key, "card": 1, "text": "Because."})
        commands.run(w, "build.item.end", {"key": keys[0], "as": "done", "why": "Merged"})
        commands.run(w, "build.card.drop", {"key": keys[1]})
        self.host.handle("answer", {"desk": "build", "key": keys[2], "card": 1, "button": "Yes", "origin": "dashboard"})
        self.tick("10:30")
        self.assertEqual([(x["title"], x["body"]) for x in self.told()], [("2 answers", "Card 1; Card 2")])

    def test_a_desk_turned_on_again_waits_for_the_next_mark(self):
        self.every(30)
        self.put("One")
        self.at("10:20")
        test_desks.Desks.set(self, "build", False)
        self.assertEqual(self.at("10:30"), [])
        test_desks.Desks.set(self, "build", True)
        self.assertEqual([self.at("10:40"), self.at("11:00")], [[], ["One"]])

    def test_a_store_that_cannot_be_saved_loses_nothing(self):
        self.every(30)
        self.put("One")
        w = self.host.workers["build"]
        with mock.patch.object(w, "save", side_effect=OSError("disk full")):
            self.every(0, "build")
            self.assertEqual((w.store.data["every"], self.at("10:30")), (None, []))
        self.assertEqual(self.at("10:31"), ["One"])

    def test_the_marks_are_on_the_clock_of_the_time_zone(self):
        for zone, every, now, last in (("Asia/Kolkata", 60, "10:20", "10:00"), ("Asia/Kathmandu", 30, "10:44", "10:30"),
                                       ("America/St_Johns", 120, "11:59", "10:00"), ("Asia/Kathmandu", 120, "00:05", "00:00")):
            self.zone(zone)
            at = datetime.fromisoformat(f"2026-12-23T{now}:00").timestamp()
            self.assertEqual(datetime.fromtimestamp(phone.mark(every, at)).strftime("%H:%M"), last, (zone, every))


class Text(unittest.TestCase):
    def test_plain(self):
        for md, text in (
                ("## Plan\n\n- [x] **Ship** `1.29`\n- _Then_ rest", "Plan\nShip 1.29\nThen rest"),
                ("![a shot](x.png) See [the PR](https://example.com/a_b).", "a shot See the PR."),
                ("Before\n```sh\nrm -rf x\n```\nAfter", "Before\nAfter"),
                ("<details><summary>Why</summary>\n\n<b>CI</b>, red &amp; slow</details>", "Why\nCI, red & slow"),
                ("| A | B |\n|---|---|\n| one | two |", "A B\none two"),
                ("> quoted\n\n---\n1. first", "quoted\nfirst"),
                ("keep snake_case, 2 * 3, a < b and ~5 minutes", "keep snake_case, 2 * 3, a < b and ~5 minutes"),
                (None, "")):
            with self.subTest(md):
                self.assertEqual(phone.plain(md), text)

    def test_a_body_is_told_by_its_question(self):
        for body, text in (("All 4 checks pass on 1.29. Merge it?\nThanks", "Merge it?"),
                           ("**Sign in** to the registry.\nThen press Done.", "Sign in to the registry. Then press Done."),
                           ("", ""), ("word " * 99, None)):
            got = phone.asks({"body": body})
            if text is None:
                self.assertTrue(len(got) <= phone.BODY_MAX and got.endswith("word…"), got)
            else:
                self.assertEqual(got, text)


if __name__ == "__main__":
    unittest.main()
