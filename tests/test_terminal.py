"""The terminal program: nothing it draws controls the terminal, it fits any size, and no access token leaves aoe.py."""
import base64
import contextlib
import io
import json
import os
import pty
import queue
import re
import select
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from desk_terminal import aoe
from desk_terminal.__main__ import PULL, REFUSALS, App, Feed, joined, keys
from desk_terminal.box import Editor
from desk_terminal.screen import PLAIN, Pane, contrast, lines, look, nearest, painted
from desk_terminal.text import cells, clean, wrap
from tests.test_worker_contract import ROOT, build_plugin

SGR = re.compile(r"\x1b\[[0-9;]*m")
THEME = {"background": "#1f1f1f", "text": "#e5e5e5", "accent": "#f59e0b", "title": "#fbbf24", "terminal_active": "#0d9488", "branch": "#0d9488",
         "waiting": "#fbbf24", "dimmed": "#8f8f8f", "error": "#ef4444", "running": "#22c55e", "appearance": "dark", "syntax": {}}
HOSTILE = "a\x1b[2J\x1b]0;title\x07\x1bPx\x1b\\\x9b5mb\u202ec\r\nd\x00\u200b"


def card(k, **more):
    return {"text": f"{k} A title", "sub": "Merge it?", "open": {"desk": "build", "key": k}, **more}


LIST = {"ok": True, "head": "2 need you", "page": "/desks", "sections": [
    {"title": "Build desk", "note": "2 need you", "rows": [card("w1"), card("w2", text="w2 日本語のタイトル 🎉 " * 5)]},
    {"title": "Parked", "note": "1", "fold": True, "rows": [{"text": "w3 Later", "open": {"desk": "build", "key": "w3"}}]}]}
TABS = [{"desk": "_needs", "title": "Needs you", "needs": 2},
        {"desk": "build", "title": "Build", "needs": 1},
        {"desk": "notes", "title": "Notes", "needs": 0}]
CARD = {"ok": True, "head": "2 need you", "page": "/desks?link=build.w1", "sections": [
    {"rows": [{"text": "w1 A title", "style": "title"}, {"text": HOSTILE}, {"text": "x " * 300},
              {"text": "https://x.y/1", "open": {"url": "https://x.y/1"}}]},
    {"rows": [{"text": "[ Merge ]", "open": {"page": "/desks?link=build.w1"}}, {"text": "now", "more": True, "style": "dim"}]},
    {"title": "Sessions", "rows": [{"text": "w1: plan", "open": {"session": "abc", "profile": "work"}}]}]}


class Text(unittest.TestCase):
    def test_clean_leaves_nothing_that_controls_the_terminal(self):
        self.assertEqual(clean(HOSTILE), "abc d")
        self.assertEqual(clean("\x1b[31mred\x1b[0m \x1b(B\tok"), "red     ok")

    def test_wrap_counts_cells(self):
        self.assertEqual(wrap("one two three", 7), ["one two", "three"])
        self.assertEqual(wrap("日本語日本", 5), ["日本", "語日", "本"])
        self.assertEqual(wrap("", 5), [""])


