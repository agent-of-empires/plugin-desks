"""The screen as text: a view's lines at a width, a pane that scrolls over them, and the frame around one or two panes."""
import json
import re

from .text import cell, cells, clean, fit, head, pad, wrap, wrapped

SPLIT = 100  # columns from which the list and the card stand side by side
# without aoe's theme: the terminal's own colours. fill: the selected thing; soft: the one under the mouse; rule: the line over the side the keys go to; mark: text selected with the mouse
PLAIN = {"base": "", "fill": "1;7", "soft": "22;97;100", "mark": "0;30;46", "rule": "1", "off": "2", "name": "1", "title": "1", "head": "1", "dim": "2", "code": "36", "warn": "33",
         "link": "4;36", "note": "36", "trouble": "31", "calm": "32", "add": "32", "del": "31"}
FAR = 1 << 20  # a cell past the end of any line
REACH = 3  # lines a step in a card may skip to the next thing to open, before it scrolls instead


def look(theme, few=False):
    """The styles in the colours of aoe's theme; few: as the nearest of the terminal's 256. On the theme's own background, so that
    its text can be read on any terminal."""
    need = ("background", "text", "accent", "title", "terminal_active", "branch", "waiting", "dimmed", "error", "running")
    c = {k: tuple(int(theme[k][i:i + 2], 16) for i in (1, 3, 5)) for k in need if re.fullmatch("#[0-9a-fA-F]{6}", str(theme.get(k)))}
    if len(c) < len(need):
        return PLAIN
    c["soft"] = soft(c["background"], c["text"], 1.8 if few else 1.3)
    c["ink"] = max((0, 0, 0), (255, 255, 255), key=lambda x: contrast(x, c["accent"]))

    def code(name, at=38):
        return f"{at};5;{nearest(c[name])}" if few else f"{at};2;" + ";".join(map(str, c[name]))
    return {"base": f"{code('text')};{code('background', 48)}", "fill": f"1;{code('ink')};{code('accent', 48)}", "soft": f"{code('text')};{code('soft', 48)}", "mark": f"0;{code('background')};{code('text', 48)}", "rule": "1;" + code("accent"),
            "off": code("dimmed"), "name": "1;" + code("title"), "title": "1", "head": "1;" + code("terminal_active"), "dim": code("dimmed"),
            "code": code("branch"), "warn": code("waiting"), "link": "4;" + code("branch"), "note": code("branch"), "trouble": code("error"),
            "calm": code("running"), "add": code("running"), "del": code("error")}


def soft(ground, text, enough):
    """The ground with as little of the text's colour as can be seen on it: a grey, so that a terminal of 16 colours has one too."""
    mixed = [tuple(round(g + (t - g) * i / 20) for g, t in zip(ground, text)) for i in range(1, 11)]
    return next((x for x in mixed if contrast(x, ground) >= enough), mixed[-1])


def contrast(a, b):
    def light(c):
        return sum(w * (x / 3294.6 if x <= 10 else ((x / 255 + .055) / 1.055) ** 2.4) for w, x in zip((.2126, .7152, .0722), c)) + .05
    return max(light(a), light(b)) / min(light(a), light(b))


def nearest(c):
    """The colour's place among the 256: in the cube of six steps, or on the greys."""
    steps = (0, 95, 135, 175, 215, 255)
    cube = [min(range(6), key=lambda i: abs(steps[i] - x)) for x in c]
    grey = min(range(24), key=lambda i: abs(8 + 10 * i - sum(c) / 3))

    def far(got):
        return sum((x - y) ** 2 for x, y in zip(got, c))
    return 232 + grey if far([8 + 10 * grey] * 3) < far([steps[i] for i in cube]) else 16 + 36 * cube[0] + 6 * cube[1] + cube[2]


def ink(style, s):
    return f"\x1b[{style}m{s}\x1b[0m" if style else s


def under(style, code):
    """The code for a piece of what the mouse is on."""
    return f"{code};{style['soft']}" if code else style["soft"]


