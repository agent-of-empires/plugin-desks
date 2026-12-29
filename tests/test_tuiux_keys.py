"""TUI UX fitness functions, tier 1: keys, hints, help, confirm, reachability, parity, colour.

Each check encodes a property from docs/tui-ux.md and reports violations to the baseline ratchet in
tests/tuiux/baseline.py: no violation outside tests/tuiux/baseline.json is allowed.
"""
import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from desk_core import view as core_view
from desk_core.actions import ACTIONS, ACTION_BY_ID, HELP_ONLY, TAB_NEEDS
from desk_terminal import aoe
from desk_terminal.__main__ import DISPLAY_KEYS, KEYS, App
from desk_terminal.box import Confirm, Editor
from desk_terminal.screen import MIN_COLS, MIN_ROWS, PLAIN, contrast, look, painted
from tests.test_terminal import CARD as CARD_FULL, LIST, SGR, THEME
from tests.tuiux import hosts
from tests.tuiux.baseline import check

ROOT = Path(__file__).resolve().parent.parent


def raw_for(key):
    """The bytes a key hint means, and the press name its binding has (None for move-only hints)."""
    return DISPLAY_KEYS.get(key, key)


def _key_press(key):
    raw = raw_for(key)
    if len(raw) > 1 and raw not in KEYS:
        return None
    return KEYS.get(raw)


class Escape(unittest.TestCase):
    """FF-01 escape: there is always a way out."""

    def test_quit_keys_in_every_context(self):
        found = []
        for name, app in hosts.contexts():
            # q quits wherever it is not text; Ctrl-C quits everywhere.
            hosts.draw(app, 120, 30)
            fresh = hosts.contexts()
            quit_by_q = next(a for n, a in fresh if n == name)
            if name not in ("editor", "palette"):
                quit_by_q.typed(["q"])
                if not quit_by_q.done:
                    found.append(f"{name}: q did not quit")
            quit_by_ctrl_c = next(a for n, a in fresh if n == name)
            if name == "editor":
                quit_by_ctrl_c.box = Editor({"act": "ask", "title": "Ask", "max": 100, "desk": "build"}, "")
            quit_by_ctrl_c.typed(["\x03"])
            if not quit_by_ctrl_c.done:
                found.append(f"{name}: Ctrl-C did not quit")
        check(self, "FF-01 escape", found)

    def test_an_editor_with_words_refuses_ctrl_c_and_says_why(self):
        app = hosts.make_app()
        app.box = Editor({"act": "ask", "title": "Ask", "max": 100, "desk": "build"}, "some words")
        app.typed(["\x03"])
        self.assertFalse(app.done)
        self.assertIn("words", app.note)
        self.assertIn("Esc keeps them", app.note)

    def test_main_restores_the_terminal_on_exit(self):
        calls = []

        class Stdout:
            def isatty(self):
                return True

            def write(self, s):
                calls.append(("write", s))

            def flush(self):
                pass

        class Stdin:
            def isatty(self):
                return True

        def boom(*_):
            raise RuntimeError("stop")

        with mock.patch("desk_terminal.__main__.sys.stdin", Stdin()), \
                mock.patch("desk_terminal.__main__.sys.stdout", Stdout()), \
                mock.patch("desk_terminal.__main__.termios.tcgetattr", lambda fd: ["old"]), \
                mock.patch("desk_terminal.__main__.termios.tcsetattr", lambda fd, when, old: calls.append(("restore", old))), \
                mock.patch("desk_terminal.__main__.tty.setraw", lambda fd: None), \
                mock.patch("desk_terminal.__main__.loop", boom), \
                mock.patch("desk_terminal.__main__.os.execv", lambda *a: None):
            with self.assertRaises(RuntimeError):
                __import__("desk_terminal.__main__", fromlist=["main"]).main()
        self.assertIn(("restore", ["old"]), calls)
        self.assertTrue(any(kind == "write" and "\x1b[?1049l" in text for kind, text in calls))


class Hints(unittest.TestCase):
    """FF-02 hints-complete and FF-03 hints-true."""

    SIZES = [(cols, rows) for cols in (40, 48, 60, 80, 100, 120, 160, 200)
             for rows in (10, 12, 16, 24, 60)]

    def test_bar_never_drops_a_hint_without_a_marker(self):
        found = []
        for name in ("list", "card", "confirm", "editor", "help", "palette"):
            for cols, rows in self.SIZES:
                app = dict(hosts.contexts())[name]
                hosts.draw(app, cols, rows)
                hints = app.hints()
                bar = hosts.bar(app, cols, rows)
                missing = [f"{k} {w}" for k, w, _ in hints if f"{k} {w}" not in bar]
                if missing and "… ?" not in bar:
                    found.append(f"{name}@{cols}x{rows}: dropped {len(missing)} hint(s) with no marker")
        check(self, "FF-02 hints-complete", found)

    def test_every_hint_is_a_real_binding_and_every_binding_is_hinted_or_listed(self):
        found = []
        for name, app in hosts.contexts():
            hosts.draw(app, 120, 30)
            for key, word, press in app.hints():
                if press is None:
                    continue
                if name == "editor":
                    continue  # editor keys are text keys; FF-04/help list them
                got = _key_press(key)
                if got != press:
                    found.append(f"{name}: hint '{key} {word}' shows press {press!r} but its key runs {got!r}")
        # every bound press name is hinted in at least one context or in HELP_ONLY with a reason
        hinted = set()
        for name, app in hosts.contexts():
            hosts.draw(app, 120, 30)
            for key, word, press in app.hints():
                if press:
                    hinted.add(press)
        bound = set(KEYS.values())
        for press in sorted(bound):
            if press not in hinted and press not in HELP_ONLY:
                found.append(f"binding {press!r} is neither hinted nor in HELP_ONLY")
        for key, reason in HELP_ONLY.items():
            if not reason.strip():
                found.append(f"HELP_ONLY {key!r} has no reason sentence")
        check(self, "FF-03 hints-true", found)


