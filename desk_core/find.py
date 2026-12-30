"""Finding a card in aoe's search (Cmd+K): aoe sends what the maintainer types (`desks.find` in aoe-plugin.toml), and gets
rows of plain text, each with the page link it opens. The link of an old answer, as "build.w90.3", names a closed card by
its number. What was typed is never logged or kept."""
import html
import re
import unicodedata

from . import slots, state
from .card import summary as answer_line

LIMIT, BYTES = 50, 120 * 1024  # of an answer: aoe takes as many results, and 128 KiB
TITLE, DETAIL, META = 200, 300, 80  # characters; aoe cuts what is longer
LEAD = 24  # characters shown before the matching place in a longer text
NEAR = 3  # letters from which a word may have a wrong one
FEW = 6  # words at most among which typing errors are looked for: more are a pasted text
KEY, REF, NAME, SAID, TEXT = range(5)  # where a word was found, the best place first
TAG = re.compile(r"<!--.*?-->|</?[a-z][^>]*>", re.S | re.I)
LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "ı": "i", "æ": "ae", "œ": "oe", "þ": "th"})
ROUND = re.compile(r"(.+)\.(\d{1,9})")
ADDRESS = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([\w.-]+/[\w.-]+)/(pull|issues)/(\d+)(?:[/?#].*)?")


class Whole(str):
    """A PR's or an issue's full name, from its address: no longer number fits."""


def bare(s):
    """In lower case and without accents."""
    s = str(s or "").casefold()
    if s.isascii():
        return s
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).translate(LETTERS)


def text(*parts):
    """Markdown and HTML as text to look in."""
    s = TAG.sub(" ", "\n".join(str(p) for p in parts if p))
    return bare(html.unescape(s).replace("*", "").replace("`", ""))


def meant(word):
    """What a typed word is looked for as: of a pasted GitHub address the PR or issue, as "acme/widgets#811" or in an address."""
    m = ADDRESS.fullmatch(word)
    return [Whole(f"{m[1]}#{m[3]}"), Whole(f"{m[1]}/{m[2]}/{m[3]}")] if m else [word]


def line(s):
    return " ".join(str(s or "").split())


def said(a):
    """The maintainer's answer in their own words: what they chose, then what they wrote."""
    parts = [a.get("button"), *(x for q in a.get("answers") or [] for x in (*q.get("picks", []), q.get("other"))), a.get("text")]
    return line(" · ".join(line(p) for p in parts if line(p)) or answer_line(a))


def of_card(c):
    return text(c.get("body"), *(x for q in c.get("questions") or [] for x in (q.get("header"), q.get("text"))),
                *(b.get("label") for b in c.get("buttons") or []), *(r.get("body") for r in c.get("replies") or []),
                *(r.get("text") for r in c.get("reports") or []))


def edits(a):
    return text(*(r.get("body") for r in a.get("replies") or []))


class Entry:
    """An item as the search looks at it: read once for each change of the item."""

    def __init__(self, it):
        self.version = version(it)
        key, repo = bare(it["key"]), bare(it.get("repo"))
        numbers = [*((repo, it.get(k)) for k in ("num", "pr", "issue")), *((bare(x["repo"]), x["pr"]) for x in it.get("otherPrs") or []),
                   *(("", n) for n in re.findall(r"^[a-z]+(\d+)$", key))]  # 493 finds w493 too
        self.keys = {key, *(k for r, n in numbers if n for k in (f"{n}", f"#{n}", *(f"{x}#{n}" for x in (r, r.split("/")[-1]) if x)))}
        self.title = bare(it.get("title"))
        ctx = it.get("context") or {}
        self.text = text(it.get("note"), it.get("result"), it.get("repo"), it.get("author"), *(ctx.get(k) for k in ("about", "origin", "now")),
                         *(x.get("text") for x in it.get("feed") or []))
        a, c = it.get("answer"), it.get("card")
        self.rounds = [{"n": h.get("n"), "said": said(h["answer"]) if h.get("answer") else "", "at": (h.get("answer") or {}).get("at") or h.get("closedAt"),
                        "ask": state.card_ask({"card": h}), "text": of_card(h) + edits(h.get("answer") or {})} for h in reversed(it.get("history") or [])]
        # the item as it is now goes first: its open card, or that none is
        self.rounds.insert(0, {"n": None, "said": said(a) if a else "", "at": (a or {}).get("at"), "ask": state.card_ask({**it, "card": c}),
                               "text": of_card(c or {}) + edits(a or {})})
        for r in self.rounds:
            r["words"] = bare(r["said"])
        self.tokens = set(re.findall(r"\w+", " ".join([self.title, self.text, *(f"{r['words']} {r['text']}" for r in self.rounds)])))

    def place(self, forms):
        """Where one typed word is, in any of its forms, or None."""
        if any(f in self.keys for f in forms):
            return KEY
        if any(has(k, f, True) for f in forms if re.search(r"\d", f) for k in self.keys):
            return REF
        for at, where in ((NAME, [self.title]), (SAID, [r["words"] for r in self.rounds]), (TEXT, [self.text, *(r["text"] for r in self.rounds)])):
            if any(has(s, f) for f in forms for s in where):
                return at
        return None

    def best(self, words, places, open_):
        """The card a hit is about: the one with most of the words in its answer, then in its text. Else the open one, or
        the last that was answered. Words of the title lead to no other card than the open one."""
        rounds = self.rounds
        if not open_ and not rounds[0]["said"]:
            rounds = sorted(rounds, key=lambda r: not r["said"])  # stable: the newest answered one first

        other = [forms for forms, at in zip(words, places) if at > NAME]

        def hits(r):
            return tuple(sum(any(has(r[k], f) for f in forms) for forms in of) for k, of in (("words", other if open_ else words), ("text", other)))
        return max(rounds, key=hits)


def version(it):
    last = (it.get("feed") or [{}])[-1]  # its words too: lastFeed counts in seconds
    return it.get("updatedAt"), it.get("state"), it.get("lastFeed"), last.get("text"), len(it.get("history") or [])


def has(s, word, starts=False):
    """Whether it is in there; one of two letters only where a word begins."""
    if isinstance(word, Whole):
        return word in s and bool(re.search(rf"(?<![\w.-]){re.escape(word)}(?!\d)", s))
    if starts:
        return s.startswith(word)
    return word in s if len(word) > 2 else word in s and bool(re.search(rf"(?<!\w){re.escape(word)}", s))


def near(w, t):
    """Whether one wrong, missing, extra or swapped letter makes the typed word this one, or how a longer one begins."""
    if abs(len(t) - len(w)) > 1 and (len(w) < 5 or len(t) < len(w)):
        return False
    i = next((i for i, (a, b) in enumerate(zip(w, t)) if a != b), min(len(w), len(t)))
    same = t.startswith if len(w) >= 5 else lambda rest, at: t[at:] == rest
    return same(w[i + 1:], i + 1) or same(w[i:], i + 1) or same(w[i + 1:], i) or t[i:i + 2] == w[i:i + 2][::-1] and same(w[i + 2:], i + 2)


def window(s, words):
    """A longer text from shortly before the first of the words on, so that it is in view."""
    low, at = "", []
    for i, c in enumerate(s):
        b = bare(c)
        low += b
        at += [i] * len(b)
    first = min((at[low.find(f)] for forms in words for f in forms if f and f in low), default=0)
    if first > 2 * LEAD:
        cut = s.rfind(" ", 0, first - LEAD) + 1 or first
        s = "…" + s[cut:]
    return s


class Finder:
    def __init__(self, host):
        self.host, self.entries = host, {}

    def items(self):
        """Every item of the desks that are on, with its entry."""
        old, self.entries = self.entries, {}
        for did, w in self.host.workers.items():
            for key, it in w.store.items.items():
                e = old.get((did, key))
                self.entries[did, key] = e = e if e and e.version == version(it) else Entry(it)
                yield w, it, e

    def find(self, params):
        q = params if isinstance(params, dict) else {}
        limit = q.get("limit") if isinstance(q.get("limit"), int) else LIMIT
        typed = [x for x in dict.fromkeys(x.strip(".,;:!?\"'()<>") for x in bare(q.get("query")).split()) if x.strip("#")]
        every = list(self.items())
        words = [meant(x) for x in typed]
        hits = self.hits(every, words)
        if not hits and len(typed) <= FEW:
            known = set().union(*(e.tokens for *_, e in every))
            words = [[x, *(t for t in known if near(x, t))] if len(x) >= NEAR and x.isalpha() else meant(x) for x in typed]
            hits = self.hits(every, words)
        hits.sort(key=lambda h: (h["rank"], not h["need"], -state.moment(h["at"])))
        out = [self.row(h, words) for h in hits[:max(1, min(limit, LIMIT))]]
        while state.compact(out) > BYTES:
            out.pop()
        return {"total": len(hits), "results": out}

    def hits(self, every, words):
        out = []
        for w, it, e in every if words else ():
            places = [e.place(forms) for forms in words]
            if None in places:
                continue
            open_ = (it.get("state") or "open") == "open"
            r = e.best(words, places, open_)
            need = open_ and not (r["n"] and r["said"])
            out.append({"w": w, "it": it, "round": r, "need": need, "rank": (min(places) if min(places) == KEY else REF, max(places), sum(places)),
                        "at": (it.get("card") or {}).get("at") or it.get("updatedAt") if need else
                        it.get("closedAt") if it.get("state") in state.ENDED else r["said"] and r["at"] or it.get("stageAt") or it.get("updatedAt")})
        return out

    def row(self, h, words):
        w, it, r = h["w"], h["it"], h["round"]
        ref = f"#{it['num']}" if it.get("num") else it["key"]
        link, old = slots.link_to(w.desk, it["key"]), r["n"] and (r["said"] or r["ask"])
        if old and slots.LINK_OK.match(f"{link}.{r['n']}") and link != w.desk.id:
            link = f"{link}.{r['n']}"
        detail = f"You: {window(r['said'], words)}" if r["said"] else window(r["ask"], words)
        return {"title": state.clip(line(it.get("title")) or it["key"], TITLE), **({"detail": state.clip(detail, DETAIL)} if detail else {}),
                "meta": state.clip(f"{ref} · {w.desk.title}" if len(self.host.registry) > 1 else ref, META),
                "status": self.status(h), **({"at": h["at"]} if h["at"] else {}), "link": link}

    def status(self, h):
        it = h["it"]
        if h["need"]:
            return {"text": "Needs you", "tone": "warn", "icon": "circle-dot"}
        if it.get("state") in state.ENDED:
            return {"text": "Done", "tone": "neutral", "icon": "check"} if it["state"] == "done" else {"text": "Dropped", "tone": "neutral", "icon": "x"}
        if h["round"]["said"]:
            return {"text": "Answered", "tone": "success", "icon": "check"}
        return {"text": state.GROUPS[state.group_of(it, h["w"].desk)], "tone": "info", "icon": "circle"}


def linked(w, link):
    """(the item's key, the closed card's number) of a link's part after the desk, as "w90.3"; (None, None) when the desk has
    no such item. A key can hold a dot itself, so the last part is a number only when the whole is no item."""
    keys = {slots.link_value(k): k for k in w.store.items}
    if link in keys:
        return keys[link], None
    m = ROUND.fullmatch(link)
    return (keys[m[1]], int(m[2])) if m and m[1] in keys else (None, None)


def opened(w, link):
    """What the page gets for a link: which item it is, and the closed card it names, which may be older than those the page
    has; `gone` when it is not kept."""
    key, n = linked(w, link)
    if not key:
        return {"gone": True}
    if n is None:
        return {"key": key}
    h = next((h for h in w.store.items[key].get("history") or [] if h.get("n") == n), None)
    return {"key": key, "n": n, **({"round": state.shown(h)} if h else {"gone": True})}