def marked(pieces, span, style):
    """(code, text) pieces as a row, the characters from and to which are selected."""
    if not span:
        return "".join(ink(c, s) for c, s in pieces if s)
    out, at, (a, b) = [], 0, span
    for code, s in pieces:
        i, j = (max(0, min(len(s), x - at)) for x in (a, b))
        out += [ink(c, x) for c, x in ((code, s[:i]), (style["mark"], s[i:j]), (code, s[j:])) if x]
        at += len(s)
    return "".join(out)


def painted(rows, style):
    """The rows on the theme's background, to the end of each."""
    base = f"\x1b[0;{style['base']}m" if style["base"] else "\x1b[0m"
    return [base + x.replace("\x1b[0m", base) for x in rows]


def through(text, x):
    """The characters up to and with the one at a cell."""
    n = head(text, x) + 1
    while n < len(text) and not cell(text[n]):
        n += 1
    return min(n, len(text))


def folding(do):
    """Which fold it is: a group of the desks is one for each choice of desks."""
    return do["fold"], *do.get("desks", ())


def lines(view, width, folds=None, compact=False):
    """A view's lines: {text, style, id?, do?}; the ones with `do` can be selected, and every line of that thing has its `id`.
    compact: a line a row, cut to fit. folds: {folding(): whether it is open}, once that was chosen here.
    For a copy of the text: `in`, its indent; `gap`, what was dropped where it goes on from the line before; `pad`, the blanks before a note."""
    out, seen, width, owner = [], {}, width - 2, None

    def apart(text, note, room):
        """The text, the note at the end of the room, and the blanks between."""
        s = pad(text, room - cells(note) - 1) + " "
        return s + note, (len(fit(text, room - cells(note) - 1)), len(s))

    def add(text, style, do=None, indent=0, more=False, blanks=None):
        nonlocal owner
        name = do and json.dumps(do, sort_keys=True)
        if do:
            seen[name] = seen.get(name, 0) + 1
            name = f"{name}.{seen[name]}"
        owner = name if do else owner if more else None
        indent = min(indent, width // 4)
        room = width - indent
        for i, (gap, x) in enumerate([("", fit(text, room))] if compact else wrapped(text, room)):
            out.append({"text": " " * indent + x, "style": style, "in": indent, **({"id": owner} if owner else {}), **({"do": do} if do and i == 0 else {}),
                        **({"gap": gap} if i else {}), **({"pad": tuple(indent + n for n in blanks)} if blanks else {})})
    for s in view.get("sections") or []:
        title, note, rows = clean(s.get("title")), clean(s.get("note")), s.get("rows") or []
        if out:
            out.append({"text": "", "style": None})
        group = s.get("group") or {}
        fold = {"fold": title, **({"group": group["name"], "desks": group["desks"]} if group else {})} if s.get("fold") else None
        shut = fold and not (folds or {}).get(folding(fold), group.get("open", False))
        if title:
            title = f"{'▸' if shut else '▾'} {title}" if fold else title
            gap, blanks = width - cells(title) - cells(note), None
            if note and (gap > 0 or compact):
                title, blanks = apart(title, note, width)
            elif note:
                title = f"{title} ({note})"
            add(title, "head", fold or s.get("open"), blanks=blanks)
        if shut:
            continue
        for r in rows:
            do, text = r.get("open"), clean(r.get("text"))
            live = "● " if r.get("live") else ""
            end, blanks = clean(r.get("note")), None
            if end and compact:
                (text, blanks), live = apart(live + text, end, width - min(int(r.get("indent") or 0), width // 4)), ""
            elif end:
                text = f"{text} ({end})"
            add(live + text, r.get("style") or ("link" if do and ("url" in do or "page" in do) else None), do,
                int(r.get("indent") or 0), bool(r.get("more")), blanks)
            if r.get("sub"):
                add(clean(r["sub"]), "warn", indent=4, more=True)
            if r.get("aside"):
                add(clean(r["aside"]), "code", indent=4, more=True)
    return out


class Pane:
    """A window over lines, with the selected one."""

    def __init__(self, reach=None):
        self.lines, self.height, self.top, self.cur, self.reach = [], 1, 0, None, reach
        self.sel, self.held = None, False  # where the selected text begins and ends, as (line, cell); whether the button is still down

    def show(self, new, height):
        """New lines: the selection stays on the same thing, or where it was. Text being selected holds the lines as they are."""
        if self.held:
            new = self.lines
        elif self.sel:
            a, b = min(self.sel)[0], max(self.sel)[0] + 1
            if [x["text"] for x in self.lines[a:b]] != [x["text"] for x in new[a:b]]:
                self.sel = None
        old = self.lines[self.cur].get("id") if self.cur is not None and self.cur < len(self.lines) else None
        shown = self.target()
        self.lines, self.height = new, max(1, height)
        at = next((i for i, x in enumerate(new) if old and x.get("id") == old), None)
        if at is None and (self.cur is not None or self.reach is None):
            can = [i for i, x in enumerate(new) if x.get("do")]
            at = min(can, key=lambda i: abs(i - (self.cur or 0))) if can else None
        moved, self.cur = at != self.cur, at
        self.scroll(0)
        if moved or shown and not self.target():  # a smaller window must not hide it; the wheel may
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

    def spot(self, x, y):
        """The text's place at a cell of the window, or the nearest beyond its edges."""
        i = self.top + max(0, min(y, self.height - 1))
        if i >= len(self.lines) or y >= self.height:
            return max(0, min(i, len(self.lines) - 1)), FAR
        return i, max(0, x - 2) if y >= 0 else 0

    def span(self, i):
        """The characters of a line that are selected: (from, to)."""
        if not self.sel or not min(self.sel)[0] <= i <= max(self.sel)[0] or i >= len(self.lines):
            return None
        (first, x), (last, y) = sorted(self.sel)
        text, least = self.lines[i]["text"], self.lines[i].get("in", 0)
        a, b = head(text, x) if i == first else 0, through(text, y) if i == last else len(text)
        return max(a, least), max(b, least)

    def words(self):
        """The selected text as it was before it was laid out: paragraphs whole, no blanks around."""
        rows = [(x, *self.span(i)) for i, x in enumerate(self.lines) if self.span(i)]
        least, out = min((x["in"] for x, a, b in rows if b > a), default=0), ""
        for n, (x, a, b) in enumerate(rows):
            i, j = x.get("pad", (b, b))
            s = x["text"][a:b] if not a < i < j < b else f"{x['text'][a:i]} {x['text'][j:b]}"
            out += s if not n else x["gap"] + s if "gap" in x else "\n" + " " * (x["in"] - least if s else 0) + s
        return "\n".join(x.rstrip() for x in out.split("\n")).strip("\n")

    def around(self, spot, whole):
        """Select the word at a place, or the whole paragraph."""
        i, x = spot
        text = self.lines[i]["text"] if i < len(self.lines) else ""
        a = b = head(text, x)
        if whole:
            first = last = i
            while "gap" in self.lines[first]:
                first -= 1
            while last + 1 < len(self.lines) and "gap" in self.lines[last + 1]:
                last += 1
            self.sel = (first, 0), (last, FAR)
        elif text[a:a + 1].strip():
            while a and text[a - 1] != " ":
                a -= 1
            while b + 1 < len(text) and text[b + 1] != " ":
                b += 1
            self.sel = (i, cells(text[:a])), (i, cells(text[:b]))

    def target(self):
        visible = self.cur is not None and self.top <= self.cur < self.top + self.height
        return self.lines[self.cur].get("do") if visible else None

    def drawn(self, width, style, active=True, over=None, down=False):
        """The window's rows, each `width` cells wide, with their styles: the selected thing filled while the keys come here, with an edge while not.
        over: the id of the thing under the mouse; down: so is the button, which fills it too."""
        out, name = [], self.lines[self.cur].get("id") if self.cur is not None and self.cur < len(self.lines) else None
        for i in range(self.top, self.top + self.height):
            x = self.lines[i] if i < len(self.lines) else {"text": "", "style": None}
            on = name and x.get("id") == name
            lit = over and x.get("id") == over
            span = self.span(i)
            span = span and (span[0] + 2, span[1] + 2)
            if on and active or lit and down:
                out.append(marked([(style["fill"], pad(("▸ " if on and i == self.cur else "  ") + x["text"], width))], span, style))
                continue
            code, text = style.get(x.get("style")), fit(x["text"], width - 2)
            if on and i == self.cur:
                code = f"{code};1" if code else "1"
            words = text.lstrip()
            pieces = [(style["rule"], "▌"), ("", " ")] if on else [("", "  ")]
            pieces += [("", text[:len(text) - len(words)]), (code, words), ("", " " * (width - 2 - cells(text)))]
            out.append(marked([(under(style, c) if lit else c, s) for c, s in pieces], span, style))
        return out

    def more(self):
        return self.top + self.height < len(self.lines)


def titled(name, width, style, active, over=False, down=False):
    """A side's name on a line, which stands out while the keys go there. over, down: the mouse is on it, and its button down."""
    bar, line, word = ("━", style["rule"], style["name"]) if active else ("─", style["off"], style["off"])
    name, gap = fit(name, max(0, width - 4)), " "
    if over:
        line, word = (style["fill"],) * 2 if down else (under(style, line), under(style, word))
        gap = ink(style["fill"] if down else style["soft"], gap)
    return f"{ink(line, bar)}{gap}{ink(word, name)}{gap}{ink(line, bar * (width - cells(name) - 3))}" if width > 6 else ink(line, bar * width)


def keybar(hints, cols, style, most=1, over=None, down=False, marker="help"):
    """The keys, in as many rows as they need and may have, and where each stands: (rows, {(row, from, to): what a click on it presses}).
    over: what the one under the mouse presses; down: so is the button. A hint that does not fit leaves `… ?` at the end:
    the bar never drops an action silently; marker is what a click on `?` presses, None when it is inert."""
    rows_h, at, dropped = [[]], 0, False
    for item in hints:
        key, word = item[0], item[1]
        n = cells(f"{key} {word}")
        if at + n > cols:
            if not rows_h[-1] or n > cols or len(rows_h) == most:
                dropped = True
                break
            rows_h.append([])
            at = 0
        rows_h[-1].append(item)
        at += n + 2
    if dropped:
        row = rows_h[-1]
        width = lambda items: sum(cells(f"{k} {w}") for k, w, _ in items) + 2 * (len(items) - 1)
        while row and width(row) + 2 + 3 > cols:
            row.pop()
        rows_h[-1] = [*row, ("…", "?", marker)]
    out, spots = [], {}
    for r, items in enumerate(rows_h):
        pieces_out, from_ = [], 0
        for key, word, press in items:
            n = cells(f"{key} {word}")
            pieces = [(style["name"], key), ("", " "), (style["dim"], word)]
            if press and press == over:
                pieces = [(style["fill"], f"{key} {word}")] if down else [(under(style, c), s) for c, s in pieces]
            pieces_out.append("".join(ink(c, s) for c, s in pieces))
            if press:
                spots[r, from_, from_ + n] = press
            from_ += n + 2
        out.append("  ".join(pieces_out))
    return out, spots


def tabbar(tabs, active, cols, style, over=None, down=False):
    """One row of tabs: the active tab is always fully drawn, and a clipped bar ends with `…`.
    Returns (row, [(from, to, press)]), the press being `tab:<desk>` when a tab is clicked."""
    if not tabs:
        return None, []
    pieces = []
    for t in tabs:
        n = t.get("needs") or 0
        text = f"{'▸ ' if t.get('desk') == active else ''}{clean(t.get('title'))}" + (f" {n}" if n else "")
        pieces.append((t.get("desk"), text))
    ids = [d for d, _ in pieces]
    at = ids.index(active) if active in ids else 0

    def render(chosen):
        body = " · ".join(pieces[i][1] for i in chosen)
        return ("… " if chosen[0] > 0 else "") + body + (" …" if chosen[-1] < len(pieces) - 1 else "")

    chosen = list(range(len(pieces)))
    if cells(render(chosen)) > cols:
        chosen = [at]
        room = True
        while room:
            room = False
            for cand in ([chosen[0] - 1] if chosen[0] > 0 else []) + ([chosen[-1] + 1] if chosen[-1] < len(pieces) - 1 else []):
                trial = sorted([*chosen, cand])
                if cells(render(trial)) <= cols:
                    chosen, room = trial, True
            if len(chosen) == len(pieces) and chosen == list(range(len(pieces))):
                break
    # fit the titles into the room left by the markers and separators
    left = 2 if chosen[0] > 0 else 0
    right = 2 if chosen[-1] < len(pieces) - 1 else 0
    room = max(0, cols - left - right - 3 * (len(chosen) - 1))
    raw = [cells(pieces[i][1]) for i in chosen]
    widths = list(raw)
    if sum(widths) > room:
        n = len(chosen)
        widths = [1] * n if room >= n else [0] * n
        extra = room - sum(widths)
        order = ([chosen.index(at)] if at in chosen else []) + [i for i in range(n) if i != (chosen.index(at) if at in chosen else -1)]
        for pos in order:
            if extra <= 0:
                break
            add = min(max(0, raw[pos] - widths[pos]), extra)
            widths[pos] += add
            extra -= add
    out, x, spots = [], 0, []

    def put(text, code, desk=None):
        nonlocal x
        a = x
        out.append(ink(code, text) if code else text)
        x += cells(text)
        if desk is not None:
            spots.append((a, x, f"tab:{desk}"))

    if chosen[0] > 0:
        put("… ", style["off"])
    for n, i in enumerate(chosen):
        if n:
            put(" · ", style["off"])
        desk, text = pieces[i]
        text = fit(text, widths[n]) if widths[n] > 0 else ""
        if desk == active or (over == f"tab:{desk}" and down):
            put(text, style["fill"], desk)
        elif over == f"tab:{desk}":
            put(text, style["soft"], desk)
        else:
            put(text, style["off"], desk)
    if chosen[-1] < len(pieces) - 1:
        put(" …", style["off"])
    return ("".join(out), spots) if x <= cols else ("", [])


def linked(note, cols):
    """A note's rows, with each piece of the address at its end a link to the whole: a terminal can't put a wrapped one together."""
    out, m = wrap(note, cols), re.search(r"https?://[!-~]+$", note)
    left = len(m[0]) if m else 0
    for i in range(len(out) - 1, -1, -1):
        n = min(left, len(out[i]))
        left -= n
        if n:
            out[i] = f"{out[i][:-n]}\x1b]8;;{m[0]}\x1b\\{out[i][-n:]}\x1b]8;;\x1b\\"
    return out


def frame(cols, rows, head, trouble, note, style, build, box, keys, tabs_row=None):
    """The whole screen: the count, what is wrong, the tab strip, build(height)'s rows, a note, the open box and keys' rows; and where the second begins."""
    head_rows = [ink(f"1;{style['warn']}" if head[:1].isdigit() else style["calm"], fit(head, cols))]
    trouble_rows = [ink(style["trouble"], x) for x in (wrap(trouble, cols)[:4] if trouble else [])]
    tab_rows = [tabs_row] if tabs_row is not None else []
    # a phone's browser takes a tap beside an address as one on it, so the keys keep their distance
    note_rows = [*linked(note, cols)[:5], ""] if note else []
    show = len(trouble_rows)
    if box:  # the open box stays in the frame: the note gives its rows first, before the box and keys
        room = max(0, rows - len(keys) - len(head_rows) - len(tab_rows) - min(len(trouble_rows), 4) - len(box) - 1)
        if len(note_rows) > room:
            keep = max(0, room - 1)  # the blank separator takes one row too
            note_rows = [*note_rows[:keep], ""] if keep else []
        show = min(show, max(0, rows - len(keys) - len(head_rows) - len(tab_rows) - len(note_rows) - len(box) - 1))
    foot = [ink(style["note"], x) for x in note_rows] + box
    top = [*head_rows, *trouble_rows[:show], *tab_rows]
    out = [*top, *build(max(1, rows - len(top) - len(foot) - len(keys))), *foot]
    return [*out[:max(0, rows - len(keys))], *keys][:rows], len(top)
