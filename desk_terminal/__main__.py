"""The loop: keys, resizes and fresh views. A thread asks aoe, so that a slow answer never holds up a key."""
import os
import queue
import re
import select
import signal
import sys
import termios
import threading
import tty
from pathlib import Path

from . import aoe
from .screen import PLAIN, REACH, SPLIT, Pane, frame, ink, keybar, lines, look, painted, titled
from .text import clean

EVERY = 3.0  # seconds between two looks
ROOT = Path(__file__).resolve().parent.parent
START = ROOT / ".aoe-build" / "bin" / "desk-terminal"
KEYS = {"\x1b[A": "up", "\x1bOA": "up", "k": "up", "\x1b[B": "down", "\x1bOB": "down", "j": "down", "\r": "enter", "\x1b[C": "enter",
        "\x1bOC": "enter", "\x1b": "back", "\x1b[D": "back", "\x1bOD": "back", "\x1b[5~": "pgup", "\x1b[6~": "pgdn", " ": "pgdn", "b": "browser",
        "n": "next"}
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1006l\x1b[?1000l"  # clicks and the wheel, as \x1b[<button;column;row and M or m
WHEEL = {64: -3, 65: 3}


def keys(data):
    """The keys, a click or turn of the wheel as (button, column, row, pressed) from 0, and the start of one that is still to come."""
    held = re.search(r"\x1b\[(<[0-9;]*)?$", data)
    rest = held[0] if held else ""
    out = []
    for m in re.finditer(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b[\[O][0-9;]*[A-Za-z~]|\x1b|.", data[:len(data) - len(rest)], re.S):
        if m[1]:
            out.append((int(m[1]), int(m[2]) - 1, int(m[3]) - 1, m[4] == "M"))
        elif m[0] in KEYS:
            out.append(KEYS[m[0]])
    return out, rest


class App:
    """What is on the screen and what a key does to it."""

    def __init__(self, act=None):
        self.list, self.cards, self.open = None, {}, None  # views; (desk, key) of the card shown
        self.reading = False  # the keys go to the card
        self.trouble, self.note, self.folds = "", "", set()
        self.left, self.right = Pane(), Pane(REACH)
        self.style, self.spots, self.body, self.split, self.held = PLAIN, {}, (0, 0), None, None  # where a click lands, from the last draw
        self.act = act or {"url": aoe.browse, "page": lambda p: aoe.browse(aoe.page_url(p)), "session": aoe.attach}

    def took(self, want, view, card, error):
        """A look's answer. What was read last stays while there is no new one."""
        self.trouble = f"No answer from the desks, trying again: {error}" if error else ""
        if view:
            self.list = view
        if card:
            self.cards[want] = card

    def draw(self, cols, rows):
        wide = cols >= SPLIT
        card = self.cards.get(self.open)
        listed = max(40, cols * 2 // 5) if wide else cols
        self.split = listed if wide else None

        def build(height):
            named = height > 2  # the line with the sides' names
            height -= named
            self.body = int(named), height
            if wide or not self.reading:
                self.left.show(lines(self.list or {}, listed, self.folds, compact=True), height)
                if wide:
                    self.follow()
            if wide or self.reading:
                view = self.cards.get(self.open) or {"sections": [{"rows": [{"text": "Reading…" if self.open else "", "style": "dim"}]}]}
                self.right.show(lines(view, cols - listed - 3 if wide else cols, self.folds), height)
            if not wide:
                top = [titled("‹ Back to the list" if self.reading else "Desks", cols, self.style, True)] * named
                return [*top, *(self.right if self.reading else self.left).drawn(cols, self.style)]
            sides = [([titled(name, width, self.style, on)] * named) + pane.drawn(width, self.style, on) for name, width, pane, on in
                     (("Desks", listed, self.left, not self.reading), ("Card", cols - listed - 3, self.right, self.reading))]
            return [f"{a} {ink(self.style['off'], '│')} {b}" for a, b in zip(*sides)]

        def keys():
            more = (self.right if self.reading else self.left).more()
            row, self.spots = keybar([*[("↓", "more", "pgdn")] * more, ("↑↓", "move" if self.reading else "select", None), ("Enter", "open", "enter"),
                                      *[("Esc", "back", "back"), ("n", "next card", "next")] * self.reading, ("b", "browser", "browser")],
                                     cols, self.style)
            return row
        head = clean((card if self.reading and card else self.list or {}).get("head")) or "Desks"
        trouble = self.trouble or ("" if self.list else "Reading the desks…")
        out, top = frame(cols, rows, head, trouble, self.note, self.style, build, keys)
        named, height = self.body
        self.body = top + named, min(height, max(0, len(out) - 1 - top - named))
        self.foot = len(out) - 1
        return out

    def hit(self, x, y):
        """What stands at a cell: a key's name, or the side (is it the card?) and the id of the thing there."""
        top, height = self.body
        if y == self.foot:
            return next((press for (a, b), press in self.spots.items() if a <= x < b), None)
        right = self.reading if self.split is None else x > self.split
        if y == top - 1 and self.split is None and self.reading:
            return "back"
        pane = self.right if right else self.left
        at = pane.top + y - top
        if top - 1 <= y < top + height:
            return right, pane.lines[at].get("id") if y >= top and at < len(pane.lines) else None
        return None

    def mouse(self, button, x, y, pressed):
        """A click counts when the button comes up on the cell and the thing it went down on: a fresh look can have moved the rows."""
        if button in WHEEL:
            (self.right if (self.reading if self.split is None else x > self.split) else self.left).scroll(WHEEL[button])
        elif button == 0 and pressed:
            self.held = x, y, self.hit(x, y)
        elif button == 0:
            held, self.held = self.held, None
            got = self.hit(x, y)
            if got and held == (x, y, got):
                self.click(got)

    def click(self, got):
        if isinstance(got, str):
            return self.press(got)
        right, name = got
        if self.reading and not right:
            self.press("back")
        self.note, self.reading = "", right
        pane = self.right if right else self.left
        at = next((i for i, x in enumerate(pane.lines) if name and x.get("id") == name), None)
        if at is not None:
            pane.cur = at
            self.go(pane.lines[at].get("do") or {})

    def follow(self):
        """Side by side, the card beside the list is the selected one."""
        do = self.left.target() or {}
        if "key" in do and not self.reading:
            self.show(do)

    def show(self, do):
        if self.open != (do["desk"], do["key"]):
            self.open = (do["desk"], do["key"])
            self.right = Pane(REACH)

    def press(self, key):
        self.note = ""
        pane = self.right if self.reading else self.left
        if key in ("up", "down"):
            pane.move(1 if key == "down" else -1)
        elif key in ("pgup", "pgdn"):
            pane.scroll((pane.height - 1) * (1 if key == "pgdn" else -1))
        elif key == "back":
            self.reading, self.right = False, Pane(REACH)  # the card beside the list shows from its top
        elif key == "next":
            self.next()
        elif key == "browser":
            view = self.cards.get(self.open) if self.reading else self.list
            self.go({"page": view["page"]} if view and view.get("page") else {})
        elif key == "enter":
            self.go(pane.target() or {})

    def next(self):
        """The next card that waits, after the open one."""
        wait = [r["open"] for s in (self.list or {}).get("sections") or [] for r in s["rows"] if "sub" in r]
        at = next((i for i, d in enumerate(wait) if (d["desk"], d["key"]) == self.open), -1)
        if wait:
            self.go(wait[(at + 1) % len(wait)])
            self.left.cur = next((i for i, x in enumerate(self.left.lines) if x.get("do") == wait[(at + 1) % len(wait)]), self.left.cur)
            self.left.reveal()

    def go(self, do):
        try:
            if "fold" in do:
                self.folds ^= {do["fold"]}
            elif "key" in do:
                self.show(do)
                self.reading = True
            elif "session" in do:
                self.note = self.act["session"](do["session"], do.get("profile"))
            else:
                self.note = next((self.act[k](do[k]) for k in ("url", "page") if k in do), "")
                if do.get("answer"):
                    self.note = f"Answers are given on the Desks page, not here. {self.note}"
        except aoe.Failed as e:
            self.note = f"That did not work: {e}"


class Feed(threading.Thread):
    """Asks for the list and the open card, every few seconds and at once for another card."""

    def __init__(self, poke):
        super().__init__(daemon=True)
        self.poke, self.want, self.due, self.got, self.style = poke, None, threading.Event(), queue.SimpleQueue(), PLAIN

    def ask(self, want):
        if want != self.want:
            self.want = want
            self.due.set()

    def run(self):
        self.style = look(*aoe.theme())
        while True:
            self.due.clear()
            want, view, card, error = self.want, None, None, ""
            try:
                card = aoe.view(*want) if want else None
                view = aoe.view()
            except aoe.Failed as e:
                error = str(e)
            self.got.put((want, view, card, error))
            self.poke()
            self.due.wait(EVERY)


def version():
    try:
        return (ROOT / "aoe-plugin.toml").read_bytes()
    except OSError:
        return None


def loop(app, ours):
    r, w = os.pipe()
    os.set_blocking(w, False)

    def poke(*_):
        try:
            os.write(w, b".")
        except BlockingIOError:
            pass
    signal.signal(signal.SIGWINCH, poke)
    for s in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, lambda *_: sys.exit(0))
    feed, last, rest = Feed(poke), None, ""
    feed.start()
    while True:
        size, app.style = os.get_terminal_size(), feed.style
        out = painted(app.draw(*size), app.style)
        feed.ask(app.open)
        if (size, out) != last:
            last = size, out
            sys.stdout.write("\x1b[?2026h\x1b[H" + "\r\n".join(x + "\x1b[K" for x in out) + "\x1b[J\x1b[?2026l")
            sys.stdout.flush()
        ready = select.select([0, r], [], [])[0]
        if r in ready:
            os.read(r, 4096)
            while not feed.got.empty():
                app.took(*feed.got.get())
            if version() not in (None, ours) and START.is_file():
                return  # an update: start its program
        if 0 in ready:
            data = os.read(0, 1024)
            if not data:
                sys.exit(0)
            got, rest = keys(rest + data.decode(errors="replace"))
            for k in got:
                app.press(k) if isinstance(k, str) else app.mouse(*k)


def main():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("desk-terminal needs a terminal: start it as a session in aoe")
    old = termios.tcgetattr(0)
    tty.setraw(0)
    sys.stdout.write("\x1b[?1049h\x1b[?25l" + MOUSE_ON)
    try:
        loop(App(), version())
    finally:
        sys.stdout.write(MOUSE_OFF + "\x1b[0m\x1b[?1049l\x1b[?25h")
        sys.stdout.flush()
        termios.tcsetattr(0, termios.TCSADRAIN, old)
    os.execv(START, [str(START)])


if __name__ == "__main__":
    main()
