"""Cards that share a label, across the desks, and one press that answers several of them. Each card gets an ordinary answer
of its own, checked and kept on its own desk; what is one here is the press, so that one Undo takes it back."""
import contextlib

from . import state
from .worker import by_hand, not_signed_in, now

SHOWN = 30  # labels in a page's entry, the ones with the most cards first
NAMED = 3  # cards a message names
PRESSES = 5  # kept also once they are read, for what an Undo says
TEXTS_MAX = 500_000  # bytes of one reply on all its cards: an orchestrator reads them in one go, and aoe passes on 1 MiB


def names(titles):
    more = len(titles) - NAMED
    return ", ".join(titles[:NAMED]) + (f" and {more} more" if more > 0 else "")


def cards(n):
    return f"{n} card{'s' * (n != 1)}"


class Labels:
    def __init__(self, host):
        self.host = host
        self.presses = []  # the last ones that answered a card, the newest last: {by, label, what, sent: [(desk, key, card number, title)]}
        self.said = {}  # what became of the last press or Undo: {by, n? or back?: cards answered or taken back, note}

    def groups(self):
        """{label: the rows of its open cards}, the longest waiting first; a label of one card makes no group."""
        out = {}
        for did, w in self.host.workers.items():
            for it in [] if w.setting_up() else w.needs_you():
                c = it.get("card") or {}
                for name in c.get("labels") or []:
                    out.setdefault(name, []).append({
                        **state.waiting(did, it), "n": c["n"], "buttons": [b["label"] for b in c.get("buttons") or []],
                        **{"rec": b["label"] for b in c.get("buttons") or [] if b.get("rec")}})
        for rows in out.values():
            rows.sort(key=lambda r: r.get("at") or "~")
        return out

    def counts(self):
        groups = sorted(((name, len(rows)) for name, rows in self.groups().items() if len(rows) > 1), key=lambda x: (-x[1], x[0]))
        return [{"name": name, "n": n} for name, n in groups]

    def public(self, label=None):
        """What both views show: the newest press with answers no orchestrator has read (`left`), of `label` if given, and
        what became of the last press or Undo (`said`)."""
        for p in reversed(self.presses):
            left = self.unread(p)
            if left and label in (None, p["label"]):
                ms = max(map(state.hold_ms, left))
                return {**{k: p[k] for k in ("by", "label", "what")}, "left": len(left), **({"ms": ms} if ms else {}), "said": self.said}
        return {"left": 0, "said": self.said} if self.said else None

    def unread(self, press):
        return [it for *_, it in self.cards_of(press) if it and (it.get("answer") or {}).get("by") == press["by"]]

    def cards_of(self, press):
        """(desk id, card number, title, the item) of each card it answered; no item once its desk is off or it is gone."""
        for did, key, n, title in press["sent"]:
            w = self.host.workers.get(did)
            yield did, n, title, w and w.store.items.get(key)

    def answer(self, params):
        """{by, label, cards: [[desk, key, its card's number]], button?, text?}: the same answer on each."""
        by, label, picked = params.get("by"), params.get("label"), params.get("cards")
        if not (isinstance(by, str) and 0 < len(by) <= 40 and isinstance(label, str) and isinstance(picked, list)) or by == self.said.get("by"):
            return
        at, sent, missed, whys = now(), [], [], []
        if why := self.host.refusal(params, "Answers go", "Not sent"):
            whys, picked = [why], []
        elif state.size(params.get("text")) * len(picked) > TEXTS_MAX:
            whys, picked = [f"Nothing sent: your reply is too long for {cards(len(picked))} at once. Shorten it, or tick fewer."], []
        for did in dict.fromkeys(x[0] for x in picked):
            w, gave = self.host.workers.get(did), []
            with w.whole("Not sent") if w else contextlib.nullcontext() as kept:
                for _, key, n in (x for x in picked if x[0] == did):
                    why = w.answered_with({**params, "key": key, "card": n}, at, {"label": label, "by": by}) if w else "That desk is off."
                    title = (w and w.store.items.get(key) or {}).get("title") or key
                    if why:
                        whys.append(why)
                        missed.append(title)
                    else:
                        gave.append((did, key, n, title))
            if gave and kept.why:
                whys.append(kept.why)
                missed += [title for *_, title in gave]
            elif gave:
                sent += gave
                w.release_later()
            if w:
                w.push()
        why = whys[0] if len({*whys}) == 1 else "They changed, or were answered already."
        self.said = {"by": by, "n": len(sent), "note": "" if not whys else f"Sent to {len(sent)} of {cards(len(picked))}. Not to {names(missed)}: {why}" if sent else why}
        if sent:
            self.presses.append({"by": by, "label": label, "what": params.get("button") or "Your reply", "sent": sent})
            self.presses = [p for p in self.presses[:-PRESSES] if self.unread(p)] + self.presses[-PRESSES:]

    def undo(self, params):
        """All of the press `at` that is still unread; the answers already read stay, as do those of a desk that can't save it, and
        the note names them."""
        by = params.get("at")
        press = next((p for p in self.presses if p["by"] == by), None)
        if not by_hand(params) or not press:
            self.said = {"by": by, "note": "Nothing taken back: that answer is too old." if by_hand(params) else not_signed_in(params, "Undo")}
            return
        back, read, off, mine, failed = 0, [], [], {}, {}
        for did, n, title, it in self.cards_of(press):
            if did not in self.host.workers:
                off.append(title)
            elif it and (it.get("answer") or {}).get("by") == by:
                mine.setdefault(did, []).append((it, title))
            elif it and any(h.get("n") == n and h.get("closed") == "answered" for h in it.get("history") or []):
                read.append(title)
        there = [(self.host.workers[did], given) for did, given in mine.items()]
        for w, given in there:
            with w.whole() as undone:
                for it, _ in given:
                    w.taken_back(it)
            if undone.why:
                failed.setdefault(undone.why, []).extend(title for _, title in given)
            else:
                back += len(given)
        for w, _ in there:
            w.push()
        note = (f"Taken back: {back} of {cards(len(press['sent']))}." if back else "Nothing taken back.") + (
            f" The orchestrator had read {names(read)}." if read else "") + (f" The desk is off: {names(off)}." if off else "") + "".join(
            f" Not {names(titles)}: {why}" for why, titles in failed.items())
        self.said = {"by": by, "back": back, "note": note if read or off or failed and (back or len(failed) > 1) else "".join(failed)}
