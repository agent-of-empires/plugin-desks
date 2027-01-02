"""The one card kind: its shape (body, questions or buttons or neither, rec, session, media),
the answer from the page (button or picks plus the reply), Undo until the orchestrator reads it,
the relay into the session the card names, and the record each card leaves."""
import json
from datetime import datetime, timezone
from unittest import mock

from desk_core import card as cards, state, view
from desk_core.errors import CommandError
from desk_core.rpc import HostError
from tests.base import CONTEXT, Case, answers, ask
from tests.helpers import page_of

QS = [ask("Scope", "One file or two?", "One", "Two", rec="Two"),
      ask("Tests", "Which tests?", "Unit", "e2e", "Both", multi=True)]


class Shape(Case):
    def test_questions_buttons_or_neither_and_the_rec_first(self):
        c = cards.shape({"body": "b", "questions": QS})
        self.assertEqual([o["label"] for o in c["questions"][0]["options"]], ["Two", "One"])
        self.assertTrue(c["questions"][0]["options"][0]["rec"] and c["questions"][1]["multi"])
        for wrong in ({"buttons": ["Merge"]}, {"questions": [{"header": "A", "question": "B?", "options": ["x", "y"], "rec": "x"}]}):
            with self.assertRaises(CommandError):  # a reason needs the one button it is for
                cards.shape({"body": "b", "why": "All checks pass.", **wrong})
        self.assertEqual(cards.shape({"body": "b", "buttons": ["Merge", "Wait"], "rec": "Merge", "why": "All checks\n pass."})["why"], "All checks pass.")
        c = cards.shape({"body": "b", "buttons": ["Done", "Can't do it"], "rec": "Can't do it"})
        self.assertEqual(c["buttons"], [{"label": "Can't do it", "rec": True}, {"label": "Done"}])
        self.assertEqual(cards.shape({"body": "Anything to add?"}), {"body": "Anything to add?"})
        self.assertEqual(cards.shape({"questions": QS[:1]})["questions"][0]["header"], "Scope")  # no body: fine

    def test_refusals(self):
        for p, why in (({}, "body"), ({"body": "b", "questions": QS, "buttons": ["Go"]}, "not both"),
                       ({"body": "b", "buttons": [f"b{i}" for i in range(5)]}, "1 to 4"),
                       ({"body": "b", "buttons": ["Go", "go"]}, "of its own"),
                       ({"body": "b", "buttons": ["Go"], "rec": "Stop"}, "rec"),
                       ({"body": "b", "questions": [ask("X", "q", "Only")]}, "2 to 4"),
                       ({"body": "b", "questions": [ask("X", "q", "A", "Other")]}, "Other"),
                       ({"body": "x" * (cards.BODY_MAX + 1)}, "at most")):
            with self.assertRaises(CommandError, msg=p) as e:
                cards.shape(p)
            self.assertIn(why, str(e.exception), p)

    def test_card_put_numbers_each_card_and_replaces_an_open_one(self):
        key = self.run_("item.put", title="t", **CONTEXT)["key"]
        self.assertEqual(self.run_("card.put", key=key, body="first", buttons=["Go"])["card"], 1)
        out = self.run_("card.put", key=key, body="second", questions=QS, stage="asking", note="two questions")
        self.assertEqual(out["card"], 2)
        it = self.item(key)
        self.assertEqual((it["state"], it["stage"], it["note"], it["card"]["body"]), ("open", "asking", "two questions", "second"))
        (rec,) = it["history"]
        self.assertEqual((rec["n"], rec["closed"], rec["body"]), (1, "replaced", "first"))
        self.assertIn("is not a session of", self.run_("card.put", key=key, body="b", session="S9")["error"])

    def test_card_drop_withdraws_it_into_the_record(self):
        key = self.run_("card.put", title="t", body="b", buttons=["Go"], rec="Go", why="All checks pass.", **CONTEXT)["key"]
        self.assertTrue(self.run_("card.drop", key=key)["ok"])
        it = self.item(key)
        self.assertEqual((it["card"], it["state"], it["history"][0]["closed"]), (None, "active", "withdrawn"))
        rec = state.full(it)["history"][0]  # with what it showed, in both views
        self.assertEqual(rec["why"], "All checks pass.")
        self.assertIn({"text": "Why it recommends this: All checks pass.", "style": "dim"}, view.record(rec))


