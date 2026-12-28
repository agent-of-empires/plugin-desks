"""What the maintainer puts together for one card and has not sent. The worker checks it, as it checks the page's (Host.act)."""
from .text import clean


class Draft:
    def __init__(self):
        self.card = None  # the number of the card the picks are for
        self.reply, self.question, self.sent = "", "", False
        self.old = []  # words for a card that is gone
        self.find = {}  # name -> what its choices are searched for
        self.fields = {}  # name -> words for what a row sends, changed from the row's value
        self.fieldBase = None  # the saved overrides the field drafts started from
        self.baseFields = set()  # the fields covered by fieldBase
        self.ticks = None  # which of a label's cards the answer is for, or which desks to start
        self.gave = {}  # an answer to a label -> its words, for an Undo
        self.clear()

    def clear(self):
        self.picks, self.other, self.on, self.edits, self.skips = {}, {}, set(), {}, set()

    def state(self):
        """What the answer is made of, to see whether it has changed."""
        return repr((self.card, self.reply, self.old, self.picks, self.other, sorted(self.on), self.edits, sorted(self.skips)))

    def unsent(self):
        """Whether there is an answer that has not gone."""
        return not self.sent and bool(self.reply.strip() or self.old or any(self.picks.values()) or self.on or self.edits or self.skips)

    def see(self, form):
        """The card as it is now. Another one than the picks are for: those go, and the words stay."""
        if not form or form["card"] == self.card:
            return
        if self.sent:
            self.reply = ""
        else:
            self.old += [x for x in (*self.other.values(), *self.edits.values()) if x.strip()]
        self.clear()
        self.card, self.sent = form["card"], False

    def put(self, name, value, saved, base=None):
        """A field's new value; the saved one again is no change. base: the saved values it was chosen beside."""
        if value == saved:
            self.fields.pop(name, None)
            self.baseFields.discard(name)
            if not self.baseFields:
                self.fieldBase = None
            return
        if base is not None:
            if self.fieldBase is None:
                self.fieldBase = dict(base)
            self.baseFields.add(name)
        self.fields[name] = value

    def tick(self, ids):
        """What can be ticked, as it is now: a label's cards, or the desks to start with. All are ticked as it opens; a new or changed one was not read, so it is not."""
        first = self.ticks is None
        self.ticks = {x: first if first else self.ticks.get(x, False) for x in ids}

    def ticked(self, do):
        return [c for c in do["cards"] if self.ticks is None or self.ticks.get(f"{c[0]} {c[1]} {c[2]}")]

    def starts(self, do):
        return [x for x in do["ticks"] if self.ticks is None or self.ticks.get(x)]

    def pick(self, do):
        q, label = do["q"], do["label"]
        had = self.picks.get(q, [])
        if label in had:
            self.picks[q] = [x for x in had if x != label]
        elif do.get("multi"):
            self.picks[q] = [*had, label]
        else:
            self.picks[q] = [label]
            self.on.discard(q)

    def own(self, do, text):
        """The question's Other, in words."""
        q = do["q"]
        self.other[q] = text
        self.on.discard(q)
        if text.strip():
            self.on.add(q)
            if not do.get("multi"):
                self.picks[q] = []

    def edit(self, i, text, drafted):
        self.edits.pop(i, None)
        if text.strip() and text != drafted:
            self.edits[i] = text
            self.skips.discard(i)

    def answer(self, form, button=None):
        """What goes to the worker, as the page sends it (answerParams in model.ts)."""
        answers = {q["id"]: {"picks": [x for x in q["labels"] if x in self.picks.get(q["id"], [])],
                             **({"other": self.other[q["id"]]} if q["id"] in self.on else {})} for q in form["questions"]}
        replies = [{"i": d["i"], "skip": True} if d["i"] in self.skips else {"i": d["i"], "body": self.edits[d["i"]]}
                   for d in form["drafts"] if d["i"] in self.skips or d["i"] in self.edits]
        return {"method": "answer", "card": form["card"], **({"button": button} if button else {}),
                **({"answers": got} if (got := {k: a for k, a in answers.items() if a["picks"] or a.get("other")}) else {}),
                **({"replies": replies} if replies else {}), **({"text": self.reply} if self.reply.strip() else {})}

    def count(self, form):
        """How many of the card's questions have an answer, as the page counts them."""
        qs = form["questions"]
        return f"{sum(bool(self.picks.get(q['id']) or q['id'] in self.on) for q in qs)} of {len(qs)} answered" if qs else ""

    def said(self, form, sent):
        """The same in rows, to read before it goes."""
        out = [{"text": sent["button"], "style": "title"}] if sent.get("button") else []
        for q in form["questions"]:
            a = sent.get("answers", {}).get(q["id"], {})
            got = [*a.get("picks", []), *([f"Other: {one_line(a['other'])}"] if a.get("other") else [])]
            out.append({"text": f"{q['header']}: {', '.join(got) or 'no answer'}", "style": None if got else "warn"})
        for d in form["drafts"]:
            how = "skipped" if d["i"] in self.skips else "as you edited it" if d["i"] in self.edits else "as drafted"
            out.append({"text": f"{d['name']}: {how}"})
        return out + ([{"text": "Your words:", "style": "dim"}, *rows(sent["text"])] if sent.get("text") else [])


