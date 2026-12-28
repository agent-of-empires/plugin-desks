"""Pane transcripts for desk-terminal sessions: the desks' cards and the maintainer's answers,
fed as finished turns through sessions.transcript.append (capability session.transcript.provide,
aoe plugin API 47).

A desk-terminal session is a session of the desks tool (the plugin's [[agent_integrations]]
entry that runs desk-terminal). A device opted into aoe's structured view for it reads the
session's transcript, so the cards the desk-terminal shows render there as cards too. Only the
plugin whose agent integration provides the session's tool may append, which is this plugin for
the desks tool; a desk orchestrator's own session belongs to its agent's plugin.

Each card becomes one turn: an agent entry with the card as the orchestrator wrote it, and,
once answered, a user entry with the answer. Turn ids are stable, so the host drops a turn
already recorded after a restart of the worker.
"""
from . import card as cards
from .rpc import HostError, log

TOOL = "desks"  # the plugin's own agent integration, which runs desk-terminal
RECENT = 20  # most recent cards per desk fed to a desk-terminal session
TEXT_MAX = 60 * 1024  # bytes of one entry, under aoe's 64 KiB limit
TURN_MAX = 256  # bytes of aoe's turn_id limit


def clip(text, most=TEXT_MAX):
    """One entry's text, cut on a character boundary under aoe's byte cap."""
    s = str(text or "")
    if len(s.encode("utf-8")) <= most:
        return s
    return s.encode("utf-8")[:most].decode("utf-8", "ignore")[:-1] + "…"


def turn_id(text):
    """aoe takes a turn_id of 1 to 256 bytes; a longer one is shortened with a digest."""
    if len(text.encode("utf-8")) <= TURN_MAX:
        return text
    import hashlib
    return "desks-" + hashlib.sha1(text.encode("utf-8")).hexdigest()


def card_text(w, item, card):
    """The card as one agent message: the desk and item, what it asks, its options and buttons."""
    head = " · ".join(x for x in (w.desk.name, item.get("title") or item.get("key")) if x)
    lines = [f"**{head}**"]
    if card.get("body"):
        lines += ["", str(card["body"])]
    for q in card.get("questions") or []:
        lines += ["", f"**{q.get('header', '')}**: {q.get('text', '')}"]
        for o in q.get("options") or []:
            line = f"- {o.get('label', '')}"
            if o.get("text"):
                line += f": {o['text']}"
            if o.get("rec"):
                line += " (recommended)"
            lines.append(line)
    for b in card.get("buttons") or []:
        lines.append(f"- {b.get('label', '')}" + (" (recommended)" if b.get("rec") else ""))
    return clip("\n".join(lines).strip())


def answer_text(w, item, rec):
    """The maintainer's answer to one card as one user message."""
    a = rec.get("answer") or {}
    head = f"Reply on {w.desk.name}: {item.get('title') or item.get('key')}"
    line = cards.summary(a) if isinstance(a, dict) else ""
    words = str(a.get("text") or "").strip() if isinstance(a, dict) else ""
    parts = [head]
    if line:
        parts.append(line)
    if words and words not in line:
        parts.append(words)
    return clip("\n\n".join(parts)) or head


def turns(host):
    """Finished turns for the desks' cards, the oldest first: one per card, and one per answer."""
    out = []
    for did, w in host.workers.items():
        found = []
        for key, item in w.store.items.items():
            card = item.get("card")
            if isinstance(card, dict):
                at = card.get("at") or item.get("updatedAt") or ""
                found.append((str(at), did, w, item, card))
            for h in item.get("history") or []:
                if not isinstance(h, dict):
                    continue
                at = h.get("at") or h.get("closedAt") or item.get("updatedAt") or ""
                found.append((str(at), did, w, item, h))
        found.sort(key=lambda x: x[0])
        for at, did, w, item, card in found[-RECENT:]:
            n = card.get("n") or 0
            base = f"{did}:{item.get('key')}:card{n}"
            out.append({"at": at, "turn_id": turn_id(f"desks:{base}"),
                        "entries": [{"kind": "agent", "text": card_text(w, item, card)}]})
            if card.get("answer"):
                out.append({"at": str(card.get("closedAt") or at), "turn_id": turn_id(f"desks:{base}:answer"),
                            "entries": [{"kind": "user", "text": answer_text(w, item, card)}]})
    out.sort(key=lambda t: t["at"])
    unique = {}
    for t in out:
        unique[t["turn_id"]] = t
    return list(unique.values())


class Transcript:
    """Feeds the desks tool's sessions their pane transcript, at each tick."""

    def __init__(self, host):
        self.host = host
        self.sent = {}  # session id -> set of turn ids appended in this run
        self.stopped = None  # why the host refuses appends (missing grant), once said

    def sessions(self):
        """The live, archived-free desk-terminal sessions of the host's profile."""
        try:
            rows = (self.host.call("sessions.list", {}) or {}).get("sessions") or []
        except HostError as e:
            log(f"transcript: sessions.list: {e}")
            return []
        return [r for r in rows if isinstance(r, dict) and r.get("id") and r.get("tool") == TOOL
                and not r.get("archived") and not r.get("trashed")]

    def tell(self):
        """Append the cards' turns to each desk-terminal session, once each."""
        if self.stopped:
            return
        rows = self.sessions()
        ids = {r["id"] for r in rows}
        for old in list(self.sent):
            if old not in ids:
                del self.sent[old]
        if not rows:
            return
        todo = turns(self.host)
        if not todo:
            return
        for row in rows:
            sid = row["id"]
            seen = self.sent.setdefault(sid, set())
            for turn in todo:
                if turn["turn_id"] in seen:
                    continue
                try:
                    self.host.call("sessions.transcript.append",
                                   {"session_id": sid, "turn_id": turn["turn_id"], "entries": turn["entries"]})
                except HostError as e:
                    if e.kind in ("capability_missing", "plugin_not_declaring"):
                        self.stopped = str(e)
                        log(f"transcript: {e}; no turns sent")
                        return
                    log(f"transcript: append to {sid}: {e}")
                    continue
                seen.add(turn["turn_id"])
