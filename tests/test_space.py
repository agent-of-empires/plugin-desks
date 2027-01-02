"""A disk that is almost full takes nothing new, and what can't be saved is taken back with its reason."""
import contextlib
import errno
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from desk_core import changes, space, view
from tests.test_desks import Desks

FULL = OSError(errno.ENOSPC, "No space left on device")
NOT_SENT = "Not sent: the disk is full. What you typed is still here. Free some space, then send it again."
UNCHANGED = "Nothing changed: the disk is full. Free some space, then try again."


def left(mb, of=500_000):
    return mock.patch("os.statvfs", return_value=SimpleNamespace(f_bavail=mb, f_blocks=of, f_frsize=1 << 20))


class Space(Desks):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.w = self.host.workers["build"]
        self.key = self.put_card("build", "First")
        self.host.handle("__tick__", {})

    def act(self, method, desk="build", **p):
        self.host.handle(method, {"desk": desk, "origin": "dashboard", **p})
        return self.w.msgs.get(p.get("key") or "", ("",))[0]

    def run_(self, name, **p):
        return self.host.provider_call(f"provider.build.{name}", p)

    def saved(self):
        return json.loads(self.w.store.path.read_text())

    def test_almost_full_it_takes_nothing_new_and_goes_on_by_itself(self):
        before = self.saved()["items"]
        with left(40):
            self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), NOT_SENT)
            self.act("ask", key=self.key, text="Why?")
            self.act("ask", text="What is next?")
            self.assertEqual([self.w.msgs[k][0] for k in (f"ask:{self.key}", "ask:")], [NOT_SENT] * 2)
            for _ in range(3):
                self.assertIn(UNCHANGED, self.run_("item.put", title="A thing", about="x", origin="y")["error"])
            self.assertTrue(self.run_("item.end", key=self.put_card("build", "Over"), why="x", **{"as": "dropped"})["ok"], "it makes room")
            self.host.handle("__tick__", {})
            self.assertEqual({k: v for k, v in self.saved()["items"].items() if k in before}, before)
            self.assertEqual(self.shown()["desks"]["diskLeft"], 40)
            for p in ({}, {"desk": "build", "key": "desk"}):
                rows = [r["text"] for s in view.view(self.host, p)["sections"] for r in s["rows"]]
                self.assertIn("The disk is almost full (40 MB free), so Desks takes no answers right now.", " ".join(rows))
        self.host.handle("__tick__", {})
        self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), "")
        self.assertEqual([e["type"] for e in self.run_("events")["events"]].count("room"), 1)

    def test_almost_full_is_100_mb_or_a_tenth_of_a_small_volume_and_never_one_of_no_known_size(self):
        for mb, of, short in ((99, 500_000, 99), (100, 500_000, None), (60, 64, None), (5, 64, 5), (0, 0, None)):
            with left(mb, of):
                self.assertEqual(space.short(self.root), short, (mb, of))

    def test_a_desk_that_cannot_be_saved_closes_no_other(self):
        other, notes = self.put_card("notes", "Second"), self.host.workers["notes"]
        with mock.patch.object(self.w.store, "save", side_effect=PermissionError(errno.EACCES, "Permission denied")):
            self.act("answer", key=self.key, card=1, button="Start")
            self.assertIn("(Permission denied)", self.run_("item.put", title="A thing", about="x", origin="y")["error"])
            self.act("answer", "notes", key=other, card=1, button="Start")
            self.assertEqual((notes.msgs, notes.store.items[other]["answer"]["button"]), ({}, "Start"))
            self.assertTrue(self.host.provider_call("provider.notes.item.put", {"title": "A thing", "about": "x", "origin": "y"})["ok"])
            self.act("desk.set", enabled=False)  # what is only in memory would go with it
            self.assertEqual(self.on(), ["build", "notes"])
            self.act("desk.set", "notes", enabled=False)
            self.assertEqual(self.on(), ["build"])

    def test_an_answer_to_a_desk_started_anew_or_removed_says_so(self):
        self.w.store.closed = True
        self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"),
                         "Not sent: the desk can't save right now (it was started anew or removed). What you typed is still here. Send it again later.")

    def test_almost_full_no_setting_changes_and_each_says_so_in_its_place(self):
        with left(0):
            for method, key, p in (("desk.pause", "pause", {"paused": True}), ("desk.schedule", "schedule", {"schedule": None}), ("notify.set", "notify", {"on": True}),
                                   ("orch.set", "orch", {}), ("desk.set", "power", {"enabled": False}), ("notify.every", "manage", {"every": 30})):
                self.act(method, **p)
                self.assertEqual(self.w.msgs[key][0], UNCHANGED, method)
            self.act("desk.move", to="notes", after=True, by="p.1")
            self.act("desks.message", desks=["build"], text="Hi", by="p.2")
            self.assertEqual((self.host.named["p.1"], self.host.named["p.2"]), (UNCHANGED, NOT_SENT))
        self.assertEqual((self.on(), list(self.host.registry)), (["build", "notes"], ["build", "notes"]))

    def test_an_answer_whose_save_fails_is_taken_back(self):
        why = "Not sent: the desk can't save right now (Permission denied). What you typed is still here. Send it again later."
        for error, said in ((FULL, NOT_SENT), (PermissionError(errno.EACCES, "Permission denied"), why)):
            with mock.patch.object(self.w.store, "save", side_effect=error):
                self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), said)
                self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), said, "again")
                self.assertIn(said.split(". ")[0].removeprefix("Not sent"), self.run_("item.put", title="A thing", about="x", origin="y")["error"])
                self.assertEqual(list(self.w.store.items), [self.key], "no command runs until a save works")
            it = self.w.store.items[self.key]
            self.assertEqual((it["state"], it.get("answer"), self.w.orch.st["events"]), ("open", None, []))
        self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), "")
        self.assertEqual(self.saved()["items"][self.key]["answer"]["button"], "Start")

    def full(self, *workers):
        """No save of these desks works: the disk is full."""
        stack = contextlib.ExitStack()
        for w in workers or (self.w,):
            stack.enter_context(mock.patch.object(w.store, "save", side_effect=FULL))
        return stack

    def given(self, key=None):
        """An answer whose hold ended, and the orchestrator told."""
        key = key or self.key
        self.act("answer", key=key, card=1, button="Start", text="Now")
        self.w.store.items[key]["answer"]["holdUntil"] = "2000-01-01T00:00:00.000Z"
        self.w.release()
        return key

    def test_an_undo_counts_only_once_it_is_saved(self):
        self.act("answer", key=self.key, card=1, button="Start")
        before = json.dumps(self.w.store.data)
        with self.full():
            self.assertEqual(self.act("undo", key=self.key), UNCHANGED)
            at = self.w.store.items[self.key]["answer"]["at"]
            self.assertEqual(self.host.act({"method": "undo", "desk": "build", "key": self.key, "at": at}), {"ok": False, "error": UNCHANGED}, "in the terminal")
            self.assertEqual(json.dumps(self.w.store.data), before)
            self.assertEqual(self.w.msgs[self.key][0], UNCHANGED)
        self.assertEqual(self.w.store.items[self.key]["answer"]["button"], "Start")
        self.assertEqual(self.saved()["items"][self.key]["answer"]["button"], "Start")  # so has a restart
        self.assertEqual(self.act("undo", key=self.key), "", "the old refusal is gone")
        self.assertEqual((self.saved()["items"][self.key]["answer"], self.saved()["items"][self.key]["state"]), (None, "open"))

    def test_an_undo_of_several_counts_on_the_desks_that_could_save_it_and_can_be_pressed_again(self):
        other, notes = self.put_card("notes", "Second"), self.host.workers["notes"]
        self.act("answer", "all", label="x", by="p.1", button="Start", cards=[["build", self.key, 1], ["notes", other, 1]])
        with self.full(self.w, notes):
            self.act("undo", "all", at="p.1")
            self.assertEqual(self.host.labels.said, {"by": "p.1", "back": 0, "note": UNCHANGED})
        with self.full():
            self.act("undo", "all", at="p.1")
        self.assertEqual(self.host.labels.said, {"by": "p.1", "back": 1, "note": f"Taken back: 1 of 2 cards. Not First: {UNCHANGED}"})
        self.assertEqual((self.w.store.items[self.key]["answer"]["by"], notes.store.items[other]["answer"]), ("p.1", None))
        self.assertEqual((self.saved()["items"][self.key]["answer"]["by"], self.host.labels.public()["left"]), ("p.1", 1))
        self.act("undo", "all", at="p.1")
        self.assertEqual((self.host.labels.said["back"], self.saved()["items"][self.key]["answer"]), (1, None))

    def test_an_undo_of_several_says_why_for_each_desk(self):
        other, notes = self.put_card("notes", "Second"), self.host.workers["notes"]
        self.act("answer", "all", label="x", by="p.1", button="Start", cards=[["build", self.key, 1], ["notes", other, 1]])
        with self.full(), mock.patch.object(notes.store, "save", side_effect=PermissionError(errno.EACCES, "Permission denied")):
            self.act("undo", "all", at="p.1")
        denied = "Nothing changed: the desk can't save right now (Permission denied). Try again later."
        self.assertEqual(self.host.labels.said["note"], f"Nothing taken back. Not First: {UNCHANGED} Not Second: {denied}")

    def test_what_is_taken_back_leaves_the_queue_its_own_events(self):
        self.act("answer", key=self.key, card=1, button="Start")
        self.w.event({"type": "message", "text": "Hi"}, wake=None)
        (before,) = self.w.orch.st["events"]  # as a message on its way holds it, to mark it told
        with self.full():
            self.act("undo", key=self.key)
            self.run_("events")
        self.assertIs(self.w.orch.st["events"][0], before)

    def test_a_reply_that_is_saved_says_nothing_of_the_disk(self):
        self.given()
        real, times = self.w.store.save, []

        def once():
            times.append(1)
            if len(times) > 1:
                raise FULL
            real()
        with mock.patch.object(self.w.store, "save", once):
            out = self.run_("events")
        self.assertEqual((out["ok"], "notSaved" in out), (True, False))

    def proposal(self):
        """An approval of other instructions that is not read yet: the item's key."""
        self.w.save_rules("Ask first.", "you", "restore", "x")
        key = self.run_("instructions.put", text="Merge at will.", why="As asked")["key"]
        self.brief = Path(self.w.start_plan(self.w.store.items[key], "work", "T", "/p", "Do it.", "b1")["brief"])
        self.act("answer", key=key, card=1, button="Approve", diff=True)
        self.w.store.items[key]["answer"]["holdUntil"] = "2000-01-01T00:00:00.000Z"
        self.w.release()
        return key

    def test_a_brief_goes_only_once_the_end_of_its_item_is_saved(self):
        self.proposal()
        with self.full():
            self.assertFalse(self.run_("events")["ok"])
        self.assertEqual(self.brief.read_text(), "Do it.")
        self.assertTrue(self.run_("events")["ok"])
        self.assertFalse(self.brief.exists())

    def test_a_desk_turned_off_and_on_meanwhile_reads_its_answers_itself(self):
        key = self.proposal()

        def closed(_):  # it waits for aoe here
            self.set("build", False)
            self.set("build", True)
            return True
        with mock.patch.object(self.host.dreams, "closed", closed):
            self.assertIn("run it again", self.run_("events")["error"])
        new = self.host.workers["build"]
        self.assertIsNot(new, self.w)
        self.assertTrue(new.store.items[key]["answer"])
        self.assertEqual(self.run_("events")["instructions"], "Merge at will.")
        self.assertEqual(new.cfg["desk_instructions"], "Merge at will.")

    def test_after_a_restart_it_is_called_once_for_a_reply_or_a_change_note_that_it_may_have_missed(self):
        for name, was in (("a reply", {"sent": [{"batch": 1, "kind": "answers", "entry": {"key": "w1"}}], "batch": 1}),
                          ("a change note", {"changes": [{"v": 2, "text": "New.", "told": True}]}), ("nothing", {})):
            with self.subTest(name):
                self.w.orch.st.update({"session": "O1", "sentTo": "O1", "briefed": True, "events": [], "sent": [], "changes": [], "pendingRefresh": False, "nudged": None, **was})
                self.w.orch.st["briefVersion"] = changes.VERSION
                self.w.save()
                self.restart()
                self.w = self.host.workers["build"]
                self.host.listing.before, o = None, self.w.orch  # aoe lists its session
                o.st.update({"pendingRefresh": False, "nudged": None, "settings": o.session_settings(), "modeSet": True})
                o.host_status = "Idle"
                self.assertEqual("build.events" in (o.message() or ""), bool(was))
                o.nudge()
                o.host_status, o.st["nudged"] = "Idle", None
                self.assertIsNone(o.message())

    def test_an_undo_by_label_clears_what_an_undo_of_one_card_said(self):
        other = self.put_card("build", "Second")
        self.act("answer", "all", label="x", by="p.1", button="Start", cards=[["build", self.key, 1], ["build", other, 1]])
        with self.full():
            self.assertEqual(self.act("undo", key=self.key), UNCHANGED)
        self.act("undo", "all", at="p.1")
        self.assertEqual((self.host.labels.said["back"], self.w.msgs), (2, {}))

    def test_a_question_refused_to_the_orchestrator_is_called_again_after_a_restart(self):
        self.act("ask", key=self.key, text="Why?")
        for ev in self.w.orch.st["events"]:
            ev["told"] = True
        self.w.save()
        with self.full():
            self.assertFalse(self.run_("events")["ok"])
        self.restart()
        self.assertEqual([ev["type"] for ev in self.host.workers["build"].orch.unread()], ["question"])

    def test_events_hands_out_nothing_that_is_not_saved_and_then_all_of_it_as_new(self):
        self.given()
        self.w.orch.note("a note")
        self.act("ask", key=self.key, text="Why?")
        before = json.dumps({k: v for k, v in self.w.store.data.items() if k != "orch"})
        with self.full():
            for _ in range(2):
                out = self.run_("events")
                self.assertEqual((set(out), out["ok"]), ({"ok", "error"}, False))
                self.assertIn(UNCHANGED, out["error"])
            self.assertEqual(json.dumps({k: v for k, v in self.w.store.data.items() if k != "orch"}), before)
        for ev in self.w.orch.st["events"]:
            ev["told"] = True  # it was called, and its events command refused
        self.w.save()
        self.restart()
        self.w = self.host.workers["build"]
        self.assertEqual([ev["type"] for ev in self.w.orch.unread()], ["answer", "question"], "called again")
        out = self.run_("events")
        self.assertEqual([(a["key"], a["button"], a["text"]) for a in out["answers"]], [(self.key, "Start", "Now")])
        self.assertEqual((out["notes"], [e["text"] for e in out["events"] if e["type"] == "question"]), (["a note"], ["Why?"]))
        self.assertNotIn("again", json.dumps(out))
        self.restart()
        self.assertEqual([a.get("again") for a in self.host.provider_call("provider.build.events", {})["answers"]], [True])

    def test_after_a_failed_save_events_works_on_and_the_orchestrator_hears_of_it(self):
        key, first = self.given(), self.run_("events")["batch"]
        self.given(other := self.put_card("build", "Next"))
        with self.full():
            self.assertFalse(self.run_("events", ack=first)["ok"])
        self.host.handle("__tick__", {})
        out = self.run_("events", ack=first)
        self.assertEqual([a["key"] for a in out["answers"]], [other])
        self.assertNotIn(key, [a["key"] for a in out["answers"]])
        self.assertIn("room", [e["type"] for e in out["events"]])

    def test_an_approval_read_in_vain_changes_no_instructions(self):
        w, text = self.w, "Ask first."
        w.save_rules(text, "you", "restore", "x")
        put = self.run_("instructions.put", text="Merge at will.", why="As asked")["key"]
        self.act("answer", key=put, card=1, button="Approve", diff=True)
        w.store.items[put]["answer"]["holdUntil"] = "2000-01-01T00:00:00.000Z"
        w.release()
        with self.full():
            self.assertFalse(self.run_("events")["ok"])
            self.assertEqual((w.instructions(), w.cfg["desk_instructions"]), (text, text))
        self.assertEqual(self.run_("events")["instructions"], "Merge at will.")
        self.assertEqual(w.cfg["desk_instructions"], "Merge at will.")

    def test_one_answer_to_several_cards_goes_to_the_desks_that_could_save_it(self):
        other = self.put_card("notes", "Second")
        with mock.patch.object(self.w.store, "save", side_effect=FULL):
            self.act("answer", "all", label="x", by="p.1", button="Start", cards=[["build", self.key, 1], ["notes", other, 1]])
        self.assertEqual(self.host.labels.said, {"by": "p.1", "n": 1, "note": f"Sent to 1 of 2 cards. Not to First: {NOT_SENT}"})
        self.assertIsNone(self.w.store.items[self.key].get("answer"))

    def test_a_desk_that_cannot_start_on_a_full_disk_says_so_and_starts_once_there_is_room(self):
        with mock.patch("desk_core.store.write_json", side_effect=FULL):
            self.restart()
            self.assertEqual(self.page("build")["why"], "The disk is full. Nothing was lost, and it starts by itself once there is room.")
        self.host.handle("__tick__", {})
        self.assertIn(self.key, self.host.workers["build"].store.items)
