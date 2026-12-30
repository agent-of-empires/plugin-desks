"""What opens over the last lines: a field for words, and the confirm before anything is sent."""
from .screen import Pane, ink, lines, marked, through, titled
from .text import cells, clean, fit, head

KEYS = {"\x1b[D": "left", "\x1bOD": "left", "\x1b[C": "right", "\x1bOC": "right", "\x1b[A": "up", "\x1bOA": "up", "\x1b[B": "down", "\x1bOB": "down",
        "\x1b[H": "home", "\x1bOH": "home", "\x1b[1~": "home", "\x01": "home", "\x1b[F": "end", "\x1bOF": "end", "\x1b[4~": "end", "\x05": "end",
        "\x1b[5~": "pgup", "\x1b[6~": "pgdn", "\x7f": "back", "\x08": "back", "\x1b[3~": "del", "\x15": "cut", "\x17": "word", "\x1b\x7f": "word",
        "\r": "line", "\n": "line", "\x1b\r": "line"}


class Editor:
    """A field of several lines. It knows no key that sends."""
    def __init__(self, do, text):
        self.do, self.text, self.at, self.max = do, text, len(text), do["max"]
        self.width = 80
        self.sel, self.held, self.rows, self.first = None, False, [(0, len(text))], 0  # the selected text, as two places in it; the rows last drawn, and which was on top
        self.lead, self.page = 2, 5  # lines over them; text rows shown, one page of PgUp/PgDn

    @property
    def over(self):
        """How many characters too many it holds: nothing is cut, and it can't be sent so."""
        return max(0, len(self.text.strip()) - self.max)

    def insert(self, s):
        s = "\n".join(clean(x) for x in s.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
        self.text = self.text[:self.at] + s + self.text[self.at:]
        self.at += len(s)

    def key(self, raw):
        do = KEYS.get(raw)
        if do is None:
            if len(raw) == 1 and raw.isprintable():
                self.insert(raw)
            return
        start = self.text.rfind("\n", 0, self.at) + 1
        if do == "line":
            self.insert("\n")
        elif do in ("left", "right"):
            self.at = max(0, min(len(self.text), self.at + (1 if do == "right" else -1)))
        elif do == "home":
            self.at = start
        elif do == "end":
            end = self.text.find("\n", self.at)
            self.at = len(self.text) if end < 0 else end
        elif do in ("up", "down"):
            self.step(1 if do == "down" else -1)
        elif do in ("pgup", "pgdn"):
            for _ in range(max(1, self.page)):
                self.step(1 if do == "pgdn" else -1)
        elif do == "del":
            self.text = self.text[:self.at] + self.text[self.at + 1:]
        else:
            cut = self.at - 1
            if do == "cut":
                cut = start
            elif do == "word":
                cut = max(0, *(self.text[:self.at].rstrip().rfind(c) + 1 for c in " \n"))
            cut = max(0, cut)
            self.text, self.at = self.text[:cut] + self.text[self.at:], cut

    def layout(self):
        """The text's rows as (from, to), broken after spaces where it can be; a cell stays free for the cursor."""
        out, at = [], 0
        for x in self.text.split("\n"):
            end = at + len(x)
            while (n := head(self.text[at:end], self.width - 1)) < end - at:
                n = max(1, n)
                space = self.text.rfind(" ", at, at + n)
                n = n if space < 0 else space + 1 - at
                out.append((at, at + n))
                at += n
            out.append((at, end))
            at = end + 1
        return out

    def row(self, rows):
        return next(i for i in range(len(rows) - 1, -1, -1) if rows[i][0] <= self.at)

    def step(self, by):
        rows = self.layout()
        y = self.row(rows)
        col = cells(self.text[rows[y][0]:self.at])
        if 0 <= y + by < len(rows):
            a, b = rows[y + by]
            last = b - (y + by + 1 < len(rows) and rows[y + by + 1][0] == b)  # the end of a broken row is the next one's start
            self.at = min(last, a + head(self.text[a:b], col))

    def spot(self, x, y):
        a, b = self.rows[max(0, min(self.first + y, len(self.rows) - 1))]
        return min(b, max(a, a + through(self.text[a:b], x) - 1 if x >= 0 else a))

    def words(self):
        return self.text[min(self.sel):max(self.sel) + 1]

    def scroll(self, by):
        """It shows the cursor's row, so the mouse does not move it."""

    def drawn(self, cols, height, style):
        self.width = cols
        hint = f"{self.max:,} characters at most: {self.over:,} too many" if self.over else f"{len(self.text)}/{self.max}. {clean(self.do.get('hint'))}"
        out = [titled(clean(self.do["title"]), cols, style, True), ink(style["warn" if self.over else "dim"], fit(hint, cols))][:max(1, min(2, height - 1))]
        self.lead = len(out)
        rows, room = self.layout(), max(1, height - len(out))
        self.page = room
        y = self.row(rows)
        first = max(0, min(y - room + 1 + (y + 1 < len(rows)), len(rows) - room))
        first = min(first, y)
        self.rows, self.first = rows, first
        for i in range(first, first + room):
            a, b = rows[i] if i < len(rows) else (0, 0)
            s, k = self.text[a:b], self.at - a
            span = self.sel and (min(self.sel) - a, max(self.sel) + 1 - a)
            out.append(marked([("", s[:k]), ("7", s[k:k + 1] or " "), ("", s[k + 1:])] if i == y else [("", s)], span, style))
        return out


class Confirm:
    """What will be sent, whole. `y` sends it."""

    def __init__(self, do, rows, params, since):
        self.do, self.rows, self.params, self.since, self.pane = do, rows, params, since, Pane(0)

    def drawn(self, cols, height, style):
        top = titled(clean(self.do["title"]), cols, style, True)
        self.pane.show(lines({"sections": [{"rows": self.rows}]}, cols), max(1, height - 1))
        return [top, *self.pane.drawn(cols, style, False)][:max(1, height)]
