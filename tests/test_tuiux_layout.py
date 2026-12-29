"""TUI UX fitness functions, layout: resize contract, truncation, and the tab strip (FF-10, FF-11, FF-16)."""
import unittest

from desk_terminal.screen import MIN_COLS, MIN_ROWS
from desk_terminal.text import cells
from tests.test_terminal import LIST
from tests.tuiux import hosts
from tests.tuiux.baseline import check

LONG_TITLE = "A very long title that should stay visible even beside a long note"
LONG_NOTE = "answered 3 minutes ago: yes that is fine, please go ahead"


def noted_view():
    return {"ok": True, "head": "1 need you", "page": "/desks", "sections": [{
        "title": "Build desk",
        "rows": [
            {"text": LONG_TITLE, "note": LONG_NOTE, "open": {"desk": "build", "key": "b1"}},
            {"text": "short", "open": {"desk": "build", "key": "b2"}},
        ]}]}


class Resize(unittest.TestCase):
    """FF-10 resize: exactly rows lines, no line wider than cols, and the tiny-size promise holds."""

    def test_every_size_draws_exactly_rows_lines_without_overflow(self):
        found = []
        cols_list = (20, 30, 39, 40, 41, 60, 80, 99, 100, 120, 160, 200)
        rows_list = (3, 9, 10, 11, 12, 16, 24, 40, 60)
        for cols in cols_list:
            for rows in rows_list:
                apps = dict(hosts.contexts())
                for name in ("list", "card", "help", "palette"):
                    app = apps[name]
                    out = hosts.draw(app, cols, rows)
                    if len(out) != rows:
                        found.append(f"{name}@{cols}x{rows}: drew {len(out)} lines, not {rows}")
                    for line in out:
                        if cells(line) > cols:
                            found.append(f"{name}@{cols}x{rows}: a line is {cells(line)} cells wide")
                            break
                        if "\x1b" in line:
                            found.append(f"{name}@{cols}x{rows}: an escape sequence leaked into the text")
                            break
                    if (cols < MIN_COLS or rows < MIN_ROWS) and rows >= 6:
                        text = " ".join(" ".join(out).split())
                        if f"at least {MIN_COLS}x{MIN_ROWS}" not in text:
                            found.append(f"{name}@{cols}x{rows}: no note saying the size needed")
                        if "q quits" not in text:
                            found.append(f"{name}@{cols}x{rows}: no note saying which keys still work")
        check(self, "FF-10 resize", found)

    def test_the_selected_row_survives_a_resize(self):
        app = hosts.make_app()
        hosts.draw(app, 120, 30)
        app.press("down")
        hosts.draw(app, 120, 30)
        cur = app.left.lines[app.left.cur]["id"]
        hosts.draw(app, 80, 24)
        hosts.draw(app, 120, 30)
        self.assertEqual(app.left.lines[app.left.cur]["id"], cur)