class Answer(Case):
    def setUp(self):
        super().setUp()
        self.key = self.run_("card.put", title="Add a thing", body="Start?", buttons=["Start", "Not now"],
                             rec="Start", **CONTEXT)["key"]

    def test_a_button_and_the_reply_reach_the_orchestrator_as_given(self):
        self.assertEqual(self.answer(button="Start", text="Keep it small."), "")
        it = self.item()
        self.assertEqual((it["state"], it["answer"]["button"], it["answer"]["text"]), ("answered", "Start", "Keep it small."))
        (ev,) = self.w.store.data["orch"]["events"]
        self.assertEqual((ev["type"], ev["key"], ev["card"], ev.get("now")), ("answer", "w1", 1, True))
        out = self.run_("events")
        (a,) = out["answers"]
        self.assertEqual((a["key"], a["card"], a["button"], a["text"]), ("w1", 1, "Start", "Keep it small."))
        self.assertIn("re-checking what it depends on", out["note"])
        it = self.item()
        self.assertEqual((it["card"], it["answer"], it["state"]), (None, None, "active"))
        self.assertEqual(it["feed"][-1]["by"], "you")
        self.assertIn("Start", it["feed"][-1]["text"])
        self.assertIn("Keep it small.", it["feed"][-1]["text"])

    def test_the_reply_alone_is_an_answer_and_a_bad_one_is_refused(self):
        self.assertEqual(self.answer(text="Wait for the release."), "")
        self.assertEqual(self.item()["answer"]["text"], "Wait for the release.")
        self.w.undo({"key": "w1", "origin": "dashboard"})
        self.assertIn("button", self.answer())  # nothing chosen, nothing written
        self.assertIn("button", self.answer(button="Merge it"))  # not one of its buttons
        self.assertIsNone(self.item().get("answer"))

    def test_questions_take_picks_other_and_the_reply(self):
        self.run_("card.put", key="w1", body="Two things.", questions=QS)
        self.assertIn("Tests has no answer", self.answer(**answers("One")))  # Tests unanswered, no reply
        self.assertEqual(self.answer(**answers("One", ["Unit", "e2e"])), "")
        (a,) = self.run_("events")["answers"]
        self.assertEqual([(x["header"], x["question"], x["picks"]) for x in a["answers"]],
                         [("Scope", "One file or two?", ["One"]), ("Tests", "Which tests?", ["Unit", "e2e"])])
        self.run_("card.put", key="w1", body="Again.", questions=QS)
        self.assertEqual(self.answer(**answers({"other": "Three files"}), text="Skip the tests question."), "")
        (a,) = self.read()["answers"]
        self.assertEqual(([x["header"] for x in a["answers"]], a["answers"][0]["other"], a["text"]),
                         (["Scope"], "Three files", "Skip the tests question."))  # Tests left to the reply

    def test_the_feed_keeps_the_words_beside_a_pick_under_a_question_headed_reply(self):
        self.run_("card.put", key="w1", body="Post it?", questions=[ask("Reply", "Post the reply?", "Post it", "Hold")])
        self.answer(**answers("Post it"), text="Keep it short.")
        self.run_("events")
        self.assertEqual(self.item()["feed"][-1]["text"], "Reply: Post it\n\nKeep it short.")
        self.run_("card.put", key="w1", body="And now?")
        self.answer(text="Wait a day.")
        self.run_("events")
        self.assertEqual(self.item()["feed"][-1]["text"], "Reply: Wait a day.")  # the words alone: once

    def test_undo_until_the_orchestrator_reads_it(self):
        self.answer(button="Not now")
        self.w.undo({"key": "w1", "origin": "socket"})
        self.assertEqual(self.item()["state"], "answered")  # only from the page
        self.w.undo({"key": "w1", "origin": "dashboard"})
        it = self.item()
        self.assertEqual((it["state"], it["answer"], it["card"]["n"]), ("open", None, 1))
        self.assertEqual(self.run_("events")["answers"], [])  # its event went too
        self.answer(button="Start")
        self.run_("events")
        self.w.undo({"key": "w1", "origin": "dashboard"})
        self.assertIn("Too late to undo", self.w.msgs["w1"][0])

    def test_an_answer_waits_out_its_hold_before_the_orchestrator_hears_of_it(self):
        self.run_("card.put", title="Second", body="Go?", buttons=["Go"], **CONTEXT)
        self.answer(button="Start", held=True)
        self.assertEqual(self.w.store.data["orch"]["events"], [])  # nothing to wake it
        self.assertEqual(self.run_("events")["answers"], [])  # nor to read
        self.w.release()
        self.assertEqual(self.w.store.data["orch"]["events"], [])  # its time is not up
        self.answer("w2", button="Go", held=True)
        self.item()["answer"]["holdUntil"] = "2000-01-01T00:00:00.000Z"  # a timer a restart lost: the tick sends it
        self.w.tick()
        (ev,) = self.w.store.data["orch"]["events"]
        self.assertEqual((ev["key"], ev.get("now")), ("w1", True))
        self.assertEqual([a["key"] for a in self.run_("events")["answers"]], ["w1"])  # w2 keeps its own hold
        self.w.undo({"key": "w2", "origin": "dashboard"})
        self.w.release()
        self.assertEqual((self.item("w2")["state"], self.w.store.data["orch"]["events"]), ("open", []))

    def test_the_orchestrator_can_not_read_a_held_answer_another_way(self):
        self.answer(button="Not now", held=True)
        for x in (self.run_("state", key="w1")["item"], self.run_("state")["items"][0]):
            self.assertEqual((x["state"], x["card"]["n"]), ("open", 1))
            self.assertNotIn("Not now", json.dumps({k: v for k, v in x.items() if k not in ("card", "context")}))
        for name, p in (("card.put", {"body": "Again?"}), ("card.drop", {}), ("item.end", {"as": "done", "why": "x"})):
            self.assertIn("may still take it back", self.run_(name, key="w1", **p)["error"])
        self.assertIsNotNone(self.item()["answer"])
        self.hold_ends(self.w)
        self.assertIn("Not now", self.run_("state", key="w1")["item"]["answered"])
        self.assertIn("read it with events first", self.run_("card.drop", key="w1")["error"])

    def test_a_release_leaves_alone_the_answer_given_while_it_wakes_the_orchestrator(self):
        self.run_("card.put", title="Second", body="Go?", buttons=["Go"], **CONTEXT)
        for key, button in (("w1", "Start"), ("w2", "Go")):
            self.answer(key, held=True, button=button)
            self.item(key)["answer"]["holdUntil"] = "2000-01-01T00:00:00.000Z"

        def wake():  # it gives up the lock, and the maintainer answers again
            if not self.item("w2")["answer"].get("text"):
                self.w.undo({"key": "w2", "origin": "dashboard"})
                self.answer("w2", held=True, text="Wait.")
        self.w.wake = self.w.orch.wake = wake
        self.w.release()
        self.assertGreater(self.item("w2")["answer"]["holdUntil"], "2020")
        self.assertEqual([a["key"] for a in self.run_("events")["answers"]], ["w1"])

    def test_undo_refuses_an_answer_given_again_within_the_same_second(self):
        at = []
        for ms in (100, 200):
            with mock.patch("desk_core.worker.now", lambda: datetime(2026, 12, 22, 3, 0, 0, ms * 1000, tzinfo=timezone.utc)):
                self.answer(button="Start", held=True)
                at.append(self.item()["answer"]["at"])
                if ms == 100:
                    self.w.undo({"key": "w1", "origin": "dashboard", "at": at[0]})
        self.w.undo({"key": "w1", "origin": "dashboard", "at": at[0]})
        self.assertIn("a newer answer", self.w.msgs["w1"][0])
        self.assertEqual(self.item()["answer"]["at"], at[1])

    def test_a_restart_times_what_is_still_held(self):
        with mock.patch.object(self.w, "release_later") as later, mock.patch.object(self.w, "refresh"):
            self.w.start()
            later.assert_not_called()
            self.answer(button="Start", held=True)
            later.reset_mock()
            self.w.start()
            later.assert_called_once()

    def test_only_the_page_answers_and_only_the_card_it_showed(self):
        self.w.answer({"key": "w1", "card": 1, "button": "Start", "origin": "socket"})
        self.assertIsNone(self.item().get("answer"))
        self.assertIn("dashboard", self.w.msgs["w1"][0])
        self.w.answer({"key": "w1", "card": 7, "button": "Start", "origin": "dashboard"})
        self.assertIn("the card changed", self.w.msgs["w1"][0])
        self.assertIsNone(self.item().get("answer"))

    def test_a_needs_you_stage_closes_with_its_card(self):
        for stage, close, left in (("needs you", "answer", None), ("Needs-you", "drop", None),
                                   ("needs you", "replace", "needs you"), ("working", "answer", "working")):
            self.run_("card.put", key="w1", body="Start?", buttons=["Start"], stage=stage)
            if close == "answer":
                self.answer(button="Start")
                self.run_("events")
            elif close == "drop":
                self.run_("card.drop", key="w1")
            else:
                put = self.run_("card.put", key="w1", body="Again?", buttons=["Start"])
                self.assertTrue(put.get("ok"), put)
            self.assertEqual(self.item().get("stage"), left, (stage, close))

    def test_a_card_waits_while_an_answer_is_pending(self):
        self.answer(button="Start")
        self.assertIn("answer", self.run_("card.put", key="w1", body="b")["error"])
        self.assertIn("answer", self.run_("item.end", key="w1", **{"as": "done"}, why="x")["error"])