class Screen(unittest.TestCase):
    def setUp(self):
        self.did = []
        self.app = App({k: lambda *a, k=k: self.did.append((k, *a)) or f"{k} done" for k in ("url", "page", "session")} | {"copy": lambda text: "Copied."})
        self.app.took(None, LIST, None, "")

    def draw(self, cols=80, rows=24):
        return [SGR.sub("", x) for x in self.app.draw(cols, rows)]

    def open(self):
        self.app.press("enter")
        self.app.took(("build", "w1"), LIST, CARD, "")

    def test_tabs_switch_by_bracket_number_and_click(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "")
        self.draw()
        self.app.press("tab.next")
        self.assertEqual(self.app.tab, "build")
        self.app.press("tab.prev")
        self.app.press("tab3")
        self.assertEqual(self.app.tab, "notes")
        self.click("Build")
        self.assertEqual(self.app.tab, "build")

    def test_a_tab_keeps_its_selection(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "")
        self.draw()
        self.app.press("tab2")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "build"}, None, "")
        self.draw()
        self.app.press("down")
        self.draw()
        pick = self.app.left.target()
        self.assertEqual(pick, {"desk": "build", "key": "w2"})
        self.app.press("tab1")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "_needs"}, None, "")
        self.draw()
        self.app.press("tab2")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "build"}, None, "")
        self.draw()
        self.assertEqual(self.app.left.target(), pick)

    def test_a_late_escape_keeps_mouse_reports_home_end_and_pastes_whole(self):
        self.assertEqual(joined("\x1b", "[H", True), (["\x1b[H"], ""))
        self.assertEqual(joined("\x1b", "[<35;10;5M", True), ([(35, 9, 4, True)], ""))
        self.assertEqual(joined("\x1b", "[200~a\x1b[201~", True), ([("paste", "a")], ""))
        self.assertEqual(joined("\x1b", "[A", True), (["\x1b[A"], ""))
        self.assertEqual(joined("\x1b", "q", True), (["\x1b", "q"], ""))
        self.assertEqual(joined("\x1b[1", "o", True), (["o"], ""))
        self.assertEqual(joined("\x1b", "[1;5C", True), (["\x1b[1;5C"], ""))
        self.assertEqual(joined("\x1b", "[15~", True), (["\x1b[15~"], ""))

    def test_a_small_screen_keeps_the_editor_visible_and_the_help_marker_is_inert_in_it(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "No answer from the desks, trying again: " + "a long reason " * 8)
        self.draw(32, 10)
        self.assertIn("help", set(self.app.spots.values()))
        self.app.box = Editor({"act": "reply", "title": "Your reply", "hint": "", "max": 100, "desk": "build", "key": "w1"}, "my draft words")
        got = "\n".join(self.draw(32, 10))
        self.assertIn("my draft words", got)
        self.assertNotIn("help", set(self.app.spots.values()))

    def test_a_click_disarms_the_second_q(self):
        self.app.quit_once = True
        self.app.click((False, None))
        self.assertFalse(self.app.quit_once)

    def test_small_screens_keep_the_strip_and_the_error(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "")
        self.app.took(None, None, None, "no local daemon is running")
        got = "\n".join(self.draw(32, 22))
        self.assertIn("Needs you", got)
        self.assertIn("No answer from the desks", got)

    def test_a_tab_switch_drops_the_old_rows_and_keeps_the_strip(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "")
        self.draw()
        self.app.press("tab2")
        shown = "\n".join(self.draw())
        self.assertIn("Needs you", shown)
        self.assertIn("Notes", shown)
        self.assertNotIn("w1 A title", shown)
        self.app.press("tab3")
        self.assertEqual(self.app.tab, "notes")

    def test_passing_a_tab_before_its_list_arrives_keeps_its_selection(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "")
        self.draw()
        self.app.press("tab2")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "build"}, None, "")
        self.draw()
        self.app.press("down")
        self.draw()
        pick = self.app.left.target()
        self.assertEqual(pick, {"desk": "build", "key": "w2"})
        self.app.press("tab1")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "_needs"}, None, "")
        self.draw()
        self.app.press("tab.next")  # to Build, whose list has not arrived yet
        self.app.press("tab.next")  # on to Notes
        self.assertEqual(self.app.tab, "notes")
        self.app.press("tab2")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "build"}, None, "")
        self.draw()
        self.assertEqual(self.app.left.target(), pick)

    def test_a_tab_keeps_a_saved_wheel_position_until_its_rows_or_window_change(self):
        tabs = [{"desk": "_needs", "title": "Needs you", "needs": 0}, {"desk": "build", "title": "Build", "needs": 40}]
        rows = [{"text": f"w{i} A title", "open": {"desk": "build", "key": f"w{i}"}} for i in range(40)]
        view = {"ok": True, "head": "40 need you", "page": "/desks", "tabs": tabs, "active": "build",
                "sections": [{"title": "Build desk", "rows": rows}]}
        self.app.took(None, {**view, "active": "_needs", "sections": []}, None, "")
        self.draw(160, 12)
        self.app.press("tab2")
        self.app.took(None, view, None, "")
        self.draw(160, 12)
        self.app.mouse(65, 5, 5, True)  # the wheel over the list
        self.draw(160, 12)
        saved = self.app.left.top
        self.assertGreater(saved, 0)
        self.assertIsNone(self.app.left.target())  # the wheel left the selection out of view
        self.app.press("tab1")
        self.app.took(None, {**view, "active": "_needs", "sections": []}, None, "")
        self.draw(160, 12)
        self.app.press("tab2")
        self.app.took(None, view, None, "")
        self.draw(160, 12)
        self.assertEqual((self.app.left.top, self.app.left.target()), (saved, None))
        self.app.press("tab1")
        self.app.took(None, {**view, "active": "_needs", "sections": []}, None, "")
        self.draw(160, 12)
        self.app.press("tab2")
        changed = {**view, "sections": [{"title": "New", "rows": [{"text": "w9x", "open": {"desk": "build", "key": "w9x"}}]}, *view["sections"]]}
        self.app.took(None, changed, None, "")
        self.draw(160, 12)
        self.assertEqual(self.app.left.target(), {"desk": "build", "key": "w0"})

    def test_a_small_screen_trims_a_note_before_an_open_editor_and_its_separator(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "")
        self.app.box = Editor({"act": "reply", "title": "Your reply", "hint": "", "max": 100, "desk": "build", "key": "w1"}, "my draft words")
        self.app.press("quit")
        got = self.draw(32, 10)
        self.assertIn("my draft words", "\n".join(got))
        self.assertIn("Not quit", "\n".join(got))

    def test_a_tab_keeps_the_open_cards_place(self):
        self.app.took(None, {**LIST, "tabs": TABS}, None, "")
        self.draw()
        self.app.press("enter")
        self.app.took(("build", "w1"), LIST, CARD, "")
        self.draw(80, 12)
        self.app.press("pgdn")
        self.draw(80, 12)
        top = self.app.right.top
        self.assertGreater(top, 0)
        self.app.press("tab2")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "build"}, None, "")
        self.draw(80, 12)
        self.app.press("tab1")
        self.app.took(None, {**LIST, "tabs": TABS, "active": "_needs"}, None, "")
        self.draw(80, 12)
        self.assertEqual((self.app.tab, self.app.right.top), ("_needs", top))

    def test_q_quits(self):
        self.app.typed(keys("q")[0])
        self.assertTrue(self.app.done)

    def test_question_mark_opens_help_and_esc_closes_it(self):
        self.app.typed(keys("?")[0])
        self.assertTrue(self.app.help_open)
        shown = "\n".join(self.draw())
        self.assertIn("Next desk tab", shown)
        self.assertIn("Quit the terminal view", shown)
        self.app.press("back")
        self.assertFalse(self.app.help_open)

    def test_help_wraps_and_scrolls_to_show_every_instruction_at_a_narrow_width(self):
        self.app.typed(keys("?")[0])
        seen = []
        for _ in range(20):
            seen.append("\n".join(self.draw(32, 12)))
            if not self.app.help_pane.more():
                break
            self.app.press("pgdn")
        text = " ".join(" ".join(seen).split())
        self.assertIn("refused while your words are unsent", text)
        self.assertNotIn("refused while …", text)

    def test_every_size_is_filled_and_never_passed(self):
        for reading in (False, True):
            for cols, rows in ((32, 22), (41, 21), (80, 24), (160, 50), (10, 4), (3, 1)):
                got = self.draw(cols, rows)
                self.assertEqual(len(got), rows, (cols, rows))
                for x in got:
                    self.assertLessEqual(cells(x), cols, x)
                    self.assertEqual(clean(x), x)
            self.open()
        self.assertNotIn("\x1b[2J", "".join(self.app.draw(80, 24)))

    def test_narrow_stacks_and_wide_stands_side_by_side(self):
        self.assertFalse(any("x x x" in x for x in self.draw()))
        self.open()
        self.assertFalse(any("Build desk" in x for x in self.draw()))
        wide = self.draw(160, 50)
        self.assertTrue(any("Build desk" in x for x in wide) and any("x x x" in x for x in wide))
        self.app.press("back")
        self.assertTrue(any("Build desk" in x for x in self.draw()))

    def test_wide_shows_the_selected_card_and_opening_it_does_not_lose_the_selection(self):
        self.draw(160, 50)
        self.assertEqual(self.app.open, ("build", "w1"))
        self.app.press("down")
        self.draw(160, 50)
        self.assertEqual(self.app.open, ("build", "w2"))
        self.app.took(None, {**LIST, "sections": [{"title": "New", "rows": [card("w0")]}, *LIST["sections"]]}, None, "")
        self.draw(160, 50)
        self.assertEqual(self.app.open, ("build", "w2"))

    def test_a_fold_is_shut_until_it_is_opened(self):
        self.assertEqual([x["text"] for x in lines({"sections": [{"title": "History", "fold": True, "rows": [{"text": "x"}]}]}, 40)], ["▸ History"])

    def test_keys_open_folds_links_sessions_and_the_page(self):
        self.draw()
        for k in ("down", "down", "enter"):
            self.app.press(k)
        self.assertTrue(any("w3 Later" in x for x in self.draw()))
        self.app.press("next")
        self.assertEqual(self.app.open, ("build", "w1"))
        self.app.took(("build", "w1"), LIST, CARD, "")
        self.draw()
        self.app.press("browser")
        for _ in range(2):
            for _ in range(12):
                if self.app.right.target():
                    break
                self.app.press("down")
                self.draw()
            self.app.press("enter")
            self.draw()
            self.app.press("down")
            self.draw()
        self.assertEqual(self.did, [("page", "/desks?link=build.w1"), ("url", "https://x.y/1"), ("page", "/desks?link=build.w1")])

    def test_a_lost_worker_shows_a_line_and_keeps_what_was_read(self):
        self.app.took(None, None, None, "no local daemon is running")
        got = self.draw()
        self.assertEqual(got[:2], ["2 need you", "No answer from the desks, trying again: no local daemon is running"])
        self.assertTrue(any("w1 A title" in x for x in got))
        self.app.took(None, LIST, None, "")
        self.assertNotIn("No answer", "".join(self.draw()))

    def test_a_card_left_is_shown_from_its_top(self):
        self.draw(80, 12)
        self.open()
        self.draw(80, 12)
        self.app.press("pgdn")
        self.draw(80, 12)
        self.assertGreater(self.app.right.top, 0)
        self.app.press("back")
        self.draw(160, 8)
        self.assertEqual(self.app.right.top, 0)

    def test_keys_in_one_read_are_told_apart(self):
        self.assertEqual(keys("\x1b[B\x1bOA\x1b[1;5Zjq\x03\r"), (["\x1b[B", "\x1bOA", "\x1b[1;5Z", "j", "q", "\x03", "\r"], ""))
        self.assertEqual(keys("j\x1b[<0;12;3M\x1b[<0;12;3m\x1b[<65;1;1Mk"), (["j", (0, 11, 2, True), (0, 11, 2, False), (65, 0, 0, True), "k"], ""))
        for whole, want in (("\x1b[<0;12;3M", (0, 11, 2, True)), ("\x1b[200~a\ry\x1b[Bn\x1b[201~", ("paste", "a\ry\x1b[Bn")), ("\x1b[6~", "\x1b[6~"), ("\x1bOA", "\x1bOA")):
            for cut in range(1, len(whole)):
                got, rest = keys("j" + whole[:cut])
                self.assertEqual((got, keys(rest + whole[cut:])), (["j"], ([want], "")), (whole, cut))
        for whole, body in (("\x1b[200~a\x1b[200~b\x1b[201~", "a\x1b[200~b"), ("\x1b[200~1\x1b[201~\x1b[200~a\x1b[200~\x1b[201~", "a\x1b[200~")):
            for cut in range(1, len(whole)):  # what is pasted may hold the start of a paste: no letter of it is a key
                got, rest = keys(whole[:cut])
                self.assertEqual((got + keys(rest + whole[cut:])[0])[-1:], [("paste", body)], (whole, cut))
                self.assertFalse([x for x in got if x[0] != "paste"], (whole, cut))

    def test_an_esc_alone_is_the_key_once_nothing_follows(self):
        self.assertEqual(keys("j\x1b"), (["j"], "\x1b"))
        self.assertEqual(keys("\x1b", over=True), (["\x1b"], ""))
        self.assertEqual(keys("\x1b[200~cut off", over=True), ([("paste", "cut off")], ""))
        self.assertEqual(keys("\x1b[<0;1", over=True), ([], ""))

    def at(self, text, cols=80, rows=24, start=0):
        """The cell where a text stands on the screen."""
        for y, x in enumerate(self.draw(cols, rows)):
            if text in x[start:]:
                return cells(x[:x.index(text, start)]), y
        self.fail(f"{text} is not shown")

    def click(self, text, cols=80, rows=24, start=0):
        x, y = self.at(text, cols, rows, start)
        self.app.mouse(0, x, y, True)
        self.app.mouse(0, x, y, False)
        return self.draw(cols, rows)

    def test_a_click_does_what_enter_does_there(self):
        for cols in (80, 160):
            with self.subTest(cols):
                self.setUp()
                self.click("w2 ", cols)
                self.assertEqual((self.app.open, self.app.reading), (("build", "w2"), True))
                self.click("Esc back", cols)
                self.assertFalse(self.app.reading)
                self.click("Merge it?", cols)  # what it asks belongs to the item
                self.assertEqual((self.app.open, self.app.reading), (("build", "w1"), True))
                self.app.took(("build", "w1"), LIST, CARD, "")
                right = 65 if cols == 160 else 0
                for text in ("https://x.y/1", "[ Merge ]", "now", "w1: plan", "b browser"):
                    self.click(text, cols, start=right * (text != "b browser"))
                self.assertEqual(self.did, [("url", "https://x.y/1"), ("page", "/desks?link=build.w1"), ("page", "/desks?link=build.w1"),
                                            ("session", "abc", "work"), ("page", "/desks?link=build.w1")])
                self.click("Back to the list" if cols == 80 else "Desks", cols)
                self.assertFalse(self.app.reading)
                self.assertIn("w3 Later", "\n".join(self.click("Parked", cols)))
                self.assertNotIn("w3 Later", "\n".join(self.click("Parked", cols)))

    def test_each_piece_of_a_wrapped_address_links_to_the_whole(self):
        url = "http://127.0.0.1:8080/plugins/agent-of-empires.desks/desks?link=build.w1"
        for cols in (40, 80, 200):
            with self.subTest(cols):
                self.app.note = f"No browser here. Click the address, or copy it: {url}"
                rows = self.app.draw(cols, 24)
                got = re.findall(r"\x1b]8;;([^\x1b]+)\x1b\\(.*?)\x1b]8;;\x1b\\", "\n".join(rows))
                self.assertEqual(({to for to, _ in got}, "".join(text for _, text in got)), ({url}, url))
                self.assertEqual(len(got), {40: 2, 80: 1, 200: 1}[cols])
        self.app.note = "Opened nothing"
        self.assertNotIn("\x1b]8", "".join(self.app.draw(40, 24)))

    def test_empty_space_on_a_side_moves_the_keys_there(self):
        self.draw(160, 50)
        for x, reading in ((100, True), (5, False)):
            self.app.mouse(0, x, 40, True)
            self.app.mouse(0, x, 40, False)
            self.assertEqual((self.app.reading, self.did), (reading, []))

    def test_only_a_left_press_and_release_on_the_same_thing_is_a_click(self):
        x, y = self.at("w1 A title")
        for events in ([(0, x, y, True), (0, x + 5, y, False)], [(0, x, y, False)], [(2, x, y, True), (2, x, y, False)],
                       [(0, x, 0, True), (0, x, 0, False)], [(0, 500, 500, True), (0, 500, 500, False)]):
            for e in events:
                self.app.mouse(*e)
            self.assertFalse(self.app.reading, events)
        self.app.mouse(0, x, y, True)
        self.app.took(None, {**LIST, "sections": [{"title": "Build desk", "rows": [card("w0"), *LIST["sections"][0]["rows"]]}]}, None, "")
        self.draw()
        self.app.mouse(0, x, y, False)  # w0 stands there now
        self.assertFalse(self.app.reading)

    def test_the_wheel_scrolls_the_side_under_the_pointer_and_clicks_land_after_it(self):
        self.draw(160, 10)
        self.app.took(("build", "w1"), LIST, CARD, "")
        self.draw(160, 10)
        self.app.mouse(65, 100, 5, True)
        self.draw(160, 10)
        self.assertEqual((self.app.left.top, self.app.right.top, self.app.reading), (0, 3, False))
        self.app.mouse(65, 100, 5, True)
        self.click("https://x.y/1", 160, 10)
        self.assertEqual(self.did, [("url", "https://x.y/1")])

    def move(self, x, y, button=35):
        """Whether the screen has to be drawn again."""
        return self.app.typed(keys(f"\x1b[<{button};{x + 1};{y + 1}M")[0])

    def lit(self, how="soft", cols=80):
        """The text with that ground: nothing else has it."""
        self.app.style = {**PLAIN, "soft": "48;5;1", "fill": "48;5;2"}
        code = {"soft": "48;5;1", "fill": "48;5;2"}[how]
        got = ("".join(re.findall(rf"\x1b\[(?:[0-9;]*;)?{code}m([^\x1b]*)", x)).strip() for x in self.app.draw(cols, 24))
        return [x for x in got if x]

    def test_what_a_click_would_open_or_press_is_lit_under_the_mouse(self):
        for cols in (80, 160):
            with self.subTest(cols):
                self.setUp()
                x, y = self.at("w2 ", cols)
                self.move(x, y)
                (name, sub), filled = self.lit(cols=cols), self.lit("fill", cols)
                self.assertTrue(name.startswith("w2 ") and sub == "Merge it?" and filled[0].endswith("w1 A title"), (name, sub, filled))
                self.move(x, y + 1)  # what it asks belongs to it
                self.assertEqual(self.lit(cols=cols), [name, sub])
                self.move(*self.at("Parked", cols))
                self.assertEqual([" ".join(x.split()) for x in self.lit(cols=cols)], ["▸ Parked 1"])
                self.open()
                self.move(*self.at("[ Merge ]", cols, start=65 if cols == 160 else 0))
                self.assertEqual(self.lit(cols=cols), ["[ Merge ]", "now"])
                self.move(*self.at("Esc back", cols))
                self.assertEqual(self.lit(cols=cols), ["Esc back"])
                for text in ("x x x", "2 need you", "↑↓ move"):
                    self.move(*self.at(text, cols, start=65 if cols == 160 and "x" in text else 0))
                    self.assertEqual(self.lit(cols=cols), [], text)
                    if cols == 160:  # the other side's name leads there, this one's nowhere
                        for reading, name, want in ((True, " Desks ", True), (True, " Card ", False), (False, " Desks ", False), (False, " Card ", True)):
                            self.app.reading = reading
                            self.move(*self.at(name, cols))
                            self.assertEqual([x.strip("━─ ") for x in self.lit(cols=cols)], [name.strip()] * want, (reading, name))
                        self.app.reading = True
        self.draw()
        self.move(*self.at("Back to the list"))
        self.assertEqual([x.strip("━ ") for x in self.lit()], ["‹ Back to the list"])  # not the key that does the same

    def test_it_is_filled_while_the_button_is_down_on_it(self):
        x, y = self.at("w2 ")
        self.move(x, y)
        self.assertEqual(len(self.lit("fill")), 2)  # the selected one
        self.app.mouse(0, x, y, True)
        self.assertEqual((len(self.lit("fill")), self.lit()), (4, []))
        x, y = self.at("Parked")
        self.move(x, y, 32)  # dragged away: letting go there does nothing
        self.assertEqual((len(self.lit("fill")), self.lit()), (2, []))
        self.app.mouse(0, x, y, False)
        self.assertFalse(self.app.reading)
        x, y = self.at("↓ more" if self.app.left.more() else "a ask")
        self.move(x, y)
        self.app.mouse(0, x, y, True)
        self.assertIn("a ask", self.lit("fill"))

    def test_the_light_goes_with_a_key_and_with_a_mouse_that_never_moves(self):
        x, y = self.at("w2 ")
        self.move(x, y)
        self.assertTrue(self.lit())
        self.app.typed(["z"])
        self.assertEqual(self.lit(), [])
        self.click("Parked")  # a finger on the dashboard: a press from nowhere
        self.assertIsNone(self.app.lit)
        self.move(*self.at("Parked"))
        self.click("Parked")
        self.assertIsNotNone(self.app.lit)  # a mouse is still there
        self.app.took(None, {**LIST, "sections": [{"title": "New", "rows": [{"text": f"{i}"} for i in range(20)]}]}, None, "")
        self.draw()
        self.assertIsNone(self.app.lit)  # other rows came under it

    def test_only_another_thing_under_the_mouse_is_worth_a_new_screen(self):
        x, y = self.at("w2 ")
        self.assertTrue(self.move(x, y))
        self.draw()
        self.assertEqual([self.move(x + i, y + i % 2) for i in range(40)], [False] * 40)
        self.assertTrue(self.move(x, y - 1))
        self.draw()
        self.assertFalse(self.move(x, y - 2))

    def test_the_whole_selected_thing_is_filled_and_keeps_an_edge_when_the_keys_leave(self):
        def marked(how):
            return [SGR.sub("", x) for x in self.app.draw(160, 50) if x.startswith(how)]
        self.app.style = look(THEME)
        fill, edge = f"\x1b[{self.app.style['fill']}m", f"\x1b[{self.app.style['rule']}m▌"
        self.assertEqual([("A title" in x, "Merge it?" in x) for x in marked(fill)], [(True, False), (False, True)])
        self.assertEqual(marked(edge), [])
        self.open()
        self.assertEqual(marked(fill), [])
        self.assertEqual([x[:13].rstrip() for x in marked(edge)], ["▌ w1 A title", "▌     Merge i"])

    def test_a_smaller_window_keeps_the_selection_in_view_and_the_wheel_need_not(self):
        pane, new = Pane(), lines({"sections": [{"rows": [card(f"w{i}") for i in range(20)]}]}, 40)
        pane.show(new, 40)
        pane.cur = 30
        pane.show(new, 10)
        self.assertEqual(pane.target(), {"desk": "build", "key": "w15"})
        pane.scroll(-20)
        pane.show(new, 10)
        self.assertEqual((pane.top, pane.target()), (2, None))

    def test_a_card_scrolls_where_nothing_is_near(self):
        pane = Pane(3)
        pane.show(lines({"sections": [{"rows": [{"text": str(i)} for i in range(40)] + [{"text": "u", "open": {"url": "u"}}]}]}, 20), 10)
        pane.move(1)
        self.assertEqual((pane.top, pane.target()), (1, None))
        for _ in range(40):
            pane.move(1)
        self.assertEqual(pane.target(), {"url": "u"})