class Help(unittest.TestCase):
    """FF-04 help: ? teaches from anywhere, and Esc returns to the same state."""

    def test_help_opens_and_closes_without_losing_state(self):
        found = []
        for name, app in hosts.contexts():
            if name in ("editor", "help", "palette"):
                continue
            hosts.draw(app, 120, 30)
            before = (app.open, app.reading, app.left.cur, app.left.top, app.box)
            app.typed(["?"])
            if not app.help_open:
                found.append(f"{name}: ? did not open help")
                continue
            drawn = "\n".join(hosts.draw(app, 120, 30))
            if "Everywhere" not in drawn or "Quit the terminal view" not in drawn:
                found.append(f"{name}: help does not list the shared action table")
            app.typed(["\x1b"])
            if app.help_open:
                found.append(f"{name}: Esc did not close help")
            after = (app.open, app.reading, app.left.cur, app.left.top, app.box)
            if before != after:
                found.append(f"{name}: help changed state {before!r} -> {after!r}")
        # the editor treats ? as the user's own text, as q is treated where q is text
        app = hosts.make_app()
        app.box = Editor({"act": "ask", "title": "Ask", "max": 100, "desk": "build"}, "")
        app.typed(["?"])
        if app.help_open or app.box.text != "?":
            found.append("editor: ? is not text")
        check(self, "FF-04 help", found)

    def test_help_is_built_from_the_table_and_scrolls(self):
        app = hosts.make_app()
        app.press("help")
        text = "\n".join(r["text"] for s in app.help_view()["sections"] for r in s["rows"])
        for group, ids in __import__("desk_terminal.__main__", fromlist=["HELP_GROUPS"]).HELP_GROUPS:
            self.assertIn(group, "\n".join(s.get("title") or "" for s in app.help_view()["sections"]))
            for aid in ids:
                self.assertIn(ACTION_BY_ID[aid].title, text)
        hosts.draw(app, 120, 30)
        # scroll a small window
        hosts.draw(app, 60, 10)
        top = app.help_pane.top
        app.press("pgdn")
        hosts.draw(app, 60, 10)
        self.assertGreaterEqual(app.help_pane.top, top)


class ConfirmRule(unittest.TestCase):
    """FF-05 confirm: what leaves is confirmed and named; what does not leave is not."""

    TO = {"desk": "build", "key": "b1"}

    def app(self):
        app = hosts.make_app()
        app.cards[("build", "b1")] = hosts.CARD_B
        return app

    def test_outbound_acts_open_a_named_confirm_and_safe_ones_do_not(self):
        found = []
        for act, extra in (("do", {"method": "x", "say": ["hello"], "title": "Do it?"}),
                           ("ask", {"title": "Ask", "card": 1}),
                           ("undo", {"at": "12:00"})):
            app = self.app()
            if act == "ask":
                app.draft(self.TO).question = "Why?"
                app.confirm({"act": act, **self.TO, **extra})
            else:
                app.choose({"act": act, **self.TO, **extra})
            if app.out:
                found.append(f"{act}: reached App.out without a Confirm")
            if not isinstance(app.box, Confirm):
                found.append(f"{act}: did not open a Confirm")
                continue
            title = str(app.box.do.get("title", ""))
            if "build" not in title.lower():
                found.append(f"{act}: confirm title {title!r} does not name the desk")
        for act, extra in (("pick", {"q": "q1", "label": "One"}),
                           ("tick", {"id": "build b1 1"})):
            app = self.app()
            app.choose({"act": act, **self.TO, **extra})
            if app.box is not None:
                found.append(f"{act}: harmless act opened {type(app.box).__name__}")
        check(self, "FF-05 confirm", found)

    def test_undo_has_one_rule_whichever_path_reaches_it(self):
        found = []
        # u by key takes back with no confirm
        app = self.app()
        app.undoable = (("build", "b1"), "12:00", app.clock() + 5)
        app.press("undo")
        by_key = bool(app.out) and app.box is None
        # the [ Undo ] row opens a confirm
        app2 = self.app()
        app2.choose({"act": "undo", **self.TO, "at": "12:00"})
        by_row = isinstance(app2.box, Confirm) and not app2.out
        if not by_key or not by_row:
            found.append("undo: u takes back with no confirm while the Undo row opens a Confirm")
        check(self, "FF-05 confirm", found)

    def test_y_counts_only_after_calm_and_refusal_says_so(self):
        now = [0.0]
        app = App(clock=lambda: now[0])
        app.took(None, hosts.TABBED, None, "")
        app.cards[("build", "b1")] = hosts.CARD_B
        do = {"act": "do", **self.TO, "method": "x", "say": ["hi"], "title": "Do it?"}
        app.choose(do)
        self.assertIsInstance(app.box, Confirm)
        app.boxed("yes", calm=now[0])
        self.assertEqual(app.out, [])
        self.assertIn("Once more", app.note)
        now[0] += 0.41
        app.boxed("yes", calm=now[0])
        self.assertEqual(len(app.out), 1)
        self.assertEqual(app.out[0][0], do)
        self.assertIsNone(app.box)


