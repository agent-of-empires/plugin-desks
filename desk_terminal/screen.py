"""The screen as text: a view's lines at a width, a pane that scrolls over them, and the frame around one or two panes."""
import json

from .text import cells, clean, fit, pad, wrap

SPLIT = 100  # columns from which the list and the card stand side by side
STYLE = {"title": "1", "head": "1", "dim": "2", "code": "36", "warn": "33", "link": "36"}
REACH = 3  # lines a step in a card may skip to the next thing to open, before it scrolls instead


def lines(view, width, folds=frozenset(), compact=False):
    """A view's lines: {text, style, id?, do?}; the ones with `do` can be selected. compact: a line a row, cut to fit.
    folds: the folded sections that are open."""
    out, seen, width = [], {}, width - 2

    def add(text, style, do=None, indent=0):
        name = do and json.dumps(do, sort_keys=True)
        if do:
            seen[name] = seen.get(name, 0) + 1
            name = f"{name}.{seen[name]}"
        indent = min(indent, width // 4)
        room = width - indent
        for i, x in enumerate([fit(text, room)] if compact else wrap(text, room)):
            out.append({"text": " " * indent + x, "style": style, **({"do": do, "id": name} if do and i == 0 else {})})
    for s in view.get("sections") or []:
        title, note, rows = clean(s.get("title")), clean(s.get("note")), s.get("rows") or []
        if out:
            out.append({"text": "", "style": None})
        fold = {"fold": title} if s.get("fold") else None
        if title:
            title = f"{'-' if title in folds else '+'} {title}" if fold else title
            gap = width - cells(title) - cells(note)
            if note and (gap > 0 or compact):
                title = f"{pad(title, width - cells(note) - 1)} {note}"
            elif note:
                title = f"{title} ({note})"
            add(title, "head", fold)
        if fold and fold["fold"] not in folds:
            continue
        for r in rows:
            do, text = r.get("open"), clean(r.get("text"))
            live = "● " if r.get("live") else ""
            add(live + text, r.get("style") or ("link" if do and ("url" in do or "page" in do) else None), do, int(r.get("indent") or 0))
            if r.get("sub"):
                add(clean(r["sub"]), "warn", indent=4)
    return out


class Pane:
    """A window over lines, with the selected one."""

    def __init__(self, reach=None):
        self.lines, self.height, self.top, self.cur, self.reach = [], 1, 0, None, reach

    def show(self, new, height):
        """New lines: the selection stays on the same thing, or where it was."""
        old = self.lines[self.cur].get("id") if self.cur is not None and self.cur < len(self.lines) else None
        self.lines, self.height = new, max(1, height)
        at = next((i for i, x in enumerate(new) if old and x.get("id") == old), None)
        if at is None and (self.cur is not None or self.reach is None):
            can = [i for i, x in enumerate(new) if x.get("do")]
            at = min(can, key=lambda i: abs(i - (self.cur or 0))) if can else None
        moved, self.cur = at != self.cur, at
        self.scroll(0)
        if moved:
            self.reveal()

    def scroll(self, by):
        self.top = max(0, min(self.top + by, len(self.lines) - self.height))

    def reveal(self):
        if self.cur is not None:
            self.top = min(max(self.top, self.cur - self.height + 2), max(0, self.cur - 1))
            self.scroll(0)

    def move(self, by):
        """To the next line that can be selected, or, when none is near, by a line."""
        last = self.top + self.height
        start = self.cur if self.cur is not None and self.top <= self.cur < last else (self.top - 1 if by > 0 else last)
        to = next((i for i in (range(start + 1, len(self.lines)) if by > 0 else range(min(start, len(self.lines)) - 1, -1, -1))
                   if self.lines[i].get("do")), None)
        if to is not None and (self.reach is None or self.top - self.reach <= to < last + self.reach):
            self.cur = to
            self.reveal()
        else:
            self.scroll(by)

    def target(self):
        visible = self.cur is not None and self.top <= self.cur < self.top + self.height
        return self.lines[self.cur].get("do") if visible else None

    def drawn(self, width, active=True):
        """The window's rows, each `width` cells wide, with their styles."""
        out = []
        for i in range(self.top, self.top + self.height):
            x = self.lines[i] if i < len(self.lines) else {"text": "", "style": None}
            on = i == self.cur and x.get("do")
            codes = [c for c in (STYLE.get(x["style"]), "7" if on and active else None) if c]
            s = pad(("▸ " if on else "  ") + x["text"], width)
            out.append(f"\x1b[{';'.join(codes)}m{s}\x1b[0m" if codes else s)
        return out

    def more(self):
        return self.top + self.height < len(self.lines)


def frame(cols, rows, head, trouble, note, keys, build):
    """The whole screen: the count, what is wrong, build(height)'s rows, a note and the keys."""
    top = [f"\x1b[{'1;33' if head[:1].isdigit() else '32'}m{fit(head, cols)}\x1b[0m"]
    top += [f"\x1b[31m{x}\x1b[0m" for x in (wrap(trouble, cols)[:3] if trouble else [])]
    foot = [f"\x1b[36m{x}\x1b[0m" for x in (wrap(note, cols)[:5] if note else [])] + [f"\x1b[2m{fit(keys, cols)}\x1b[0m"]
    body = build(max(1, rows - len(top) - len(foot)))
    out = [*top, *body, *foot]
    return out if len(out) <= rows else [*out[:max(0, rows - 1)], out[-1]][:rows]