class Select(unittest.TestCase):
    """Text dragged over with the mouse."""
    WORDS = "The fix is committed on build/w1-theme and it waits for a word from you before it goes to the remote"
    URL = "https://example.com/" + "a-long-path/" * 12
    CARD = {"ok": True, "head": "1 needs you", "sections": [{"rows": [
        {"text": WORDS}, {"text": "• one", "indent": 2}, {"text": "• two 日本語", "indent": 4}, {"text": "[ Merge ]", "open": {"url": "https://x.y/1"}}, {"text": URL}]}]}

    def setUp(self):
        self.now, self.copied, self.did = 0.0, [], []
        self.app = App({"copy": lambda text: self.copied.append(text) or "Copied.", "url": lambda u: self.did.append(u) or ""}, clock=lambda: self.now)
        self.app.took(None, LIST, None, "")
        self.draw()
        self.app.took(("build", "w1"), LIST, self.CARD, "")

    def draw(self, cols=110, rows=24):
        return [SGR.sub("", x) for x in self.app.draw(cols, rows)]

    def at(self, text, last=False):
        y, x = [(y, x) for y, x in enumerate(self.draw()) if text in x][-1]
        return cells(x[:x.rindex(text) + (len(text) - 1) * last]), y

    def drag(self, a, b, *between):
        self.app.mouse(0, *a, True)
        for x in (*between, b):
            self.app.mouse(32, *x, True)
            self.draw()
        self.app.mouse(0, *b, False)
        self.draw()

    def marked(self):
        self.app.style = {**PLAIN, "mark": "48;5;9"}
        return ["".join(re.findall(r"\x1b\[48;5;9m([^\x1b]*)", x)) for x in self.app.draw(110, 24) if "\x1b[48;5;9m" in x]

    def test_a_drag_copies_the_paragraph_as_it_was_before_it_was_wrapped(self):
        first, last = self.at("The fix"), self.at("the remote", True)
        self.assertGreater(last[1], first[1])
        for a, b in ((first, last), (last, first)):
            self.drag(a, b)
            self.assertEqual((self.copied.pop(), self.app.note, self.did), (self.WORDS, "Copied.", []))
            self.assertEqual(" ".join(self.marked()), self.WORDS)  # nothing of the list or the frame
        self.drag(self.at("• one"), self.at("two 日本語", True))
        x, y = self.at("two 日")
        self.drag((x + 6, y), (x + 7, y), (80, 20))  # a wide character from either of its cells
        self.drag(self.at(self.URL[:12]), (109, self.at("[ Merge ]")[1] + 6))
        self.assertEqual(self.copied, ["• one\n  • two 日本語", "本", self.URL])

    def test_it_stays_on_the_side_where_it_began_and_the_list_is_copied_without_its_blanks(self):
        self.drag(self.at("Build desk"), (90, self.at("w1 A title")[1]))
        self.assertEqual(self.copied, ["Build desk 2 need you\nw1 A title"])

    def test_the_next_click_or_key_ends_it_and_does_its_own(self):
        for end, reading in ((lambda: self.app.typed(["\r"]), True), (lambda: [self.app.mouse(0, *self.at("w2 "), p) for p in (True, False)], True)):
            self.app.leave()
            self.drag(self.at("Build desk"), self.at("2 need you", True))
            self.draw()
            self.assertTrue(self.marked())
            end()
            self.assertEqual((self.marked(), self.app.reading, len(self.copied)), ([], reading, 1))
            self.copied.clear()

    def test_a_shaky_click_is_a_click_and_a_drag_back_to_its_start_is_none(self):
        x, y = self.at("Merge ]")
        self.drag((x, y), (x + 1, y))
        self.assertEqual((self.did, self.copied), (["https://x.y/1"], []))
        self.drag((x, y), (x, y), (x + 2, y))
        self.assertEqual((self.did, self.copied), (["https://x.y/1"], ["M"]))

    def test_a_drag_past_the_edge_scrolls_while_the_mouse_rests(self):
        self.app.took(("build", "w1"), LIST, {"ok": True, "sections": [{"rows": [{"text": f"row {i}"} for i in range(60)]}]}, "")
        self.draw()
        start = self.at("row 0")
        self.app.mouse(0, *start, True)
        self.app.note = "Copied."
        self.app.mouse(32, start[0], 23, True)
        self.assertEqual(self.app.note, "")  # the last copy's
        top = self.app.right.top
        self.assertFalse(self.app.pull())
        for _ in range(100):
            self.now += PULL
            self.app.pull()
        self.assertGreater(self.app.right.top, top)
        self.app.mouse(0, start[0], 23, False)
        self.assertEqual(self.copied, ["\n".join(f"row {i}" for i in range(60))])
        self.assertFalse(self.app.pulls())

    def test_a_fresh_look_changes_nothing_under_a_drag_and_ends_the_light_on_other_text(self):
        a, b = self.at("The fix"), self.at("the remote", True)
        other = {"ok": True, "sections": [{"rows": [{"text": "Something else"}]}]}
        self.app.mouse(0, *a, True)
        self.app.mouse(32, *b, True)
        self.app.took(("build", "w1"), LIST, other, "")
        self.draw()
        self.app.mouse(0, *b, False)
        self.assertEqual(self.copied, [self.WORDS])
        self.assertEqual(self.marked(), [])

    def test_two_clicks_take_the_word_and_three_the_paragraph(self):
        at = self.at("build/w1")
        for _ in range(3):
            self.now += 0.1
            for pressed in (True, False):
                self.app.mouse(0, *at, pressed)
            self.draw()
        self.assertEqual(self.copied, ["build/w1-theme", self.WORDS])

    def test_in_a_field_and_in_the_confirm(self):
        self.app.box = Editor({"act": "ask", "title": "Ask", "max": 1000, "desk": "build"}, "first words\n" + self.WORDS)
        self.drag(self.at("words"), self.at("from", True))
        self.assertEqual(self.copied.pop(), "words\n" + self.WORDS[:self.WORDS.index("from") + 4])
        self.assertTrue(self.marked())
        self.app.draft(self.app.box.do).question = self.WORDS
        self.app.confirm(self.app.box.do)
        self.drag(self.at("The fix", False), self.at("The fix", True))
        self.assertEqual(self.copied, ["The fix"])