class Relay(Case):
    def test_an_answer_goes_into_the_session_the_card_names(self):
        self.started()
        self.run_("card.put", key="w1", body="The session asks.", session="S1",
                  questions=[ask("Scope", "One file or two?", "One", "Two")])
        self.answer(**answers("Two"), text="And keep the old flag.")
        (a,) = self.run_("events")["answers"]
        self.assertEqual(a["session"], "S1")
        path = self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-card-1.md"
        text = path.read_text()
        self.assertIn("One file or two?", text)
        self.assertIn("Two", text)
        self.assertIn("And keep the old flag.", text)
        sends = [p for m, p in self.calls if m == "sessions.message.send" and p["session_id"] == "S1"]
        self.assertTrue(sends and "1-card-1.md" in sends[-1]["message"])

    def test_a_relay_that_fails_says_why_and_the_answer_still_arrives(self):
        self.started()
        self.run_("card.put", key="w1", body="b", session="S1", buttons=["Go"])
        self.purged()
        self.w.sync_sessions = lambda: None
        self.refuse["sessions.message.send"] = __import__("desk_core.rpc", fromlist=["HostError"]).HostError(
            {"message": "session not found", "data": {"kind": "session_not_found"}})
        self.answer(button="Go")
        (a,) = self.run_("events")["answers"]
        self.assertEqual(a["button"], "Go")
        (ev,) = self.read()["events"]
        self.assertEqual((ev["type"], ev["key"], ev["card"], ev["session"]), ("relay_failed", "w1", 1, "S1"))
        self.assertIn("session_not_found", ev["why"])
        self.assertIn("tell it yourself", ev["why"])

    def test_an_answer_for_a_session_that_is_gone_is_sent_nowhere(self):
        self.started()
        self.run_("card.put", key="w1", body="b", session="S1", buttons=["Go"])
        self.w.gone("S1", "purged")
        self.read()
        self.calls.clear()
        self.answer(button="Go")
        out = self.read()
        (a,) = out["answers"]
        self.assertEqual((a["button"], a["session"]), ("Go", "S1"))
        self.assertIn("the session is gone", a["relay"])
        self.assertEqual(([e for e in self.read()["events"] if e["type"] == "relay_failed"], self.w.store.data["relays"]), ([], []))
        self.assertFalse([p for m, p in self.calls if m == "sessions.message.send"])

    def test_a_relay_refused_by_a_session_being_purged_is_told_only_while_its_item_is_open(self):
        self.w.relay_soon = lambda: None  # the relay runs after the reply, and what the orchestrator does next can be faster
        self.refuse["sessions.message.send"] = HostError({"message": "session is Deleting", "data": {"kind": "session_transient"}})
        for sid, ended in (("S1", False), ("S2", True)):
            with self.subTest(ended=ended):
                key = self.work_item()
                self.started(sid, key=key)
                self.run_("card.put", key=key, body="b", session=sid, buttons=["Go"])
                self.answer(key, button="Go")
                self.assertEqual(len(self.read()["answers"]), 1)
                if ended:
                    self.assertTrue(self.run_("item.end", key=key, **{"as": "done", "why": "Posted."})["ok"])
                self.w.relay()
                self.assertEqual(self.w.store.data["relays"], [])
                self.assertEqual([e["key"] for e in self.read()["events"] if e["type"] == "relay_failed"], [] if ended else [key])


