"""Answering in the terminal: what is put together, what it takes to send it, and the real program in a pty against a real worker."""
import contextlib
import json
import os
import pty
import re
import select
import signal
import socket
import sys
import tempfile
import termios
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

from desk_terminal.__main__ import CALM, App, keys
from desk_terminal.box import Confirm, Editor
from desk_terminal.text import cells, clean
from tests import test_worker_contract as contract

SGR = re.compile(r"\x1b\[[0-9;]*m")
TO = {"desk": "build", "key": "w1"}


def does(act, **kw):
    return {"open": {"act": act, **TO, **kw}}


def field(act, title, **kw):
    return does(act, title=title, hint="In your words.", max=100, **kw)


def view(n=1, answered=False):
    rows = [{"text": f"Card {n}", "style": "title"}]
    if not answered:
        rows += [{"text": "One", **does("pick", q="q1", label="One")}, {"text": "Two", **does("pick", q="q1", label="Two")},
                 {"text": "Other", **field("other", "Scope", q="q1")},
                 {"text": "Unit", **does("pick", q="q2", label="Unit", multi=True)}, {"text": "e2e", **does("pick", q="q2", label="e2e", multi=True)},
                 {"text": "Else", **field("other", "Tests", q="q2", multi=True)},
                 {"text": "Done, thanks.", "part": 1}, {"text": "Second line.", "part": 1},
                 {"text": "Edit reply 1", **field("edit", "Reply 1", i=1)}, {"text": "Skip reply 1", **does("skip", i=1)},
                 {"text": "Your reply", **field("reply", "Your reply", send="Send this answer?")}, {"text": "[ Send the answer ]", **does("send", title="Send this answer?")}]
    else:
        rows += [{"text": "[ Undo ]", **does("undo", at="12:00", title="Take your answer back?")}]
    rows += [{"text": "Ask about this card", **field("ask", "Ask about this card", card=n)}]
    form = {"card": n, "questions": [{"id": "q1", "header": "Scope", "labels": ["One", "Two"]}, {"id": "q2", "header": "Tests", "labels": ["Unit", "e2e"]}],
            "drafts": [{"i": 1, "name": "Reply 1", "body": "Done, thanks.\nSecond line."}]}
    return {"ok": True, "head": "1 needs you", "page": "/desks?link=build.w1", "sections": [{"rows": rows}], **({} if answered else {"form": form})}


LIST = {"ok": True, "head": "1 needs you", "page": "/desks", "sections": [
    {"title": "Build desk", "rows": [{"text": "w1 A title", "sub": "Which?", "open": TO}]},
    {"title": "Orchestrators", "rows": [
        {"text": "Ask the Build orchestrator", "open": {"act": "ask", "desk": "build", "title": "Ask the Build orchestrator", "hint": "", "max": 1000}},
        {"text": "Build orchestrator", "open": {"session": "s1"}},
        {"text": "Ask the Notes orchestrator", "open": {"act": "ask", "desk": "notes", "title": "Ask the Notes orchestrator", "hint": "", "max": 1000}}]}]}


