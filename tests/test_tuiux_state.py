"""TUI UX fitness functions, state: focus, preview, breadcrumb, latency, tabs-state and palette.

Covers FF-06, FF-07, FF-08, FF-12, FF-17 and FF-18 from docs/tui-ux.md.
"""
import random
import time
import unittest

from desk_core.actions import ACTIONS
from desk_terminal.__main__ import App
from desk_terminal.box import Confirm
from desk_terminal.screen import SPLIT
from tests.test_terminal import LIST
from tests.tuiux import hosts
from tests.tuiux.baseline import check

CARD_VIEW = {"ok": True, "head": "1 need you", "page": "/desks?link=build.b1", "form": {},
             "sections": [{"rows": [{"text": "b1 A title", "style": "title"}, {"text": "Merge it?"}]}]}


def cards(desk, n):
    return [hosts.card(desk, f"{desk}k{i}") for i in range(n)]


class Focus(unittest.TestCase):
    """FF-06 focus: the selection moves only when a key moves it, and is always on a target."""

    def test_random_walk_keeps_the_selection_valid(self):
        found = []
        rng = random.Random(0xA8)
        app = hosts.make_app()
        view = hosts.TABBED
        keys = ["up", "down", "up", "down", "enter", "back", "next", "prev", "order", "less", "more",
                "browser", "help", "palette", "tab.next", "tab.prev", "tab2", "tab3", "pgdn", "pgup", "ask"]
        for _ in range(120):
            key = rng.choice(keys)
            app.press(key)
            if rng.random() < 0.5:
                hosts.look(app, view)
            cols, rows = rng.choice((80, 120)), rng.choice((10, 16, 24))
            out = hosts.draw(app, cols, rows)
            if app.box is not None or app.help_open or app.palette is not None:
                continue
            pane = app.right if app.reading else app.left
            visible = pane.lines[pane.top:pane.top + pane.height]
            if not any(x.get("do") for x in visible):
                continue
            if pane.cur is None or not (pane.top <= pane.cur < pane.top + pane.height):
                found.append("walk: the selection is not on a visible line")
                continue
            if not pane.lines[pane.cur].get("do"):
                found.append("walk: the selection is on a line that does nothing")
            if "▸" not in "\n".join(out):
                found.append("walk: the selected row has no ▸ glyph on screen")
        check(self, "FF-06 focus", found)

    def test_a_removed_selected_row_is_announced(self):
        found = []
        app = hosts.make_app()
        hosts.draw(app, 120, 30)
        app.press("down")
        hosts.draw(app, 120, 30)
        gone = app.left.lines[app.left.cur].get("id")
        view = {"ok": True, "head": "1 need you", "page": "/desks", "tabs": hosts.tabs_for(["build"]),
                "sections": [{"title": "Build desk", "rows": [hosts.card("build", "b2")]}]}
        hosts.look(app, view)
        hosts.draw(app, 120, 30)
        still = app.left.lines[app.left.cur].get("id") if app.left.cur is not None else None
        if still != gone and not app.note:
            found.append("the selected row disappeared and the selection moved with no note")
        check(self, "FF-06 focus", found)


class Preview(unittest.TestCase):
    """FF-07 preview: the split preview is the selection, or its title says what it shows."""

    def test_split_preview_matches_the_selected_row(self):
        found = []
        app = hosts.make_app()
        app.cards[("build", "b1")] = hosts.CARD_B
        hosts.draw(app, max(SPLIT, 120), 30)
        for i, line in enumerate(app.left.lines):
            do = line.get("do")
            if not do:
                continue
            app.left.cur = i
            hosts.draw(app, 120, 30)
            if "key" in do and "act" not in do:
                if app.open != (do["desk"], do["key"]):
                    found.append(f"list row {line['text'].strip()!r} does not preview its card")
                else:
                    app.cards[app.open] = hosts.CARD_B  # the card for this row has arrived
            else:
                # a fold, action or link: the Card pane must say what it is showing instead of a stale card
                title_row = hosts.draw(app, 120, 30)[2]
                if "Card" not in title_row or "fold" in title_row.lower() or "action" in title_row.lower():
                    continue
                if app.cards.get(app.open) is not None:
                    found.append(f"list row {line['text'].strip()!r} leaves a stale card under the Card title")
        check(self, "FF-07 preview", found)