class Theme(unittest.TestCase):
    def test_a_theme_colours_the_screen_and_its_ground(self):
        got = look(THEME)
        self.assertEqual((got["fill"], got["base"]), ("1;38;2;0;0;0;48;2;245;158;11", "38;2;229;229;229;48;2;31;31;31"))
        self.assertIn(";38;2;255;255;255;", look({**THEME, "accent": "#000080"})["fill"])
        self.assertEqual(look(THEME, True)["fill"], "1;38;5;16;48;5;214")
        self.assertEqual(painted(["a\x1b[1mb\x1b[0mc"], got), [f"\x1b[0;{got['base']}ma\x1b[1mb\x1b[0;{got['base']}mc"])
        self.assertEqual(painted(["a"], PLAIN), ["\x1b[0ma"])
        self.assertEqual([look(THEME, few)["soft"] for few in (False, True)], ["38;2;229;229;229;48;2;51;51;51", "38;5;254;48;5;239"])
        self.assertEqual([nearest(c) for c in ((0, 0, 0), (255, 255, 255), (31, 31, 31))], [16, 231, 234])

    def test_the_selected_words_can_be_read_on_any_accent(self):
        for c in ((r, g, b) for r in range(0, 256, 51) for g in range(0, 256, 51) for b in range(0, 256, 51)):
            self.assertGreater(max(contrast(c, (0, 0, 0)), contrast(c, (255, 255, 255))), 4.5)

    def test_without_a_whole_theme_the_terminal_s_own_colours_stay(self):
        for theme in ({}, {**THEME, "accent": "\x1b[2J"}, {**THEME, "text": 3}, {k: v for k, v in THEME.items() if k != "error"}):
            self.assertIs(look(theme), PLAIN)


