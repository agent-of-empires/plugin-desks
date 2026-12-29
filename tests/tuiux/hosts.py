"""Fixture views and apps for the TUI UX checks: no pty, no sleeps, no real desk store."""
import copy

from desk_core.actions import TAB_NEEDS
from desk_core.view import only_desk
from desk_terminal.__main__ import App
from desk_terminal.box import Confirm, Editor
from desk_terminal.screen import PLAIN
from tests.test_terminal import CARD, LIST, SGR


def card(desk, key, **more):
    return {"text": f"{key} A title", "sub": "Merge it?", "open": {"desk": desk, "key": key}, **more}


def tabs_for(desks):
    out = [{"desk": TAB_NEEDS, "title": "Needs you", "count": 0, "needs": 0, "key": "1"}]
    for i, did in enumerate(desks):
        title = did.capitalize()
        out.append({"desk": did, "title": title, "count": 1, "needs": 1, "key": str(i + 2) if i + 2 <= 9 else ""})
    return out


TABBED = {"ok": True, "head": "2 need you", "page": "/desks",
          "tabs": tabs_for(["build", "review"]),
          "sections": [
              {"title": "Needs you", "rows": [card("build", "b1"), card("review", "r1")]},
              {"title": "Build desk", "rows": [card("build", "b1"), card("build", "b2")]},
              {"title": "Review desk", "rows": [card("review", "r1"), card("review", "r2")]},
              {"title": "Parked", "note": "1", "fold": True, "rows": [card("build", "b9")]},
          ]}

CARD_B = {"ok": True, "head": "2 need you", "page": "/desks?link=build.b1", "tabs": TABBED["tabs"],
          "form": {"card": 1, "questions": [], "drafts": []},
          "sections": [{"rows": [{"text": "b1 A title", "style": "title"}, {"text": "Merge it?"},
                                 {"text": "[ Send the answer ]", "open": {"act": "send", "desk": "build", "key": "b1", "title": "Send this? b1 A title"}}]}]}


def tabbed_view(n=2, rows=None):
    """A view with the leading Needs you tab and n desk tabs, each desk with one waiting row."""
    desks = [f"desk{i}" for i in range(n)]
    tabs = tabs_for(desks)
    sections = [{"title": "Needs you", "rows": [card(d, f"{d}w1") for d in desks]}]
    sections += [{"title": f"{d.capitalize()} desk", "rows": rows[d] if rows else [card(d, f"{d}w1")]} for d in desks]
    return {"ok": True, "head": f"{n} need you", "page": "/desks", "tabs": tabs, "sections": sections}


def make_app(view=None, act=None):
    calls = []
    acts = {"copy": lambda text: calls.append(("copy", text)) or "Copied.",
            "url": lambda u: calls.append(("url", u)) or f"Opened {u}",
            "page": lambda p: calls.append(("page", p)) or f"Page {p}",
            "session": lambda s, profile=None: calls.append(("session", s, profile)) or ""}
    app = App(act or acts)
    app.calls = calls
    app.took(None, copy.deepcopy(view or TABBED), None, "")
    return app


def look(app, view=None):
    """What Feed does on the next look: the view for the active tab arrives."""
    view = copy.deepcopy(view or TABBED)
    tabs = view.get("tabs") or []
    if tabs and app.tab not in (None, TAB_NEEDS):
        view["sections"] = only_desk(view.get("sections") or [], app.tab)
    app.took(None, view, None, "")
    return view


def open_card(app, view=None, card_view=None):
    look(app, view)
    app.draw(120, 30)
    app.press("enter")
    app.took(app.open, view or TABBED, card_view or CARD_B, "")


def contexts():
    """One fresh app per key context the checks cover."""
    out = []
    app = make_app()
    out.append(("list", app))
    app = make_app()
    open_card(app)
    out.append(("card", app))
    app = make_app()
    app.box = Confirm({"act": "answer", "desk": "build", "key": "b1", "title": "Send?"}, [{"text": "x"}],
                      {"method": "answer", "desk": "build", "key": "b1"}, app.clock())
    out.append(("confirm", app))
    app = make_app()
    app.box = Editor({"act": "ask", "title": "Ask", "max": 100, "desk": "build"}, "some words")
    out.append(("editor", app))
    app = make_app()
    app.press("help")
    out.append(("help", app))
    app = make_app()
    app.press("palette")
    out.append(("palette", app))
    return out


def plain(rows):
    return [SGR.sub("", x) for x in rows]


def draw(app, cols=120, rows=30):
    return plain(app.draw(cols, rows))


def screen(app, cols=120, rows=30):
    return "\n".join(draw(app, cols, rows))


def bar(app, cols=120, rows=30):
    most = 3 if rows >= 16 else 1
    return "\n".join(draw(app, cols, rows)[-most:])
