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
from .screen import REACH, SPLIT, Pane, frame, lines
from .text import clean

EVERY = 3.0  # seconds between two looks
ROOT = Path(__file__).resolve().parent.parent
START = ROOT / ".aoe-build" / "bin" / "desk-terminal"
KEYS = {"\x1b[A": "up", "\x1bOA": "up", "k": "up", "\x1b[B": "down", "\x1bOB": "down", "j": "down", "\r": "enter", "\x1b[C": "enter",
        "\x1bOC": "enter", "\x1b": "back", "\x1b[D": "back", "\x1bOD": "back", "\x1b[5~": "pgup", "\x1b[6~": "pgdn", " ": "pgdn", "b": "browser",
        "n": "next"}


def keys(data):
    return [KEYS[k] for k in re.findall(r"\x1b[\[O][0-9;]*[A-Za-z~]|\x1b|.", data, re.S) if k in KEYS]


class App:
    """What is on the screen and what a key does to it."""

    def __init__(self, act=None):
        self.list, self.cards, self.open = None, {}, None  # views; (desk, key) of the card shown
        self.reading = False  # the keys go to the card
        self.trouble, self.note, self.folds = "", "", set()
        self.left, self.right = Pane(), Pane(REACH)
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

        def build(height):
            listed = max(40, cols * 2 // 5) if wide else cols
            if wide or not self.reading:
                self.left.show(lines(self.list or {}, listed, self.folds, compact=True), height)
                if wide:
                    self.follow()
            if wide or self.reading:
                view = self.cards.get(self.open) or {"sections": [{"rows": [{"text": "Reading…" if self.open else "", "style": "dim"}]}]}
                self.right.show(lines(view, cols - listed - 3 if wide else cols, self.folds), height)
            if not wide:
                return (self.right if self.reading else self.left).drawn(cols)
            return [f"{a} \x1b[2m│\x1b[0m {b}" for a, b in zip(self.left.drawn(listed, not self.reading),
                                                              self.right.drawn(cols - listed - 3, self.reading))]
        head = clean((card if self.reading and card else self.list or {}).get("head")) or "Desks"
        trouble = self.trouble or ("" if self.list else "Reading the desks…")
        hint = "↑↓ move  Enter open  Esc back  n next card  b browser" if self.reading else "↑↓ select  Enter open  b browser"
        out = frame(cols, rows, head, trouble, self.note, hint, build)
        if (self.right if self.reading else self.left).more():
            out = frame(cols, rows, head, trouble, self.note, f"↓ more  {hint}", build)
        return out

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
        except aoe.Failed as e:
            self.note = f"That did not work: {e}"


class Feed(threading.Thread):
    """Asks for the list and the open card, every few seconds and at once for another card."""

    def __init__(self, poke):
        super().__init__(daemon=True)
        self.poke, self.want, self.due, self.got = poke, None, threading.Event(), queue.SimpleQueue()

    def ask(self, want):
        if want != self.want:
            self.want = want
            self.due.set()

    def run(self):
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
    feed, last = Feed(poke), None
    feed.start()
    while True:
        size = os.get_terminal_size()
        out = app.draw(*size)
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
            for k in keys(data.decode(errors="replace")):
                app.press(k)


def main():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("desk-terminal needs a terminal: start it as a session in aoe")
    old = termios.tcgetattr(0)
    tty.setraw(0)
    sys.stdout.write("\x1b[?1049h\x1b[?25l")
    try:
        loop(App(), version())
    finally:
        sys.stdout.write("\x1b[?1049l\x1b[?25h")
        sys.stdout.flush()
        termios.tcsetattr(0, termios.TCSADRAIN, old)
    os.execv(START, [str(START)])


if __name__ == "__main__":
    main()