class Aoe(unittest.TestCase):
    def test_the_theme_is_read_and_nothing_is_added_to_the_maintainer_s(self):
        asked = []

        def run(*argv):
            asked.append(argv[1:])
            if argv[2] == "explain":
                return {"theme.name": 'theme.name = "light"\n  source: user', "theme.color_mode": 'theme.color_mode = "palette"'}[argv[3]]
            Path(argv[5]).write_text('accent = "#c96442"\n')
        with mock.patch.object(aoe, "run", run):
            self.assertEqual(aoe.theme(), ({"accent": "#c96442"}, True))
        self.assertEqual(asked[1][:4], ("theme", "export", "light", "-o"))
        self.assertFalse(Path(asked[1][4]).exists())
        for out in ("", 'theme.name = ""'):  # no file comes of it
            self.ran(out=out)
            self.assertEqual(aoe.theme(), ({}, False))
        self.ran(2, err="unknown command")
        self.assertEqual(aoe.theme(), ({}, False))

    def test_a_copy_goes_to_the_terminal_and_only_where_something_passes_it_on(self):
        sent = f"\x1b]52;c;{base64.b64encode('日本 x'.encode()).decode()}\x07"
        for out, says in (("1 0 on", "Copied."), ("1 0 external", "Copied."), ("0 1 on", "Copied."), ("", "Copied."),  # aoe's preview, a terminal, a tmux that does not say
                          ("0 0 on", "Not copied: aoe"), ("1 1 off", "Not copied: tmux")):  # pinned Live Send; tmux's clipboard off
            with self.subTest(out), mock.patch.dict(os.environ, TMUX_PANE="%1"), contextlib.redirect_stdout(io.StringIO()) as wrote:
                self.ran(out=out)
                note = aoe.copy("日本 x")
                self.assertTrue(note.startswith(says), note)
                self.assertEqual(wrote.getvalue(), sent if says == "Copied." else "")

    def test_with_tmux_s_default_the_terminal_used_last_gets_the_copy_from_tmux_itself(self):
        for clients, fails, want in (("7 /dev/pts/3\n12 /dev/pts/4\n9 /dev/pts/5\n", False, "Copied."), ("7 /dev/pts/4\n", True, "Not copied: tmux"), ("", False, "Not copied: tmux")):
            loads = []

            def run(*argv, text=None):
                if argv[1] == "load-buffer":
                    loads.append((argv[2:], text))
                    if fails:  # a tmux before 3.2
                        raise aoe.Failed("unknown flag -w")
                return clients if argv[1] == "list-clients" else "1 2 external"
            with self.subTest(clients), mock.patch.dict(os.environ, TMUX_PANE="%1"), mock.patch.object(aoe, "run", run), contextlib.redirect_stdout(io.StringIO()) as wrote:
                self.assertTrue(aoe.copy("日本 x").startswith(want))
                self.assertEqual((loads, wrote.getvalue()), ([(("-w", "-t", "/dev/pts/4", "-"), "日本 x")] if clients else [], ""))

    def ran(self, code=0, out="", err=""):
        p = mock.patch.object(aoe.subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, err))
        self.addCleanup(p.stop)
        return p.start()

    def test_no_access_token_is_returned(self):
        self.ran(out="https://u:p@desk.example:8443/base/?token=SECRET&x=1#t\n")
        self.assertEqual(aoe.page_url("/desks?link=build.w1"), "https://desk.example:8443/base/desks?link=build.w1")
        for out in ("", "\n", "http://[\n", "file:///x\n"):
            self.ran(out=out)
            with self.assertRaises(aoe.Failed):
                aoe.page_url("/desks")
        self.ran(1, err="\x1b[31mError: no reply from http://h:1/api?token=SECRET now\nmore")
        with self.assertRaises(aoe.Failed) as e:
            aoe.view()
        self.assertEqual(str(e.exception), "no reply from http://h:1/api now")

    def test_a_look_never_starts_the_daemon(self):
        run = self.ran(out=json.dumps(LIST))
        self.assertEqual(aoe.view("build", "w1"), LIST)
        self.assertEqual(run.call_args.kwargs["env"]["AOE_NO_AUTOSTART"], "1")

    def test_only_web_addresses_reach_the_browser(self):
        seen = {k: v for k, v in os.environ.items() if k not in ("TMUX_PANE", "SSH_CONNECTION", "SSH_TTY")}
        with mock.patch.object(aoe.subprocess, "Popen") as popen, mock.patch.object(aoe.shutil, "which", return_value="/bin/x"), \
                mock.patch.object(aoe.sys, "platform", "linux"), mock.patch.dict(os.environ, {**seen, "DISPLAY": ":0"}, clear=True):
            for u in ("javascript:alert(1)", "file:///etc/passwd", "-a", "https://x.y/a b", "https://x.y\n"):
                aoe.browse(u)
            popen.assert_not_called()
            aoe.browse("https://x.y/a")
            self.assertEqual(popen.call_args.args[0][1], "https://x.y/a")

    def test_a_mac_over_ssh_shows_the_address_instead(self):
        with mock.patch.object(aoe.subprocess, "Popen") as popen, mock.patch.object(aoe.shutil, "which", return_value="/bin/x"), \
                mock.patch.object(aoe.sys, "platform", "darwin"), mock.patch.object(aoe, "run") as run, \
                mock.patch.dict(os.environ, {"TMUX_PANE": "%1", "SSH_CONNECTION": "from its start"}):
            run.return_value = "SSH_CONNECTION=10.0.0.1 22 10.0.0.2 22\n"
            self.assertIn("No browser here", aoe.browse("https://x.y/a"))
            popen.assert_not_called()
            run.return_value = "-SSH_CONNECTION\n"  # attached since on the Mac itself
            self.assertEqual(aoe.browse("https://x.y/a"), "Opened https://x.y/a")

    def test_a_session_opens_only_from_full_screen(self):
        with mock.patch.dict(os.environ, {"TMUX_PANE": "%1"}), mock.patch.object(aoe, "run") as run:
            run.side_effect = lambda *a: "0\n" if "display-message" in a else ""
            self.assertIn("Tab for full screen", aoe.attach("abcdef123456"))
            run.side_effect = lambda *a: "1\n" if "display-message" in a else "aoe_plan_abcdef12\naoe_other_99999999\n" if "list-sessions" in a else ""
            self.assertEqual(aoe.attach("abcdef123456", "work"), "")
            self.assertEqual([c.args for c in run.call_args_list[-2:]],
                             [("tmux", "set-window-option", "-t", "=aoe_plan_abcdef12:", "window-size", "latest"),
                              (os.environ.get("AOE_BIN") or "aoe", "-p", "work", "session", "attach", "abcdef123456")])

    def test_a_structured_session_opens_with_acp_attach_and_any_other_refusal_stays(self):
        refused = aoe.Failed("structured view sessions are managed by `aoe serve`; cannot `aoe session attach`")

        def calls(error):
            def fake(*a):
                if "display-message" in a:
                    return "1\n"
                if "session" in a and "attach" in a and error:
                    raise error
                return ""
            with mock.patch.dict(os.environ, {"TMUX_PANE": "%1"}), mock.patch.object(aoe, "run", side_effect=fake) as run:
                try:
                    out = aoe.attach("abcdef123456", "work")
                except aoe.Failed as e:
                    out = e
                opened.extend(c.args for c in run.call_args_list if "new-window" in c.args)
                return out, [c.args[1:] for c in run.call_args_list if c.args[0] != "tmux"]
        opened = []
        out, seen = calls(refused)
        self.assertEqual((out, seen), ("", [("-p", "work", "session", "attach", "abcdef123456")]))  # then a tmux window, below
        (window,) = opened
        self.assertEqual(window[:4], ("tmux", "new-window", "-n", "acp-abcdef12"))
        self.assertEqual(shlex.split(window[4]), [os.environ.get("AOE_BIN") or "aoe", "-p", "work", "acp", "attach", "abcdef123456"])
        out, seen = calls(aoe.Failed("session not found"))
        self.assertEqual((str(out), seen), ("session not found", [("-p", "work", "session", "attach", "abcdef123456")]))