def one_line(text):
    return " ".join(text.split())


def rows(text):
    return [{"text": x} for x in text.split("\n")]


def filled(view, draft):
    """The view with the maintainer's marks and words in it. draft(do): the Draft a row belongs to."""
    out = []
    for s in view.get("sections") or []:
        new, edited, chosen = [], set(), None
        for r in s.get("rows") or []:
            do = r.get("open") or {}
            act, d = do.get("act"), draft(do) if "act" in do else None
            i = r.get("part")
            if act is None and i is None:
                new.append(r)
                continue
            if i is not None:  # a drafted text
                d = draft({})
                if i not in d.edits:
                    new.append({**r, "style": "dim"} if i in d.skips else r)
                elif i not in edited:
                    edited.add(i)
                    new += rows(d.edits[i])
                continue
            text = clean(r["text"])
            if act == "pick":
                text = f"{mark(do['label'] in d.picks.get(do['q'], []), do)} {text}"
            elif act == "other":
                text = f"{mark(do['q'] in d.on, do)} {text}" + (f": {one_line(d.other[do['q']])}" if d.other.get(do["q"]) else "")
            elif act == "skip":
                text = f"{mark(do['i'] in d.skips, {'multi': True})} {text}"
            elif act == "tick":
                text = f"{mark(d.ticks is None or d.ticks.get(do['id']), {'multi': True})} {text}"
            elif act == "send" and "button" not in do and (count := d.count(view["form"])):
                r = {**r, "note": count}
            elif act == "press":
                n = len(d.ticked(do))
                if not n:
                    continue
                text = f"[ {text} {n} ]"
            elif act == "do" and "ticks" in do:
                n = len(d.starts(do))
                if not n:
                    continue
                text = f"[ {text} {f'{n} desks' if n > 1 else 'the desk'} ]"
            elif act == "set":
                if do["value"] and "of" in do and do["of"] != d.fields.get("agent", do["base"].get("agent", "")):
                    continue  # a model of the agent that was picked before: the next look brings the new one's
                on = d.fields.get(do["name"], do.get("saved")) == do["value"]
                if on and "saved" in do:
                    chosen = text
                elif do["value"] and d.find.get(do["name"], "").lower() not in f"{text} {do['value']}".lower():
                    continue
                text = f"{mark(on, do)} {text}"
            elif act == "find":
                text += f": {d.find[do['name']]}" if d.find.get(do["name"]) else ""
            elif act == "field":
                words = "" if chosen else one_line(d.fields.get(do["name"], ""))
                if "saved" in do:  # the last of the choices
                    text, chosen = f"{mark(words, do)} {text}", chosen or words
                text += f": {words}" if words else ""
            elif act in ("reply", "ask"):
                words = one_line(d.reply if act == "reply" else d.question)
                text += f": {words}" if words else ""
            new.append({**r, "text": text})
            if act == "reply":
                new += [{"text": f"From the card before: {one_line(x)}", "open": {**do, "act": "old", "i": i}} for i, x in enumerate(d.old)]
            if act == "edit" and do["i"] in d.edits:
                new[-1]["text"] += " (edited)"
                new.append({"text": "Back to the draft", "indent": r.get("indent"), "open": {**do, "act": "unedit"}})
        out.append({**s, "rows": new, **({"note": chosen} if chosen else {})})
    return {**view, "sections": out}


def mark(on, do):
    return ("[x]" if on else "[ ]") if do.get("multi") else "(•)" if on else "( )"
