"""The loop: keys, resizes and fresh views. Threads ask and tell aoe, so that a slow answer never holds up a key."""
import codecs
import math
import os
import queue
import re
import secrets
import select
import signal
import sys
import termios
import threading
import time
import tty
from pathlib import Path

from . import aoe
from .box import KEYS as BOX_KEYS, Confirm, Editor
from .draft import Draft, filled, one_line, rows
from .screen import PLAIN, REACH, SPLIT, Pane, folding, frame, ink, keybar, lines, look, painted, tabbar, titled
from .text import clean, fit, wrap

EVERY = 3.0  # seconds between two looks
REFUSALS = 20  # and how often what nobody waits for is said again to one who refuses it: a desk can be off or gone
ESCAPED = 0.05  # seconds after which an Esc is the key, not the start of one over a slow line
REPORTED = 0.5  # and after the last report of the mouse: until then it is most likely the start of the next one
PASTED = 10.0  # and without anything typed, after which a paste or a longer sequence without an end is over: the rest of one must not be typed
PULL = 0.05  # and between two lines that scroll by while text is dragged past a side's edge
AGAIN = 0.4  # and after a click, within which another makes it a double one
CALM = 0.4  # seconds a confirm has stood, and no key came, before `y` counts: pasted or buffered text never confirms
ROOT = Path(__file__).resolve().parent.parent
START = ROOT / ".aoe-build" / "bin" / "desk-terminal"
KEYS = {"\x1b[A": "up", "\x1bOA": "up", "k": "up", "\x1b[B": "down", "\x1bOB": "down", "j": "down", "\r": "enter", "\x1b[C": "enter",
        "\x1bOC": "enter", "\x1b": "back", "\x1b[D": "back", "\x1bOD": "back", "\x1b[5~": "pgup", "\x1b[6~": "pgdn", " ": "pgdn", "b": "browser",
        "n": "next", "p": "prev", "a": "ask", "y": "yes", "o": "order", "<": "less", ">": "more", "u": "undo",
        "q": "quit", "\x03": "quit", "?": "help",
        "[": "tab.prev", "]": "tab.next", "\t": "tab.next", "\x1b[Z": "tab.prev",
        **{str(i): f"tab{i}" for i in range(1, 10)}}