class Breadcrumb(unittest.TestCase):
    """FF-08 breadcrumb: where you are and one step back."""

    def test_esc_pops_exactly_one_step(self):
        app = hosts.make_app()
        hosts.draw(app, 120, 30)
        app.press("enter")
        first = app.open
        app.go({"desk": "build", "key": "b2"})
        app.reading = True
        hosts.draw(app, 120, 30)
        app.press("back")
        if not (app.reading and app.open == first):
            self.fail(f"Esc did not go back one card: reading={app.reading} open={app.open} first={first}")
        app.press("back")
        if app.reading:
            self.fail("Esc did not return to the list from the first card")

    def test_every_screen_names_its_mode(self):
        app = hosts.make_app()
        listing = "\n".join(hosts.draw(app, 80, 24))
        self.assertIn("Desks", listing)
        app.press("enter")
        app.took(app.open, hosts.TABBED, hosts.CARD_B, "")
        reading = "\n".join(hosts.draw(app, 80, 24))
        self.assertTrue("‹ Back" in reading or "Card" in reading)

    def test_a_next_or_previous_jump_announces_a_lost_trail(self):
        found = []
        view = {"ok": True, "head": "2 need you", "page": "/desks", "tabs": hosts.tabs_for(["build"]),
                "sections": [{"title": "Build desk", "rows": [hosts.card("build", "b1"), hosts.card("build", "b2")]}]}
        app = hosts.make_app(view)
        hosts.draw(app, 120, 30)
        app.press("enter")
        app.go({"desk": "build", "key": "b2"})
        app.reading = True
        hosts.draw(app, 120, 30)
        had = list(app.trail)
        app.press("next")
        if had and not app.trail and not app.note:
            found.append("n/p jump discards the back stack without saying so")
        check(self, "FF-08 breadcrumb", found)


class Latency(unittest.TestCase):
    """FF-12 ui-latency: no key blocks the screen."""

    def test_a_slow_action_returns_the_key_at_once(self):
        found = []

        def slow(name):
            def go(*a):
                time.sleep(2.0)
                return f"{name} done"
            return go

        app = App({"url": slow("url"), "page": slow("page"), "session": slow("session"), "copy": lambda t: "Copied."})
        app.took(None, hosts.TABBED, None, "")
        hosts.draw(app, 120, 30)
        started = time.monotonic()
        app.press("browser")
        elapsed = time.monotonic() - started
        if elapsed > 0.05:
            found.append("the browser key blocks the screen until its action returns")
        check(self, "FF-12 ui-latency", found)


class TabsState(unittest.TestCase):
    """FF-17 tabs-state: switching tabs keeps each tab's place, draft and card; a gone desk is announced."""

    def view(self):
        desks = ["desk0", "desk1"]
        return {"ok": True, "head": "2 need you", "page": "/desks", "tabs": hosts.tabs_for(desks), "sections": [
            {"title": "Needs you", "rows": [hosts.card("desk0", "desk0k0"), hosts.card("desk1", "desk1k0")]},
            {"title": "Desk0 desk", "rows": cards("desk0", 12)},
            {"title": "Desk1 desk", "rows": cards("desk1", 12)},
        ]}

    def test_switching_tabs_and_back_keeps_selection_scroll_card_and_draft(self):
        view = self.view()
        app = hosts.make_app(view)
        hosts.draw(app, 120, 12)
        app.press("tab2")  # the desk0 tab
        view0 = hosts.look(app, view)
        hosts.draw(app, 120, 12)
        for _ in range(5):
            app.press("down")
            hosts.draw(app, 120, 12)
        cur = app.left.lines[app.left.cur]["id"]
        cur_key = app.left.lines[app.left.cur]["do"]["key"]
        top = app.left.top
        app.press("enter")
        app.took(app.open, view0, CARD_VIEW, "")
        hosts.draw(app, 120, 12)
        app.draft({"desk": "desk0", "key": cur_key}).reply = "kept words"
        before = (app.tab, app.reading, app.open, app.left.cur and app.left.lines[app.left.cur]["id"],
                  app.left.top, app.draft({"desk": "desk0", "key": cur_key}).reply)
        app.press("tab.next")
        hosts.look(app, view)
        hosts.draw(app, 120, 12)
        self.assertEqual(app.tab, "desk1")
        app.press("tab.prev")
        hosts.look(app, view)
        hosts.draw(app, 120, 12)
        after = (app.tab, app.reading, app.open, app.left.cur and app.left.lines[app.left.cur]["id"],
                 app.left.top, app.draft({"desk": "desk0", "key": cur_key}).reply)
        self.assertEqual(before, after)
        self.assertEqual(top, after[4])

    def test_a_desk_that_disappears_moves_to_its_neighbour_and_says_so(self):
        view = self.view()
        app = hosts.make_app(view)
        hosts.draw(app, 120, 24)
        app.press("tab3")  # desk1
        hosts.look(app, view)
        hosts.draw(app, 120, 24)
        gone = {"ok": True, "head": "1 need you", "page": "/desks", "tabs": hosts.tabs_for(["desk0"]), "sections": [
            {"title": "Needs you", "rows": [hosts.card("desk0", "desk0k0")]},
            {"title": "Desk0 desk", "rows": cards("desk0", 12)},
        ]}
        app.took(None, gone, None, "")
        self.assertIn(app.tab, ["needs", "desk0"])
        self.assertIn("gone", app.note)
        self.assertIn("moved to", app.note)