class Answer(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.app = App({}, clock=lambda: self.now)
        self.app.took(None, LIST, None, "")
        self.draw()
        self.type("\r")
        self.look()

    def look(self, n=1, answered=False):
        self.app.took(("build", "w1"), LIST, view(n, answered), "")
        return self.draw()

    def draw(self, cols=80, rows=40):
        return [SGR.sub("", x) for x in self.app.draw(cols, rows)]

    def type(self, data, wait=1.0):
        """As one read, `wait` seconds after the one before."""
        self.now += wait
        got, rest = keys(data)
        self.app.typed(got + (keys(rest, over=True)[0] if rest else []))
        return self.draw()

    def click(self, text):
        for y, x in enumerate(self.draw()):
            if text in x:
                at = cells(x[:x.index(text)]), y
                self.now += 1
                self.app.mouse(0, *at, True)
                self.app.mouse(0, *at, False)
                return self.draw()
        self.fail(f"{text} is not shown")

    def sent(self):
        (_, params), = self.app.out
        self.app.out.clear()
        return params

    def test_u_takes_back_the_answer_shown_while_it_is_held(self):
        def held(at, ms=2000):
            self.app.took(("build", "w1"), LIST, {**view(1, True), "hold": {"at": at, "ms": ms}}, "")
            return "\n".join(self.draw())
        self.assertIn("u takes it back (2 s)", held("one"))
        self.now += 1.5
        self.assertIn("(1 s)", held("one"))  # an older look counts on from the first
        self.type("\x1b")  # to the list, where its time runs out
        self.now += 5
        self.type("\r")
        self.assertIn("(2 s)", held("two"))  # the page took that back and answered again
        self.type("u")
        self.assertEqual(self.sent(), {"method": "undo", "desk": "build", "key": "w1", "at": "two"})
        self.app.sending = None
        held("three")
        self.assertNotIn("u take", "\n".join(self.look(answered=True)))  # it went
        self.type("u")
        self.assertEqual(self.app.out, [])

    def test_a_field_or_confirm_takes_the_light_from_what_it_covers_and_y_counts_beside_a_moving_mouse(self):
        def row(text):
            return next(y for y, x in enumerate(self.draw()) if text in x)

        def lit():
            self.draw()
            return self.app.lit and self.app.lit[0]
        self.click("One")
        at = f"\x1b[<35;5;{row('Two') + 1}M"
        self.type(at)
        self.assertTrue(lit())
        for opened in ("Your reply", "[ Send the answer ]"):
            self.click(opened)
            self.type(at)
            self.assertIsNone(lit(), opened)
            if opened == "Your reply":
                self.type("\x1b")
        self.type(f"\x1b[<35;2;{row('y send') + 1}M")
        self.assertEqual(lit(), "yes")
        self.type(at)
        self.type("y" + at, wait=0)
        self.assertEqual(self.sent()["method"], "answer")

    def test_the_whole_answer_goes_as_the_page_sends_it(self):
        for text in ("One", "Two", "e2e", "Unit"):
            self.click(text)
        shown = "\n".join(self.draw())
        for x in ("( ) One", "(•) Two", "[x] Unit", "[x] e2e", "( ) Other", "[ ] Else", "2 of 2 answered"):
            self.assertIn(x, shown)
        self.click("Else")
        self.type("by hand")
        self.type("\x1b")
        self.click("Edit reply 1")
        self.type(" More.")
        self.assertIn("Second line. More.", "\n".join(self.type("\x1b")))
        self.click("Your reply")
        self.type("Small,")
        self.type("\r")
        self.type("please.")
        shown = "\n".join(self.type("\x13"))
        for x in ("Send this answer?", "Scope: Two", "Tests: Unit, e2e, Other: by hand", "Reply 1: as you edited it", "Small,", "please.", "y send"):
            self.assertIn(x, shown)
        self.assertEqual(self.app.out, [])
        self.type("y")
        self.assertEqual(self.sent(), {"method": "answer", **TO, "card": 1, "answers": {"q1": {"picks": ["Two"]}, "q2": {"picks": ["Unit", "e2e"], "other": "by hand"}},
                                       "replies": [{"i": 1, "body": "Done, thanks.\nSecond line. More."}], "text": "Small,\nplease."})

    def test_a_pick_goes_on_to_the_next_question_and_a_double_enter_answers_one(self):
        self.app.right.cur = next(i for i, x in enumerate(self.app.right.lines) if x["text"].endswith("One"))
        self.type("\r")
        at = lambda: self.app.right.target()
        self.assertEqual((self.app.draft(TO).picks, at()["q"], at()["label"]), ({"q1": ["One"]}, "q2", "Unit"))
        for _ in range(8):
            self.type("\r", wait=0.1)  # the second press of a double one, or the key held down
        self.assertNotIn("q2", self.app.draft(TO).picks)
        self.type("\r")
        self.assertEqual((self.app.draft(TO).picks["q2"], at()["label"]), (["Unit"], "Unit"))  # more of these may be picked
        self.click("Two")
        self.assertEqual(at()["act"], "send")
        self.assertEqual((self.app.out, self.app.box), ([], None))

    def test_an_own_move_after_a_pick_counts_at_once(self):
        one = next(i for i, x in enumerate(self.app.right.lines) if x["text"].endswith("One"))
        for move, label in (("\x1b[B", "e2e"), ("\x1b[A", "Other")):
            self.app.right.cur = one
            self.type("\r")
            self.type(move, wait=0.1)
            to = self.app.right.target()
            self.type("\r", wait=0.1)
            self.assertTrue(self.app.box if to["act"] == "other" else self.app.draft(TO).picks.get(to["q"]) == [label], to)
            self.app.box = None
            self.app.drafts.clear()

    def test_a_double_click_answers_one_question_though_the_next_comes_under_the_mouse(self):
        rows = lambda: [SGR.sub("", x) for x in self.app.draw(80, 6)]
        row = lambda text: next(y for y, x in enumerate(rows()) if text in x)

        def press(y):
            self.now += 0.1
            for down in (True, False):
                self.app.mouse(0, 8, y, down)
        y = row("One")
        press(y)
        self.assertIn("Unit", rows()[y])
        press(y)
        self.assertEqual(self.app.draft(TO).picks, {"q1": ["One"]})
        press(row("e2e"))  # elsewhere it counts at once
        self.assertEqual(self.app.draft(TO).picks["q2"], ["e2e"])

    def test_one_pick_or_other_and_either_is_taken_back(self):
        self.click("One")
        self.click("Other")
        self.type("Three")
        shown = "\n".join(self.type("\x1b"))
        self.assertIn("(•) Other: Three", shown)
        self.assertIn("( ) One", shown)
        self.assertIn("( ) Other: Three", "\n".join(self.click("( ) One")))  # the words stay
        shown = "\n".join(self.click("(•) One"))
        self.assertIn("( ) One", shown)
        self.assertIn("0 of 2 answered", shown)
        self.click("Other")
        self.type("\x15")
        self.assertIn("( ) Other ", "\n".join(self.type("\x1b")))
        self.click("[ Send the answer ]")
        self.assertIsNone(self.app.box)
        self.assertIn("Choose an answer or write a reply first.", self.app.note)

    def test_a_draft_is_skipped_or_goes_back(self):
        self.click("Skip reply 1")
        self.click("[ Send the answer ]")
        self.type("y")
        self.assertEqual(self.sent()["replies"], [{"i": 1, "skip": True}])
        self.app.sent(TO, {"method": "answer"}, "That card is gone.")
        self.assertEqual(self.app.note, "That card is gone.")
        self.click("Edit reply 1")  # an edit takes the skip back
        self.type("!")
        self.type("\x1b")
        self.assertNotIn("[x] Skip", "\n".join(self.draw()))
        self.click("Back to the draft")
        self.assertFalse(self.app.draft(TO).unsent())
        self.click("Edit reply 1")
        self.type("\x15\x7f\x15")
        self.type("\x1b")
        self.assertFalse(self.app.draft(TO).edits)  # an empty one is the draft again

    def test_only_a_y_by_itself_and_a_moment_later_sends(self):
        self.click("One")
        for data, wait in (("y", CALM / 2), ("\x1b[200~y\x1b[201~", 1), ("yy", 1), ("ny", 1), ("\r", 1), (" ", 1), ("\x13", 1)):
            with self.subTest(data=data):
                self.click("[ Send the answer ]")
                self.assertIsInstance(self.app.box, Confirm)
                self.type(data, wait)
                self.assertEqual((self.app.out, self.app.sending), ([], None))
                self.type("\x1b")
                self.assertIsNone(self.app.box)
        self.click("Two")
        self.click("[ Send the answer ]")
        self.click("y send")
        self.assertEqual(self.sent()["answers"], {"q1": {"picks": ["Two"]}})

    def test_unmarked_pasted_lines_open_fields_at_most(self):
        for text in ("y\r\x13y\ry", "\r\ry\x13y"):
            for i in range(0, len(text) + 1):  # however the reads fall, with no pause between
                self.setUp()
                self.click("One")
                self.click("Your reply")
                self.type(text[:i] or "\x1b", 1)
                self.type(text[i:] or "\x1b", 0.01)
                self.assertEqual(self.app.out, [], (text, i))

    def test_a_paste_outside_a_field_does_nothing(self):
        before = self.draw()
        shown = self.type("\x1b[200~n\rb\ry\x1b[201~")
        self.assertIn("Pasted text goes into a field", "\n".join(shown))
        self.assertIsNone(self.app.box)
        self.assertEqual(shown[:6], before[:6])

    def test_a_field_outlives_looks_sizes_and_the_card(self):
        self.click("One")
        self.click("Other")
        self.type("\x1b[200~日本\r\nmine\x1b[31m\x1b[201~")
        self.look()
        for cols, rows in ((160, 50), (32, 22), (80, 24)):
            shown = "\n".join(self.draw(cols, rows))
            self.assertIn("日本", shown)
            self.assertIn("mine", shown)
        self.assertEqual(self.app.box.text, "日本\nmine")
        self.look(2)
        self.type("\x1b")
        self.assertIn("The card has changed", self.app.note)
        shown = "\n".join(self.draw())
        self.assertIn("( ) One", shown)
        self.click("From the card before: 日本 mine")
        self.type(" too")
        self.type("\x1b")
        self.assertIn("Your reply: 日本 mine too", "\n".join(self.draw()))

    def test_a_card_that_changes_closes_its_confirm_and_takes_the_picks(self):
        self.click("One")
        self.click("Your reply")
        self.type("Mine")
        self.type("\x13")
        self.look()
        self.assertIsInstance(self.app.box, Confirm)
        self.look(2)
        self.assertIsNone(self.app.box)
        self.assertIn("the card has changed", self.app.note)
        self.assertEqual((self.app.draft(TO).picks, self.app.draft(TO).reply), ({}, "Mine"))

    def test_undo_brings_the_answer_back_to_change(self):
        self.click("One")
        self.click("[ Send the answer ]")
        self.type("y")
        self.assertIn("Sending…", "\n".join(self.draw()))
        self.app.sent({"act": "send", **TO}, self.sent(), "")
        self.assertFalse(self.app.unsent())
        self.look(answered=True)
        self.click("[ Undo ]")
        self.type("y")
        self.assertEqual(self.sent(), {"method": "undo", **TO, "at": "12:00"})
        self.app.sent({"act": "undo", **TO}, {"method": "undo"}, "")
        self.assertIn("(•) One", "\n".join(self.look()))

    def test_a_question_keeps_its_words_until_it_has_gone(self):
        self.type("a")
        self.type("Why?")
        self.type("\x13")
        self.type("y")
        self.assertEqual(self.sent(), {"method": "ask", **TO, "card": 1, "text": "Why?"})
        self.app.sent(TO, {"method": "ask"}, "no answer", lost=True)
        self.assertIn("It may not have arrived: no answer", self.app.note)
        self.assertIn("Ask about this card: Why?", "\n".join(self.draw()))
        self.app.sent(TO, {"method": "ask", "text": "Why?"}, "")
        self.assertNotIn("Why?", "\n".join(self.draw()))

    def test_what_is_written_while_the_last_one_goes_stays_unsent(self):
        self.type("a")
        self.type("Why?")
        self.type("\x13")
        self.type("y")
        self.type("a")
        self.type(" And when?")
        self.type("\x1b")
        self.app.sent(TO, self.sent(), "")
        self.assertEqual(self.app.draft(TO).question, "Why? And when?")
        self.app.draft(TO).question = ""
        for changed in (lambda: self.click("Two"), lambda: self.look(2)):
            self.look(1)
            self.click("One")
            self.click("Your reply")
            self.type("Mine")
            self.type("\x13")
            self.type("y")
            changed()
            self.app.sent(TO, self.sent(), "")
            self.assertEqual(self.app.unsent(), ["w1"])

    def test_a_asks_the_desk_of_the_selected_row(self):
        self.type("\x1b")
        self.type("a")
        self.assertEqual(self.app.box.do["desk"], "build")
        self.type("Next?")
        self.type("\x13")
        self.type("y")
        self.assertEqual(self.sent(), {"method": "ask", "desk": "build", "text": "Next?"})
        ask = {"act": "ask", "desk": "build"}
        self.app.sent({**ask, "hint": ""}, {"method": "ask", "text": "Next?"}, "")
        self.assertEqual(self.app.note, "")  # its row in the list shows it
        self.app.sent({**ask, "hint": "The desk is paused."}, {"method": "ask", "text": "Next?"}, "")
        self.assertEqual(self.app.note, "The desk is paused.")
        self.app.left.cur = next(i for i, x in enumerate(self.app.left.lines) if x["text"].startswith("Build orch"))
        self.draw()
        self.type("a")
        self.assertIsNone(self.app.box)
        self.assertEqual(self.app.left.target()["act"], "ask")

    def test_what_an_update_would_lose(self):
        self.assertEqual(self.app.unsent(), [])
        self.click("One")
        self.assertEqual(self.app.unsent(), ["w1"])
        self.app.late = True
        self.assertIn("what you wrote on w1", "\n".join(self.draw()))
        self.app.took(None, {**LIST, "sections": LIST["sections"][1:]}, None, "")  # answered elsewhere
        self.assertEqual(self.app.unsent(), [])

    def test_words_left_on_another_tabs_card_stay_unsent_and_hold_quit(self):
        self.click("Your reply")
        self.type("Mine")
        self.type("\x1b")  # keeps the words and closes the field
        self.assertEqual(self.app.draft(TO).reply, "Mine")
        tabs = [{"desk": "_needs", "title": "Needs you", "needs": 1, "cards": [["build", "w1"]]},
                {"desk": "notes", "title": "Notes", "needs": 0, "cards": []}]
        self.app.took(None, {**LIST, "tabs": tabs, "active": "_needs"}, None, "")
        self.type("]")  # to the Notes tab
        self.app.took(None, {"ok": True, "head": "0 needs you", "page": "/desks", "active": "notes", "tabs": tabs,
                             "sections": [{"title": "Notes desk", "rows": []}]}, None, "")
        self.assertEqual(self.app.tab, "notes")
        self.assertEqual(self.app.unsent(), ["w1"])
        self.type("q")
        self.assertFalse(self.app.done)
        self.assertIn("not sent", self.app.note)

    def test_words_left_on_a_label_card_hold_quit_on_another_tabs_list(self):
        want = ("all", "label.merge when green")
        card = {"ok": True, "head": "1 needs you", "page": "/desks", "sections": [{"rows": [
            {"text": "Your reply", "open": {"act": "reply", "desk": "all", "key": want[1], "title": "Your reply", "max": 100, "hint": ""}}]}]}
        self.app.took(want, LIST, card, "")
        self.app.go({"desk": want[0], "key": want[1]})
        self.click("Your reply")
        self.type("Mine")
        self.type("\x1b")
        tabs = [{"desk": "_needs", "title": "Needs you", "needs": 1, "cards": [["build", "w1"], ["all", want[1]]]},
                {"desk": "notes", "title": "Notes", "needs": 0, "cards": []}]
        self.app.took(None, {**LIST, "tabs": tabs, "active": "_needs"}, None, "")
        self.type("]")  # to the Notes tab
        self.app.took(None, {"ok": True, "head": "0 needs you", "page": "/desks", "active": "notes", "tabs": tabs,
                             "sections": [{"title": "Notes desk", "rows": []}]}, None, "")
        self.assertEqual(self.app.tab, "notes")
        self.assertEqual(self.app.unsent(), [want[1]])
        self.type("q")
        self.assertFalse(self.app.done)
        self.assertIn("not sent", self.app.note)

    def test_a_desk_list_newer_than_needs_you_clears_superseded_waiting_cards(self):
        tabs = [{"desk": "_needs", "title": "Needs you", "needs": 1, "cards": [["build", "w1"]]},
                {"desk": "build", "title": "Build", "needs": 1, "cards": [["build", "w1"]]}]
        self.click("Your reply")
        self.type("Mine")
        self.type("\x1b")
        self.app.took(None, {**LIST, "tabs": tabs, "active": "_needs"}, None, "")
        self.assertEqual(self.app.unsent(), ["w1"])
        self.type("]")
        self.assertEqual(self.app.tab, "build")
        clear = [{"desk": "_needs", "title": "Needs you", "needs": 0, "cards": []},
                 {"desk": "build", "title": "Build", "needs": 0, "cards": []}]
        self.app.took(None, {**LIST, "tabs": clear, "active": "build",
                             "sections": [{"title": "Build desk", "rows": [{"text": "w1 answered", "open": TO}]}]}, None, "")
        self.assertEqual(self.app.unsent(), [])

    def test_one_desk_left_keeps_the_open_editor_and_the_kept_reply(self):
        tabs = [{"desk": "_needs", "title": "Needs you", "needs": 1}, {"desk": "build", "title": "Build", "needs": 1},
                {"desk": "notes", "title": "Notes", "needs": 0}]
        self.app.took(None, {**LIST, "tabs": tabs, "active": "_needs"}, None, "")
        self.type("]")
        self.assertEqual(self.app.tab, "build")
        self.app.took(None, {**LIST, "tabs": tabs, "active": "build"}, None, "")
        self.draw()
        self.type("\r")
        self.app.took(("build", "w1"), LIST, view(1), "")
        self.draw()
        self.click("Your reply")
        self.type("Mine")
        one = {"ok": True, "head": "1 needs you", "page": "/desks", "tabs": [], "active": "build",
               "sections": [{"title": "Build desk", "open": {"desk": "build", "key": "desk"},
                             "rows": [{"text": "w1 A title", "sub": "Which?", "open": TO}]}]}
        self.app.took(None, one, None, "")
        self.assertEqual(self.app.tab, "_needs")
        self.assertIsInstance(self.app.box, Editor)
        self.assertEqual(self.app.box.text, "Mine")
        self.type("\x1b")  # keeps the words in the card's draft
        self.assertEqual(self.app.unsent(), ["w1"])

    def test_removing_the_active_desk_keeps_the_open_editor(self):
        tabs = [{"desk": "_needs", "title": "Needs you", "needs": 1}, {"desk": "build", "title": "Build", "needs": 1},
                {"desk": "notes", "title": "Notes", "needs": 0}]
        self.app.took(None, {**LIST, "tabs": tabs, "active": "_needs"}, None, "")
        self.type("]")
        self.app.took(None, {**LIST, "tabs": tabs, "active": "build"}, None, "")
        self.draw()
        self.type("\r")
        self.app.took(("build", "w1"), {**LIST, "tabs": tabs, "active": "build"}, view(1), "")
        self.draw()
        self.click("Your reply")
        self.type("Mine")
        left = {**LIST, "tabs": [tabs[0], tabs[2]], "active": "build", "sections": [{"title": "Notes desk", "open": {"desk": "notes", "key": "desk"}, "rows": []}]}
        self.app.took(None, left, None, "")
        self.assertEqual(self.app.tab, "notes")
        self.assertIn("The Build desk is gone: moved to Notes.", self.app.note)
        self.assertIsInstance(self.app.box, Editor)
        self.assertEqual(self.app.box.text, "Mine")

    def test_a_copy_only_editor_refuses_ctrl_s_again_and_esc_closes_it(self):
        self.click("Your reply")
        self.type("Mine")
        self.app.took(("build", "w1"), {"ok": True, "head": "0 needs you", "page": "/desks", "tabs": [],
                                            "sections": [{"title": "Notes desk", "open": {"desk": "notes", "key": "desk"}, "rows": []}]}, None, "")
        self.type("\x13")  # the desk is gone: the field stays to copy from
        self.assertIsInstance(self.app.box, Editor)
        self.assertIn("copy your words", self.app.note)
        self.type(" more")
        self.type("\x13")  # a second Ctrl+S still sends nothing and closes nothing
        self.assertIsInstance(self.app.box, Editor)
        self.assertIn("copy your words", self.app.note)
        self.assertEqual((self.app.box.text, self.app.draft(TO).reply), ("Mine more", ""))
        self.type("\x1b")  # Esc closes the copy-only field
        self.assertIsNone(self.app.box)
        self.assertEqual(self.app.draft(TO).reply, "")

    def test_q_waits_for_a_confirmed_answer_on_its_way_and_a_second_q_quits_past_words(self):
        self.app.sending = {"act": "send", **TO}
        self.app.press("quit")
        self.assertFalse(self.app.done)
        self.assertIn("on its way", self.app.note)
        self.app.press("quit")  # a second q does not quit past an answer on its way
        self.assertFalse(self.app.done)
        shown = " ".join(clean(x) for x in self.draw(60, 24))
        self.assertIn("on its way", shown)  # and Sending... does not hide the refusal
        self.app.sending = None
        self.click("One")  # a picked option counts as unsent
        self.assertEqual(self.app.unsent(), ["w1"])
        self.type("q")
        self.assertFalse(self.app.done)
        self.assertIn("not sent", self.app.note)
        self.app.click((False, None))  # a click is a new action
        self.type("q")
        self.assertFalse(self.app.done)
        self.type("q")
        self.assertTrue(self.app.done)

    def test_a_reply_for_another_tab_does_not_move_the_active_one(self):
        tabs = [{"desk": "_needs", "title": "Needs you", "needs": 1}, {"desk": "build", "title": "Build", "needs": 1},
                {"desk": "notes", "title": "Notes", "needs": 0}]
        self.app.took(None, {**LIST, "tabs": tabs, "active": "_needs"}, None, "")
        self.app.press("tab3")
        self.assertEqual(self.app.tab, "notes")
        old = {"ok": True, "head": "1 needs you", "page": "/desks", "tabs": [], "active": "build",
               "sections": [{"title": "Build desk", "open": {"desk": "build", "key": "desk"}, "rows": []}]}
        self.app.took(None, old, None, "")
        self.assertEqual(self.app.tab, "notes")
        self.assertNotIn("gone", self.app.note)
        gone = {**old, "active": "notes"}
        self.app.took(None, gone, None, "")
        self.assertEqual(self.app.tab, "_needs")
        self.assertIn("The Notes desk is gone", self.app.note)

    def test_every_size_holds_a_field_and_a_confirm_and_every_key_shows(self):
        for opened in ("Your reply", "[ Send the answer ]"):
            self.click(opened)
            for cols, rows in ((32, 22), (41, 21), (80, 24), (160, 50), (10, 4), (3, 1)):
                got = self.draw(cols, rows)
                self.assertEqual(len(got), rows, (cols, rows))
                for x in got:
                    self.assertLessEqual(cells(x), cols, x)
                    self.assertEqual(clean(x), x)
                if cols >= 32:
                    last = " ".join(got[-3:])
                    for key in ("Ctrl+S", "Esc", "Enter") if opened == "Your reply" else ("y send", "Esc"):
                        self.assertIn(key, last, (cols, rows))
            if opened == "Your reply":
                self.type("\x1b[200~" + "日本語 long words " * 5 + "\x1b[201~")
                self.type("\x1b")
        self.type("\x1b")
        last = " ".join(self.draw(32, 22)[-3:])
        for key in ("↑↓", "Enter", "Esc", "n next", "a ask", "b browser"):
            self.assertIn(key, last)


class Places(unittest.TestCase):
    """What is no card: a desk, its instructions, Manage desks."""
    setUp, draw, type, click, sent = Answer.setUp, Answer.draw, Answer.type, Answer.click, Answer.sent
    look = Answer.look

    def at(self, desk, key, rows):
        self.app.took(None, {**LIST, "sections": [{"title": "Build desk", "open": {"desk": "build", "key": "desk"}, "rows": LIST["sections"][0]["rows"]},
                                                  *LIST["sections"][1:]]}, None, "")
        self.app.go({"desk": desk, "key": key})
        self.app.took((desk, key), self.app.list, {"ok": True, "head": "1 needs you", "page": "/desks", "sections": [{"rows": rows}]}, "")
        return self.draw()

    def test_an_action_says_what_it_does_and_goes_after_a_yes(self):
        do = {"act": "do", "desk": "build", "key": "desk", "method": "desk.pause", "title": "Pause the Build desk?", "say": ["Your answers wait."], "params": {"paused": True}}
        self.at("build", "desk", [{"text": "[ Pause ]", "open": do}])
        shown = "\n".join(self.click("[ Pause ]"))
        for x in ("Pause the Build desk?", "Your answers wait.", "y yes"):
            self.assertIn(x, shown)
        self.assertEqual(self.app.out, [])
        self.type("y")
        self.assertEqual(self.sent(), {"method": "desk.pause", "desk": "build", "paused": True})
        self.app.sent(do, {"method": "desk.pause"}, "", note="")
        self.assertEqual(self.app.note, "Done.")

    def test_a_form_goes_with_its_words_and_is_empty_after(self):
        to = {"desk": "manage", "key": "manage"}
        do = {"act": "do", **to, "method": "desk.add", "title": "Design it?", "say": [], "fields": {"name": "name", "icon": "icon"}}
        self.at("manage", "manage", [{"text": "Name", "open": {"act": "field", **to, "name": "name", "title": "Name", "max": 40, "hint": ""}},
                                     {"text": "tag", "open": {"act": "set", **to, "name": "icon", "value": "tag"}},
                                     {"text": "bug", "open": {"act": "set", **to, "name": "icon", "value": "bug"}}, {"text": "[ Design ]", "open": do}])
        self.click("Name")
        self.type("Release desk")
        self.type("\x1b")
        self.click("tag")
        self.click("bug")
        self.click("bug")
        self.assertEqual(self.app.draft(do).fields, {"name": "Release desk"})
        self.click("bug")
        shown = "\n".join(self.draw())
        self.assertIn("Name: Release desk", shown)
        self.assertIn("(•) bug", shown)
        self.assertIn("( ) tag", shown)
        self.assertEqual(self.app.unsent(), ["manage"])
        self.click("[ Design ]")
        self.type("y")
        self.assertEqual(self.sent(), {"method": "desk.add", "desk": "manage", "name": "Release desk", "icon": "bug"})
        self.app.sent(do, {"method": "desk.add"}, "Nothing added.")
        self.assertEqual((self.app.note, self.app.unsent()), ("Nothing added.", ["manage"]))
        sent = {"method": "desk.add", "name": "Release desk", "icon": "bug"}
        self.click("Name")
        self.type("s")
        self.type("\x1b")
        self.app.sent(do, sent, "")  # written while it went: it stays
        self.assertEqual(self.app.draft(do).fields, {"name": "Release desks"})
        self.app.sent(do, {**sent, "name": "Release desks"}, "")
        self.assertEqual(self.app.unsent(), [])

    def settings(self, agent="", model="", models=("aoe-free",), of=None):
        """A desk's own page, as places.orchestrator builds it. of: the agent whose models these are."""
        to, base = {"desk": "build", "key": "desk"}, {k: v for k, v in (("agent", agent), ("model", model)) if v}

        def choice(name, value, text, **more):
            return {"text": text, "open": {"act": "set", **to, "name": name, "value": value, "saved": base.get(name, ""), "base": base, **more}}
        also = {"with": {"model": model}}
        self.do = {"act": "do", **to, "method": "orch.set", "title": "Change the orchestrator session?", "say": [], "fields": {"agent": "agent", "model": "model"},
                   "defaults": {"agent": agent, "model": model}, "blank": {"agent": "Default: claude", "model": "Default: the agent's own"}, "params": {"base": base}}
        listed = {"title": "Search models", "max": 80, "hint": ""}
        self.at("build", "desk", [])
        self.app.took(("build", "desk"), self.app.list, {"ok": True, "head": "", "page": "/desks", "sections": [
            {"title": "Agent", "note": "Default: claude", "rows": [*(choice("agent", x, x or "Default: claude", **also) for x in ("", "pi", "omp")),
                {"text": "Other agent", "open": {"act": "field", **to, "name": "agent", "saved": agent, "base": base, **listed, **also}}]},
            {"title": "Model", "note": "Default: the agent's own", "rows": [
                {"text": "Search models", "open": {"act": "find", **to, "name": "model", **listed}},
                *(choice("model", x, x or "Default: the agent's own", of=agent if of is None else of) for x in ("", *models)),
                {"text": "Other…", "open": {"act": "field", **to, "name": "model", "saved": model, "base": base, **listed, "title": "Other model"}}]},
            {"rows": [{"text": "[ Save ]", "open": self.do}]}]}, "")

    def save(self):
        self.click("[ Save ]")
        self.type("y")
        return self.sent()

    def test_a_choice_is_marked_and_saved_and_another_agent_starts_with_its_default_model(self):
        self.settings("pi", "aoe-free")
        self.assertRegex("\n".join(self.draw()), r"(?s)Agent +pi.*\(•\) pi.*Model +aoe-free.*\(•\) aoe-free")
        self.click("( ) omp")
        self.assertEqual(self.app.chosen(), {"agent": "omp"})
        self.assertRegex("\n".join(self.draw()), r"(?s)Agent +omp.*\(•\) Default: the agent's own")
        self.click("( ) pi")  # the saved agent, and its model with it: nothing to send
        self.assertEqual((self.app.draft(self.do).fields, self.app.unsent()), ({}, []))
        self.click("( ) omp")
        self.assertEqual(self.save(), {"method": "orch.set", "desk": "build", "base": {"agent": "pi", "model": "aoe-free"}, "agent": "omp", "model": ""})

    def test_a_typed_agent_starts_with_its_default_model_and_never_shows_those_of_the_one_before(self):
        self.settings("pi", "aoe-free")
        self.click("Other agent")
        self.type("omp\x1b")
        self.assertEqual(self.app.draft(self.do).fields, {"agent": "omp", "model": ""})
        self.assertNotIn("aoe-free", "\n".join(self.draw()))
        self.settings("pi", "aoe-free", of="omp")  # the next look
        self.assertIn("( ) aoe-free", "\n".join(self.draw()))

    def test_the_old_agent_chosen_again_while_a_save_is_on_its_way_stays(self):
        self.settings("pi")
        self.click("( ) omp")
        sent = self.save()
        self.click("( ) pi")
        self.app.sent(self.do, sent, "")
        self.settings("omp")
        self.assertRegex("\n".join(self.draw()), r"Agent +pi")
        self.assertEqual({k: v for k, v in self.save().items() if k in ("base", "agent")}, {"base": {"agent": "omp"}, "agent": "pi"})

    def test_an_add_takes_the_agent_and_its_model_along_or_leaves_both(self):
        self.settings()
        do, fields = {**self.do, "method": "desk.add"}, {"agent": "pi", "model": "aoe-free"}
        for meanwhile, left in (({}, {}), ({"model": "fast"}, {"agent": "pi", "model": "fast"}), ({"agent": "omp", "model": ""}, {"agent": "omp", "model": ""})):
            with self.subTest(meanwhile):
                draft = self.app.draft(do)
                draft.fields = {**fields, "name": "Release desk", **meanwhile}
                self.app.sent({**do, "fields": {**do["fields"], "name": "name"}}, {"method": "desk.add", "desk": "manage", **fields, "name": "Release desk"}, "")
                self.assertEqual(draft.fields, left)

    def test_models_are_searched_and_one_outside_the_list_is_typed(self):
        self.settings(models=("aoe-free", "big"))
        self.click("Search models")
        self.type("BIG\x1b")
        shown = "\n".join(self.draw())
        self.assertIn("( ) big", shown)
        self.assertNotIn("aoe-free", shown)
        self.click("( ) Other…")
        self.type("fast\x1b")
        self.assertIn("(•) Other…: fast", "\n".join(self.draw()))
        self.assertRegex("\n".join(self.click("[ Save ]")), r"(?s)Agent: Default: claude.*Model: fast")
        self.type("\x1b")
        self.assertEqual(self.save(), {"method": "orch.set", "desk": "build", "base": {}, "agent": "", "model": "fast"})

    def test_a_choice_keeps_the_saved_values_it_was_made_beside_until_the_worker_refuses_them(self):
        self.settings("pi")
        self.click("( ) omp")
        self.settings("", "new")  # saved elsewhere meanwhile
        self.assertEqual(self.save()["base"], {"agent": "pi"})
        # another action of the desk leaves the choice and its base
        self.app.sent({**self.do, "method": "desk.rename", "fields": {"name": "name"}}, {"method": "desk.rename", "desk": "build", "name": "x"}, "")
        self.assertEqual(self.app.draft(self.do).fieldBase, {"agent": "pi"})
        self.app.sent(self.do, {"method": "orch.set"}, "Not changed: the desk's orchestrator settings changed since you saw them. Look at them again.")
        self.assertEqual({k: v for k, v in self.save().items() if k in ("base", "agent")}, {"base": {"model": "new"}, "agent": "omp"})


    def test_the_default_chosen_over_an_own_agent_is_unsent_also_once_the_worker_refused_it(self):
        self.settings("pi")
        self.click("( ) Default: claude")
        self.assertEqual((self.app.draft(self.do).fields, self.app.unsent()), ({"agent": ""}, ["desk"]))
        self.assertIn("Agent: Default: claude", "\n".join(self.click("[ Save ]")))
        self.type("\x1b")
        self.app.sent(self.do, {"method": "orch.set"}, "Not changed: the desk's orchestrator settings changed since you saw them. Look at them again.")
        self.assertEqual((self.app.draft(self.do).fields, self.app.unsent()), ({"agent": ""}, ["desk"]))

    def test_esc_goes_back_the_way_it_came_and_the_worker_hears_which_card_is_open(self):
        self.assertEqual(self.app.quiet, [{"method": "focus", "desk": "build", "key": "w1"}])
        self.type("\x1b")
        self.at("build", "desk", [{"text": "w1 A title", "open": TO}, {"text": "Instructions", "open": {"desk": "build", "key": "instructions"}}])
        self.assertEqual(self.app.quiet[1:], [{"method": "focus", "desk": "build", "key": None}])  # a desk is no card
        self.click("w1 A title")
        self.assertIn("‹ Back ", "\n".join(self.draw()))
        self.assertEqual(self.app.quiet[2:], [{"method": "focus", "desk": "build", "key": "w1"}])
        self.type("\x1b")
        self.assertEqual((self.app.open, self.app.reading), (("build", "desk"), True))
        self.type("\x1b")
        self.assertFalse(self.app.reading)

    def test_a_place_that_is_gone_is_left(self):
        do = {"act": "do", "desk": "build", "key": "desk", "method": "desk.remove", "title": "Remove?", "say": []}
        self.at("build", "desk", [{"text": "[ Remove ]", "open": do}])
        self.app.go(TO)
        self.app.sent(do, {"method": "desk.remove"}, "")
        self.assertEqual((self.app.open, self.app.reading), (("build", "w1"), True))  # left already
        self.app.go({"desk": "build", "key": "desk"})
        self.app.sent(do, {"method": "desk.remove"}, "")
        self.assertFalse(self.app.reading)

    def test_next_and_previous_order_and_width(self):
        two = {"title": "Build desk", "rows": [{"text": f"w{i} A title", "sub": "?", "note": "3h", "open": {"desk": "build", "key": f"w{i}"}} for i in (1, 2, 3)]}
        self.app.took(None, {**LIST, "sections": [two]}, None, "")
        for key, want in (("n", "w2"), ("n", "w3"), ("n", "w1"), ("p", "w3"), ("p", "w2")):
            self.type(key)
            self.assertEqual(self.app.open, ("build", want))
        self.type("\x1b")
        self.assertTrue(any(x.rstrip().endswith("3h") for x in self.draw()))
        self.type("o")
        self.assertEqual(self.app.order, "time")
        self.type("o")
        self.assertIsNone(self.app.order)
        self.draw(160, 50)
        before = self.app.split
        self.app.press("more")
        self.draw(160, 50)
        self.assertEqual(self.app.split, before + 4)
        for _ in range(60):
            self.app.press("less")
        for x in self.draw(100, 50):
            self.assertLessEqual(cells(x), 100)
        self.assertEqual(self.app.split, 40)

    def test_a_group_opens_as_the_desk_keeps_it_and_a_change_is_told(self):
        group = {"title": "Queued", "note": "1", "fold": True, "group": {"name": "queued", "desks": ["build"], "open": True}, "rows": [{"text": "w9 Later", "open": {"desk": "build", "key": "w9"}}]}
        self.type("\x1b")
        self.app.quiet.clear()
        self.app.took(None, {**LIST, "sections": [group]}, None, "")
        self.assertIn("w9 Later", "\n".join(self.draw()))
        self.assertNotIn("w9 Later", "\n".join(self.click("Queued")))
        self.assertEqual(self.app.quiet, [{"method": "folds.set", "desk": "build", "folded": {"queued": True}}])
        self.app.took(None, {**LIST, "sections": [{**group, "group": {**group["group"], "desks": ["notes"]}}]}, None, "")
        self.assertIn("w9 Later", "\n".join(self.draw()))  # another desk's is as that desk keeps it


class Field(unittest.TestCase):
    def field(self, text="", most=100):
        return Editor({"act": "reply", "title": "T", "hint": "", "max": most}, text)

    def test_keys(self):
        for start, pressed, want in (
                ("ab", "\x1b[D|X", "aXb"), ("ab", "\x01|X", "Xab"), ("ab", "\x01|\x05|X", "abX"), ("ab", "\x7f", "a"), ("ab", "\x01|\x1b[3~", "b"),
                ("one two ", "\x17", "one "), ("one", "\x17", ""), ("a\nb c", "\x15", "a\n"), ("a", "\r|b", "a\nb"), ("a", "\x03|\t|\x1bq|\x13", "a"),
                ("abc\nd", "\x1b[A|X", "aXbc\nd"), ("a\nbcd", "\x1b[A|\x1b[B|X", "a\nbXcd"), ("", "\x7f|\x1b[A|\x1b[3~|é", "é")):
            e = self.field(start)
            for k in pressed.split("|"):
                e.key(k)
            self.assertEqual(e.text, want, (start, pressed))

    def test_the_cursor_moves_by_what_is_drawn_and_never_sticks(self):
        e = self.field("one two three four five 日本語日本語 x")
        e.drawn(10, 5, {k: "" for k in ("rule", "name", "off", "dim", "warn")})
        seen = [e.at]
        for _ in range(10):
            e.key("\x1b[A")
            seen.append(e.at)
        self.assertLess(seen[-1], 10)
        self.assertEqual(len(set(seen)), len(e.layout()))
        for a, b in e.layout():
            self.assertLess(cells(e.text[a:b]), 11)
        for _ in range(10):
            e.key("\x1b[B")
        self.assertEqual(e.row(e.layout()), len(e.layout()) - 1)

    def test_what_is_too_long_stays_and_is_said(self):
        e = self.field("abc", 5)
        e.insert("defg")
        self.assertEqual((e.text, e.over), ("abcdefg", 2))
        self.assertIn("2 too many", "".join(e.drawn(60, 5, {k: "" for k in ("rule", "name", "off", "dim", "warn")})))


AOE = """#!{py}
import json, socket, sys
if sys.argv[1:4] != ["plugin", "call", "agent-of-empires.desks"]:
    sys.exit(1)
with socket.socket(socket.AF_UNIX) as s:
    s.connect({path!r})
    s.sendall(json.dumps([sys.argv[4], json.loads(sys.argv[6])]).encode() + b"\\n")
    print(s.makefile().readline())
"""


class Real(contract.Started):
    """The program as aoe starts it, in a pty, and the worker as aoe starts it."""

    def serve(self, path):
        server = socket.socket(socket.AF_UNIX)
        server.bind(path)
        server.listen()
        self.addCleanup(server.close)
        self.calls = []

        def go():
            with contextlib.suppress(OSError):
                while True:
                    c, _ = server.accept()
                    with c, c.makefile() as f:
                        name, params = json.loads(f.readline())
                        self.assertNotIn((self.data / "terminal.key").read_text(), json.dumps(params))
                        self.calls.append((name, json.loads(params["call"])["params"] if name == "desks.act" else params))
                        with contextlib.suppress(BrokenPipeError, AssertionError):
                            c.sendall(json.dumps(self.host.command(name, params, f"t-{len(self.calls)}")).encode() + b"\n")
        threading.Thread(target=go, daemon=True).start()

    def program(self, cols=80, rows=24):
        aoe = Path(self.short) / "aoe"
        aoe.write_text(AOE.format(py=sys.executable, path=f"{self.short}/s"))
        aoe.chmod(0o755)
        pid, self.fd = pty.fork()
        if not pid:
            os.chdir(self.short)
            os.execve(self.plugin / ".aoe-build/bin/desk-terminal", ["desk-terminal"],
                      {"HOME": self.short, "DESK_DATA_DIR": str(self.data), "PATH": os.environ["PATH"], "AOE_BIN": str(aoe), "LANG": "C.UTF-8"})
        self.raw = b""

        def stop():
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            os.close(self.fd)
        self.addCleanup(stop)
        self.pid = pid
        self.size(cols, rows)

    def size(self, cols, rows):
        termios.tcsetwinsize(self.fd, (rows, cols))

    def screen(self):
        done = self.raw.rsplit(b"\x1b[?2026l", 1)[0]
        return SGR.sub("", re.sub(r"\x1b\[[KJ]", "", done.rsplit(b"\x1b[H", 1)[-1].decode())).split("\r\n")

    def until(self, pred, why):
        end = time.monotonic() + 20
        while not pred():
            self.assertLess(time.monotonic(), end, why + "\n" + "\n".join(self.screen()))
            if select.select([self.fd], [], [], 0.05)[0]:
                self.raw += os.read(self.fd, 65536)

    def shows(self, *texts):
        self.until(lambda: all(x in "\n".join(self.screen()) for x in texts), f"not shown: {texts}")

    def keys(self, data):
        os.write(self.fd, data.encode() if isinstance(data, str) else data)

    def click(self, text):
        self.shows(text)
        y, x = next((y, cells(x[:x.index(text)])) for y, x in enumerate(self.screen()) if text in x)
        self.keys(f"\x1b[<0;{x + 1};{y + 1}M\x1b[<0;{x + 1};{y + 1}m")

    def looks(self, n=2):
        """n more looks have come and gone."""
        want = self.views() + n + 1
        self.until(lambda: self.views() >= want, "no more looks")

    def views(self):
        return sum(1 for name, _ in self.calls if name == "desks.view")

    def acts(self):
        """What was sent, but for which card is open."""
        return [p for name, p in self.calls if name == "desks.act" and p["method"] != "focus"]

    def yes(self, then):
        """y, by itself, until it counts."""
        for _ in range(20):
            self.keys("y")
            end = time.monotonic() + CALM + 0.2
            while time.monotonic() < end and then not in "\n".join(self.screen()):
                if select.select([self.fd], [], [], 0.05)[0]:
                    self.raw += os.read(self.fd, 65536)
            if then in "\n".join(self.screen()):
                return
        self.fail(f"{then} did not show\n" + "\n".join(self.screen()))

    def cmd(self, name, **p):
        self.n = getattr(self, "n", 0) + 1
        out = self.host.command(f"build.{name}", p, f"h-{self.n}")
        self.assertTrue(out["ok"], out)
        return out

    def set_up(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")  # a socket's path is short
        self.addCleanup(tmp.cleanup)
        self.short = tmp.name
        _, self.host, self.data = self.start()
        self.said(self.host, lambda m: "not set up yet" in m)
        self.cmd("instructions.put", text="## Sessions\n- Keep at most 3 work sessions at a time.", why="Set up")

    def test_a_change_is_approved_and_a_desk_paused_removed_and_brought_back(self):
        self.set_up()
        self.cmd("instructions.put", text="## Sessions\n- Keep at most 4 work sessions at a time.", why="One more")
        self.serve(f"{self.short}/s")
        self.program(80, 40)
        self.click("Change to the desk instructions")
        self.shows("One more", "+- Keep at most 4 work", "Not in use until you approve it.")
        self.click("[ Approve ]")
        self.yes("[ Undo ]")
        self.keys("u")
        self.shows("Taken back.", "[ Approve ]")
        self.click("[ Approve ]")
        self.yes("[ Undo ]")
        self.assertIn("at most 3", Path(self.cmd("brief")["file"]).read_text())
        self.until(lambda: self.cmd("events").get("instructions"), "the answer was not read")
        self.assertIn("at most 4", Path(self.cmd("brief")["file"]).read_text())
        self.shows("In use: One more")
        self.keys("\x1b")
        self.shows("Add, remove or design a desk")
        self.click("Build desk")
        self.click("[ Pause ]")
        self.yes("[ Resume ]")
        self.click("[ Remove the desk ]")
        self.shows("Remove the Build desk?")
        self.yes("Done.")
        self.click("Add, remove or design a desk")
        self.click("[ Bring back the Build desk")
        self.yes("Build desk (Paused)")

    def test_a_card_is_answered_undone_and_answered_again_and_questions_go(self):
        self.set_up()
        self.cmd("item.put", title="Add a thing", repo=contract.REPO, issue=17, about="Grace wants a thing.", origin="Your message", now="Not started.")
        question = [{"header": "Scope", "question": "One file or two?", "options": [{"label": "One"}, {"label": "Two"}], "rec": "One"}]
        self.cmd("card.put", key="w1", body="Which way?", questions=question)
        self.serve(f"{self.short}/s")
        self.program()
        self.click("Add a thing")
        self.click("( ) Two")
        self.shows("(•) Two")

        # words: pasted lines, a letter in two reads, looks and a new size in between
        self.click("Your reply")
        self.shows("Ctrl+S continue")
        self.keys("\x1b[200~First line\ry\rn\x1b[201~")
        self.keys("é".encode()[:1])
        self.shows("First line")
        self.keys("é".encode()[1:])
        self.looks()
        self.size(40, 30)
        self.until(lambda: len(self.screen()) == 30, "not drawn again")
        self.shows("First line", "né", "Ctrl+S")
        self.keys("\x13")
        self.shows("Send this answer? widgets#17", "Scope: Two", "y send")
        self.keys("\x1b[200~y\x1b[201~")
        self.looks(1)
        self.assertEqual(self.acts(), [])
        self.yes("[ Undo ]")
        self.shows("You answered in the terminal:", "Scope: Two", "First line", "Sent. u takes it back (", "u take it back")
        # u takes it back while it is held, with no confirm: first, as the hold is short
        self.keys("u")
        self.shows("Taken back.", "[ Send the answer ]")
        self.assertEqual(self.acts(), [{"method": "answer", "desk": "build", "key": "w1", "card": 1, "answers": {"q1": {"picks": ["Two"]}}, "text": "First line\ny\nné"},
                                       {"method": "undo", "desk": "build", "key": "w1", "at": mock.ANY}])
        self.assertEqual(self.cmd("state", key="w1")["item"]["state"], "open")
        self.click("[ Send the answer ]")
        self.yes("[ Undo ]")

        # back, and then another card under the confirm
        self.click("[ Undo ]")
        self.shows("Take your answer back?")
        self.yes("(•) Two")
        self.click("[ Send the answer ]")
        self.shows("Send this answer?")
        self.cmd("card.put", key="w1", body="It moved. Which way now?", questions=question)
        self.shows("the card has changed", "( ) Two")
        self.click("One (recommended)")
        self.click("[ Send the answer ]")
        self.shows("Scope: One")
        self.yes("[ Undo ]")
        self.assertEqual(self.cmd("events")["answers"], [])  # held for a few seconds
        got = []
        self.until(lambda: got.extend(self.cmd("events")["answers"]) or got, "the hold never ended")
        (a,) = got
        self.assertEqual((a["card"], a["answers"][0]["picks"], a["text"]), (2, ["One"], "First line\ny\nné"))

        # a question about the item, and one to the desk from the list
        self.keys("a")
        self.shows("Ctrl+S continue")
        self.keys("How far?\x13")
        self.shows("Send this?", "How far?")
        self.yes("Sent.")
        self.keys("\x1b")
        self.shows("Ask the Build orchestrator")
        self.click("Ask the Build orchestrator")
        self.keys("What is next?\x13")
        self.shows("Send this?")
        self.yes("You asked · ")
        asked = [e for e in self.cmd("events")["events"] if e["type"] == "question"]
        self.assertEqual([e["text"] for e in asked], ["How far?", "What is next?"])

        os.kill(self.pid, signal.SIGTERM)
        self.until(lambda: b"\x1b[?1049l" in self.raw, "the terminal was not given back")
        for mode in (b"\x1b[?2004l", b"\x1b[?1000l", b"\x1b[?25h"):
            self.assertIn(mode, self.raw)


if __name__ == "__main__":
    unittest.main()