class Record(Case):
    def test_each_card_keeps_what_it_showed_the_answer_and_what_was_reported(self):
        key = self.run_("card.put", title="t", body="Start?", buttons=["Start"], **CONTEXT)["key"]
        self.answer(button="Start", text="Go.")
        self.run_("events")
        self.assertTrue(self.run_("item.update", key=key, card=1, text="Started S1 on build/w1-t.")["ok"])
        self.assertTrue(self.run_("item.update", key=key, card=1, text="Plan approved by you; building.")["ok"])
        self.assertIn("no card 9", self.run_("item.update", key=key, card=9, text="x")["error"])
        (rec,) = self.item(key)["history"]
        self.assertEqual((rec["n"], rec["body"], rec["buttons"], rec["closed"]), (1, "Start?", [{"label": "Start"}], "answered"))
        self.assertEqual((rec["answer"]["button"], rec["answer"]["text"]), ("Start", "Go."))
        self.assertTrue(rec["answer"]["at"] <= rec["takenAt"])
        self.assertEqual([r["text"] for r in rec["reports"]], ["Started S1 on build/w1-t.", "Plan approved by you; building."])
        full = self.run_("state", key=key)["item"]
        self.assertEqual(full["history"][0]["reports"][0]["text"], "Started S1 on build/w1-t.")
        self.assertEqual([f["by"] for f in full["feed"]], ["you", "orch", "orch"])
        # the page shows the record, its answer in words
        self.w.focus({"key": key, "origin": "dashboard"})
        page = page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1])
        (shown,) = page["focus"]["history"]
        self.assertIn("Start", shown["answer"]["summary"])

    def test_a_report_on_a_card_still_open_reaches_its_record(self):
        key = self.run_("card.put", title="t", body="Wait for CI?", buttons=["Wait"], **CONTEXT)["key"]
        self.assertTrue(self.run_("item.update", key=key, card=1, text="CI is still running.")["ok"])
        self.answer(key, button="Wait")
        self.run_("events")
        (rec,) = self.item(key)["history"]
        self.assertEqual([r["text"] for r in rec["reports"]], ["CI is still running."])

    def test_an_end_closes_an_open_card_and_records_ended(self):
        key = self.run_("card.put", title="t", body="Still wanted?", buttons=["Yes"], **CONTEXT)["key"]
        self.assertTrue(self.run_("item.end", key=key, **{"as": "dropped"}, why="Not wanted.")["ok"])
        it = self.item(key)
        self.assertEqual((it["state"], it["card"], it["history"][-1]["closed"]), ("dropped", None, "ended"))
