"""Notifications about new cards: the switch of each desk, what one says and opens, and one that counts for many; and
a change to the desk instructions that waits."""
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
        self.during = None  # runs once while aoe answers a notification, as another thread can: the lock is free then
        host_call = self.host.call

        def call(m, p=None, **kw):
            out = host_call(m, p, **kw)
            if m == "ui.notify":
                hook, self.during = self.during, None
                if hook:
                    hook()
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
                                        "push": {"tag": f"answer:{link}"}, "toast": False} for i in range(phone.ANSWERS)])
        run("item.update", key=key, card=1, text="Progress, no answer.")
        self.clock += phone.WINDOW
        w.ask({"key": key, "card": 1, "text": "Again?", "origin": "dashboard"})
        run("item.update", key=key, card=1, text="Yes.")
        self.assertEqual(self.titles(), ["Answer: Add a thing"])
        self.switch("build", on=False)
        w.ask({"key": key, "card": 1, "text": "Off?", "origin": "dashboard"})
        run("item.update", key=key, card=1, text="Still answered on the page.")
        self.assertEqual(self.told(), [])

    def propose(self, text, why="Fewer sessions", did="build"):
        out = commands.run(self.host.workers[did], f"{did}.instructions.put", {"text": text, "why": why})
        self.assertTrue(out.get("proposed"), out)
        return out["proposed"]

    def while_told(self, hook):
        """Send a change with `hook` run while aoe answers: the proposal's id then, and the reply."""
        w, seen = self.host.workers["build"], []

        def during():
            seen.append(w.store.data["proposed"]["id"])
            hook(w)
        self.during = during
        out = commands.run(w, "build.instructions.put", {"text": "Ask first.\nAsk twice.", "why": "Fewer sessions"})
        return out, seen[0]

    def test_a_change_decided_while_its_notification_goes_still_gets_its_reply(self):
        out, pid = self.while_told(lambda w: w.handle("instructions.discard", {"id": w.store.data["proposed"]["id"], "origin": "dashboard"}))
        self.assertEqual((out["ok"], out["proposed"]), (True, pid))
        self.assertIsNone(self.host.workers["build"].store.data["proposed"])
        self.assertEqual(len(self.told()), 1)

    def test_a_change_replaced_while_its_notification_goes_sends_no_second_one(self):
        out, pid = self.while_told(lambda w: commands.run(w, "build.instructions.put", {"text": "Ask first.\nAsk thrice.", "why": ""}))
        self.assertEqual(out["proposed"], pid)
        self.assertEqual(len(self.told()), 1)
        prop = self.host.workers["build"].store.data["proposed"]
        self.assertTrue(prop["told"] and prop["id"] != pid and "Ask thrice." in prop["text"], prop)

    def test_a_notification_that_failed_leaves_the_change_that_replaced_it_untold_for_the_next_to_try_again(self):
        self.reply = HostError({"code": -32000, "message": "no"})
        out, pid = self.while_told(lambda w: commands.run(w, "build.instructions.put", {"text": "Ask first.\nAsk thrice.", "why": ""}))
        self.assertEqual(out["proposed"], pid)
        self.assertEqual(len(self.told()), 1)
        self.assertFalse(self.host.workers["build"].store.data["proposed"]["told"])
        self.reply = {"push": "queued"}
        self.propose("Ask first.\nAsk 4 times.")
        self.assertEqual(len(self.told()), 1)

    def test_a_change_to_the_instructions_is_told_also_when_the_desk_is_off_and_once_while_it_waits(self):
        self.switch("build", on=False)
        w = self.host.workers["build"]
        self.propose("Ask first.\nAsk twice.", "**Fewer** sessions")
        link = "build.instructions"
        self.assertEqual(self.told(), [{"title": f"Instructions change: {w.desk.name}", "body": "Fewer sessions",
                                        "link": {"page": "desks", "value": link}, "push": {"tag": "proposed:build"}, "toast": False}])
        self.propose("Ask first.\nAsk thrice.", "")  # a newer text replaces it: no second notification, no place taken
        self.propose("Ask first.\nAsk thrice.", "")  # the same text sent again
        self.assertEqual(self.told(), [])
        self.assertEqual(len(w.host.phone.answered), 1)
        self.assertIn("Ask thrice.", w.store.data["proposed"]["text"])

    def test_after_a_decision_the_next_change_is_told_again(self):
        w = self.host.workers["build"]
        pid = self.propose("Ask first.\nAsk twice.")
        self.assertEqual(len(self.told()), 1)
        w.handle("instructions.discard", {"id": pid, "origin": "dashboard"})
        self.assertEqual(self.told(), [])
        self.propose("Ask first.\nAsk thrice.")
        self.assertEqual(len(self.told()), 1)

    def test_past_its_share_of_the_cap_a_change_is_on_the_page_only(self):
        w = self.host.workers["build"]
        for _ in range(phone.ANSWERS):  # the shared places, taken by answers
            self.assertTrue(w.host.phone.room())
        self.propose("Ask first.\nAsk twice.")
        self.assertEqual(self.told(), [])
        self.assertIn("Ask twice.", w.store.data["proposed"]["text"])

    def test_a_change_that_found_no_room_is_told_with_the_next_one_that_replaces_it(self):
        w = self.host.workers["build"]
        for _ in range(phone.ANSWERS):
            self.assertTrue(w.host.phone.room())
        self.propose("Ask first.\nAsk twice.")
        self.assertEqual(self.told(), [])
        self.propose("Ask first.\nAsk thrice.")  # still no room
        self.assertEqual(self.told(), [])
        self.clock += phone.WINDOW
        self.propose("Ask first.\nAsk 4 times.")
        self.assertEqual(self.titles(), [f"Instructions change: {w.desk.name}"])
        self.propose("Ask first.\nAsk 5 times.")  # told now: no second one
        self.assertEqual(self.told(), [])

    def test_a_notification_that_failed_leaves_a_change_put_after_the_first_was_discarded_told(self):
        refused, sent, p2 = HostError({"code": -32000, "message": "no"}), {"push": "queued"}, []

        def replace(w):
            w.handle("instructions.discard", {"id": w.store.data["proposed"]["id"], "origin": "dashboard"})
            self.reply = sent  # the second change's own notification goes
            p2.append(commands.run(w, "build.instructions.put", {"text": "Ask first.\nAsk thrice.", "why": ""})["proposed"])
            self.reply = refused  # the first one's fails after that
        self.reply = refused
        out, pid = self.while_told(replace)
        self.assertEqual(out["proposed"], pid)
        prop = self.host.workers["build"].store.data["proposed"]
        self.assertEqual((prop["id"], prop["told"]), (p2[0], p2[0]))
        self.told()
        self.reply = sent
        self.propose("Ask first.\nAsk 4 times.")
        self.assertEqual(self.told(), [])

    def test_a_change_whose_notification_aoe_refused_is_told_with_the_next_one_but_one_that_may_have_gone_is_not(self):
        refused = HostError({"code": -32000, "message": "no"})
        unknown = HostError({"code": -32603, "message": "timed out", "data": {"kind": "timeout"}})
        for reply, again in ((refused, 1), ({"push": "rate_limited"}, 1), (unknown, 0)):
            self.clock += phone.WINDOW
            self.reply = reply
            self.propose("Ask first.\nAsk twice.")
            self.assertEqual(len(self.told()), 1)
            self.reply = {"push": "queued"}
            self.propose("Ask first.\nAsk thrice.")
            self.assertEqual(len(self.told()), again, reply)
            self.propose("Ask first.\nAsk 4 times.")
            self.assertEqual(self.told(), [], reply)
            w = self.host.workers["build"]
            w.handle("instructions.discard", {"id": w.store.data["proposed"]["id"], "origin": "dashboard"})

    def test_approving_or_discarding_a_change_and_the_first_instructions_tell_nothing(self):
        self.host.workers["notes"].store.data["instructions"] = ""
        out = commands.run(self.host.workers["notes"], "notes.instructions.put", {"text": "Ask first.", "why": "Set up"})
        self.assertTrue(out["ok"] and not out.get("proposed"), out)
        for what in ("approve", "discard"):
            self.clock += phone.WINDOW  # room again, so that nothing told is down to the decision
            pid = self.propose(f"Ask first.\nAsk to {what}.")  # not the text the approval made live
            self.assertEqual(len(self.told()), 1)
            self.clock += phone.WINDOW
            self.host.workers["build"].handle(f"instructions.{what}", {"id": pid, "origin": "dashboard"})
            self.assertEqual(self.told(), [], what)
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