class Truncation(unittest.TestCase):
    """FF-11 truncation: cut with a marker, keep the row's own name, and open it to read the rest."""

    def test_a_long_row_cuts_with_a_marker(self):
        found = []
        view = {"ok": True, "head": "1 need you", "page": "/desks", "sections": [{
            "title": "Build desk", "rows": [{"text": LONG_TITLE, "open": {"desk": "build", "key": "b1"}}]}]}
        for cols in (40, 60, 80):
            app = hosts.make_app(view)
            out = hosts.draw(app, cols, 24)
            row = next((line.rstrip() for line in out if line.lstrip().startswith("▸")), "")
            if row and LONG_TITLE not in row and not row.endswith("…"):
                found.append(f"list@{cols}: a cut row does not end with …")
        check(self, "FF-11 truncation", found)

    def test_a_row_with_a_long_note_keeps_its_own_text(self):
        found = []
        for cols in (40, 60, 80):
            app = hosts.make_app(noted_view())
            out = hosts.draw(app, cols, 24)
            row = next((line for line in out if "answered 3 minutes ago" in line), "")
            own = row.split("answered")[0].strip().lstrip("▸ ").strip()
            if cells(own) < 12:
                found.append(f"row with a long note keeps {cells(own)} cells of its own text at {cols} cols")
        check(self, "FF-11 truncation", found)

    def test_opening_a_cut_row_shows_the_full_text(self):
        view = {"ok": True, "head": "1 need you", "page": "/desks", "sections": [{
            "title": "Build desk", "rows": [{"text": LONG_TITLE, "open": {"desk": "build", "key": "b1"}}]}]}
        card = {"ok": True, "head": "1 need you", "page": "/desks?link=build.b1", "form": {},
                "sections": [{"rows": [{"text": LONG_TITLE, "style": "title"}]}]}
        app = hosts.make_app(view)
        hosts.draw(app, 40, 24)
        app.press("enter")
        app.took(app.open, view, card, "")
        text = " ".join(" ".join(hosts.draw(app, 40, 24)).split())
        self.assertIn(" ".join(LONG_TITLE.split()), text)


class TabsVisible(unittest.TestCase):
    """FF-16 tabs-visible: the active tab is fully drawn, clipping is marked, and every tab is reachable."""

    def tabs_view(self, n):
        return hosts.tabbed_view(n)

    def test_active_tab_is_drawn_and_clipping_is_marked(self):
        found = []
        for n in range(1, 13):
            view = self.tabs_view(n)
            for cols in (40, 60, 100, 200):
                app = hosts.make_app(view)
                out = hosts.draw(app, cols, 24)
                row = out[app.tabs_at] if app.tabs_at is not None else ""
                active = next((t for t in app.tabs() if t["desk"] == app.tab), app.tabs()[0])
                active_text = f"▸ {active['title']}" + (f" {active['needs']}" if active.get("needs") else "")
                if active_text not in row:
                    found.append(f"{n} desks@{cols}: active tab {active_text!r} is not fully drawn")
                if any(t["title"] not in row for t in app.tabs()) and "…" not in row:
                    found.append(f"{n} desks@{cols}: clipped tab bar has no … marker")
        check(self, "FF-16 tabs-visible", found)

    def test_tab_order_is_registry_order_and_every_tab_is_reachable(self):
        found = []
        for n in range(1, 13):
            view = self.tabs_view(n)
            app = hosts.make_app(view)
            ids = [t["desk"] for t in app.tabs()]
            if ids[0] != "needs":
                found.append(f"{n} desks: Needs you is not the leading tab")
            if ids != [t["desk"] for t in view["tabs"]]:
                found.append(f"{n} desks: tab order does not match the view's tabs")
            # numeric keys jump to the tab that names them
            for t in app.tabs():
                if not t.get("key"):
                    continue
                a = hosts.make_app(view)
                a.press(f"tab{t['key']}")
                if a.tab != t["desk"]:
                    found.append(f"{n} desks: key {t['key']} does not reach tab {t['desk']}")
            # ] cycles through every tab and back to the start
            a = hosts.make_app(view)
            seen = [a.tab]
            for _ in range(len(ids)):
                a.press("tab.next")
                seen.append(a.tab)
            if len(set(seen)) != len(ids) or seen[-1] != ids[0]:
                found.append(f"{n} desks: ] does not cycle through every tab")
            # [ cycles the other way
            a = hosts.make_app(view)
            back = [a.tab]
            for _ in range(len(ids)):
                a.press("tab.prev")
                back.append(a.tab)
            if len(set(back)) != len(ids) or back[-1] != ids[0]:
                found.append(f"{n} desks: [ does not cycle through every tab")
            # order does not change between looks
            hosts.look(a, view)
            if [t["desk"] for t in a.tabs()] != ids:
                found.append(f"{n} desks: tab order changed between looks")
        check(self, "FF-16 tabs-visible", found)


if __name__ == "__main__":
    unittest.main()