class Whisper(unittest.TestCase):
    """What the worker is told with nobody waiting for it."""

    def test_the_latest_of_each_is_said_again_until_it_is_taken(self):
        lost, taken, gone = ({"method": "focus", "desk": d, "key": k} for d, k in (("a", "w1"), ("a", "w2"), ("b", "w3")))
        folds = [{"method": "folds.set", "desk": "a", "folded": {g: True}} for g in ("queued", "done")]
        said, heard, feed = queue.SimpleQueue(), [], Feed(lambda: None)

        def act(p):
            heard.append(p)
            said.put(p)
            if p is lost or p is folds[0] and heard.count(p) < 3:
                raise aoe.Failed("no answer")
            return "That desk is gone." * (p is gone), ""

        def until(p, n):
            while heard.count(p) < n:
                said.get(timeout=20)
        with mock.patch.object(aoe, "act", act), mock.patch("desk_terminal.__main__.EVERY", 0.001):
            threading.Thread(target=feed.whisper, daemon=True).start()
            for p in (lost, *folds, gone):
                feed.quiet.put(p)
            until(lost, 2)
            feed.quiet.put(taken)
            until(taken, 1)
            before = heard.count(lost)
            until(gone, REFUSALS + 1)
            end = {"method": "focus", "desk": "c", "key": None}
            feed.quiet.put(end)
            until(end, 1)
        self.assertEqual([heard.count(p) for p in (lost, taken, *folds, gone)], [before, 1, 3, 1, REFUSALS + 1])