HELP_GROUPS = (
    ("Everywhere", (("q / Ctrl-C", "Quit the terminal view"), ("?", "Show help"))),
    ("Desk tabs", (("] / Tab", "Next desk tab"), ("[ / Shift-Tab", "Previous desk tab"), ("1-9", "Go to a desk tab (1-9)"))),
    ("The list", (("↑ / k", "Move up"), ("↓ / j", "Move down"), ("Enter", "Open the selected row"), ("n", "Next waiting card in this tab"),
                 ("p", "Previous waiting card in this tab"), ("a", "Ask the orchestrator"), ("o", "Sort the list"), ("<", "Narrow the list"),
                 (">", "Widen the list"), ("b", "Open in the browser"), ("PgDn / Space", "Page down"))),
    ("A card", (("↑ / k", "Move up"), ("↓ / j", "Move down"), ("Enter", "Open the selected row"), ("n", "Next waiting card in this tab"),
                ("p", "Previous waiting card in this tab"), ("a", "Ask the orchestrator"), ("b", "Open in the browser"), ("Esc", "Back or close"),
                ("u", "Take the answer back"), ("PgDn / Space", "Page down"))),
    ("A confirm", (("y", "Send it (confirm)"), ("Esc", "Back or close"), ("↑ / k", "Move up"), ("↓ / j", "Move down"),
                  ("PgUp", "Page up"), ("PgDn / Space", "Page down"))),
)
# clicks, the wheel and, from a terminal that can, every move, as \x1b[<button;column;row and M or m
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1003h\x1b[?1006h", "\x1b[?1006l\x1b[?1003l\x1b[?1000l"
PASTE_ON, PASTE_OFF = "\x1b[?2004h", "\x1b[?2004l"  # a paste comes between \x1b[200~ and \x1b[201~
TOKEN = re.compile(r"\x1b\[200~(?P<paste>.*?)\x1b\[201~|\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b[\[O][0-9;]*[A-Za-z~]|\x1b[^\x1b\[O]|\x1b|.", re.S)
FULL = re.compile(r"^\x1b(?:\[(?:[0-9]+;)*\d*[A-Z~]|O[A-Z])$")  # a complete terminal key: an arrow with a modifier, F1-F12, Home, End
WHEEL = {64: -3, 65: 3}
MOVED, NO_BUTTON = 32, 3  # in a report's button: the mouse moved; none is down
TAB_NEEDS = "_needs"  # the leading tab: every desk, what waits for you first (not a valid desk id)
MARKED = 4.0  # seconds the closed card a link led to stands out
EARLIER = ("Earlier cards",)  # its fold
PLACES = ("desk", "instructions", "manage")  # what is no card
LEAVES = ("design.drop", "design.approve", "desk.remove")  # the place is gone after it


def keys(data, over=False):
    """What was typed, as it came: a key, ("paste", text), or a click or turn of the wheel as (button, column, row, pressed) from 0; and the
    start of one that is still to come. over: nothing more comes."""
    start = data.find("\x1b[200~", data.rfind("\x1b[201~") + 1)  # the first paste without an end: what is in it may look like another
    held = re.search(r"\x1b(?:\[(?:<?[0-9;]*)|O)?$", data)
    rest = data[start:] if start >= 0 else held[0] if held else ""
    out = []
    for m in TOKEN.finditer(data[:len(data) - len(rest)]):
        if m["paste"] is not None:
            out.append(("paste", m["paste"]))
        elif m[2]:
            out.append((int(m[2]), int(m[3]) - 1, int(m[4]) - 1, m[5] == "M"))
        else:
            out.append(m[0])
    if rest and over:
        out += [("paste", rest[6:])] if rest.startswith("\x1b[200~") else ["\x1b"] if rest == "\x1b" else []
        rest = ""
    return out, rest


def joined(rest, text, late):
    """The keys of bytes that follow a begun sequence in `rest`. late: its time ran out while they waited; it then
    goes on only if they complete a known sequence (a click or paste tuple, or a key of the list or of a field) or
    still leave it unfinished, and what follows them is read on its own."""
    got, left = keys(rest + text)
    if late and rest:
        before, pending = keys(rest)
        cross = got[len(before):len(before) + 1]
        whole = bool(cross) and (isinstance(cross[0], tuple) or (isinstance(cross[0], str) and (cross[0] in KEYS or cross[0] in BOX_KEYS or FULL.match(cross[0]))))
        if pending and not left and cross and not whole:
            got, left = [*keys(rest, over=True)[0], *keys(text)[0]], keys(text)[1]
    return got, left


def near(a, b):
    """Whether a hand that meant to hold still may have moved the mouse from one cell to the other."""
    return abs(a[0] - b[0]) < 2 and abs(a[1] - b[1]) < 2


def moved(x):
    """Whether it is a move of the mouse and no more."""
    return len(x) == 4 and isinstance(x, tuple) and bool(x[0] & MOVED)


class App:
    """What is on the screen and what a key does to it."""

    def __init__(self, act=None, clock=time.monotonic):
        self.list, self.cards, self.open = None, {}, None  # views; (desk, key) of the card shown
        self.reading = False  # the keys go to the card
        self.started = False  # the selection was put on the first card that waits
        self.trouble, self.note, self.folds = "", "", {}
        self.trail, self.order, self.wider = [], None, 0  # what Esc goes back to; how the list is sorted; columns the list was made wider by
        self.left, self.right = Pane(), Pane(REACH)
        self.style, self.spots, self.body, self.split, self.held = PLAIN, {}, (0, 0), None, None  # where a click lands, from the last draw
        self.at, self.rests, self.lit = None, False, None  # the mouse's cell while it counts; whether it stays there with no button down; what is drawn as under it
        self.grip, self.picked, self.pulled = None, None, 0.0  # (what holds the text the button went down on, its first column and row, that cell); what holds selected text; when it last scrolled by itself
        self.onto = self.pressed = None  # (when a pick moved the selection on, to which line, the cell that was clicked); the cell being clicked
        self.clicks, self.size = (-AGAIN, (0, 0), 0), None  # the last click on plain text: when, where, the how many-th
        self.drafts, self.box = {}, None  # (desk, key) -> what is not sent yet; the open field or confirm
        self.quiet = []  # for the loop to send too, and nobody waits for it: which card is open, which groups
        self.out, self.sending, self.late = [], None, False  # for the loop to send; what is on its way; an update waits for the drafts
        self.went = None  # the answer's draft as it was sent
        self.undoable = None  # ((desk, key), the answer's at, until when on self.clock) while u takes it back
        self.mark = None  # the closed card a link led to: {n, until: when it stops standing out, once it is in view}
        self.clock, self.last, self.told = clock, 0.0, None  # told: the card the worker knows to be open
        self.tab = TAB_NEEDS  # the active tab: TAB_NEEDS (every desk) or a desk id
        self.tab_list = []  # the strip's tabs from the last view, kept while another tab's list is on its way
        self.memory, self.restore_mem, self.restore_right, self.tabs_seen = {}, None, None, None  # per-tab selection, scroll, open card and trail
        self.quit_once = False  # q was refused once: a second q quits anyway
        self.help_open, self.help_pane = False, Pane()  # ? help over the same state, Esc closes it
        self.done = False  # q or Ctrl-C asked to quit
        self.tabs_at, self.tab_spots = None, []  # the tab row's line and the click spots on it
        self.act = act or {"url": aoe.browse, "page": lambda p: aoe.browse(aoe.page_url(p)), "session": aoe.attach, "copy": aoe.copy}

    def took(self, want, view, card, error):
        """A look's answer. What was read last stays while there is no new one."""
        self.trouble = f"No answer from the desks, trying again: {error}" if error else ""
        if view and view.get("active") in (None, self.tab):  # a list for another tab is out of date: wait for this tab's own
            self.sync_tabs(view)
            self.list = view
        if view and view.get("go"):  # it comes once, also with a list that is out of date
            self.sent_to(view["go"])
        if card:
            self.cards[want] = card
            hold, was = card.get("hold"), self.undoable
            if hold:
                until = self.clock() + hold["ms"] / 1000
                self.undoable = want, hold["at"], min(until, was[2]) if was and was[:2] == (want, hold["at"]) else until
            elif was and was[0] == want:
                self.undoable = None
            gone = card.get("round") or {}
            if self.mark and self.open == want and gone.get("n") == self.mark["n"] and not gone["kept"] and not self.mark["until"]:
                self.mark["until"], self.note = self.clock(), f"Card {gone['n']} is not kept any more: a job keeps its last 30."
            form = card.get("form")
            self.draft({"desk": want[0], "key": want[1]}).see(form)
            if "cards" in card:
                self.draft({"desk": want[0], "key": want[1]}).tick(card["cards"])
            box = self.box
            if isinstance(box, Confirm) and box.params["method"] == "answer" and (box.do["desk"], box.do["key"]) == want \
                    and (form or {}).get("card") != box.params.get("card"):
                self.box, self.note = None, "Not sent: the card has changed. Read it again."

    def draft(self, do):
        return self.drafts.setdefault((do["desk"], do.get("key")) if "desk" in do else self.open, Draft())

    def chosen(self):
        """What more to ask of the open one. On a desk's own page, and where desks are added: the agent that is picked there and not
        saved, and whether the models are looked at; there also whether the form for one of your own is open."""
        if self.mark:
            return {"round": self.mark["n"]}
        if not self.open or self.open[1] not in ("desk", "manage"):
            return {}
        agent = self.draft(dict(zip(("desk", "key"), self.open))).fields.get("agent")
        return {**({} if agent is None else {"agent": agent}), **({"models": True} if self.folds.get(("Model",)) else {}),
                **({"form": True} if self.open[1] == "manage" and self.folds.get(("Or design your own desk",)) else {})}

    def waiting(self):
        """The cards that wait for an answer, in the list's order."""
        return [r["open"] for s in (self.list or {}).get("sections") or [] for r in s["rows"] if "sub" in r]

    def unsent(self):
        """Whose words an update of the program would lose: an answer counts while its card waits, on any tab."""
        cards = {(r["open"]["desk"], r["open"]["key"]) for s in (self.list or {}).get("sections") or [] for r in s["rows"] if "sub" in r}
        cards |= {(x["desk"], x["key"]) for s in (self.list or {}).get("sections") or [] for r in s["rows"] if (x := r.get("open") or {}).get("desk") == "all"}
        cards |= {(d, k) for t in self.tab_list for d, k in t.get("cards") or ()}
        cards |= {self.open} if (self.cards.get(self.open) or {}).get("cards") else set()
        # a field draft counts while it has words, and a cleared override too: blanking one is a change
        return [key or desk for (desk, key), d in self.drafts.items()
                if d.question.strip() or (d.fields and (d.baseFields or any(map(str.strip, d.fields.values()))))
                or (desk, key) in cards and d.unsent()]

    def sent(self, do, params, error, lost=False, note=""):
        """What became of it."""
        self.sending = None
        draft = self.draft(do)
        if error:
            if "settings changed since you saw them" in error:  # the values it was based on are gone; what was
                draft.fieldBase = None  # typed stays, so an update of the program does not lose a cleared override
            self.note = f"It may not have arrived: {error}. Look before you send it again." if lost else error
        elif params["method"] == "ask":
            draft.question = "" if draft.question == params["text"] else draft.question  # what was written meanwhile stays
            # a question to a desk is a row of its own in the list: only what it waits for is said
            self.note = ("Sent. " if do.get("key") else "") + clean(do.get("hint"))
        elif params["method"] == "answer" and "cards" in params:
            draft.gave[params["by"]] = params.get("text", "")
            if not note and draft.reply == params.get("text"):  # a note names cards it did not reach: the words stay for them
                draft.reply = ""
            self.note = note or f"Sent to {len(params['cards'])}."
        elif params["method"] == "answer":
            draft.sent, self.note = draft.state() == self.went, "Sent. n goes to the next card."
        elif do["act"] == "do":
            pair = ("agent", "model") if params["method"] == "desk.add" else ()  # one chosen meanwhile keeps the other
            stay = pair if any(draft.fields.get(x, "") != params.get(x, "") for x in pair) else ()
            for to, name in (do.get("fields") or {}).items():
                if name not in stay and draft.fields.get(name) == params[to]:
                    draft.fields.pop(name, None)
                    draft.baseFields.discard(name)
            if params["method"] == "orch.set":  # the base is this form's; another action leaves what is typed in it
                draft.baseFields.clear()
            if not draft.baseFields:
                draft.fieldBase = None
            self.note = note or "Done."
            if params["method"] in LEAVES and self.open == (do["desk"], do["key"]):
                self.leave()
        else:
            words = draft.gave.pop(params.get("at"), "")
            draft.reply = draft.reply if draft.reply.strip() else words or draft.reply
            draft.sent, self.note = False, note or "Taken back."
            self.undoable = None

    def draw(self, cols, rows):
        if self.size != (cols, rows):
            self.unselect()
        self.size = cols, rows
        out = self.drawn(cols, rows)
        if self.under() != self.lit:  # only now is it known where everything stands
            self.lit = self.under()
            out = self.drawn(cols, rows)
        return out

    def tabs(self):
        return list(self.tab_list)

    def hints(self):
        """The key bar's hints for the current context: every one is a real binding."""
        if self.help_open:
            return [("Esc", "close", "back"), ("↑↓", "scroll", None), ("q", "quit", "quit")]
        if isinstance(self.box, Editor):
            return [*[("Ctrl+S", "continue", "send")] * (self.box.do["act"] in ("ask", "reply")), ("Esc", "done", "back"),
                    ("Enter", "new line", None), ("Ctrl-C", "quit", "quit")]
        if self.box:
            return [("y", {"undo": "take it back", "do": "yes"}.get(self.box.do["act"], "send"), "yes"), ("Esc", "not yet", "back"),
                    *[("↑↓", "more to read", None)] * self.box.pane.more(), ("?", "help", "help"), ("q", "quit", "quit")]
        more = (self.right if self.reading else self.left).more()
        return [*[("↓", "more", "pgdn")] * more, ("↑↓", "move" if self.reading else "select", None), ("Enter", "choose" if self.reading else "open", "enter"),
                *[("u", "take it back", "undo")] * bool(self.taking()),
                *[("Esc", "back", "back"), ("n", "next card", "next"), ("p", "previous", "prev")] * self.reading, ("a", "ask", "ask"),
                *[("[", "prev tab", "tab.prev"), ("]", "next tab", "tab.next")] * (len(self.tabs()) > 1),
                *[("o", "by desk" if self.order else "longest first", "order")] * (not self.reading),
                *[("<", "narrower", "less"), (">", "wider list", "more")] * (self.split is not None), ("b", "browser", "browser"),
                ("?", "help", "help"), ("q", "quit", "quit")]

    def help_view(self):
        """`?` help: every key and what it does."""
        sections = [{"title": title, "rows": [{"text": f"{keys}   {text}"} for keys, text in rows]} for title, rows in HELP_GROUPS]
        sections.append({"title": "Editing text", "rows": [{"text": x} for x in (
            "Ctrl+S   send the words", "Esc   keep them and close", "Enter   new line", "Ctrl+U / Ctrl+W   delete to the line start / word",
            "Home / End / PgUp / PgDn   move in the field", "Ctrl-C   quit (refused while your words are unsent)")]})
        return {"sections": sections}

    def drawn(self, cols, rows):
        (over, down), wide = self.lit or (None, False), cols >= SPLIT
        card = self.cards.get(self.open)
        listed = max(40, min(cols - 40, cols * 2 // 5 + self.wider)) if wide else cols
        self.split = listed if wide else None
        tabs = self.tabs()
        active = self.tab if any(t.get("desk") == self.tab for t in tabs) else (tabs[0]["desk"] if tabs else None)
        tabs_row, tab_spots = tabbar(tabs, active, cols, self.style, over if isinstance(over, str) and over.startswith("tab:") else None, down)

        def on_side(right):
            return over[1] if isinstance(over, tuple) and over[0] == right else None

        def build(height):
            if self.help_open:
                self.body = 0, height
                self.help_pane.show(lines(self.help_view(), cols), height)
                return self.help_pane.drawn(cols, self.style, True, None, down)
            named = height > 2  # the line with the sides' names
            height -= named
            self.body = int(named), height
            if wide or not self.reading:
                self.left.show(lines(filled(self.list or {}, self.draft), listed, self.folds, compact=True), height)
                if self.restore_mem is not None and self.list and self.list.get("active") in (None, self.tab):
                    mem, self.restore_mem = self.restore_mem, None
                    pane = self.left
                    idx = next((i for i, x in enumerate(pane.lines) if mem.get("cur") and x.get("id") == mem["cur"]), None)
                    if idx is not None:
                        pane.cur, pane.top = idx, max(0, min(mem.get("top", 0), max(0, len(pane.lines) - pane.height)))
                        same = mem.get("rows") == tuple((x.get("id"), x["text"]) for x in pane.lines) and pane.height >= (mem.get("height") or pane.height)
                        if not same and not pane.top <= pane.cur < pane.top + pane.height:
                            pane.reveal()
                if self.list and not self.started:
                    self.started, first = True, (self.waiting() or [None])[0]
                    self.left.cur = next((i for i, x in enumerate(self.left.lines) if first and x.get("do") == first), self.left.cur)
                    self.left.reveal()
                if wide:
                    self.follow()
            if wide or self.reading:
                view = self.cards.get(self.open) or {"sections": [{"rows": [{"text": "Reading…" if self.open else "", "style": "dim"}]}]}
                body = lines(filled(view, self.draft), cols - listed - 3 if wide else cols, self.folds)
                at = self.stands_out(body)
                self.right.show(body, height)
                if at is not None:
                    self.right.cur, self.right.top = None, at
                    self.right.scroll(0)
                elif self.restore_right is not None and (not self.open or self.open in self.cards):
                    mem, self.restore_right = self.restore_right, None
                    idx = next((i for i, x in enumerate(self.right.lines) if mem.get("cur") and x.get("id") == mem["cur"]), None)
                    if idx is not None:
                        self.right.cur = idx
                    self.right.top = max(0, min(mem.get("top", 0), max(0, len(self.right.lines) - self.right.height)))
                    self.right.scroll(0)
            if not wide:
                top = [titled(("‹ Back" if self.trail else "‹ Back to the list") if self.reading else "Desks", cols, self.style, True, over == "title", down)] * named
                return [*top, *(self.right if self.reading else self.left).drawn(cols, self.style, True, on_side(self.reading), down)]
            sides = [([titled(name, width, self.style, on, over == ("title", pane is self.right), down)] * named) + pane.drawn(width, self.style, on, on_side(pane is self.right), down) for name, width, pane, on in
                     (("Desks", listed, self.left, not self.reading), ("Card", cols - listed - 3, self.right, self.reading))]
            return [f"{a} {ink(self.style['off'], '│')} {b}" for a, b in zip(*sides)]

        box = self.box.drawn(cols, max(2, min(10, rows // 2 - 1)), self.style) if self.box and not self.help_open else []
        bar, self.spots = keybar(self.hints(), cols, self.style, 3 if rows >= 16 else 1, over, down, None if isinstance(self.box, Editor) else "help")
        head = clean((card if self.reading and card else self.list or {}).get("head")) or "Desks"
        trouble = self.trouble or ("" if self.list else "Reading the desks…") or (
            f"An update of the Desks waits until you send or empty what you wrote on {', '.join(map(clean, self.unsent()))}."
            if self.late and self.unsent() else "")
        left = self.taking()
        note = f"Sent. u takes it back ({math.ceil(left)} s); n goes to the next card." if left and not self.box else self.note
        out, top = frame(cols, rows, head, trouble, "Sending…" if self.sending and not self.note else note, self.style, build, box, bar, tabs_row)
        named, height = self.body
        self.tabs_at = top - 1 if tabs_row is not None else None
        self.tab_spots = tab_spots
        self.foot = len(out) - min(len(bar), len(out))
        self.boxed_at = self.foot - len(box)
        self.body = top + named, min(height, max(0, self.foot - top - named))
        return out

    def hit(self, x, y):
        """What stands at a cell: a key's name, or the side (is it the card?) and the id of the thing there."""
        top, height = self.body
        if y >= self.foot:
            return next((press for (row, a, b), press in self.spots.items() if row == y - self.foot and a <= x < b), None)
        if self.tabs_at is not None and y == self.tabs_at:
            return next((press for a, b, press in self.tab_spots if a <= x < b), None)
        if self.help_open:
            return None
        right = self.reading if self.split is None else x > self.split
        if y == top - 1 and self.split is None and self.reading:
            return "back"
        pane = self.right if right else self.left
        at = pane.top + y - top
        if top - 1 <= y < top + height:
            return right, pane.lines[at].get("id") if y >= top and at < len(pane.lines) else None
        return None

    def under(self):
        """What a click would do something with, under the mouse, and whether the button went down on it; None while it is down elsewhere."""
        got = self.hit(*self.at) if self.at else None
        down = bool(got) and bool(self.held) and near(self.held, self.at) and self.held[2] == got
        if not got or self.grip and self.picked or self.held and not down or not isinstance(got, str) and self.box:
            return None
        if self.at[1] == self.body[0] - 1 and not (isinstance(got, str) and got.startswith("tab:")):
            got = "title" if got == "back" else ("title", got[0]) if got[0] != self.reading else None  # the other side's: a click goes there
        return (got, down) if got and (isinstance(got, str) or got[1] is not None) else None

    def mouse(self, button, x, y, pressed):
        """A click counts when the button comes up beside the cell and on the thing it went down on: a fresh look can have moved the rows.
        Farther away it selected the text between."""
        if button & MOVED:
            self.at = x, y
            if button & NO_BUTTON == NO_BUTTON:
                self.rests, self.held = True, None  # it came up where nobody told
                self.drop()
            else:
                self.drag(x, y)
        elif button in WHEEL:
            pane = self.help_pane if self.help_open else self.right if (self.reading if self.split is None else x > self.split) else self.left
            pane.scroll(WHEEL[button])
            if self.picked:
                self.drag(x, y)
        elif button == 0 and pressed:
            self.unselect()
            self.grip = self.grab(x, y)
            self.rests = self.rests and self.at == (x, y)  # a finger, and a click from the dashboard, come from nowhere and are gone after it
            self.at, self.held = (x, y), (x, y, self.hit(x, y))
        elif button == 0:
            self.drag(x, y)
            grip, held, self.held = self.grip, self.held, None
            self.at = (x, y) if self.rests else None
            got = self.hit(x, y)
            if not self.drop() and got and held and near(held, (x, y)) and held[2] == got and (isinstance(got, str) or not self.box):
                if not self.repeats((x, y)):
                    self.pressed = x, y
                    self.click(got)
                    self.pressed = None
                if grip and got[1] is None:
                    self.again(grip, x, y)

    def grab(self, x, y):
        """What holds the text at a cell, with its first column and row there, and the cell."""
        if self.help_open:
            return None
        top, height = self.body
        if self.box and self.boxed_at < y < self.foot:
            what, lead = (self.box, self.box.lead) if isinstance(self.box, Editor) else (self.box.pane, 1)
            return what, 0, self.boxed_at + lead, (x, y)
        if not top <= y < top + height:
            return None
        right = self.reading if self.split is None else x > self.split
        return self.right if right else self.left, self.split + 3 if right and self.split is not None else 0, top, (x, y)

    def drag(self, x, y):
        """The button is down, and the mouse at a cell: from two cells away on, the text between is selected."""
        if not self.grip:
            return
        what, left, top, start = self.grip
        if not self.picked:
            if near(start, (x, y)):
                return
            self.picked, what.held, self.pulled, self.note = what, True, self.clock(), ""
            begin = what.spot(start[0] - left, start[1] - top)
        else:
            begin = what.sel[0]
        what.sel, self.at = (begin, what.spot(x - left, y - top)), (x, y)

    def pulls(self):
        """By how many lines the text goes on under a mouse that was dragged past its edge."""
        if not self.grip or not self.picked or not self.at or isinstance(self.picked, Editor):
            return 0
        y = self.at[1] - self.grip[2]
        return max(-3, min(3, y if y < 0 else max(0, y - self.picked.height + 1)))

    def pull(self):
        """Whether it was time for that."""
        by = self.pulls()
        if not by or self.clock() - self.pulled < PULL:
            return False
        self.pulled = self.clock()
        self.picked.scroll(by)
        self.drag(*self.at)
        return True

    def drop(self):
        """The button came up. Whether text was selected, which is copied then."""
        self.grip, dragged = None, self.grip and self.picked
        if not dragged:
            return False
        dragged.held, words = False, dragged.words()
        if words.strip():
            self.note = self.act["copy"](words)
        else:
            self.unselect()
        return True

    def unselect(self):
        if self.picked:
            self.picked.sel, self.picked.held = None, False
        self.grip = self.picked = None

    def again(self, grip, x, y):
        """A click on plain text: the second one selects the word there, the third its paragraph."""
        (at, cell, n), now = self.clicks, self.clock()
        n = n + 1 if now - at < AGAIN and near(cell, (x, y)) else 1
        self.clicks = now, (x, y), n
        if n in (2, 3):
            what, left, top, _ = grip
            what.around(what.spot(x - left, y - top), n == 3)
            if what.sel:
                self.picked, self.note = what, self.act["copy"](what.words())

    def click(self, got):
        if isinstance(got, str):
            return self.press(got, self.clock())
        right, name = got
        self.quit_once = False  # a click is a new action: a second q no longer quits past the warning
        if self.reading and not right:
            self.leave()
        self.note, self.reading = "", right
        pane = self.right if right else self.left
        at = next((i for i, x in enumerate(pane.lines) if name and x.get("id") == name), None)
        if at is not None:
            pane.cur = at
            self.go(pane.lines[at].get("do") or {})

    def follow(self):
        """Side by side, the card beside the list is the selected one."""
        do = self.left.target() or {}
        if "key" in do and "act" not in do and not self.reading:
            self.show(do)

    def sent_to(self, go):
        """aoe opened this view on a page link: to the card, and in it to the closed card it names."""
        if isinstance(self.box, Editor):  # what was typed stays as a draft
            self.keep()
            if self.box:  # its desk is gone: the words stay to be copied
                return
        self.box, self.help_open = None, False
        if "gone" in go:
            self.note = go["gone"]
            return
        if self.tab not in (TAB_NEEDS, go["desk"]):
            self.switch_tab(target=go["desk"])
        self.unmark()
        self.right, self.restore_right = Pane(REACH), None  # from its top, also when an old answer of the same card was open
        self.show(go)
        self.trail, self.reading, self.note = [], True, ""
        self.looked()
        if go.get("round"):
            self.mark, self.folds[EARLIER] = {"n": go["round"], "until": None}, True

    def stands_out(self, body):
        """Marks the lines of the closed card a link led to; the first one's place when it has just come."""
        at = next((i for i, x in enumerate(body) if self.mark and x.get("round") == self.mark["n"]), None)
        if at is None:
            return None
        new = self.mark["until"] is None
        if new:
            self.mark["until"] = self.clock() + MARKED
        if self.clock() < self.mark["until"]:
            for x in body[at:next((i for i in range(at + 1, len(body)) if body[i].get("round")), len(body))]:
                if x["text"]:
                    x["lit"] = True
        return at if new else None

    def unmark(self):
        if self.mark:
            self.mark = None
            self.folds.pop(EARLIER, None)

    def show(self, do):
        if self.open != (do["desk"], do["key"]):
            self.unmark()
            self.open = (do["desk"], do["key"])
            self.right = Pane(REACH)
            self.draft(do).ticks = None

    def typed(self, got):
        """What one read brought; whether it can change the screen. A move of the mouse is no key: `y` counts beside it."""
        at, before, was = self.clock(), self.last, self.picked and self.picked.sel
        typed = [x for x in got if not moved(x)]
        if typed:
            self.last = at
        for x in got:
            if not isinstance(x, tuple) or x[0] == "paste":
                self.at = None
                self.unselect()
            if isinstance(x, tuple) and x[0] == "paste":
                self.quit_once = False
                if isinstance(self.box, Editor):
                    self.box.insert(x[1])
                else:
                    self.note = "Pasted text goes into a field: open one first, as your reply or a question."
            elif isinstance(x, tuple):
                self.mouse(*x)
            elif isinstance(self.box, Editor):
                self.write(x)
            else:
                for k in (x if len(x) == 2 else [x]):  # Esc and a key, or Alt and one
                    if k in KEYS:
                        self.press(KEYS[k], at if len(typed) == 1 and at - before >= CALM else None)
        return bool(typed) or self.under() != self.lit or (self.picked and self.picked.sel) != was

    def write(self, raw):
        if raw == "\x03":
            self.press("quit")
        elif raw == "\x1b":
            self.press("back")
        elif raw == "\x13":
            self.press("send")
        else:
            self.note = ""
            self.box.key(raw)

    def taking(self):
        """Seconds left in which u takes back the answer on the open card, else 0."""
        if not self.undoable or not self.reading or self.undoable[0] != self.open:
            return 0
        left = self.undoable[2] - self.clock()
        if left <= 0:
            self.undoable = None
        return max(0, left)

    def ticks(self):
        """Seconds until the countdown shows another number or the mark goes, or None."""
        left = self.taking()
        shown = (self.mark or {}).get("until")
        fades = shown - self.clock() if shown else 0
        return min([*[left - int(left) or 1] * bool(left), *[fades] * (fades > 0)], default=None)

    def sync_tabs(self, view):
        """Keep the active tab in the tabs the view gives; a desk that disappeared moves to its neighbour and says so."""
        tabs = (view or {}).get("tabs") or []
        ids = [t["desk"] for t in tabs]
        self.tab_list = tabs
        if not tabs:  # one desk at most: it and Needs you show the same list, and the strip is hidden
            prev, self.tabs_seen = self.tabs_seen or [], None
            if self.tab != TAB_NEEDS:
                alive = any((s.get("open") or {}).get("desk") == self.tab for s in (view or {}).get("sections") or [])
                if alive:  # the desk stays: keep its view, selection and open field, only the tab's name changes
                    self.tab = TAB_NEEDS
                else:
                    old_title = next((t.get("title") for t in prev if t["desk"] == self.tab), self.tab)
                    self.save_tab()
                    self.tab = TAB_NEEDS
                    self.load_tab()
                    self.note = f"The {old_title} desk is gone: moved to Needs you."
            return
        if self.tab not in ids:
            old = [t["desk"] for t in (self.tabs_seen or [])]
            at = old.index(self.tab) if self.tab in old else 0
            new = ids[min(at, len(ids) - 1)]
            old_title = next((t.get("title") for t in (self.tabs_seen or []) if t["desk"] == self.tab), self.tab)
            title = next((t.get("title") for t in tabs if t["desk"] == new), new)
            self.save_tab()
            self.tab = new
            self.load_tab()
            self.note = f"The {old_title} desk is gone: moved to {title}."
        self.tabs_seen = tabs

    def save_tab(self):
        """What this tab keeps while another is shown: selection, scroll, open card, trail and the card's place."""
        if not self.list and self.restore_mem is None:  # its list never came: keep nothing
            self.memory.pop(self.tab, None)
            return
        pane, cur = self.left, self.left.cur
        if self.restore_mem is not None:  # never restored: what was kept still holds
            cid, top = self.restore_mem.get("cur"), self.restore_mem.get("top", 0)
            rows, height = self.restore_mem.get("rows"), self.restore_mem.get("height")
        else:
            cid = pane.lines[cur].get("id") if cur is not None and cur < len(pane.lines) else None
            top = pane.top
            rows, height = tuple((x.get("id"), x["text"]) for x in pane.lines), pane.height
        right, rcur = self.right, self.right.cur
        if self.restore_right is not None:
            rcid, rtop = self.restore_right.get("cur"), self.restore_right.get("top", 0)
        else:
            rcid = right.lines[rcur].get("id") if rcur is not None and rcur < len(right.lines) else None
            rtop = right.top
        self.memory[self.tab] = {"cur": cid, "top": top, "rows": rows, "height": height, "reading": self.reading, "open": self.open,
                                 "trail": list(self.trail), "right_cur": rcid, "right_top": rtop}

    def load_tab(self):
        """Back to what this tab kept, or its top; its view is looked at again in the loop."""
        self.unmark()
        mem = self.memory.get(self.tab)
        if mem:
            self.reading, self.open, self.trail = mem["reading"], mem["open"], list(mem["trail"])
            self.restore_mem = mem
            self.restore_right = {"cur": mem.get("right_cur"), "top": mem.get("right_top", 0)}
        else:
            self.reading, self.open, self.trail = False, None, []
            self.restore_mem, self.restore_right = None, None
        self.started = bool(mem)
        box = self.box if isinstance(self.box, Editor) and self.box.text.strip() else None  # words typed stay in the field
        self.left, self.right, self.box = Pane(), Pane(REACH), box
        self.list = None  # the last tab's rows go; the strip stays in tab_list
        self.looked()

    def switch_tab(self, target=None, by=0):
        """target: a desk id or an index; by: +1/-1 from the active tab."""
        tabs = self.tabs()
        if not tabs:
            return
        ids = [t["desk"] for t in tabs]
        if isinstance(target, str):
            if target not in ids:
                return
            idx = ids.index(target)
        elif isinstance(target, int):
            idx = target
        else:
            i = ids.index(self.tab) if self.tab in ids else 0
            idx = (i + by) % len(ids)
        if not 0 <= idx < len(ids) or ids[idx] == self.tab:
            return
        self.save_tab()
        self.tab = ids[idx]
        self.load_tab()

    def open_help(self):
        self.help_open, self.help_pane = True, Pane()

    def press(self, key, calm=None):
        """calm: when it came, if it can be no part of pasted text."""
        if key == "yes" and not self.box:
            return  # nothing asks to confirm: a stray y changes nothing, not even the note
        if key != "quit":
            self.quit_once = False
        if key != "enter":
            self.onto = None
        self.note = ""
        if key == "quit":
            if isinstance(self.box, Editor) and self.box.text.strip():
                self.note = "Not quit: your words are not sent. Esc keeps them and closes the field."
            elif self.out or self.sending:
                self.note = "Not quit yet: an answer is on its way. Press q again when it is sent."
            elif words := self.unsent():
                if self.quit_once:
                    self.done = True
                else:
                    self.quit_once = True
                    self.note = f"Not quit: what you wrote on {', '.join(map(clean, words))} is not sent. Press q again to quit and lose it, or open it to send it."
            else:
                self.done = True
            return
        if self.help_open:
            if key in ("back", "help"):
                self.help_open = False
            elif key in ("up", "down"):
                self.help_pane.scroll(1 if key == "down" else -1)
            elif key in ("pgup", "pgdn"):
                self.help_pane.scroll((self.help_pane.height - 1) * (1 if key == "pgdn" else -1))
            return
        if key == "help":
            if not isinstance(self.box, Editor):  # typing stays in the field, not under a help view
                self.open_help()
            return
        if key in ("tab.next", "tab.prev") or (key.startswith("tab") and (key[3:].isdigit() or key.startswith("tab:"))):
            if not self.box:
                if key == "tab.next":
                    self.switch_tab(by=1)
                elif key == "tab.prev":
                    self.switch_tab(by=-1)
                elif key.startswith("tab:"):
                    self.switch_tab(target=key[4:])
                else:
                    self.switch_tab(target=int(key[3:]) - 1)
            return
        pane = self.right if self.reading else self.left
        if self.box:
            self.boxed(key, calm)
        elif key in ("up", "down"):
            pane.move(1 if key == "down" else -1)
        elif key in ("pgup", "pgdn"):
            pane.scroll((pane.height - 1) * (1 if key == "pgdn" else -1))
        elif key == "undo":
            # what was sent goes back: nothing goes out, so no confirm
            if self.taking() and not self.sending:
                (desk, key), at, _ = self.undoable
                self.sending, self.undoable = {"act": "undo", "desk": desk, "key": key}, None
                self.out.append((self.sending, {"method": "undo", "desk": desk, "key": key, "at": at}))
        elif key == "back" and self.reading and self.trail:
            self.open, self.right = self.trail.pop(), Pane(REACH)
            self.looked()
        elif key == "back":
            self.leave()
        elif key in ("next", "prev"):
            self.next(1 if key == "next" else -1)
        elif key == "order" and not self.reading:
            self.order, self.left.top = None if self.order else "time", 0
        elif key in ("less", "more") and self.split is not None:
            self.wider = max(-60, min(60, self.wider + (4 if key == "more" else -4)))
        elif key == "browser":
            view = self.cards.get(self.open) if self.reading else self.list
            self.go({"page": view["page"]} if view and view.get("page") else {})
        elif key == "enter":
            if not self.repeats():
                self.go(pane.target() or {})
        elif key == "ask":
            self.ask()

    def boxed(self, key, calm):
        box = self.box
        if isinstance(box, Editor):
            if getattr(box, "gone", False):  # copy only: Ctrl+S stays refused, Esc closes it
                if key == "send":
                    self.note = f"The {box.do['desk']} desk is gone: copy your words, then Esc closes the field."
                elif key == "back":
                    self.box = None
                return
            if key == "send" and box.over:
                self.note = f"Not sent: {box.over:,} characters too many. Shorten it, or send it in two parts."
                return
            if key in ("back", "send"):
                self.keep()
            if key == "send" and box.do["act"] in ("ask", "reply") and self.box is None:
                self.confirm(box.do)
        elif key == "back":
            self.box = None
        elif key in ("up", "down", "pgup", "pgdn"):
            box.pane.scroll((1 if key in ("up", "down") else 5) * (1 if key in ("down", "pgdn") else -1))
        elif key == "yes" and not (calm and calm - box.since >= CALM):
            self.note = "Once more: y counts when it comes by itself, a moment after this opened."
        elif key == "yes" and not self.sending:
            self.box, self.sending, self.went = None, box.do, self.draft(box.do).state()
            self.out.append((box.do, box.params))

    def keep(self):
        """The field's words into the draft."""
        box, self.box = self.box, None
        do, text = box.do, box.text
        gone = bool(do["act"] == "reply" and text.strip() and do["desk"] != "all" and not getattr(box, "gone", False)
                    and not any(t.get("desk") == do["desk"] for t in self.tabs())
                    and not any((s.get("open") or {}).get("desk") == do["desk"] or any((r.get("open") or {}).get("desk") == do["desk"] for r in s.get("rows") or [])
                               for s in (self.list or {}).get("sections") or []))
        if gone:
            self.box, box.gone = box, True
            self.note = f"The {do['desk']} desk is gone: copy your words, then Esc closes the field."
            return
        draft = self.draft(do)
        if do["act"] == "ask":
            draft.question = text
            return
        if do["act"] == "field":
            if "saved" in do:  # the Other of a list: emptied, the saved choice is back
                self.chose(draft, do, one_line(text) or do["saved"])
            else:
                draft.put(do["name"], text, None if self.sending else "")
            return
        if do["act"] == "find":
            draft.find[do["name"]] = one_line(text)
            return
        draft.sent = False
        if do["act"] == "reply":
            draft.reply = text
        elif do["card"] != draft.card:
            draft.old += [text] * bool(text.strip())
            self.note = "The card has changed. Your words are kept under your reply."
        elif do["act"] == "other":
            draft.own(do, text)
        else:
            draft.edit(do["i"], text, self.drafted(do))

    def drafted(self, do):
        form = (self.cards.get((do["desk"], do["key"])) or {}).get("form") or {}
        return next(("\n".join(map(clean, d["body"].split("\n"))) for d in form.get("drafts") or [] if d["i"] == do["i"]), "")

    def ask(self):
        """The question that stands in the card, or for the desk of the selected row."""
        view = self.cards.get(self.open) if self.reading else self.list
        asks = [r["open"] for s in (view or {}).get("sections") or [] for r in s["rows"] if (r.get("open") or {}).get("act") == "ask"]
        desk = (self.left.target() or {}).get("desk")
        mine = asks if self.reading or len(asks) == 1 else [do for do in asks if do["desk"] == desk]
        if mine:
            self.go(mine[0])
        elif asks:
            self.left.cur = next(i for i, x in enumerate(self.left.lines) if x.get("do") == asks[0])
            self.left.reveal()
            self.note = "Choose the desk to ask."
        else:
            self.note = "No desk can be asked now: open its session."

    def confirm(self, do):
        draft, form = self.draft(do), (self.cards.get((do["desk"], do.get("key"))) or {}).get("form")
        to = {k: do[k] for k in ("desk", "key") if k in do}
        if do["act"] == "reply" and do["desk"] == "all":  # sent from the field: as the button for the reply alone
            do = next((x for s in (self.cards.get((do["desk"], do["key"])) or {}).get("sections") or [] for r in s["rows"]
                       if (x := r.get("open") or {}).get("act") == "press" and "button" not in x), do)
        if do["act"] == "undo":
            self.box = Confirm(do, [{"text": "The orchestrator has not read it. You can change it and send it again."}],
                               {"method": "undo", **to, "at": do["at"]}, self.clock())
        elif do["act"] == "ask":
            if not draft.question.strip():
                self.note = "Write the question first."
                return
            params = {"method": "ask", **to, **({"card": do["card"]} if "card" in do else {}), "text": draft.question}
            self.box = Confirm({**do, "title": f"Send this? {do['title']}"}, rows(draft.question), params, self.clock())
        elif do["act"] == "do":
            defaults, blank = do.get("defaults") or {}, do.get("blank") or {}
            words = {to: draft.fields.get(name, defaults.get(name, "")) for to, name in (do.get("fields") or {}).items()}
            on = draft.starts(do) if "ticks" in do else []
            say = [{"text": do["ticks"][x]} for x in on] + [x for text in do.get("say") or [] for x in rows(text)]
            for name, text in words.items():
                title = f"{name[:1].upper()}{name[1:]}:"
                if name in blank:  # chosen from a list
                    say.append({"text": f"{title} {text.strip() or blank[name]}"})
                elif text.strip():
                    say += [{"text": title, "style": "dim"}, *rows(text)]
            params = {"method": do["method"], "desk": do["desk"], **(do.get("params") or {}), **({"starters": on} if on else {}), **words}
            if draft.fields and draft.fieldBase is not None:
                params["base"] = dict(draft.fieldBase)
            self.box = Confirm(do, say, params, self.clock())
        elif do["act"] == "press":
            on, words = draft.ticked(do), draft.reply.strip()
            if not words and "button" not in do:
                self.note = "Write your reply first."
                return
            if not on:
                self.note = "Tick a card first."
                return
            params = {"method": "answer", **to, "label": do["key"].removeprefix("label."), "by": secrets.token_hex(8), "cards": [c[:3] for c in on],
                      **({"button": do["button"]} if "button" in do else {}), **({"text": draft.reply} if words else {})}
            self.box = Confirm({**do, "title": f"Send this answer to {len(on)}? {do.get('button', 'Your reply')}"},
                               [*({"text": c[3]} for c in on), *([{"text": "Your words:", "style": "dim"}, *rows(draft.reply)] if words else [])], params, self.clock())
        elif form:
            do = {**do, "title": do.get("send") or do["title"]}
            params = {**draft.answer(form, do.get("button")), **to}
            if params.keys() <= {"method", "card", "desk", "key"}:
                self.note = "Choose an answer or write a reply first."
                return
            self.box = Confirm(do, draft.said(form, params), params, self.clock())
        else:
            self.note = "This card takes no answer now."

    def chose(self, draft, do, value):
        """One of a list, picked or typed. While a save is on its way the saved values are about to change, so also those are kept."""
        def put(name, value, saved):
            draft.put(name, value, None if self.sending else saved, do["base"])
        if draft.fields.get(do["name"], do["saved"]) != value:
            for name, saved in (do.get("with") or {}).items():  # another agent has other models
                put(name, saved if value == do["saved"] else "", saved)
                draft.find.pop(name, None)
        put(do["name"], value, do["saved"])

    def choose(self, do):
        """A part of the answer, or a question."""
        act = do["act"]
        draft = self.draft(do)
        if act not in ("ask", "undo", "field", "find", "set", "do"):
            draft.sent = False
        if act == "old":
            draft.reply = "\n\n".join(x for x in (draft.reply, draft.old.pop(do["i"])) if x.strip())
            do = {**do, "act": "reply"}
            act = "reply"
        if act == "pick":
            draft.pick(do)
            if not do.get("multi") and draft.picks[do["q"]]:
                self.onward(do, draft)
        elif act == "tick":
            if draft.ticks is not None:  # None: the cards are still being read
                draft.ticks[do["id"]] = not draft.ticks.get(do["id"])
        elif act == "skip":
            draft.skips ^= {do["i"]}
        elif act == "unedit":
            draft.edits.pop(do["i"], None)
        elif act == "set" and "saved" in do:
            self.chose(draft, do, do["value"])
        elif act == "set":
            if draft.fields.get(do["name"]) == do["value"]:
                draft.fields.pop(do["name"], None)
            else:
                draft.fields[do["name"]] = do["value"]
        elif act in ("send", "undo", "do", "press"):
            self.confirm(do)
        else:
            text = {"ask": lambda: draft.question, "reply": lambda: draft.reply, "other": lambda: draft.other.get(do["q"], ""),
                    "field": lambda: draft.fields.get(do["name"], ""), "find": lambda: draft.find.get(do["name"], ""),
                    "edit": lambda: draft.edits.get(do["i"]) or self.drafted(do)}[act]()
            self.box = Editor(do if act in ("ask", "field", "find") else {**do, "card": draft.card}, text)

    def onward(self, do, draft):
        """After a pick the selection goes to the next question without an answer, or to the row that sends them."""
        left = [q["id"] for q in ((self.cards.get((do["desk"], do["key"])) or {}).get("form") or {}).get("questions") or []
                if not draft.picks.get(q["id"]) and q["id"] not in draft.on]
        to = next((i for i, x in enumerate(self.right.lines) if (got := x.get("do") or {}).get("key") == do["key"]
                   and (got.get("act") == "pick" and got["q"] == left[0] if left else got.get("act") == "send")), None)
        if to is not None:
            self.right.cur, self.onto = to, (self.clock(), self.right.lines[to].get("id"), self.pressed)
            self.right.reveal()

    def repeats(self, cell=None):
        """Whether this is the press that made a pick once more, as of a double click or a key held down, now that the selection
        moved on by itself: it answers nothing. A press elsewhere, or after any other key, counts at once."""
        at, line, was = self.onto or (-AGAIN, None, None)
        pane = self.right if self.reading else self.left
        same = bool(was) and was[1] == cell[1] and near(was, cell) if cell else not was and pane.cur is not None and pane.lines[pane.cur].get("id") == line
        self.onto = (self.clock(), line, was) if same and self.clock() - at < AGAIN else None
        return bool(self.onto)

    def leave(self):
        """Back to the list; the card beside it shows from its top."""
        was, self.reading, self.right, self.trail = self.reading, False, Pane(REACH), []
        if was:
            self.looked()

    def looked(self):
        """The orchestrator hears which card is open when the maintainer speaks of "this": the page's focus."""
        desk, key = self.open or ("", "")
        on = self.reading and key and key not in PLACES and desk not in ("manage", "all") and not key.startswith("instructions.")
        now = (desk, key) if on else None
        if now != self.told:
            for gone in [self.told] if self.told and (not now or now[0] != self.told[0]) else []:
                self.quiet.append({"method": "focus", "desk": gone[0], "key": None})
            if now:
                self.quiet.append({"method": "focus", "desk": desk, "key": key})
            self.told = now

    def next(self, by):
        """The card that waits after the open one, or before it."""
        wait = self.waiting()
        at = next((i for i, d in enumerate(wait) if (d["desk"], d["key"]) == self.open), -1 if by > 0 else 0)
        if wait:
            to = wait[(at + by) % len(wait)]
            self.go(to)
            self.trail = []
            self.left.cur = next((i for i, x in enumerate(self.left.lines) if x.get("do") == to), self.left.cur)
            self.left.reveal()
        else:
            self.note = "No card waits."

    def go(self, do):
        try:
            if "act" in do:
                self.choose(do)
            elif "fold" in do:
                name, view = folding(do), self.cards.get(self.open) if self.reading else self.list
                was = next((s.get("group") or {} for s in (view or {}).get("sections") or [] if clean(s.get("title")) == do["fold"]), {}).get("open", False)
                self.folds[name] = not self.folds.get(name, was)
                for desk in do.get("desks") or []:
                    self.quiet.append({"method": "folds.set", "desk": desk, "folded": {do["group"]: not self.folds[name]}})
            elif "key" in do:
                if self.reading and self.open and self.open != (do["desk"], do["key"]):
                    self.trail.append(self.open)
                self.show(do)
                self.reading = True
                self.looked()
            elif "session" in do:
                self.note = self.act["session"](do["session"], do.get("profile"))
            else:
                self.note = next((self.act[k](do[k]) for k in ("url", "page", "copy") if k in do), "")
        except aoe.Failed as e:
            self.note = f"That did not work: {e}"


class Feed(threading.Thread):
    """Asks for the list and the open card, every few seconds and at once for another card."""

    def __init__(self, poke, own=False):
        super().__init__(daemon=True)
        self.own = own  # it is the page's terminal view
        self.poke, self.want, self.order, self.due, self.got, self.told, self.style = poke, None, None, threading.Event(), queue.SimpleQueue(), queue.SimpleQueue(), PLAIN
        self.quiet, self.chosen, self.tab = queue.SimpleQueue(), None, None

    def ask(self, want, order=None, chosen=None, tab=None):
        """chosen: what the open desk's choices depend on (App.chosen). tab: the active desk tab."""
        if (want, order, chosen, tab) != (self.want, self.order, self.chosen, self.tab):
            self.want, self.order, self.chosen, self.tab = want, order, chosen, tab
            self.due.set()

    def send(self, do, params):
        """Beside the looks: it can take a while."""
        def go():
            error, lost, note = "", False, ""
            try:
                error, note = aoe.act(params)
            except aoe.Failed as e:
                error, lost = str(e), True
            self.told.put((do, params, error, lost, note))
            self.due.set()
            self.poke()
        threading.Thread(target=go, daemon=True).start()

    def whisper(self):
        """One after the other, so that the last one said is the last one heard; the latest of each kind again until it is taken."""
        waits = {}  # what it is about -> it, and how often it was refused
        while True:
            try:
                p = self.quiet.get(timeout=EVERY if waits else None)
                while True:
                    waits[p["method"], p["desk"], *p.get("folded", ())] = p, 0
                    p = self.quiet.get_nowait()
            except queue.Empty:
                pass
            for about, (p, n) in list(waits.items()):
                try:
                    if aoe.act(p)[0] and n < REFUSALS:
                        waits[about] = p, n + 1
                    else:
                        del waits[about]
                except aoe.Failed:
                    pass

    def run(self):
        threading.Thread(target=self.whisper, daemon=True).start()
        self.style = look(*aoe.theme())
        while True:
            self.due.clear()
            want, chosen, view, card, error = self.want, self.chosen or {}, None, None, ""
            try:
                card = aoe.view(*want, **chosen) if want else None
                view = aoe.view(order=self.order, tab=self.tab, own=self.own)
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


def loop(app, ours, own=False):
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
    feed, last, rest, decoded = Feed(poke, own), None, "", codecs.getincrementaldecoder("utf-8")("replace")
    feed.start()
    size, out, fresh, until, reported = None, [], True, None, -REPORTED
    while True:
        if fresh:
            size, app.style = os.get_terminal_size(), feed.style
            out = painted(app.draw(*size), app.style)
        feed.ask(app.open, app.order, app.chosen(), app.tab)
        if (size, out) != last:
            last = size, out
            sys.stdout.write("\x1b[?2026h\x1b[H" + "\r\n".join(x + "\x1b[K" for x in out) + "\x1b[J\x1b[?2026l")
            sys.stdout.flush()
        while app.out:
            feed.send(*app.out.pop(0))
        while app.quiet:
            feed.quiet.put(app.quiet.pop(0))
        tick = app.ticks()
        waits = [PULL] * bool(app.pulls()) + ([] if until is None else [max(0, until - time.monotonic())]) + ([] if tick is None else [tick])
        ready = select.select([0, r], [], [], min(waits) if waits else None)[0]
        fresh = app.pull() or r in ready or tick is not None
        if until is not None and time.monotonic() >= until and 0 not in ready:  # timed out, and nothing more of it is on its way
            (got, rest), until = keys(rest, over=True), None
            fresh = app.typed(got) or fresh
        if r in ready:
            os.read(r, 4096)
            while not feed.got.empty():
                app.took(*feed.got.get())
            while not feed.told.empty():
                app.sent(*feed.told.get())
            app.late = version() not in (None, ours) and START.is_file()
            if app.late and not (app.box or app.grip or app.sending or app.unsent()):
                return  # an update: start its program
        if 0 in ready:
            data = os.read(0, 65536)
            if not data:
                sys.exit(0)
            late = until is not None and time.monotonic() >= until
            got, rest = joined(rest, decoded.decode(data), late)
            now = time.monotonic()
            if any(isinstance(x, tuple) and len(x) == 4 for x in got):
                reported = now
            # Alt and [ or O begin like a sequence too, so those wait no longer than an Esc
            until = None if not rest else now + PASTED if len(rest) > 2 else max(now + ESCAPED, reported + REPORTED)
            fresh = app.typed(got) or fresh
            if app.done:
                sys.exit(0)


def main():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("desk-terminal needs a terminal: start it as a session in aoe")
    old = termios.tcgetattr(0)
    tty.setraw(0)
    sys.stdout.write("\x1b[?1049h\x1b[?25l" + MOUSE_ON + PASTE_ON)
    try:
        loop(App(), version(), "page" in sys.argv[1:])
    finally:
        sys.stdout.write(PASTE_OFF + MOUSE_OFF + "\x1b[0m\x1b[?1049l\x1b[?25h")
        sys.stdout.flush()
        termios.tcsetattr(0, termios.TCSADRAIN, old)
    os.execv(START, [str(START), *sys.argv[1:]])


if __name__ == "__main__":
    main()