class Reachable(unittest.TestCase):
    """FF-09 reachable: every visible target has a key path."""

    def views(self):
        return {"list": LIST, "tabbed": hosts.TABBED, "card": CARD_FULL, "card_b": hosts.CARD_B}

    def test_every_do_line_can_be_selected(self):
        found = []
        for name, view in self.views().items():
            app = hosts.make_app(view)
            app.draw(120, 30)
            if name in ("card", "card_b"):
                # open a card so its right pane is the active one
                app.go({"desk": "build", "key": "w1" if name == "card" else "b1"})
                app.reading = True
                app.draw(120, 30)
                pane = app.right
            else:
                pane = app.left
            want = {json.dumps(x["do"], sort_keys=True) for x in pane.lines if x.get("do")}
            if not want:
                continue
            pane.top = 0
            pane.cur = next((i for i, x in enumerate(pane.lines) if x.get("do")), None)
            seen = set()
            for _ in range(len(pane.lines) + 5):
                do = pane.target()
                if do:
                    seen.add(json.dumps(do, sort_keys=True))
                before = pane.cur
                pane.move(1)
                if pane.cur == before and pane.target() == do:
                    break
            if want != seen:
                found.append(f"{name}: {len(want - seen)} of {len(want)} targets not reachable by down/enter")
        check(self, "FF-09 reachable", found)


class Parity(unittest.TestCase):
    """FF-13 parity: both views, one set of actions."""

    def test_core_act_ids_are_handled_by_the_terminal(self):
        found = []
        main = (ROOT / "desk_terminal" / "__main__.py").read_text()
        act_ids = set()
        for name in ("view.py", "places.py"):
            src = (ROOT / "desk_core" / name).read_text()
            act_ids |= set(re.findall(r'"act":\s*"([^"]+)"', src))
            act_ids |= set(re.findall(r'act == "([^"]+)"', src))
        for act in sorted(act_ids):
            if f'"{act}"' not in main:
                found.append(f"desk_core produces act {act!r} that desk_terminal does not handle")
        # every action in the shared table has a unique id and a title
        ids = [a.id for a in ACTIONS]
        if len(ids) != len(set(ids)):
            found.append("desk_core.actions has duplicate action ids")
        for a in ACTIONS:
            if not a.title.strip():
                found.append(f"action {a.id!r} has no title")
        check(self, "FF-13 parity", found)


class Colour(unittest.TestCase):
    """FF-14 colour: never colour alone."""

    def test_glyphs_are_the_same_in_every_style(self):
        found = []
        app = hosts.make_app()
        plain = hosts.draw(app, 120, 30)
        app.style = look(THEME)
        themed = hosts.draw(app, 120, 30)
        app.style = look(THEME, few=True)
        few = hosts.draw(app, 120, 30)
        if plain != themed:
            found.append("PLAIN and look(theme) disagree on the drawn glyphs")
        if plain != few:
            found.append("16-colour style disagrees with PLAIN on the drawn glyphs")
        row = next((x for x in plain if "b1 A title" in x), "")
        if "▸" not in row:
            found.append("the selected row has no ▸ glyph in plain text")
        # contrast of the selected text on its fill, for the theme
        style = look(THEME)
        m = re.match(r"1;38;2;(\d+);(\d+);(\d+);48;2;(\d+);(\d+);(\d+)", style["fill"])
        if not m:
            found.append("theme fill has no readable foreground/background pair")
        else:
            fg, bg = tuple(map(int, m.groups()[:3])), tuple(map(int, m.groups()[3:]))
            if contrast(fg, bg) < 4.5:
                found.append(f"selected text contrast {contrast(fg, bg):.2f} is below 4.5:1")
        check(self, "FF-14 colour", found)

    def test_no_color_means_no_sgr(self):
        found = []
        with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
            style = look(THEME)
        app = hosts.make_app()
        app.style = style
        if any("\x1b[" in row for row in app.draw(80, 24)):
            found.append("NO_COLOR=1 still emits SGR")
        check(self, "FF-14 colour", found)


if __name__ == "__main__":
    unittest.main()