class Started(unittest.TestCase):
    def test_it_runs_nothing_from_the_folder_it_starts_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin, project = Path(tmp) / "plugin", Path(tmp) / "project"
            plugin.mkdir()
            build_plugin(plugin)
            for name in ("json.py", "desk_terminal/__init__.py", "desk_terminal/__main__.py"):
                (project / name).parent.mkdir(parents=True, exist_ok=True)
                (project / name).write_text("print('PLANTED')")
            for path in ("", "/x:", "."):  # an empty part is the current folder
                got = subprocess.run([plugin / ".aoe-build/bin/desk-terminal"], cwd=project, env={**os.environ, "PYTHONPATH": path},
                                     capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
                self.assertNotIn("PLANTED", got.stdout)
                self.assertIn("needs a terminal", got.stderr)

    def until(self, fd, want):
        out, end = b"", time.monotonic() + 20
        while want not in out:
            self.assertLess(time.monotonic(), end, out)
            if select.select([fd], [], [], 1)[0]:
                out += os.read(fd, 65536)
        return out

    def test_the_manifest_command_finds_the_built_program_and_its_rule_the_count(self):
        (agent,) = tomllib.loads((ROOT / "aoe-plugin.toml").read_text())["agent_integrations"]
        for folder in (".config/agent-of-empires", ".agent-of-empires"):  # Linux, and a Mac
            with self.subTest(folder), tempfile.TemporaryDirectory() as tmp:
                plugin = Path(tmp) / folder / "plugins" / "agent-of-empires.desks"
                plugin.mkdir(parents=True)
                build_plugin(plugin)
                fake = Path(tmp) / "aoe"
                fake.write_text(f"#!/bin/sh\ncat <<'E'\n{json.dumps(LIST)}\nE\n")
                fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
                pid, fd = pty.fork()
                if not pid:
                    os.execve("/bin/sh", ["sh", "-c", agent["command"]], {"HOME": tmp, "PATH": os.environ["PATH"], "AOE_BIN": str(fake),
                                                                        "LANG": "C.UTF-8"})
                termios.tcsetwinsize(fd, (24, 80))
                try:
                    out = self.until(fd, b"w1 A title")
                    self.assertIn(b"\x1b[?1000h\x1b[?1003h\x1b[?1006h", out)
                    for part in (b"\x1b[<35;1;1M", b"\x1b", b"[", b"<35;5", b";6M"):  # on w2: w1 is the selected one
                        os.write(fd, part)
                        time.sleep(0.07)  # longer than an Esc is waited for: a slow line
                    self.until(fd, PLAIN["soft"].encode())
                    os.write(fd, b"\x1b[<0;3;4M\x1b[<32;9;4M\x1b[<0;12;4m")  # w1's title
                    self.until(fd, b"\x1b]52;c;" + base64.b64encode(b"w1 A title") + b"\x07")
                    os.killpg(pid, signal.SIGTERM)
                    self.assertIn(b"\x1b[?1006l\x1b[?1003l\x1b[?1000l", self.until(fd, b"\x1b[?1049l"))  # the terminal is given back, and its mouse
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
                    os.close(fd)
                first = SGR.sub("", out.decode().rsplit("\x1b[H", 1)[1]).split("\r\n")[0]
                self.assertRegex(first, agent["detection"]["pane"][0]["regex"])
        for text, want in (("1 needs you", True), ("12 need you", True), ("Nothing needs you", False), ("  3 need you", False)):
            self.assertEqual(bool(re.search(agent["detection"]["pane"][0]["regex"], text)), want, text)

    def test_a_begun_sequence_is_over_in_time_though_the_desks_are_looked_at_meanwhile(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "aoe"
            fake.write_text(f"#!/bin/sh\ncat <<'E'\n{json.dumps(LIST)}\nE\n")
            fake.chmod(0o755)
            pid, fd = pty.fork()
            if not pid:
                os.execve(sys.executable, [sys.executable, "-c", "import desk_terminal.__main__ as m; m.EVERY, m.PASTED = 0.05, 0.6; m.main()"],
                          {"HOME": tmp, "PATH": os.environ["PATH"], "AOE_BIN": str(fake), "LANG": "C.UTF-8", "PYTHONPATH": str(ROOT)})
            termios.tcsetwinsize(fd, (24, 80))
            try:
                self.until(fd, b"longest first")
                os.write(fd, b"\x1b[1")
                time.sleep(1.5)
                os.write(fd, b"o")  # the end of a sequence, if one is still open
                self.until(fd, b"by desk")
            finally:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
                os.close(fd)


if __name__ == "__main__":
    unittest.main()