class Palette(unittest.TestCase):
    """FF-18 palette: filtered from the action table, searchable, Esc restores the state, Enter runs the action."""

    def snapshot(self, app):
        cur = app.left.lines[app.left.cur]["id"] if app.left.cur is not None and app.left.cur < len(app.left.lines) else None
        return (app.open, app.reading, app.tab, app.order, cur, app.left.top, type(app.box).__name__ if app.box else None)

    def test_palette_lists_the_actions_of_the_context(self):
        found = []
        for name, app in hosts.contexts():
            if name not in ("list", "card", "confirm"):
                continue
            hosts.draw(app, 120, 30)
            ctx = app.context()
            expected = [a.id for a in ACTIONS if a.in_palette and ctx in a.contexts]
            app.press("palette")
            if app.palette is None:
                found.append(f"{name}: : did not open the palette")
                continue
            got = [a.id for a in app.palette_entries()]
            if got != expected:
                found.append(f"{name}: palette lists {got}, table says {expected}")
            drawn = "\n".join(hosts.draw(app, 120, 30))
            if "Action:" not in drawn:
                found.append(f"{name}: palette has no prompt line")
        check(self, "FF-18 palette", found)

    def test_palette_search_is_by_title_prefix_and_escape_restores_state(self):
        app = hosts.make_app()
        hosts.draw(app, 120, 30)
        app.press("down")
        hosts.draw(app, 120, 30)
        before = self.snapshot(app)
        app.press("palette")
        hosts.draw(app, 120, 30)
        app.typed(["O"])
        got = [a.id for a in app.palette_entries()]
        want = [a.id for a in ACTIONS if a.in_palette and "list" in a.contexts and a.title.casefold().startswith("o")]
        self.assertEqual(got, want)
        app.typed(["z"])
        app.typed(["z"])
        app.typed(["z"])
        self.assertEqual(app.palette_entries(), [])
        self.assertIn("No action matches", "\n".join(hosts.draw(app, 120, 30)))
        for _ in range(4):
            app.typed(["\x7f"])
        self.assertTrue(app.palette_entries())
        app.press("back")
        self.assertIsNone(app.palette)
        self.assertEqual(self.snapshot(app), before)

    def test_running_an_entry_from_the_palette_does_what_its_key_does(self):
        found = []
        def summary(app):
            cur = app.left.lines[app.left.cur]["id"] if app.left.cur is not None and app.left.cur < len(app.left.lines) else None
            return (app.done, app.help_open, app.palette is not None, app.tab, app.reading, app.open, app.order,
                    cur, app.left.top, type(app.box).__name__ if app.box else None, len(app.out))

        for name in ("list", "card", "confirm"):
            app0 = dict(hosts.contexts())[name]
            hosts.draw(app0, 120, 30)
            ctx = app0.context()
            entries = [a for a in ACTIONS if a.in_palette and ctx in a.contexts and a.press]
            for idx, action in enumerate(entries):
                direct = dict(hosts.contexts())[name]
                hosts.draw(direct, 120, 30)
                direct.press(action.press)
                via = dict(hosts.contexts())[name]
                hosts.draw(via, 120, 30)
                via.press("palette")
                hosts.draw(via, 120, 30)
                for _ in range(idx):
                    via.press("down")
                    hosts.draw(via, 120, 30)
                via.press("enter")
                if summary(direct) != summary(via):
                    found.append(f"{name}: palette entry {action.id!r} differs from its key {action.press!r}")
        check(self, "FF-18 palette", found)


if __name__ == "__main__":
    unittest.main()
