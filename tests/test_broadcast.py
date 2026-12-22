"""The message to the desks: who can send it, that the chosen ones get it or none does, and when each counts as read."""
from unittest import mock

from desk_core.orchestrator import MAX_EVENTS
from tests.helpers import by_terminal
from tests.test_desks import Desks as Base


class Broadcast(Base):
    def setUp(self):
        super().setUp()
        self.host.start()
        for did, w in self.host.workers.items():
            w.store.data["instructions"] = "- Ask before a merge."
            w.orch.st.update({"session": f"S-{did}", "briefed": True, "settings": w.orch.session_settings()})
            w.orch.host_status = "Idle"
            self.listed.append({"id": f"S-{did}", "status": "Idle"})
        self.calls.clear()

    def send(self, text="No toasts from now on.", by="page.m1", origin="dashboard", to=("build", "notes")):
        self.host.handle("desks.message", {"desk": "all", "text": text, "by": by, "desks": to if to is None else list(to), "origin": origin})
        return self.entry()["desks"]["named"].get(by)

    def told(self):
        return {r["id"]: r.get("told") for r in self.entry()["desks"]["rows"]}

    def typed(self):
        return [p["session_id"] for m, p in self.calls if m == "sessions.message.send"]

    def read(self, did, **p):
        out = self.host.provider_call(f"provider.{did}.events", p)
        return [e for e in out["events"] if e["type"] == "broadcast"], out["batch"]

    def test_each_desk_gets_it_at_once_and_shows_when_it_was_read(self):
        self.assertEqual(self.send(), "")
        self.assertEqual(sorted(self.typed()), ["S-build", "S-notes"])
        self.assertEqual(self.told(), {"build": "waits", "notes": "waits"})
        self.assertEqual(self.entry()["desks"]["message"], {"at": mock.ANY, "text": "No toasts from now on.", "n": 2})
        (e,), batch = self.read("build")
        self.assertEqual(e["text"], "No toasts from now on.")
        self.assertIn("where they say otherwise, they win", e["reply"])
        self.assertIn("Only if it asks you something", e["reply"])
        self.assertEqual(self.told(), {"build": "read", "notes": "waits"})
        self.assertTrue(self.read("build")[0][0]["again"])  # until it is acknowledged
        self.assertEqual(self.read("build", ack=batch)[0], [])
        self.assertEqual(self.host.workers["build"].instructions(), "- Ask before a merge.")

    def test_it_is_urgent_so_a_turn_under_way_is_told_too(self):
        self.host.workers["build"].orch.host_status = "Running"
        self.send()
        self.assertTrue(self.host.workers["build"].orch.unread()[0]["now"])  # test_wakeups.py has the rest

    def test_a_desk_that_was_not_chosen_gets_nothing(self):
        self.assertEqual(self.send(to=["notes", "notes"]), "")
        self.assertEqual(self.typed(), ["S-notes"])
        self.assertEqual(self.told(), {"build": None, "notes": "waits"})
        self.assertEqual([len(self.read(did)[0]) for did in ("build", "notes")], [0, 1])

    def test_a_choice_that_does_not_hold_is_sent_to_none(self):
        self.set("notes", False)
        self.calls.clear()
        for i, (to, why) in enumerate(((["build", "notes"], "the Notes desk is not on"), (["build", "gone"], "one of the desks is gone"),
                                       ([], "choose a desk"), (None, "choose a desk"), (["build", 1], "choose a desk"))):
            with self.subTest(to=to):
                self.assertIn(why, self.send(by=f"page.{i}", to=to))
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.read("build")[0], [])

    def test_a_paused_desk_gets_it_on_resume_and_a_desk_that_is_off_does_not(self):
        self.set("notes", False)
        self.host.handle("desk.pause", {"desk": "build", "paused": True, "origin": "dashboard"})
        self.calls.clear()
        self.send(to=["build"])
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.told(), {"build": "paused", "notes": None})
        self.host.handle("desk.pause", {"desk": "build", "paused": False, "origin": "dashboard"})
        self.assertEqual(self.typed(), ["S-build"])
        self.set("notes", True)
        self.assertEqual(self.read("notes")[0], [])

    def test_a_desk_turned_off_with_it_unread_gets_it_later(self):
        self.send()
        self.read("build")
        self.set("build", False)
        self.set("notes", False)
        self.assertEqual(self.told(), {"build": "read", "notes": "off"})
        self.restart()
        self.assertEqual(self.told(), {"build": "read", "notes": "off"})
        self.set("notes", True)
        self.assertEqual(len(self.read("notes")[0]), 1)

    def test_only_a_signed_in_click_on_the_page_sends_it(self):
        for origin in ("token", "socket", "readonly", "cityhall", "terminal", None):
            with self.subTest(origin=origin):
                self.assertIn("Refused", self.send(by=f"p.{origin}", origin=origin))
        self.assertFalse(by_terminal(self.host, {"method": "desks.message", "desk": "build", "text": "x", "by": "t.1"})["ok"])
        for name in ("desks.message", "broadcast"):
            with self.assertRaises(LookupError):
                self.host.provider_call(f"provider.desk.{name}", {"desk": "build", "text": "x"})
        self.assertEqual(self.told(), {"build": None, "notes": None})
        self.assertEqual(self.typed(), [])

    def test_a_refusal_says_why_and_sends_nothing(self):
        self.assertIn("write the message", self.send(" \n "))
        self.assertIn("20,000 is the most", self.send("x" * 20_001, by="page.m2"))
        self.assertNotIn("message", self.entry()["desks"])

    def test_when_one_store_can_not_be_saved_none_gets_it(self):
        notes = self.host.workers["notes"]
        with mock.patch.object(notes, "save", side_effect=OSError("disk full")):
            self.assertIn("disk full", self.send())
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.read("build")[0] + self.read("notes")[0], [])
        self.assertEqual(self.send(by="page.m2"), "")

    def test_a_refusal_names_the_desks_it_could_not_be_taken_back_from(self):
        build, notes = (self.host.workers[did] for did in ("build", "notes"))
        full = OSError("read-only")
        with mock.patch.object(build, "save", side_effect=[None, full]), mock.patch.object(notes, "save", side_effect=full):
            why = self.send()
        self.assertNotIn("Nothing sent", why)
        self.assertIn("These may still get it: Build desk.", why)

    def test_a_refused_retry_names_a_desk_an_earlier_try_reached(self):
        self.send()
        self.host.named.clear()
        self.host.broadcast.last = None  # as after a stop before it was written
        build, notes = (self.host.workers[did] for did in ("build", "notes"))
        notes.orch.withdraw("broadcast", "page.m1")
        with mock.patch.object(build, "save", side_effect=OSError("full")), mock.patch.object(notes, "save", side_effect=OSError("full")):
            self.assertIn("These may still get it: Build desk.", self.send(to=["notes", "build"]))

    def test_an_older_message_asked_for_again_after_a_restart_goes_out_once(self):
        self.send("One")
        self.read("build")
        self.send("Two", by="page.m2")
        self.restart()
        self.assertEqual(self.send("One"), "")
        self.assertEqual([e["text"] for e in self.read("build")[0] if not e.get("again")], ["Two"])
        self.assertEqual(self.entry()["desks"]["message"]["text"], "Two")

    def test_sent_again_for_want_of_an_answer_it_goes_out_once(self):
        self.send()
        self.send()
        self.restart()
        self.assertEqual(self.send(), "")
        self.assertEqual(len(self.read("build")[0]), 1)

    def test_after_a_try_that_was_cut_off_no_desk_gets_it_twice(self):
        self.send()
        self.host.named.clear()
        self.host.broadcast.last = None
        self.assertEqual(self.send(), "")
        self.assertEqual([len(self.read(did)[0]) for did in ("build", "notes")], [1, 1])

    def test_many_events_do_not_push_it_out(self):
        self.send()
        w = self.host.workers["build"]
        for i in range(MAX_EVENTS + 5):
            w.event({"type": "session_file", "n": i}, wake=False)
        self.assertEqual(len(self.read("build")[0]), 1)

    def test_a_desk_not_set_up_is_told_to_answer_in_its_session(self):
        self.host.workers["build"].store.data["instructions"] = None
        self.send("Which repositories do you watch?")
        self.assertIn("answer here in your session", self.read("build")[0][0]["reply"])

    def test_a_message_from_before_the_setups_brief_is_told_after_it(self):
        w = self.host.workers["build"]
        w.store.data["instructions"] = w.cfg["desk_instructions"] = ""
        w.orch.st["briefed"] = False
        self.send()  # the wake types the brief, which names no events
        self.assertTrue(w.orch.st["briefed"])
        self.assertEqual(len(w.orch.unread()), 1)

    def test_a_setup_that_ends_while_its_brief_is_typed_leaves_the_message_to_tell(self):
        w = self.host.workers["build"]
        w.store.data["instructions"] = w.cfg["desk_instructions"] = ""
        w.orch.st["briefed"] = False
        call = self.host.call

        def meanwhile(m, p=None, **kw):
            if m == "sessions.message.send" and p["session_id"] == "S-build" and w.setting_up():
                w.save_rules("- Ask before a merge.", "orchestrator", "orchestrator", "Set up")
            return call(m, p, **kw)
        self.host.call = meanwhile
        self.send()
        self.assertFalse(w.setting_up())
        self.assertEqual(len(w.orch.unread()), 1)
        self.assertFalse(w.orch.st["briefed"])  # the full brief is still to come
        w.orch.host_status = "Idle"
        self.assertIn("orchestrator. Run", w.orch.message())

    def test_one_that_comes_while_an_older_notice_is_typed_gets_its_own(self):
        w, call = self.host.workers["build"], self.host.call

        def meanwhile(m, p=None, **kw):
            if m == "sessions.message.send" and self.host.broadcast.last is None:
                self.host.broadcast.send("page.m1", "No toasts.", ["build"])
            return call(m, p, **kw)
        self.host.call = meanwhile
        w.event({"type": "question", "key": "w1"}, urgent=True)
        self.assertEqual([e["type"] for e in w.orch.unread()], ["broadcast"])

    def test_a_new_desk_under_a_removed_ones_id_was_not_sent_it(self):
        self.send()
        self.host.handle("desk.remove", {"desk": "build", "origin": "dashboard"})
        self.host.handle("desk.add", {"starters": ["build"], "origin": "dashboard"})
        self.assertEqual(self.told(), {"notes": "waits", "build": None})

    def test_a_damaged_file_shows_no_last_message(self):
        self.send()
        for text in ("{", "[]", '{"id": 1, "at": "x", "text": "x", "desks": []}'):
            with self.subTest(text=text):
                self.host.broadcast.path.write_text(text)
                self.restart()
                self.assertNotIn("message", self.entry()["desks"])


del Base
