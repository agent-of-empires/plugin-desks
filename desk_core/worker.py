"""One desk that is on, inside the plugin's worker process (host.py owns the stdio JSON-RPC 2.0
transport, the queues and the lock, shared by every desk).

A terminal aoe session (the orchestrator) finds the work, writes the cards, starts the sessions
and carries out the maintainer's answers with its own gh, git and aoe; this process relays. It
creates that session, types short messages into it, keeps the events it reads (the maintainer's
answers from the page among them), watches the result files of the sessions it
tracks, keeps each card's record, and pushes the page state. It writes nothing to GitHub.

The host's reader thread owns stdin (rpc.Transport). Its one job thread runs everything else in
order, so each store has a single writer; page clicks and commands take the same lock.
"""
import collections
import contextlib
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import attachments, card as cards
from . import commands, dream, due, folder as folders, look, media, panes, requests, roster, rules, space, stall, state, watch
from .commands import ENDED, add_feed, aoe_worktree
from .config import (AGENT, DESK_ORCH_FIELDS, DISK_FLOOR_GB, ORCH_SETTINGS, ORCH_VALUE_MAX, QUOTA_FLOOR, Config,
                     aoe_app_dir, aoe_bin, aoe_profile, is_repo, orch_effective, orch_overrides, orch_settings,
                     orch_value_ok, repo_from_remote, plain_folder)
from .desk import File
from .errors import CommandError
from .gh import GhError, short_reason
from .orchestrator import ADDRESS, Orchestrator, clip, folder_name, has_view_flags, view_argv
from .rpc import HostError, log
from .state import ASKED, GROUPS, WORDS_ID, build, clip, group_of, latest, left_status, message, ordered, own_words, status_line, words_id
from .store import HISTORY_MAX, Store, write_json, write_text
from .times import iso, ts

DAY = 86400
ENDED_KEEP = 14 * DAY  # an item that ended stays this long after it closed
RECENT = 6  # recently opened items, sent in full along with the focused one
NO_PROJECTS = "No registered projects in this aoe profile"
NO_PLACE = "The desk has no project to start sessions in."
FOLDERS_SHOWN = 6  # to choose a project from
FOLD_GROUPS = tuple(GROUPS)
LOOSE_SHOWN = 8  # open PRs on no item the page lists
REFRESH_MINUTES = 15
LINE_GAP = 60  # seconds between two looks at what a session writes, after one that woke the orchestrator
DEFAULT_PROFILE_RETRY = 300  # seconds before aoe is asked again for a default profile it could not name
NAME = "NAME"  # in a suggested `aoe add` of the structured view that no agent is chosen for: aoe refuses it as it stands
# aoe session show's status words, as sessions.list writes them
WORKS = "Running"  # a session's aoe status while its agent works
SHOW_STATUS = {"idle": "Idle", "waiting": "Waiting", "stopped": "Stopped", "error": "Error", "running": "Running",
               "starting": "Starting"}
LIST_WIDTH = (224, 960)  # the card list's width bounds in px; the page also keeps it under half the frame
OMITTED_DONE_BYTES = 2 * 1024 * 1024  # a page of omitted done cards stays under max_bytes of desks.media in aoe-plugin.toml
DESIGN_ACTIONS = ("design.start", "design.show", "design.change", "design.redo", "design.drop", "design.approve")
# a question from the page: how long, and how the orchestrator answers it (the event carries it)
ASK_REPLY = ("not an answer: the card stays open. Answer on the item's feed with item.update {key, card, text}; "
             "anything to decide is a new card")
# one asked of the desk: it is an item of its own, at this stage until the orchestrator moves it
ASK_TITLE = 80
ASK_DESK_REPLY = ('asked of you, not about a card. First give its item a short clear title: item.put {key, title}. Answer it with card.put {key, body: the answer first, in plain words, '
                  'buttons: ["Got it"] or the choices to decide}. If it asks for work, that card asks before anything starts')
NOT_SAVED = "what this changed is only in memory for now, and saved as soon as the disk takes it. Do not send it again"

PAGE_ACTIONS = {"desk.open", "desk.rename", "desk.move", "desk.list", "desk.add", "desk.remove", "desk.restore", "desks.message", "desks.look", "desks.start", *DESIGN_ACTIONS, "focus", "answer", "undo", "ask", "draft.open", "draft.set", "desk.pause", "desk.schedule", "notify.set", "notify.every", "orch.set", "instructions.restore", "folds.set", "layout.set"}


def now():
    return datetime.now(timezone.utc)


# How long an answer waits before the orchestrator hears of it: Undo is sure to work for this long.
HOLD_SECONDS = 2


def iso_ms(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


_last_stamp = ""


def stamp():
    """An item's version, set on every change: the UTC time to the millisecond, strictly
    increasing within the worker; the page knows a cached item is stale by it."""
    global _last_stamp
    t = now()
    if _last_stamp:
        last = datetime.strptime(_last_stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        t = max(t, last + timedelta(milliseconds=1))
    _last_stamp = t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"
    return _last_stamp


TERMINAL = "terminal"  # the origin of what comes from desk_terminal/

DONE = ("Restored", "Sent to", "Taken back")  # what a message starts with that is no refusal

LINK_ONLY = ("this dashboard was opened with the access link alone, which an agent on this machine can hold too. Start it with "
             "a passphrase (aoe serve --auth passphrase, the passphrase in AOE_SERVE_PASSPHRASE), sign in, and click again")


def p_video(p):
    return (p.get("kind") or "") == "video" or p["file"].lower().endswith(media.VIDEOS)


def not_signed_in(params, what):
    """The refusal for a click whose host-set origin is not a signed-in dashboard login. "token" is anyone who
    holds the access link, and a session running as the maintainer can read it: they can't be told apart."""
    why = {"cityhall": "a City Hall page can't act on the desk", "readonly": "the dashboard is read-only",
           "token": LINK_ONLY, "socket": "it came from a program on this machine, not from the dashboard"}.get(
        str(params.get("origin") or ""), "aoe did not mark it as a signed-in dashboard click")
    return f"Refused: {what} only from a signed-in dashboard click; {why}."


RULES_TITLE, APPROVE = "Change to the desk instructions", rules.APPROVE


def by_hand(params):
    """Whether the maintainer sent it: from a signed-in dashboard, or in the terminal (Host.act)."""
    return params.get("origin") in ("dashboard", TERMINAL)


def chosen(params):
    """Who changed the instructions, as a version keeps it (rules.add)."""
    return TERMINAL if params["origin"] == TERMINAL else "you"


class StateLock:
    """Held while a job touches the store, given up while it waits on gh or the host (released),
    so a page action never waits behind a GitHub read. Reentrant."""

    def __init__(self):
        self.lock = threading.Lock()
        self.owner, self.depth = None, 0

    def __enter__(self):
        me = threading.get_ident()
        if self.owner == me:
            self.depth += 1
            return self
        self.lock.acquire()
        self.owner, self.depth = me, 1
        return self

    def __exit__(self, *exc):
        self.depth -= 1
        if not self.depth:
            self.owner = None
            self.lock.release()

    @contextlib.contextmanager
    def released(self):
        me = threading.get_ident()
        if self.owner != me:
            yield
            return
        depth = self.depth
        self.owner, self.depth = None, 0
        self.lock.release()
        try:
            yield
        finally:
            self.lock.acquire()
            self.owner, self.depth = me, depth


def _shared(name):
    """A Worker attribute that is its Host's: one transport, queue, lock and GitHub client for
    every desk in the process."""
    return property(lambda self: getattr(self.host, name), lambda self, v: setattr(self.host, name, v))


class Worker:
    """One desk that is on: its store, its orchestrator, its items and sessions. The plumbing
    and the host limits are its Host's (host.py), shared with the other desks."""

    t = _shared("t")
    jobs = _shared("jobs")
    actions = _shared("actions")
    lock = _shared("lock")
    threaded = _shared("threaded")
    main_thread = _shared("main_thread")
    started = _shared("started")
    outbox = _shared("outbox")
    gh = _shared("gh")

    def __init__(self, desk, inp=sys.stdin, out=sys.stdout, gh=None, store=None, host=None):
        self.desk = desk
        if host is None:  # a desk on its own (tests): a host holding only it
            from .host import Host
            host = Host({desk.id: desk}, inp, out, gh=gh, root=store.path.parent if store else None)
            host.fixed = True
            host.workers[desk.id] = self
        self.host = host
        self.handlers = commands.handlers(desk)
        self.commands = desk.commands()
        self.store = store or Store(host.root / desk.id / "desk.json")
        self.media = {}  # item -> its open card's media for the page, {for, n, items, files}: the last RECENT shown
        self.media_dir = self.store.path.parent / "media"  # the desk's copies of what its cards show
        self.cfg = Config({"desk_instructions": self.instructions(), "group": desk.group})
        self.projects = []
        self.folder_note = ""  # about the project chosen on the setup card, until the desk is set up
        self.no_projects = None
        self.folders = []  # with no project registered: the repositories aoe has sessions in, to choose one from
        self.projects_read = False
        self.settings = {}
        self.last_refresh = 0.0
        self.last_sync = 0.0
        self.msgs = {}
        self.unsaved = ""  # why the last save failed
        self.claimed = []  # uploads that are an item's now, for Attachments.saved
        self.questions_taken = collections.deque(maxlen=100)  # the ids of the last ones
        self.rev = 0
        self.omitted_done_snapshots = {}  # snapshot_id -> rows
        self.aoe_dir = aoe_app_dir()
        self.parked = {}
        self.parked_known = False  # whether self.parked was built from a listing
        self.orch_seen_status = None  # the orchestrator's last aoe status, for its stall check
        self.default_name = None  # of aoe's default profile, once asked
        self.default_asked = 0.0  # when it was last asked
        self.read_at = {}  # session id -> when aoe gave the first status since the start (None: another profile's row), an event up to then is older news
        self.at_start = {}  # session id -> the live status of another profile's row at the start, for the first sync
        self.early = {}  # session id -> status aoe gave while `aoe add` ran: it may be the new orchestrator's
        self.acp_known = {}  # (profile, session id) -> True for a structured session (`aoe acp status` shows events); a no is not kept
        self.orch = self.make_orch()
        self._last_paused = self.paused()  # effective paused state at the last tick, for schedule transitions

    @property
    def maintainer(self):
        return self.cfg["maintainer"]

    def item(self, p):
        key = str((p or {}).get("key") or "")
        it = self.store.items.get(key)
        if not it:
            raise CommandError(f"no item {key!r}")
        return it

    def next_id(self):
        n = self.store.data["nextId"]
        self.store.data["nextId"] = n + 1
        return n

    def iso_now(self):
        return iso(now())

    def event(self, ev, wake=True, urgent=False):
        self.orch.event(ev, wake=wake, urgent=urgent)

    def session_dir(self, sid):
        return self.aoe_dir / "artifacts" / sid if sid and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid) else None

    def card_dir(self, it):
        """The folder the open card's media is in: its session's, or the one it was found in (commands.media_from)."""
        c = it.get("card") or {}
        return self.session_dir(c.get("session") or c.get("mediaFrom") or it.get("session"))

    def item_sessions(self, item):
        """The tracked sessions working on an item, oldest first."""
        out = [s for s in self.store.data["sessions"].values() if s.get("key") == item.get("key")]
        return sorted(out, key=lambda s: self.session_order_key(s, item))

    def refresh_session_state(self, sid):
        """Set a tracked session's lifecycle word from its archived flag and last status."""
        s = self.store.data["sessions"].get(sid)
        if not s:
            return False
        before = s.get("state")
        s["state"] = state.session_state(s)
        return s["state"] != before

    def session_is_live(self, s):
        return not s.get("archived") and s.get("state") != "archived"

    def live_sessions(self, item):
        """The item's sessions that are not archived."""
        return [s for s in self.item_sessions(item) if self.session_is_live(s)]

    def session_order_key(self, s, item):
        """Sort key: creation time, then the attach order kept even when the store writes keys sorted;
        a record from before that keeps the item's current session ahead on an exact tie."""
        return (s.get("created") or "", s.get("order") or "", s.get("session") == item.get("session"), s.get("session") or "")

    def newest_live_session(self, item):
        """The item's live session created last (ties: the one attached last); None if none is live."""
        live = self.live_sessions(item)
        return max(live, key=lambda s: self.session_order_key(s, item)) if live else None

    def point_item_session(self, item):
        """Point an item at its newest live session, or None when it has none; that a live one closed is over."""
        if item is None:
            return
        self.orch.over("session_closed", [s["session"] for s in self.live_sessions(item)], item["key"])
        newest = self.newest_live_session(item)
        sid = newest["session"] if newest else None
        if item.get("session") != sid:
            item.update({"session": sid, "updatedAt": stamp()})
        if sid:
            item.pop("sessionGone", None)

    def set_session_archived(self, sid, on):
        """Set or clear a session's archived flag, in its record and its parked flags; derive its state and retarget its item."""
        flags = [f for f in self.parked.get(sid, []) if f != "archived"] + (["archived"] if on else [])
        if flags:
            self.parked[sid] = flags
        else:
            self.parked.pop(sid, None)
        s = self.store.data["sessions"].get(sid)
        if s is None:
            return False
        was = bool(s.get("archived"))
        if on:
            s["archived"] = True
        else:
            s.pop("archived", None)
        changed = self.refresh_session_state(sid)
        item = self.store.items.get(s.get("key") or "")
        if on and item and item.get("session") == sid:
            self.items_lose(sid, "session archived")
        else:
            self.point_item_session(item)
        if was != on and item:
            item["updatedAt"] = stamp()  # a cached context shows the archived label
        return changed

    def reconcile_sessions(self, listed=()):
        """Derive each tracked session's archived flag and lifecycle state, and keep each item's
        session on its newest live session. `listed`: the sessions aoe lists outside its trash. Only for
        those a missing flag says that it is not archived: no row, or one of a failed listing, proves nothing."""
        for sid, s in self.store.data["sessions"].items():
            was = bool(s.get("archived"))
            if "archived" in self.parked.get(sid, []):
                s["archived"] = True
            elif sid in listed:
                s.pop("archived", None)
            if bool(s.get("archived")) != was:
                item = self.store.items.get(s.get("key") or "")
                if item:
                    item["updatedAt"] = stamp()  # a cached context shows the archived label
            self.refresh_session_state(sid)
        for it in self.store.items.values():
            sid = it.get("session")
            s = self.store.data["sessions"].get(sid) if sid else None
            if s and not self.session_is_live(s):
                self.items_lose(sid, "session archived")
            self.point_item_session(it)

    # cards and their record -------------------------------------------------------------------
    def close_card(self, item, closed, answer=None):
        """The open card into the item's history (what it showed, what was answered, when)."""
        c = item.get("card")
        if not c:
            return None
        at = iso(now())
        rec = cards.record(c, closed, at, answer, taken=at if answer else None)
        item["history"] = [*(item.get("history") or []), rec][-HISTORY_MAX:]
        item.update({"card": None, "answer": None, "state": "active" if item.get("state") not in ENDED else item["state"],
                     "updatedAt": stamp()})
        if closed != "replaced" and " ".join(re.split(r"[\s_-]+", str(item.get("stage") or "").lower())) == GROUPS["need"].lower():
            item.pop("stage")  # an item needs you only while a card is open
            item["stageAt"] = at
        self.media.pop(item["key"], None)
        return rec

    def answered(self):
        """The items whose answer the orchestrator has not read, the oldest answer first. The items say
        so, not the queued events: those only wake it."""
        return sorted((it for it in self.store.items.values() if it.get("answer") and it.get("card")),
                      key=lambda it: it["answer"].get("at") or "")

    def release(self):
        """The answers whose hold ended, told to the orchestrator."""
        done = [it for it in self.store.items.values()
                if (it.get("answer") or {}).get("holdUntil") and ts(it["answer"]["holdUntil"]) <= now()]
        for it in done:
            del it["answer"]["holdUntil"]
            # the wake gives up the lock, and an answer after this one could be another by then
            self.event({"type": "answer", "key": it["key"], "card": it["answer"]["n"]}, wake=None)
        if done:
            self.save()
            self.push()
            self.wake()

    def release_later(self):
        if self.threaded:
            t = threading.Timer(HOLD_SECONDS + 0.05, lambda: self.jobs.put(("__release__", {"desk": self.desk.id})))
            t.daemon = True
            t.start()

    def take_answer(self, it):
        """The orchestrator read an item's answer: the card closes into its record, the answer waits to
        go into the card's session when it names one (relay), and its feed shows it."""
        self.check_drafts(it)
        c, a = it["card"], it["answer"]
        whole = a
        out = {"key": it["key"], "title": it.get("title"), "card": a["n"], "at": a["at"],
               **{k: a[k] for k in ("button", "answers", "text", "replies", "review", "label") if a.get(k)},
               **{k: c[k] for k in ("head", "outdated", "rewritten") if c.get(k)}}
        if c.get("replies"):
            try:
                out["final"] = self.final_file(it, c, a)
            except OSError as e:
                out["finalLost"] = f"could not be written ({e}); post nothing, and put the card again"
        files, where = a.get("files") or [], {}
        if files:
            try:
                self.host.attachments.claim(self, it, files)
                out.update(attachments.for_event(self, it, files))
                where = out.get("filesInSessions") or {}
            except OSError as e:
                a, files = {k: v for k, v in a.items() if k != "files"}, []
                out["filesLost"] = f"could not be kept ({e}); ask for them again"
        if not a.get("label"):  # a press on a label sends nothing of the card's own reply
            self.host.attachments.sent(f"reply {self.desk.id} {it['key']}@{a['n']}")
        sid = c.get("session")
        if sid and sid not in self.store.data["sessions"]:
            out.update({"session": sid, "relay": "the session is gone: nothing was sent to it"})
        elif sid:
            out.update({"session": sid, "relay": "goes to the session now; a relay_failed event says if it did not"})
            about = [attachments.said(where[sid])] if where.get(sid) else [attachments.unsaid(whole["files"])] if whole.get("files") else []
            if "finalLost" in out:
                about.append("Post nothing from this card: the desk could not save its final texts.")
            self.store.data["relays"].append({"session": sid, "key": it["key"], "card": a["n"], "text": "\n\n".join([cards.session_text(c, a), *about])})
        rec = self.close_card(it, "answered", {k: v for k, v in a.items() if k not in ("n", "by")})
        # for an orchestrator that no longer has this reply: state {key} shows the record
        rec.update({k: out[k] for k in ("final", "finalLost") if k in out})
        line, words = "; ".join(cards.picked(a)), a.get("text")
        line = f"{line}\n\n{words}" if line and words else line or (f"Reply: {words}" if words else cards.summary(whole))
        add_feed(it, {"at": iso(now()), "by": "you", "text": line, "card": a["n"], **({"files": files} if files else {})})
        it["lastFeed"] = iso(now())
        if c.get("rules") and self.decided(it, c, a):
            out["instructions"] = "in use now"
        elif c.get("dream") and not c.get("rules"):
            self.host.dreams.answered(self, c, a.get("button"))
            if a.get("button"):
                self.end(it, "done", f"{a['button']}: {c['dream']}")
            out["note"] = "the desk saw to it: nothing to do" if a.get("button") else (
                "words alone change nothing here: Dream mode on the plugin's settings page, off and on again, starts it. Tell them, and end the item")
        return out

    def final_path(self, key, n):
        return self.store.path.parent / "final" / f"{media.copies(key)}-{n}.json"

    def final_file(self, it, c, a):
        """The card's drafts as the maintainer left them, for whoever posts: edits applied, skipped ones left
        out. In the desk's own folder, which no sandboxed session mounts."""
        by_i = {e["i"]: e for e in a.get("replies") or []}
        kept = [{**r, "body": by_i.get(r["i"], {}).get("body") or r["body"]} for r in c["replies"]
                if not by_i.get(r["i"], {}).get("skip")]
        path = self.final_path(it["key"], a["n"])
        write_json(path, {"desk": self.desk.id, "key": it["key"], "card": a["n"], "at": a["at"],
                          **{k: a[k] for k in ("button", "answers", "text") if a.get(k)},
                          **{k: c[k] for k in ("head", "outdated", "rewritten") if c.get(k)}, "replies": kept})
        return str(path)

    def check_drafts(self, it):
        """Mark the open card when its session's drafts no longer read as the card's copy (not `outdated`:
        a PR read sets that one from the head), and take the mark off when they do again."""
        c = it.get("card") or {}
        drafted, sid = c.get("replies"), c.get("session")
        if not drafted or sid not in self.store.data["sessions"]:
            return
        folder = self.session_dir(sid)
        try:
            found = cards.review(folder, drafted[0]["pr"])[0] if drafted[0].get("kind") else cards.replies(folder)
        except CommandError:
            found = None
        if (found != drafted) != bool(c.get("rewritten")):
            c["rewritten"] = found != drafted
            it["updatedAt"] = stamp()

    def relay_soon(self):
        """The waiting answers into their sessions, after the reply that gave them: a session can be
        slow to take one."""
        if self.threaded:
            self.jobs.put(("__relay__", {"desk": self.desk.id}))
        else:
            self.relay()

    def relay(self):
        """Each waiting answer into its card's session, and each PR notice into the session named for
        it (watch.notice). An answer that does not arrive is an event, unless its item ended
        meanwhile; a notice's news goes to the orchestrator either way, marked "sentTo" when it arrived.
        One a restart or a failed save left waiting goes at the next tick, as all do while aoe can't list its sessions."""
        waiting = self.store.data["relays"]
        if waiting and self.host.listing.look() is None:
            return
        while r := next((x for x in waiting if not self.host.listing.hides(self, x["session"])), None):
            if not self.save():  # the answer is read for good before its session hears of it
                return
            if "news" in r:
                self.relay_news(r)
                waiting.remove(r)
                continue
            try:
                self.tell(r["session"], r["text"], f"card-{r['card']}")
            except Exception as e:  # whatever went wrong, the orchestrator can still tell it
                if (self.store.items.get(r["key"]) or {}).get("state") in ENDED:  # its purge can be faster than this
                    log(f"{r['key']} ended before {r['session']} heard the answer to card {r['card']}: {clip(e, 300)}")
                else:
                    self.event({"type": "relay_failed", "key": r["key"], "card": r["card"], "session": r["session"],
                                "why": f"{clip(e, 300)}; tell it yourself"}, urgent=True)
            waiting.remove(r)

    def relay_news(self, r):
        row = self.session_row(r["session"])  # before the checks, as the pane read: both give up the lock
        refused = self.pane_refuses(r["session"], row)
        it = self.store.items.get(r["key"])
        if not it:
            return
        repo, n, new = r["news"]
        sent, failed = r["session"], False
        if (it.get("state") in ENDED or watch.owner(self, it, repo, n, watch.watch_of(it, repo, n)) != sent
                or not self.awake(sent, row) or refused):
            sent = None
        else:
            try:
                self.send_line(sent, r["text"])
            except Exception as e:  # whatever went wrong, the orchestrator gets the news and is woken
                log(f"{r['key']}: {sent} did not hear of its PR: {clip(e, 300)}")
                sent, failed = None, True
        watch.tell_orchestrator(self, it, repo, n, new, sent=sent, failed=failed)

    def awake(self, sid, row):
        """Whether a line of the desk's own may go to the session: aoe starts a stopped one again when it
        gets a message, a snoozed one too, one that is Waiting shows a prompt that the line would answer, and one
        stalled on a quota or API error can't act on it.
        `row`: aoe's listing of it now; neither it nor the last status seen may say so."""
        row, rec = row or {}, self.store.data["sessions"].get(sid) or {}
        return (bool(row.get("status")) and not any(row.get(f) for f in ("archived", "trashed", "snoozed"))
                and not rec.get("stall") and not {row.get("status"), rec.get("lastStatus")} & {"Stopped", "Error", "Waiting"})

    def pane_refuses(self, sid, row):
        """aoe's status is up to a poll old: unless it says Idle, a terminal session's pane is read afresh."""
        if (row or {}).get("status") == "Idle":
            return False
        prof = self.profile_of(sid)
        return not self.is_acp(sid, prof) and self.pane_status(sid, prof) in (None, "waiting", "error", "stopped")

    def pane_status(self, sid, prof):
        """What the pane shows now; None when aoe can't say, and then nothing is typed unseen."""
        code, out, err = self.run_aoe([*(["-p", prof] if prof else []), "session", "capture", sid, "--json"], timeout=20)
        try:
            return json.loads(out)["status"]
        except (ValueError, KeyError, TypeError):
            log(f"{sid}: its pane can't be read, so nothing is typed while it runs ({clip(err or out, 200)})")
            return None

    def end(self, item, state, result):
        """The item ended: done or dropped, its card withdrawn, its sessions for the orchestrator to purge."""
        if item.get("card"):
            self.close_card(item, "ended")
        item.update({"state": state, "result": result, "closedAt": iso(now()), "updatedAt": stamp()})
        for slug in item.pop("briefs", None) or []:
            (self.store.path.parent / "briefs" / f"{slug}.md").unlink(missing_ok=True)
        for k in ("asks", "due", "waits"):
            item.pop(k, None)
        watch.slim(item)
        for s in self.item_sessions(item):
            s.pop("restored", None)
            self.orch.over("session_restored", [s["session"]])

    def tell(self, sid, text, tag):
        """An answer into a session: written to a file in its artifact folder, then one line
        pointing it there (sessions.message.send); CommandError when it does not reach it."""
        s = self.store.data["sessions"].get(sid) or {}
        folder = self.session_dir(sid)
        if not s or folder is None:
            raise CommandError("the card's session is not one the desk tracks")
        self.may_repeat(s)
        n = sum(f.endswith(".md") for f in folders.names(folder, "answers")) + 1
        path = folder / "answers" / f"{n}-{tag}.md"
        try:
            folders.write(folder, f"answers/{path.name}", (text.rstrip() + "\n").encode())
        except OSError as e:
            raise CommandError(f"could not write the answer file: {e}") from None
        inside = f"/aoe/artifacts/answers/{path.name}" if s.get("sandbox") else str(path)
        self.send_line(sid, f"The maintainer answered: read {inside} and go on as it says.")

    def send_line(self, sid, message):
        """One line typed into a tracked session; CommandError when it does not reach it."""
        if sid not in self.store.data["sessions"]:
            raise CommandError("not a session the desk tracks")
        profile = self.profile_of(sid)
        if self.foreign(profile):  # the host reaches its own profile's sessions; aoe send any
            code, _out, err = self.run_aoe(["-p", profile, "send", sid, message])
            if code != 0:
                why = clip(" ".join((err or "").split()) or f"exit {code}", 200)
                if re.search(r"not found|no session|trash|archived", why, re.I):
                    raise CommandError(f"the session can't take it ({why})")
                raise CommandError(f"aoe send did not take it ({why})")
            return
        try:
            self.call("sessions.message.send", {"session_id": sid, "message": message})
        except HostError as e:
            if e.kind in ("session_not_found", "session_trashed", "session_archived", "ignored"):
                raise CommandError(f"the session can't take it ({e.kind})") from None
            raise CommandError(f"the session did not take the message ({e.kind or e.message})") from None

    def session_guard(self, sandbox=False):
        """Refused when no session may start: paused, the disk floors (one of them for a sandboxed session
        only), the quota floor."""
        if self.paused():
            raise CommandError("Not started: the desk is paused; the maintainer resumes it.")
        if self.host.listing.holds(self):
            raise CommandError("Not started: aoe lists none of the desks' sessions right now; try again when it does.")
        disk = self.disk()
        if disk and disk["low"]:
            raise CommandError(f"Not started: disk low, {disk['freeGB']} GB free (the floor is {disk['floorGB']} GB); "
                          f"{self.host.disk_sessions()} sessions across the desks hold disk until purged: "
                          "purge finished ones first.")
        disk = self.host.sandbox_disk.state() if sandbox else None
        if disk and disk["low"]:
            raise CommandError(f"Not started: the disk sandboxes write to is low, {disk['freeGB']} GB free (the floor is "
                          f"{disk['floorGB']} GB). It belongs to {disk['runtime']}'s virtual machine; the Mac itself may still "
                          f"have room. {self.host.disk_sessions()} sessions across the desks hold disk until purged: purge "
                          f"finished ones first, and if that is not enough, ask the maintainer to make room in {disk['runtime']}. "
                          'A session that the desk instructions start without a sandbox can start: plan it with "sandbox": false.')
        until = watch.low(self)
        if until:
            left = self.gh.rate.get("remaining", QUOTA_FLOOR)
            how = f"low, {left} requests left" if left < QUOTA_FLOOR else "used up"
            raise CommandError(f"Not started: GitHub quota {how} until {watch.iso_at(until)}.")

    def start_plan(self, item, role, title, project, brief, slug, branch=None, base=None, opts=None, flags=False):
        """What the desk owns of a start: the item, the project, the branch and base, the brief
        written, and the attach params. How the session is started (profile, sandbox, agent,
        model, any aoe add flag) is the orchestrator's choice, from the desk instructions; the
        `aoe add` line here is only a suggestion."""
        opts = opts or {}
        path = self.store.path.parent / "briefs" / f"{slug}.md"
        write_text(path, brief)
        item["briefs"] = [*(item.get("briefs") or []), slug]  # deleted when the item ends
        return {"key": item["key"], "project": project, "title": title, "group": self.desk.group,
                **({"branch": branch} if branch else {}), **({"base": base} if branch and base else {}),
                "brief": str(path),
                "attach": {"key": item["key"], "session": "<id>", "role": role, "brief": slug},
                "suggestion": self.suggest_add(project, title, branch=branch, base=base, opts=opts, flags=flags)}

    def sandboxed(self, opts):
        """Whether a start with these options is in a sandbox: as it says, else as the desk suggests."""
        return self.cfg["sandbox"] if opts.get("sandbox") is None else opts["sandbox"]

    def view(self):
        """"acp" or "terminal": the view that the settings ask for now."""
        return "acp" if orch_settings(self.settings).get("acp") else "terminal"

    def effective_orch_settings(self):
        """The normalized orchestrator settings for this desk: global defaults plus its own agent/model override."""
        return orch_effective(self.settings, self.store.data.get("orchestrator"))

    def choices(self, agent, probe=False, again=False, wait=0):
        """What the desk's orchestrator can run on (choices.py); agent: whose models, None for the desk's."""
        glob, own = orch_settings(self.settings), orch_overrides(self.store.data.get("orchestrator"))
        base = glob.get("agent") or AGENT
        agent = agent if isinstance(agent, str) and agent else own.get("agent") or base
        return self.host.choices.look(agent, {agent, base, own.get("agent")}, self.cfg.get("profile") or "", bool(glob.get("acp")), probe, again, wait)

    def active_orch_settings(self):
        """The settings the selected orchestrator session was started with, or None when no session is selected."""
        orch = self.store.data.get("orch") or {}
        if orch.get("session") and isinstance(orch.get("settings"), dict):
            return orch["settings"]
        return None

    def orch_session_settings(self):
        """What the orchestrator is started with: the effective settings."""
        return self.effective_orch_settings()

    def view_flags(self):
        """Whether aoe has its view flags (has_view_flags), with the state lock given up: look again at what may have changed."""
        with self.lock.released():
            return has_view_flags(self.cfg)

    def suggest_add(self, project, title, branch=None, base=None, opts=None, flags=False):
        """An example `aoe add` for a start, marked as one: the orchestrator builds its own. flags: view_flags, of the aoe it names."""
        opts = opts or {}
        sandbox = self.sandboxed(opts)
        tool = opts.get("tool") or opts.get("agent")
        acp = self.view() == "acp"
        tool = tool or (NAME if acp and not flags else None)
        add = [self.cfg.get("aoe") or aoe_bin(), *(["-p", self.cfg["profile"]] if self.cfg.get("profile") else []), "add", project,
               "-t", title, "-g", self.desk.group, *view_argv(acp, tool, flags), *(["--tool", tool] if tool else []),
               # one on the host says so: aoe's own default can be a sandbox
               *(["-s"] if sandbox else ["--no-sandbox"] if opts.get("sandbox") is False else []),
               # never -y; only a named claude gets its mode flag, which another agent refuses
               *(["--extra-args", "--permission-mode auto"] if tool == "claude" and not acp else []),
               *(["-w", branch, "-b"] if branch else []), *(["--base-branch", base] if branch and base else []), "-l"]
        return {"aoe add": shlex.join(add),
                "note": ("a suggestion only: start the session the way the desk instructions say (profile, sandbox, "
                         "agent, model, any aoe add flag; one on the host has --no-sandbox in place of -s, since without "
                         "either aoe's default decides), then attach it with the profile you used and whether "
                         "it is sandboxed" + (f'; {NAME} stands for the agent, the same in --tool and --agent' if tool == NAME else ""))}

    # plumbing -------------------------------------------------------------------------------
    def make_orch(self):
        o = Orchestrator(self.store.data["orch"], self.call, self.cfg, self.spawn, desk=self.desk)
        o.view_flags = self.view_flags
        o.paused = lambda: self.paused() or self.retired()  # no message to the orchestrator and no new one
        o.waits_for_list = lambda: self.host.listing.holds(self)
        o.missing = lambda sid: self.host.listing.missing(self, sid)
        o.save = self.save
        o.nothing_to_watch = lambda: self.no_projects if self.projects_read else "the desk has not listed the projects yet"
        o.session_settings = self.orch_session_settings
        o.overrides = lambda: orch_overrides(self.store.data.get("orchestrator"))
        o.title = lambda: self.desk.orch_title
        data = self.store.path.parent
        if not o.st["home"]:  # every desk's was "orchestrator" once: one that has it keeps it until its next session (migrate_home)
            o.st["home"] = "orchestrator" if (data / "orchestrator").is_dir() else folder_name(self.desk)
        o.home = str(data / o.st["home"])
        o.stopped = self.orch_stopped
        o.prompted = self.orch_prompted
        o.run_aoe = lambda args, timeout=60: self.run_aoe(args, timeout)
        o.wake = self.wake
        return o

    def wake(self):
        if self.threaded and threading.get_ident() != self.main_thread:
            self.jobs.put(("__nudge__", {"desk": self.desk.id}))
        else:
            self.orch.nudge()

    def spawn(self, argv, done):
        """Run the aoe CLI with the lock given up; done(code, out, err) runs on the main loop."""
        self.host.spawn(argv, done, self)

    def _schedule(self):
        return self.store.data.get("schedule")

    def _parse_hhmm(self, value):
        if not isinstance(value, str):
            return None
        value = value.strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
            return None
        h, m = int(value[:2]), int(value[3:])
        return h * 60 + m

    def _local_now(self):
        return now().astimezone()

    _WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    _WEEKDAY_ABBR = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

    def _parse_days(self, value):
        """Days as 0..6 (Monday..Sunday): accept a list of ints or weekday names, or a comma-separated string."""
        if value is None:
            return None
        if isinstance(value, str):
            parts = [p.strip() for p in value.split(",") if p.strip()]
        elif isinstance(value, (list, tuple)):
            parts = list(value)
        else:
            return None
        if not parts:
            return None
        out = []
        for part in parts:
            if isinstance(part, bool):
                return None
            if isinstance(part, int):
                if 0 <= part <= 6:
                    out.append(part)
                    continue
                return None
            if isinstance(part, str):
                p = part.strip().lower()
                if p.isdecimal():
                    n = int(p)
                    if 0 <= n <= 6:
                        out.append(n)
                        continue
                    return None
                # full or abbreviated name
                for i, name in enumerate(self._WEEKDAYS):
                    if p == name or p == self._WEEKDAY_ABBR[i]:
                        out.append(i)
                        break
                else:
                    return None
                continue
            return None
        return out if out else None

    def in_schedule_window(self, sched=None, dt=None):
        """Whether `dt` (local) falls inside the working window of `sched`."""
        sched = sched if sched is not None else self._schedule()
        if not isinstance(sched, dict):
            return True
        if dt is None:
            dt = self._local_now()
        days = sched.get("days")
        if not isinstance(days, list) or not days:
            return True
        if dt.weekday() not in days:
            return False
        start = self._parse_hhmm(sched.get("start"))
        end = self._parse_hhmm(sched.get("end"))
        if start is None or end is None or start >= end:
            return False
        # seconds of the minute count as part of it: 09:00:30 is inside
        mins = dt.hour * 60 + dt.minute
        return start <= mins < end

    def schedule_paused_until(self):
        """The next window start (ISO, UTC) when the desk is paused by its schedule; None otherwise."""
        sched = self._schedule()
        if not isinstance(sched, dict):
            return None
        if self.store.data.get("paused"):
            return None  # a manual pause takes precedence; no scheduled resume
        hold = self.store.data.get("scheduleHoldUntil")
        if hold:
            try:
                if ts(hold) > now():
                    return None  # a hold keeps the desk running
            except Exception:
                pass
        if self.in_schedule_window(sched):
            return None
        local = self._local_now()
        raw_days = sched.get("days")
        days = [d for d in (raw_days if isinstance(raw_days, list) else []) if isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6]
        start = self._parse_hhmm(sched.get("start"))
        if not days or start is None:
            return None
        sh, sm = divmod(start, 60)
        best = None
        # two weeks cover every weekday twice, so a weekly window skipped by a daylight-saving gap is
        # found on its next occurrence instead of leaving the desk with no next start
        for offset in range(0, 15):
            d = local.date() + timedelta(days=offset)
            if d.weekday() not in days:
                continue
            naive = datetime(d.year, d.month, d.day, sh, sm)
            # both occurrences of an ambiguous (fall-back) start are kept; a start in a daylight-saving
            # gap does not exist, so use the first valid instant inside the window instead
            cands = [naive.replace(fold=fold).astimezone() for fold in (0, 1)
                     if naive.replace(fold=fold).astimezone().astimezone().replace(tzinfo=None) == naive]
            if not cands:
                lo = min(naive.replace(fold=fold).astimezone() for fold in (0, 1)).astimezone(timezone.utc)
                for mins in range(1, 241):
                    t = (lo + timedelta(minutes=mins)).astimezone()
                    if t.date() == d and self.in_schedule_window(sched, t):
                        cands = [t]
                        break
            for cand in cands:
                if cand > local and (best is None or cand < best):
                    best = cand
        if best is not None:
            return iso(best.astimezone(timezone.utc))
        # never let a missing next-window time mean the desk runs outside its hours
        return iso(now() + timedelta(days=1))

    def paused(self):
        manual = self.store.data.get("paused")
        if manual:
            return manual
        sched = self._schedule()
        if not isinstance(sched, dict):
            return None
        hold = self.store.data.get("scheduleHoldUntil")
        if hold:
            try:
                if ts(hold) > now():
                    return None  # held running
            except Exception:
                pass
        if self.in_schedule_window(sched):
            return None
        return self.schedule_paused_until() or iso(now() + timedelta(days=1))

    def call(self, method, params=None, **kw):
        return self.host.call(method, params, **kw)

    def retired(self):
        """Whether its desk was turned off, and maybe on again with another Worker: it only ends what it has under way."""
        return self.host.workers.get(self.desk.id) is not self

    def save(self, must=False):
        """Whether the store is on the disk. A save that fails breaks nothing off: the page goes on, and every tick tries
        again. must: an OSError, where the rest may not happen without it."""
        if self.t.closed.is_set() and not self.store.current():  # aoe went without ending this program, and started another
            log("not saved: another desk program wrote the store")
            self.store.closed = True
        try:
            self.store.save()
        except OSError as e:
            why = space.why(e)
            if why != self.unsaved:
                log(f"not saved, and tried again at every tick: {why}")
            self.unsaved = why
            if must:
                raise
            return False
        if self.store.closed:
            self.unsaved = "the desk can't save right now (it was started anew or removed)"
            return False
        self.unsaved = ""
        self.host.attachments.saved(self)
        return True

    def no_room(self):
        """Why a command that needs room is refused now, or "". The orchestrator then hears when there is room again."""
        why = self.host.no_room(w=self)
        if why:
            self.orch.st["refused"] = True
        return why and f'{why} Send it again once a "room" event says that the desk can save'

    def refusal(self, params, who, what="Nothing changed"):
        return self.host.refusal(params, who, what, self)

    stamp = staticmethod(stamp)
    now = staticmethod(now)

    def provider_call(self, method, params):
        name = method[len("provider."):]
        if name not in self.commands:
            raise LookupError(name)
        if self.threaded and not self.started.wait(max(self.commands[name] / 1000 - 3, 1)):
            return {"ok": False, "error": "the desk is still starting; try again in a few seconds"}
        t0 = time.monotonic()
        with self.lock:
            self.orch.seen()
            if name.split(".", 1)[1] in commands.NEED_ROOM and (why := self.no_room()):
                out = {"ok": False, "error": why}
            else:
                out = commands.run(self, name, {} if params is None else params)
            saved = self.save()
            self.push()
            if not saved and out.get("ok"):
                out = {**out, "notSaved": NOT_SAVED}
            if self.store.closed and out.get("ok"):  # nothing of it is kept
                out = {"ok": False, "error": "the desk was started anew or removed while this ran, and kept nothing of it; run it again"}
        if time.monotonic() - t0 > 2:
            log(f"{name} took {time.monotonic() - t0:.1f}s")
        return out

    def job(self, method, params):
        with self.lock:
            try:
                self.handle(method, params)
            except Exception as e:  # a failed job never takes the worker down
                log(f"{method} failed: {type(e).__name__}: {e}")

    def handle(self, method, params):
        if method == "__start__":
            self.start()
        elif method == "__tick__":
            self.tick()
        elif method == "__nudge__":
            self.orch.nudge()
        elif method == "__release__":
            self.release()
        elif method == "__spawned__":
            params["done"](*params["res"])
            if not self.orch.creating:
                to = self.early.get(self.store.data["orch"]["session"])
                self.early.clear()
                if to and self.orch.host_status is None:  # a message typed since says more than what came before it
                    self.orch_status(to)
            self.save()
            self.push()
        elif method == "__status__":
            self.read_statuses()
        elif method == "__refresh__":
            self.refresh(force=True)
        elif method == "__relay__":
            self.relay()
            self.save()
            self.push()
        elif method == "__media__":
            self.media_made(**params["made"])
        elif method == "desk.pause":
            self.set_paused(params)
        elif method == "desk.schedule":
            self.set_schedule(params)
        elif method == "notify.set":
            self.set_notify(params)
        elif method == "orch.set":
            self.set_orch_settings(params)
        elif method == "folds.set":
            self.set_folds(params)
        elif method == "layout.set":
            self.set_layout(params)
        elif method == "instructions.restore":
            self.restore_instructions(params)
        elif method == "orch.retry":
            self.retry_orchestrator(params)
        elif method == "project.add":
            self.add_project(params)
        elif method == "plugin.settings.changed":
            self.settings_changed(params)
        elif method == "session.status.changed":
            sid, to = params.get("session_id"), params.get("to")
            if sid and sid == self.store.data["orch"]["session"]:
                self.orch_status(to)
                self.save()
                self.push()
            elif sid:
                if self.orch.creating and sid not in self.store.data["sessions"]:
                    self.early[sid] = to
                if not (self.read_at.get(sid) and params.get("at") and ts(params["at"]) <= self.read_at[sid]):
                    self.session_status(sid, to, params)
        elif method == "session.lifecycle.changed":
            self.on_lifecycle(params)
        elif method in ("focus", "answer", "undo", "ask"):
            getattr(self, method)(params)

    def start(self):
        o = self.store.data["orch"]
        if o.get("blocked"):
            log("orchestrator was blocked; the plugin restarted, so creates may start again")
            o.update({"blocked": None, "fails": 0, "status": "starting", "reason": "", "lastCreate": None})
        self.orch.forget_output()
        self.orch.waited()
        self.cfg["profile"] = aoe_profile()
        self.cfg["aoe"] = aoe_bin()
        os.makedirs(self.orch.home, exist_ok=True)
        log(f"aoe profile: {self.cfg['profile'] or 'default'}; aoe CLI: {self.cfg['aoe']}")
        # purges were queued events once: to_purge says now which still hold
        o["events"] = [e for e in o["events"] if e.get("type") != "purge"]
        for it in self.store.items.values():  # cards from before the desk kept copies
            if it.get("card"):
                self.keep_media(it)
                self.host.make(self.desk.id, it["key"])
        self.read_settings()
        self.identify()
        self.forget_gone_at_start()
        if not self.parked_known:  # forget_gone_at_start already reconciled, with its stale listings kept
            self.reconcile_sessions()
        if prop := self.store.data.pop("proposed", None):  # from before such a change was a card
            if rules.whole(rules.diff(self.instructions(), prop["text"])):
                self.propose_rules(prop["text"], prop["why"])
            else:
                self.event({"type": "rules_too_long", "why": prop["why"]})
        it = self.proposal()
        if it and (it.get("card") or {}).get("rules") and not it["card"].get("diff"):  # from before instructions.put refused it
            self.withdraw_proposal()
            self.end(it, "dropped", "It changed no line of the instructions.")
        self.orch.upgrade()
        if self.desk.own:
            self.orch.redefined()
        if any((it.get("answer") or {}).get("holdUntil") for it in self.store.items.values()):
            self.release_later()  # the timer went with the last run
        self.save(must=True)
        self.push()
        if self.threaded:
            self.jobs.put(("__status__", {"desk": self.desk.id}))
        else:
            self.read_statuses()
            self.refresh(force=True)

    def redefine(self, desk):
        """The maintainer approved a change to their own desk: it goes on as it is, by the new definition."""
        self.desk = self.orch.desk = desk
        self.cfg["group"] = desk.group
        self.orch.redefined()
        self.save()

    def instructions(self):
        return self.store.data.get("instructions") or ""

    def setting_up(self):
        return not self.instructions().strip()

    def is_new(self):
        """Still to be set up and with no item: its setup is all there is to show."""
        return self.setting_up() and not self.store.items

    def setup_step(self):
        """How far the setup is (Orchestrator.setup_step), or None once the desk is set up. No project is a start that failed:
        `project`, with the `folders` to choose one from."""
        if not self.setting_up():
            return None
        if self.no_projects and not self.orch.st["session"]:
            return {"state": "failed", "reason": NO_PLACE, "hint": "choose a folder", "project": True, "folders": self.folders}
        return {**self.orch.setup_step(self.orch_stall()), **({"note": self.folder_note} if self.folder_note else {})}

    def read_settings(self, keys=None):
        for key in keys or ORCH_SETTINGS:
            try:
                self.settings[key] = (self.call("config.get", {"key": key}) or {}).get("value")
            except HostError as e:
                log(f"config.get {key}: {e}")

    def settings_changed(self, params):
        """A change to what the orchestrator runs with replaces its session when it is next Idle;
        each desk's orchestrator is titled by its desk."""
        keys = [k for k in params.get("changed_keys") or ORCH_SETTINGS if k in ORCH_SETTINGS]
        if not keys or params.get("project_path"):
            return
        before = self.orch_session_settings()
        self.read_settings(keys)
        after = self.orch_session_settings()
        if after == before:
            self.push()
            return
        log(f"orchestrator settings changed: {before or 'defaults'} -> {after or 'defaults'}")
        if (self.store.data["orch"].get("blocked") or {}).get("code") == "create_failed":
            self.orch.retry()
        self.orch.ensure()
        self.save()
        self.push()

    def identify(self):
        if self.cfg["maintainer"]:
            return
        try:
            self.cfg["maintainer"] = (self.gh.get("user") or {}).get("login") or ""
        except GhError as e:
            log(f"gh api user: {short_reason(e)}")

    def git_remote(self, path, name):
        try:
            with self.lock.released():
                r = subprocess.run(["git", "-C", path, "remote", "get-url", name], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout.strip() if r.returncode == 0 else ""

    def list_projects(self):
        """Registered aoe projects, each with its GitHub repo (upstream before origin)."""
        try:
            projects = (self.call("projects.list") or {}).get("projects", [])
        except HostError as e:
            log(f"projects.list: {e}")
            return self.projects
        out = []
        for p in projects:
            path = p.get("path") or ""
            repo = None
            for remote in ("upstream", "origin"):
                repo = repo_from_remote(self.git_remote(path, remote)) if path else None
                if repo:
                    break
            out.append({"name": p.get("name") or path.rstrip("/").rsplit("/", 1)[-1], "path": path, "repo": repo,
                        **({"git": False} if plain_folder(path) else {})})
        self.projects = out
        self.no_projects = None if out else NO_PROJECTS
        self.folders = [] if out else self.known_folders()
        return out

    def known_folders(self):
        """The repositories aoe's sessions are in, a worktree's as the repository it is of, the latest session's first."""
        try:
            rows = (self.call("sessions.list", {}) or {}).get("sessions") or []
        except HostError as e:
            log(f"sessions.list: {e}")
            return []
        paths = [p for s in reversed(rows) for p in ([r.get("source_path") for r in s.get("workspace_repos") or []]
                                                     or [(s.get("worktree") or {}).get("main_repo_path") or s.get("project_path")])]
        return [p for p in dict.fromkeys(paths) if p and is_repo(p)][:FOLDERS_SHOWN]

    def add_project(self, params):
        """The maintainer chose the folder of a project: aoe registers it, for every profile, and the desks that had none start."""
        self.msgs.pop("project", None)
        path = os.path.expanduser(str(params.get("path") or "").strip())
        why = self.refusal(params, "Projects are added") or (
               "Type the whole path of the folder, such as /home/you/project." if not os.path.isabs(path) else
               f"There is no folder {clip(path, 200)} on the machine aoe runs on." if not os.path.isdir(path) else "")
        if not why:
            code, out, _err = self.run_aoe(["project", "add", path, "--scope", "global"])
            if code == 0 and "not a git repository" in (out or ""):  # aoe's note
                self.folder_note = (f"{clip(os.path.basename(os.path.normpath(path)) or path, 60)} is not a git repository: "
                                    "sessions work directly in the folder, without branches or a diff view.")
            log(f"project add {path}: {code}")
            self.list_projects()  # one that was registered meanwhile is as good
            if self.no_projects:
                why = f"aoe did not add it. Run aoe project add {shlex.quote(path)} on the computer that runs aoe to see why."
        if why:
            self.msg("project", why)
        else:
            self.orch.ensure()
            self.host.each(lambda w: w is self or w.look_for_projects(), "project.add")
        self.save()
        self.push()

    def look_for_projects(self):
        """With no project registered, whether there is one now: the refresh is too far off for a desk that waits for it."""
        if self.no_projects:
            self.list_projects()
            if not self.no_projects:
                self.orch.ensure()
                self.save()
            self.push()

    def project_for(self, repo):
        hits = [p for p in self.projects if p["repo"] and p["repo"].lower() == (repo or "").lower()]
        hits = [p for p in hits if "git" not in p] or hits  # a folder in a repository has its remote too
        named = [p for p in hits if p["name"].lower() == repo.split("/")[-1].lower()]
        return ((named or hits) or [{}])[0].get("path")

    def save_rules(self, text, by, kind, why):
        old = self.instructions()
        if text == old:
            return None
        data = self.store.data
        data["instructions"] = text
        self.cfg["desk_instructions"] = text
        self.host.dreams.forget(self)
        if not old.strip():
            data["orch"]["briefed"] = False  # set up: the full brief, then a refresh
        v = rules.add(data["rulesHistory"], old=old, new=text, by=by, kind=kind, why=why, at=iso(now()))
        log(f"instructions: version {v['id']} by {by} ({kind}){': ' + why if why else ''}")
        return v

    def proposal(self):
        """The item of the change to the instructions that is not decided yet: one at a time, as each holds the full text."""
        return next((it for it in self.store.items.values() if it.get("rules") and it.get("state") not in ENDED), None)

    def propose_rules(self, text, why, dreamed=None):
        """A change from a desk command, which any agent on the machine can run, or `dreamed`, its title: a card that only this
        makes. Its Approve puts the text it holds in use (decided); no other card has one."""
        it = self.proposal() or {**commands.new_item(self, {"title": RULES_TITLE}), "rules": True}
        commands.open_card(self, it, {"body": why or "No reason given.", "buttons": [{"label": APPROVE}, {"label": "Discard"}],
                                      "rules": text, "diff": rules.diff(self.instructions(), text),
                                      **({"dream": dreamed} if dreamed else {})})
        why = dreamed or why
        log(f"instructions: a change proposed{': ' + why if why else ''}")
        return it

    def open_silent(self, title, card):
        """A card of the desk's own, with no notification."""
        commands.open_card(self, commands.new_item(self, {"title": title}), dict(card))

    def decided(self, it, c, a):
        """The orchestrator read the answer to a proposed change, so it can't be taken back any more. True: its text is in
        use now. Words alone decide nothing: the next change comes on the same item."""
        pressed, what = a.get("button"), c.get("dream") or c["body"]
        if pressed == APPROVE:
            self.save_rules(c["rules"], a.get("from") or "you", "approved", f"{dream.FROM if c.get('dream') else 'Approved: '}{what}")
        if pressed:
            self.end(it, "done" if pressed == APPROVE else "dropped", f"{'In use' if pressed == APPROVE else 'Discarded'}: {what}")
        if c.get("dream"):
            self.host.dreams.answered(self, c, pressed)
        return pressed == APPROVE

    def withdraw_proposal(self):
        """The card of a change made from a text that a Restore replaced, also one answered and not read yet: approved, it
        would undo the Restore. Its item's key, or None."""
        it = self.proposal()
        if not (it and it.get("card")):
            return None
        if it.get("answer"):
            self.taken_back(it)
        self.close_card(it, "withdrawn")
        return it["key"]

    def restore_instructions(self, params):
        if why := self.refusal(params, "Restore"):
            self.msg("instructions", why)
            return self.push()
        v = rules.find(self.store.data["rulesHistory"], params.get("id"))
        if not v:
            self.msg("instructions", "Nothing restored: that version is no longer in the history.")
            return self.push()
        reason = str(params.get("why") or "").strip()[:300]
        self.store.data["focusBefore"] = False
        why = f"Restored version {v['id']}" + (f": {reason}" if reason else "")
        new = self.save_rules(v["text"], chosen(params), "restore", why)
        if new is None:
            self.msg("instructions", "That version is the text in use: nothing changed.")
        else:
            it = self.proposal()
            dreamed = it and (it.get("card") or {}).get("dream")
            gone = self.withdraw_proposal()
            if dreamed:  # the desk's own: nobody proposes it again, and dream mode waits while it is open
                self.end(it, "dropped", "A Restore replaced the text it was made from.")
            self.event({"type": "rules_changed", "kind": "restore", "why": why, "version": new["id"],
                        "diff": rules.clip_diff(new["diff"]), **({"withdrawn": gone} if gone and not dreamed else {})})
            self.msg("instructions", "Restored. The orchestrator hears of it now." + (
                " The change that waited on a card was made from the text before, so that card is withdrawn." if gone else ""))
        self.save()
        self.push()

    def retry_orchestrator(self, params):
        if not by_hand(params):
            self.msg("retry", not_signed_in(params, "Retry"))
            return self.push()
        if self.orch.retry():
            log("orchestrator: Retry clicked; creates may start again")
        self.save()
        self.push()

    def focus(self, params):
        key = params.get("key")
        if key == "instructions":
            v = rules.find(self.store.data["rulesHistory"], params.get("version"))
            self.store.data["focusVersion"] = v["id"] if v else None
            self.store.data["focusBefore"] = params.get("before") is True
        if key is None or key in self.store.items or key == "instructions":
            self.store.data["focus"] = key
            self.store.data["aside"] = key in self.store.items and params.get("aside") is True
            if key in self.store.items:
                recent = [k for k in self.store.data["recent"] if k != key and k in self.store.items]
                self.store.data["recent"] = (recent + [key])[-RECENT:]
            self.save()
        self.push()
        if key in self.store.items:
            self.show_media(key)

    def media_shown(self):
        """The copies the open cards show."""
        return {p.get("kept") for x in self.store.items.values() for p in (x.get("card") or {}).get("media") or []}

    def keep_media(self, it, looked=None):
        """The open card's media pick copied into the desk's store, so it outlives its session."""
        c = it.get("card") or {}
        folder = self.card_dir(it)
        if c.get("media") and folder:
            media.keep(self.media_dir, it["key"], c, folder, self.media_shown, looked)

    def make_media(self, key):
        """The large forms of the open card's copies, pictures before videos. It runs beside the jobs; each
        result goes in as one of them (media_made)."""
        with self.lock:
            c = (self.store.items.get(key) or {}).get("card") or {}
            picks = [(i, dict(p)) for i, p in enumerate(c.get("media") or []) if media.todo(self.media_dir, p)]
        for i, p in sorted(picks, key=lambda x: p_video(x[1])):
            made = {"key": key, "n": c["n"], "i": i, "kept": p["kept"], "forms": {}, "look": None, "failed": None}
            try:
                data = folders.read(self.media_dir, p["kept"], media.READ_MAX)
                if not p.get("kind"):  # card.put had no time for it, or a card from before the desk made previews
                    made["look"] = media.look(data, p["kept"], media.PLAY_TIME)
                made["forms"] = media.convert(data, p["kept"], (made["look"] or p).get("at"))
            except media.Bad as e:
                made["failed"], made["forms"] = str(e), e.forms
            except OSError:
                made["failed"] = "the desk's copy could not be read"
            if self.threaded:
                self.jobs.put(("__media__", {"desk": self.desk.id, "made": made}))
            else:
                self.media_made(**made)

    def media_made(self, key, n, i, kept, forms, look, failed):
        """One file's large forms into the store, unless its card closed meanwhile; the orchestrator hears of
        one that failed."""
        c = (self.store.items.get(key) or {}).get("card") or {}
        p = (c.get("media") or [])[i:i + 1]
        if c.get("n") != n or not p or p[0].get("kept") != kept:
            return
        p = p[0]
        said, stored = p.get("note"), set()
        if look:
            p.update({k: look[k] for k in media.LOOKED if look.get(k)})
            forms = {**forms, **({"small": look["small"]} if look.get("small") else {})}
        try:
            for form, (ext, data) in forms.items():
                if media.put(self.media_dir, f"{kept}.{form}.{ext}", data, self.media_shown()):
                    stored.add(form)
                elif form != "film" or "play" not in forms:  # with no room for the MP4 the moving picture shows
                    failed = "only a small picture: the desk had no room for a larger one"
        except OSError as e:
            failed = f"only a small picture: the larger one could not be written ({e.strerror})"
        if "play" in stored and "film" not in stored and (note := media.cut(p.get("secs"), media.SECONDS_MAX)):
            p["note"] = note
        if p.get("note") != said:  # card.put answered before it was known
            self.event({"type": "media_shortened", "key": key, "card": n, "file": p["file"], "why": media.shortened(p["note"])})
        if failed:
            p["failed"] = failed
            log(f"media: {p['file']} ({key}): {failed}")
            self.event({"type": "media_failed", "key": key, "card": n, "file": p["file"], "why": failed})
        self.save()
        if self.media.pop(key, None):
            self.show_media(key)

    def media_of(self, key):
        self.show_media(key)
        m = self.media.get(key) or {"n": None, "items": []}
        return {"key": key, "n": m["n"], "items": m["items"]}

    def picture_part(self, fid, at, n):
        """(the size, the bytes from `at` on) of a form one of the shown cards names by this id, or of a long text
        (state.folded), else None. The page never names a file."""
        if words := self.words(fid):
            return len(words), words[at:at + n]
        if got := attachments.file_part(self, fid, at, n):
            return got
        f = self.picture_file(fid)
        with contextlib.suppress(OSError):
            return f and folders.part(self.media_dir, f, at, n)
        return None

    def words(self, fid):
        """The bytes of a long text of the maintainer's, by the id its folded one names."""
        if not fid.startswith(WORDS_ID):
            return None
        return next((t.encode(errors="replace") for it in list(self.store.items.values()) for t in own_words(it) if words_id(t) == fid), None)

    def picture_file(self, fid):
        return next((m["files"][fid] for m in list(self.media.values()) if fid in m["files"]), None)

    def show_media(self, key):
        """The open card's media pick for the page: the desk's copies, else its session's folder."""
        it = self.store.items.get(key) or {}
        c = it.get("card") or {}
        picks = c.get("media") or []
        if not picks:
            self.media.pop(key, None)
            return
        stamp_ = json.dumps(picks)
        if (self.media.get(key) or {}).get("for") == stamp_:
            return
        folder = self.card_dir(it)
        items, files = media.load(folder, picks, root=self.media_dir)
        self.media[key] = {"for": stamp_, "n": c.get("n"), "items": items, "files": files}
        while len(self.media) > RECENT:
            self.media.pop(next(iter(self.media)))
        if self.store.data.get("focus") == key:
            self.push()

    def answer(self, params):
        """The maintainer's answer to a card: kept (Undo while the orchestrator has not read it), and
        the orchestrator woken once its hold ends (release). Code reads no meaning into it."""
        key = str(params.get("key") or "")
        why = self.refusal(params, "Answers go", "Not sent") or self.answered_with(params, now())
        if not why:
            why = self.answers_kept([self.store.items[key]])
        if why:
            self.msg(key, why)
        self.push()

    def answered_with(self, params, at, press=None):
        """The answer onto its card, or why not. press: {label, by} of one that answers several cards (labels.py)."""
        it = self.store.items.get(str(params.get("key") or ""))
        if not it or not it.get("card"):
            return "That card is gone."
        if it.get("answer"):
            return "You answered this card already; Undo first to change the answer."
        if params.get("card") != it["card"].get("n"):
            return "Nothing sent: the card changed since you opened it; read it again."
        # a page from before such cards shows no diff, and says nothing of one; the terminal's rows are this worker's own (view.ask)
        if it["card"].get("rules") and not press and params.get("button") == APPROVE and params["origin"] != TERMINAL and params.get("diff") is not True:
            return "Not approved: this page is from before an update. Reload it, read the change, then approve."
        if press and it["card"].get("rules"):
            return "A change to the instructions is answered on its own card, which shows it."
        # one press on several cards takes no files
        files, why = ([], None) if press else self.host.attachments.named(self, params.get("files"))
        a, wrong = cards.answer_of(it["card"], params, files)
        if wrong or why:
            return why or wrong
        it["answer"] = {"n": it["card"]["n"], "at": iso_ms(at), **a, **(press or {}),  # to the ms: Undo names the answer by it
                        **({"from": TERMINAL} if params["origin"] == TERMINAL else {}),
                        "holdUntil": iso_ms(at + timedelta(seconds=HOLD_SECONDS))}
        it.update({"state": "answered", "updatedAt": stamp()})
        self.msgs.pop(it["key"], None)  # why an earlier try was refused

    def answers_kept(self, given):
        """The answers just given are saved, and held for their Undo. Else each is taken back, and its card open again: why."""
        if self.save():
            self.release_later()
            return ""
        for it in given:
            self.taken_back(it)
        return space.refused("Not sent", self.unsaved)

    def ask(self, params):
        """A question about an item or its card: on the item's feed, and to the orchestrator at once. It is
        no answer: the card stays open, and the reply comes on the feed (update_item). With no key it is asked of the
        desk: an item of its own, so that it shows at once, and the reply is its card (put_card). A browser repeats a
        request whose answer was cut off: a question already taken, by the page's id for it, is only shown again."""
        if params.get("id") in self.questions_taken:
            return self.push()
        if not params.get("key"):
            return self.ask_desk(params)
        key = str(params["key"])
        it = self.store.items.get(key)
        text = str(params.get("text") or "").strip()
        n = params.get("card")
        self.msgs.pop(f"ask:{key}", None)
        if why := self.refusal(params, "Questions go", "Not sent"):
            self.msg(f"ask:{key}", why)
        elif not it:
            self.msg(f"ask:{key}", "That item is gone.")
        elif not text and not params.get("files"):
            self.msg(f"ask:{key}", "Write the question first.")
        elif why := cards.too_long(text, "your question"):
            self.msg(f"ask:{key}", why)
        elif n is not None and n != (it.get("card") or {}).get("n") and not any(h.get("n") == n for h in it.get("history") or []):
            self.msg(f"ask:{key}", "Nothing sent: the card changed since you opened it; read it again.")
        elif (sent := self.asked_with(params, it))[1]:
            self.msg(f"ask:{key}", sent[1])
        else:
            files, about = sent[0], attachments.for_event(self, it, sent[0])
            at, before = iso(now()), {k: list(v) if k == "feed" else v for k, v in it.items() if k in ("feed", "lastFeed")}
            add_feed(it, {"at": at, "by": "you", "text": text or attachments.words(files), "ask": True,
                          **({"card": n} if n else {}), **({"files": files} if files else {})})
            it["lastFeed"] = at
            self.event({"type": "question", "key": key, "title": it.get("title"), **({"card": n} if n else {}), "text": text, **about,
                        "reply": ASK_REPLY}, wake=None, urgent=True)
            if why := self.question_kept(params, f"ask {self.desk.id} {key}", it, files):
                del it["feed"], it["lastFeed"]
                it.update(before)
                self.msg(f"ask:{key}", why)
        self.push()

    def asked_with(self, params, it):
        """(the question's files, now the item's, why not)"""
        files, why = self.host.attachments.named(self, params.get("files"))
        try:
            if files:
                self.host.attachments.claim(self, it, files)
        except OSError as e:
            why = f"Nothing sent: the files could not be kept ({e})."
        return files, why

    def question_kept(self, params, box, it, files):
        """The question just put in is saved, and the orchestrator woken. Else its event and files are taken back: why."""
        if not self.save():
            self.orch.st["events"].pop()
            self.host.attachments.unclaim(self, it, files)
            return space.refused("Not sent", self.unsaved)
        self.host.attachments.sent(box)
        if params.get("id"):
            self.questions_taken.append(params["id"])
        self.wake()
        return ""

    def ask_desk(self, params):
        self.msgs.pop("ask:", None)
        text = str(params.get("text") or "").strip()
        if why := self.refusal(params, "Questions go", "Not sent"):
            self.msg("ask:", why)
        elif self.setting_up():
            self.msg("ask:", "The desk is not set up yet: its orchestrator asks you first, in its session.")
        elif not text and not params.get("files"):
            self.msg("ask:", "Write the question first.")
        elif why := cards.too_long(text, "your question"):
            self.msg("ask:", why)
        elif why := self.host.attachments.named(self, params.get("files"))[1]:
            self.msg("ask:", why)
        else:
            named = text or attachments.words(self.host.attachments.named(self, params.get("files"))[0])
            it = commands.new_item(self, {"title": clip(" ".join(named.split()), ASK_TITLE), "about": clip(named, commands.CONTEXT_MAX["about"]),
                                          "origin": "You asked " + ("in the terminal" if params["origin"] == TERMINAL else "on the Desks page"),
                                          "stage": ASKED})
            files, why = self.asked_with(params, it)
            if why:
                self.msg("ask:", why)
            else:
                at = iso(now())
                it.update({"feed": [{"at": at, "by": "you", "text": named, "ask": True, "of": "desk", **({"files": files} if files else {})}], "lastFeed": at})
                self.store.items[it["key"]] = it
                self.event({"type": "question", "key": it["key"], "title": it["title"], "text": text, **attachments.for_event(self, it, files),
                            "reply": ASK_DESK_REPLY}, wake=None, urgent=True)
                if why := self.question_kept(params, f"ask {self.desk.id}", it, files):
                    del self.store.items[it["key"]]
                    self.msg("ask:", why)
        self.push()

    def undo(self, params):
        key = str(params.get("key") or "")
        it = self.store.items.get(key)
        if not by_hand(params):
            self.msg(key, not_signed_in(params, "Undo"))
        elif not it or not it.get("answer"):
            self.msg(key, "Too late to undo: the orchestrator has read it." if it else "That item is gone.")
        elif params.get("at", it["answer"]["at"]) != it["answer"]["at"]:
            self.msg(key, "Nothing taken back: there is a newer answer than the one you saw. Read it again.")
        else:
            self.taken_back(it)
        self.save()
        self.push()

    def taken_back(self, it):
        n = it["answer"]["n"]
        o = self.store.data["orch"]
        o["events"] = [e for e in o["events"] if not (e.get("type") == "answer" and e.get("key") == it["key"] and e.get("card") == n)]
        it.update({"answer": None, "state": "open", "updatedAt": stamp()})

    def set_paused(self, params):
        """Paused: no orchestrator messages and no new session. Resume sends one catch-up refresh."""
        if why := self.refusal(params, "Pause and resume work"):
            self.msg("pause", why)
            return self.push()
        want = bool(params.get("paused"))
        manual = self.store.data.get("paused")
        # no-op only when the manual state already is what is asked and the desk is not held by the schedule
        if want:
            if manual:
                return self.push()
        else:
            if not manual and self.schedule_paused_until() is None:
                return self.push()
        if want:
            self.store.data["paused"] = iso(now())
            self.store.data["scheduleHoldUntil"] = None  # a manual pause overrides the schedule
            log("desk paused")
        else:
            self.store.data["paused"] = None
            sched = self._schedule()
            if isinstance(sched, dict) and not self.in_schedule_window(sched):
                # resuming during an off window keeps the desk running until the next window opens
                self.store.data["scheduleHoldUntil"] = self.schedule_paused_until()
            else:
                self.store.data["scheduleHoldUntil"] = None
            log("desk resumed: one catch-up refresh")
            self.orch.waited()
            self.orch.note("The maintainer paused the desk for a while and resumed it; this refresh catches up.")
        self._last_paused = self.paused()
        self.save()
        self.push()
        if not want:
            if self.threaded:
                self.jobs.put(("__refresh__", {"desk": self.desk.id}))
            else:
                self.refresh(force=True)

    def set_schedule(self, params):
        """Working hours: None disables it; otherwise {days, start, end}."""
        if why := self.refusal(params, "Change the working hours"):
            self.msg("schedule", why)
            return self.push()
        params = params if isinstance(params, dict) else {}
        # the cached state catches a transition since the last tick; paused() catches one since then
        before = bool(self._last_paused) or bool(self.paused())
        # disable
        if params.get("enabled") is False or ("schedule" in params and params.get("schedule") in (None, False)):
            old = self._schedule()
            self.store.data["schedule"] = None
            self.store.data["scheduleHoldUntil"] = None
            self._after_schedule_change(before, changed=old is not None)
            return
        # build from a schedule object or top-level fields
        sched = params.get("schedule")
        if not isinstance(sched, dict):
            sched = {"days": params.get("days"), "start": params.get("start"), "end": params.get("end")}
        # days may arrive as weekday names or a comma-separated string
        days = self._parse_days(sched.get("days"))
        if days is None:
            self.msg("schedule", "Working hours: days must be a non-empty list of weekdays (0=Monday .. 6, or Mon..Sun).")
            return self.push()
        days = sorted(set(days))
        start = sched.get("start")
        end = sched.get("end")
        smin = self._parse_hhmm(start)
        emin = self._parse_hhmm(end)
        if smin is None or emin is None or smin >= emin:
            self.msg("schedule", "Working hours: start and end must be HH:MM with start before end.")
            return self.push()
        old = self._schedule()
        new_sched = {"days": days, "start": f"{smin // 60:02d}:{smin % 60:02d}", "end": f"{emin // 60:02d}:{emin % 60:02d}"}
        changed = old != new_sched
        self.store.data["schedule"] = new_sched
        # enabling/changed schedule: drop a stale hold
        if changed:
            self.store.data["scheduleHoldUntil"] = None
        self._after_schedule_change(before, changed=changed)

    def _after_schedule_change(self, before, changed=True):
        """Save a schedule change; when it lets the desk run again, catch up as a manual resume does."""
        self.msgs.pop("schedule", None)  # a successful change clears an earlier refusal
        if not changed:
            # an unchanged resubmission leaves the last tick's state alone, so a window that opened
            # since then still catches up on the next tick
            return self.push()
        after = self.paused()
        self._last_paused = after
        self.save()
        self.push()
        if before and not after:
            log("desk resumed by schedule: one catch-up refresh")
            self.orch.waited()
            self.orch.note("The desk's working hours changed; this refresh catches up.")
            if self.threaded:
                self.jobs.put(("__refresh__", {"desk": self.desk.id}))
            else:
                self.refresh(force=True)

    def set_notify(self, params):
        """Whether each new card on this desk is told with a notification, on the phone too (phone.py)."""
        on = params.get("on")
        if why := self.refusal(params, "Change the notifications"):
            self.msg("notify", why)
        elif isinstance(on, bool):
            self.store.data["notify"] = on
            self.save()
        self.push()

    def set_orch_settings(self, params):
        """This desk's orchestrator agent/model override: blank clears a field back to the global setting.
        An effective change replaces the orchestrator when it is next Idle or Stopped."""
        if why := self.refusal(params, "Change the orchestrator's session"):
            self.msg("orch", why)
            return self.push()
        own, before = dict(orch_overrides(self.store.data.get("orchestrator"))), self.orch_session_settings()
        base = params.get("base")
        if base is not None and (not isinstance(base, dict) or orch_overrides(base) != own):
            self.msg("orch", "Not changed: the desk's orchestrator settings changed since you saw them. Look at them again.")
            return self.push()
        for fld in DESK_ORCH_FIELDS:
            if fld not in params or params[fld] is None:
                continue
            v = params[fld]
            if not isinstance(v, str):
                self.msg("orch", f"Not changed: the orchestrator {fld} is a string.")
                return self.push()
            v = v.strip()
            if not v:
                own.pop(fld, None)
            elif not orch_value_ok(fld, v):
                self.msg("orch", f"Not changed: the orchestrator {fld} must be one value of at most {ORCH_VALUE_MAX} "
                                 f"characters, {'' if fld == 'agent' else 'with no spaces and '}not starting with \"-\".")
                return self.push()
            else:
                own[fld] = v
        self.msgs.pop("orch", None)
        self.store.data["orchestrator"] = own
        after = self.orch_session_settings()
        if after != before:
            log(f"orchestrator session: {after or 'defaults'} (desk override {own or 'none'})")
            if (self.store.data["orch"].get("blocked") or {}).get("code") == "create_failed":
                self.orch.retry()
            self.orch.ensure()
        self.save()
        self.push()

    def set_folds(self, params):
        f = dict(self.store.data["listFolds"])
        for g, v in (params.get("folded") or {}).items():
            if g in FOLD_GROUPS and isinstance(v, bool):
                f[g] = v
        self.store.data["listFolds"] = f
        self.save()
        self.push()

    def set_layout(self, params):
        """The card list's width in px (null: back to the default) on a desktop page."""
        lay = dict(self.store.data["listLayout"])
        width = params.get("listWidth")
        if "listWidth" in params and width is None:
            lay.pop("listWidth", None)
        elif isinstance(width, (int, float)) and not isinstance(width, bool) and width == width:
            lay["listWidth"] = int(min(max(width, LIST_WIDTH[0]), LIST_WIDTH[1]))
        if lay != self.store.data["listLayout"]:
            self.store.data["listLayout"] = lay
            self.save()
        self.push()

    # the page --------------------------------------------------------------------------------------
    def push(self):
        self.host.pushed(self)

    def payload(self, limit):
        """The desk's part of the page, within `limit` bytes."""
        self.rev += 1
        cutoff = time.time() - 120
        self.msgs = {k: v for k, v in self.msgs.items() if v[1] > cutoff}
        data = self.store.data
        global_orch, effective_orch, active_orch = orch_settings(self.settings), self.effective_orch_settings(), self.active_orch_settings()
        ctx = {"rev": self.rev, "paused": self.paused(), "schedule": self.store.data.get("schedule"),
               "schedulePausedUntil": self.schedule_paused_until(), "scheduleHoldUntil": self.store.data.get("scheduleHoldUntil"), "noProjects": self.no_projects,
               "setup": self.setting_up(), "maintainer": self.cfg["maintainer"] or None, "folds": data["listFolds"],
               "layout": data["listLayout"], "notify": data["notify"], "every": data["every"], "everyAll": self.host.phone.all, "aside": bool(data.get("aside")),
               "orchSession": {"own": orch_overrides(data.get("orchestrator")),
                               "global": {k: (global_orch.get(k) or "") for k in DESK_ORCH_FIELDS},
                               "running": active_orch is not None,
                               "now": {"agent": active_orch.get("agent") or AGENT, "model": active_orch.get("model") or ""}
                               if active_orch is not None else None,
                               "target": {"agent": effective_orch.get("agent") or AGENT, "model": effective_orch.get("model") or ""}},
               "msgs": {k: v[0] for k, v in self.msgs.items()}, "msgAt": {k: round(v[1], 3) for k, v in self.msgs.items()}}
        if data["notify"] and self.host.phone.unable:
            ctx["noPhone"] = True
        if step := self.setup_step():
            n = roster.counts(data)
            ctx.update({"step": step, "holds": [n["cards"], n["sessions"]]})  # counted here: a full page leaves cards out
        loose = self.loose_prs()
        if loose:
            ctx["loose"] = {"n": len(loose), "rows": [{"repo": x["repo"], "num": x["num"], "title": clip(x["untrusted"]["title"], 80)}
                                                      for x in loose[:LOOSE_SHOWN]]}
        extra = {"orch": self.orch.public(), "sessions": self.session_lines(), "desk": self.desk.schema()}
        st = self.orch_stall()
        if st:
            extra["orch"]["stall"] = {k: st[k] for k in ("kind", "line", "at")}
        if data.get("focus") == "instructions":
            hist = data["rulesHistory"]
            extra["instructions"] = {"text": self.instructions(), "custom": bool(data.get("instructions")),
                                     "history": rules.listing(hist)}
            v = rules.find(hist, data.get("focusVersion"))
            if v:
                old = rules.before(hist, v)
                extra["instructions"]["version"] = {"id": v["id"], "diff": rules.clip_diff(v["diff"]), "before": bool(old)}
                if old and data.get("focusBefore"):  # in place of the text in use: both may not fit the payload
                    extra["instructions"].update({"text": old, "shows": "before"})
        status = dict(data.get("status") or {})
        status["disk"] = self.disk()
        disk = self.host.sandbox_disk.state()
        if disk and disk["low"]:
            status["sandboxDisk"] = disk
        focus = data.get("focus")
        m = self.media.get(focus)
        avail = panes.available(self, data["items"][focus]) if focus in data["items"] else None
        return build(data, focus, ctx=ctx, limit=limit, extra=extra, status=status,
                     recent=data.get("recent") or (), media=m and {"key": focus, "n": m["n"], "items": m["items"]}, desk=self.desk,
                     latest=latest(data["items"]), panes=avail, avail=lambda it: panes.available(self, it))

    def omitted_done(self, start=0, snapshot_id=None):
        """A page of the done cards the desk's last page payload left out: key, title, result and closedAt,
        from `start` on, as many as fit in one reply (OMITTED_DONE_BYTES); `more` says another page follows.
        A continuation uses a server-side snapshot stored in worker state indexed by snapshot_id so
        concurrent readers and mid-pagination mutations do not corrupt or reorder pages."""
        had = self.host.built.get(self.desk.id)
        shown = {s["key"] for s in (had[1].get("items") or [])} if had and had[0] is self else set()

        rows = []
        for it in ordered(self.store.items, self.store.data["orch"].get("order")):
            if group_of(it, self.desk) != "done" or it["key"] in shown:
                continue
            rows.append({"key": it["key"], "title": clip(it.get("title") or it["key"], 200),
                         **({"result": clip(it["result"], 400)} if it.get("result") else {}),
                         **({"closedAt": it["closedAt"]} if it.get("closedAt") else {})})

        start = start if isinstance(start, int) and not isinstance(start, bool) and start > 0 else 0
        old_rows = self.omitted_done_snapshots.get(snapshot_id) if snapshot_id is not None else None
        # a positive offset needs its snapshot: a missing (expired or replaced) one restarts at page zero
        changed = old_rows is None or old_rows != rows
        reset = bool(start) and changed
        if reset:
            start = 0

        if snapshot_id is None or changed:
            snapshot_id = f"snap_{uuid.uuid4().hex[:16]}"
            self.omitted_done_snapshots[snapshot_id] = rows
            if len(self.omitted_done_snapshots) > 50:
                oldest_key = next(iter(self.omitted_done_snapshots))
                del self.omitted_done_snapshots[oldest_key]
        else:
            rows = self.omitted_done_snapshots[snapshot_id]
        rev = state.omitted_done_rev(rows)
        out, used = [], 0
        for row in rows[start:]:
            n = state.size(row)
            if out and used + n > OMITTED_DONE_BYTES:
                break
            out.append(row)
            used += n
        more = start + len(out) < len(rows)
        res = {"rows": out, "more": more, "snapshotId": snapshot_id, "rev": rev, **({"reset": True} if reset else {})}
        if not more and snapshot_id in self.omitted_done_snapshots:
            del self.omitted_done_snapshots[snapshot_id]
        return res

    def msg(self, key, text):
        self.msgs[key or "_"] = (text, time.time())

    def needs_you(self):
        """The items that need the maintainer, in the orchestrator's order."""
        from .slots import needs_you
        return needs_you(self.store.items, self.store.data["orch"]["order"])

    def under_way(self):
        """The items in progress, the late ones first: sent answers too; parked ones and those in a stage with a group
        of its own not."""
        mine = [(group_of(it, self.desk), it) for it in ordered(self.store.items, self.store.data["orch"]["order"])]
        return [it for g in ("late", "wait") for had, it in mine if had == g]

    def sessions_at_work(self):
        return sum(s.get("lastStatus") == WORKS and self.session_is_live(s) for s in self.store.data["sessions"].values())

    def covered_sessions(self):
        """Its sessions but for the archived ones and those that wait on a question of their own with no card open. What
        the others need shows as a card, or as the desk's own state."""
        o, items = self.store.data["orch"], self.store.items
        waits = lambda s: s.get("lastStatus", "Waiting" if s.get("waited") else None) == "Waiting"
        asks = lambda s: waits(s) and (items.get(s.get("key")) or {}).get("state") != "open"
        return [*([o["session"]] if o["session"] else []), *o["old"],
                *(sid for sid, s in self.store.data["sessions"].items() if self.session_is_live(s) and not asks(s))]

    def left(self):
        """The parked items, but for those with an open card."""
        return [it for it in ordered(self.store.items, self.store.data["orch"]["order"]) if group_of(it, self.desk) == "park"]

    def progress(self, left=None):
        """The desk's jobs on the overview, a line each: the maintainer's messages (`you`), the last one first, with a card
        open too; those in progress, `live` while a session of it works; then those left for now, `left` of them at
        most. And what it finished today, the last one first."""
        live = {s.get("key") for s in self.store.data["sessions"].values()
                if s.get("lastStatus") == WORKS and self.session_is_live(s)}
        labels = {s[0]: s[1] for s in self.desk.stages}
        way = self.under_way()

        def said_of(it):
            said = status_line(it, self.store.data["sessions"], labels)
            return {"status": said["text"], "at": said.get("at")}
        yours = [(it, said) for it in [*self.needs_you(), *way] if (said := message(it))]
        yours.sort(key=lambda x: x[1]["at"], reverse=True)
        keys = {it["key"] for it, _ in yours}
        rows = [{"key": it["key"], "num": it.get("num"), "title": it.get("title") or it["key"], **said,
                 "late": it["due"]["at"] if (it.get("due") or {}).get("late") else None, "live": it["key"] in live}
                for it, said in [*((it, {**(said_of({**it, "card": None}) if state.asks_note(it) or it.get("waits") else said), "you": True, "open": it["state"] == "open"})
                                   for it, said in yours),
                                 *((it, said_of(it)) for it in way if it["key"] not in keys)]]
        rows += [{"key": it["key"], "num": it.get("num"), "title": it.get("title") or it["key"], "left": True, **left_status(it)}
                 for it in self.left()[:left]]
        today = now().astimezone().date()
        done = [it for it in self.store.items.values() if it.get("state") == "done" and it.get("closedAt")
                and ts(it["closedAt"]).astimezone().date() == today]
        done.sort(key=lambda it: it["closedAt"], reverse=True)
        return rows, [{"key": it["key"], "title": it.get("title") or it["key"], "result": it.get("result")} for it in done]

    # periodic work -------------------------------------------------------------------------
    def tick(self):
        self.release()  # should a timer be lost
        if self.orch.st.get("refused") and not self.host.no_room(w=self):
            del self.orch.st["refused"]
            self.event({"type": "room", "note": "the desk can save again: send what it refused once more"})
        self.watch_lines()  # first: a refresh ends the tick
        # a hold that ran out no longer keeps the desk running
        hold = self.store.data.get("scheduleHoldUntil")
        before = self._last_paused  # effective paused state at the previous tick
        if hold:
            try:
                if ts(hold) <= now():
                    self.store.data["scheduleHoldUntil"] = None
            except Exception:
                self.store.data["scheduleHoldUntil"] = None
        after = self.paused()
        self._last_paused = after
        # the schedule turned the desk from paused to running: catch up as a manual resume does
        if before and not after:
            log("desk resumed by schedule: one catch-up refresh")
            self.orch.waited()
            self.orch.note("The desk's working hours started; this refresh catches up.")
            self.save()
            self.push()
            if self.threaded:
                self.jobs.put(("__refresh__", {"desk": self.desk.id}))
            else:
                self.refresh(force=True)
            return
        if not self.paused() and time.time() - self.last_refresh >= REFRESH_MINUTES * 60:
            self.refresh(force=True, quiet=True)
            return
        if time.time() - self.last_sync >= (15 if self.orch.held() else 120):
            self.sync_sessions()
        self.look_for_projects()
        self.relay()
        self.watch_files()
        if not self.paused():
            watch.warn(self)
        due.tick(self)
        self.orch.ensure()
        self.orch.nudge()
        self.save()
        self.push()

    def watch_files(self, only=None):
        """A result file a session wrote, new or with other content than last told (may_repeat), is an event; a question
        file (an urgent one) wakes the orchestrator at once. `only(record)`: the sessions to look at. "files" keeps
        [mtime, digest] of each; one that can't be read whole has no digest and goes by its mtime."""
        for sid, s in list(self.store.data["sessions"].items()):
            if only and not only(s):
                continue
            folder = self.session_dir(sid)
            if folder is None or not self.session_is_live(s):
                continue
            for f in self.watched(s):
                path = folder / f"{f.name}.json"
                try:
                    at = folders.stat(folder, path.name).st_mtime
                except OSError:
                    continue
                was = s["files"].get(f.name)
                before, digest = was if isinstance(was, list) else (was, None)  # a number: from before the digests
                if was == [at, digest]:
                    continue
                try:
                    got = hashlib.sha256(folders.read(folder, path.name, folders.JSON_MAX)).hexdigest()
                except OSError:
                    got = None
                s["files"][f.name] = [at, got]
                # written while the desk holds it as not working: it worked again, which a listing says late
                working = s.get("lastStatus") in (None, WORKS)
                if before == at or working and got and got == digest:
                    continue
                self.event({"type": "session_file", "key": s.get("key"), "session": sid, "file": f.name, "path": str(path)}, urgent=f.urgent)
        for it in self.store.items.values():
            self.check_drafts(it)

    def watch_lines(self):
        """The new lines in the state files of its sessions, also of one that works, for the tick's nudge."""
        for sid, s in self.store.data["sessions"].items():
            if self.session_is_live(s) and not 0 <= time.time() - s.get("lineAt", 0) < LINE_GAP:
                self.tell_lines(sid, s)

    def tell_lines(self, sid, s):
        """What the session wrote since the last look is an event, urgent unless it is only a plan; the caller wakes the
        orchestrator. One event for a session: the lines it has not read yet come with the new ones."""
        got = requests.new(self.session_dir(sid), s)
        if not got:
            return
        urgent = not requests.is_plan(got)
        if urgent:
            s["lineAt"] = time.time()
        for e in self.orch.st["events"]:
            if e.get("type") == "session_line" and e.get("session") == sid:
                got, urgent = requests.join(e["untrusted"], got), urgent or bool(e.get("now")) and not e.get("told")
        self.event({"type": "session_line", "key": s.get("key"), "session": sid, "untrusted": got},
                   wake=None if urgent else False, urgent=urgent)

    @staticmethod
    def may_repeat(s):
        """The session goes on from what it asked: a file it writes from now is told, also with the content it had."""
        s["files"] = {name: [was[0] if isinstance(was, list) else was, None] for name, was in (s.get("files") or {}).items()}

    def watched(self, s):
        """The files of the session's role, and those it was started with: an edit of the desk may have renamed or dropped them."""
        role = self.desk.role(s.get("role") or "")
        files = {f["name"]: File(**f) for f in s.get("watch") or []}
        return {**files, **{f.name: f for f in (role.watched if role else [])}}.values()

    def session_status(self, sid, status, row=None):
        s = self.store.data["sessions"].get(sid)
        if not s or s.get("lastStatus") == status:
            return
        turned = bool({WORKS, "Waiting"} & {status, s.get("lastStatus")})
        if status in ("Idle", "Waiting", "Stopped", "Error"):
            self.watch_files()  # a file written just before the Idle comes first, and is still of that turn
        s["lastStatus"], s["statusAt"] = status, iso(now())
        if status != WORKS:
            s.pop("resumed", None)  # that work is over: the next turn is an ordinary one
        if self.refresh_session_state(sid):
            turned = True
        if status not in ("Idle", "Waiting", "Stopped", "Error"):
            s.pop("stall", None)  # working again
            self.may_repeat(s)  # the orchestrator may have answered it with no card
            it = self.store.items.get(s.get("key") or "")
            if it and (it.get("asks") or {}).get("session") == sid:
                it.pop("asks")
                turned = True
            if turned:
                self.push()
            return
        ev = {"type": "session_status", "session": sid, "status": status, "key": s.get("key")}
        if status == "Error":
            ev["why"] = clip(str((row or {}).get("error") or (row or {}).get("reason") or "Error status"), 300)
        if status in ("Idle", "Waiting") and self.session_is_live(s):
            self.tell_lines(sid, s)
            turned = self.show_line(sid, s) or turned
        # a line it was not told of, such as a plan: it waits for an answer now
        self.event(ev, wake=status != "Idle" or any(e.get("type") == "session_line" and e.get("session") == sid and not e.get("told")
                                                    for e in self.orch.st["events"]))
        if status != "Stopped":
            self.check_stall(sid)
        self.save()
        if turned:
            self.push()

    def show_line(self, sid, s):
        """What the session stopped with, new since its last stop: on its item until it works again; a question there gives
        way only to another, or to what its own file says of the work since. Only shown: nothing acts on it."""
        found = requests.stopped(self.session_dir(sid), s)
        it = self.store.items.get(s.get("key") or "")
        for got in found if it and it.get("state") not in ENDED else ():
            was = it.get("asks") or {}
            over = requests.SAYS if was.get("file") == got["file"] else requests.ASKS
            if was.get("session") != sid or not requests.SAYS.match(was["text"]) or (over if requests.ASKS.match(was["text"]) else requests.SAYS).match(got["text"]):
                it["asks"] = {**got, "session": sid, "at": iso(now())}
        return bool(found)

    def orch_status(self, status):
        """The orchestrator's aoe status; a change to Idle, Waiting or Error reads its pane (or an ACP one's history) for a stall."""
        self.orch.on_status(status)
        if status == self.orch_seen_status:
            return
        self.orch_seen_status = status
        if status in ("Idle", "Waiting", "Error"):
            self.check_stall(self.store.data["orch"]["session"], orch=True)
        else:
            self.store.data["orchStall"] = None

    def orch_stall(self):
        """The orchestrator's stall to show, without an address its line has: the current session's, and not an error one while
        a failed prompt is retried (the unavailable notice says so)."""
        st = self.store.data.get("orchStall")
        if not st or st.get("session") != self.store.data["orch"]["session"]:
            return None
        return None if st["kind"] == "error" and self.orch.retrying() else {**st, "line": ADDRESS.sub("…", st["line"])}

    def orch_view(self):
        """The view the running orchestrator is in."""
        return "acp" if self.orch.structured() else "terminal"

    def orch_stopped(self):
        """Whether a quota, an API error or a sign-in holds the orchestrator up, read afresh from its pane or history. Also when
        that can't be read, or the desk was turned off meanwhile."""
        return self.orch_held_up() or self.retired()

    def orch_held_up(self):
        sid, prof = self.store.data["orch"]["session"], self.cfg.get("profile")
        if self.orch_view() == "acp":
            return self.acp_stall(sid, prof or "") is not None
        code, out, _err = self.run_aoe([*(["-p", prof] if prof else []), "session", "capture", sid,
                                        "-n", str(stall.CAPTURE_LINES), "--strip-ansi"], timeout=20)
        return code != 0 or not out.strip() or bool(stall.scan(out)) or stall.signed_out(out)

    def orch_prompted(self):
        """Whether the orchestrator's pane shows a prompt or an error now, or can't be read. An ACP one has
        no pane: it is typed into while it runs (sessions.message.send sends, steers or queues). Only a Running
        status asks this (Orchestrator.nudge); a Waiting or Error status already holds the send back there, so
        it needs no pane read."""
        if self.orch_view() == "acp":
            return False
        return self.pane_status(self.store.data["orch"]["session"], self.cfg.get("profile")) in (None, "waiting", "error")

    def is_acp(self, sid, prof):
        """Whether a work session is a structured (ACP) one. Neither sessions.list nor aoe session show names the
        view, and `aoe acp status` exits 0 for any id, so the probe reads its JSON: a structured session has a
        `highest_seq` above 0 (a terminal one, or one with no events yet, says 0). Only a yes is kept
        per session; a 0, a failed call or a text not understood (both None) is asked again at the next check, which then reads
        the pane as before."""
        known = self.acp_known.get((prof, sid))
        if known is None and (self.store.data["sessions"].get(sid) or {}).get("acp"):
            known = self.acp_known[(prof, sid)] = True  # its record says so: a failed probe after a restart must not read its pane
        if known is None:
            code, out, _err = self.run_aoe([*(["-p", prof] if prof else []), "acp", "status", sid, "--no-autostart", "--json"], timeout=20)
            try:
                seq = json.loads(out)["highest_seq"] if code == 0 else None
            except (ValueError, KeyError, TypeError):
                seq = None
            if not isinstance(seq, int):
                return None
            if seq <= 0:
                return False
            known = self.acp_known[(prof, sid)] = True
            if rec := self.store.data["sessions"].get(sid):
                rec["acp"] = True  # kept in the store: a restarted worker has no acp_known yet
        return known

    @property
    def acp_said(self):
        return self.store.data["acpSaid"]

    def acp_stall(self, sid, prof):
        """A structured session's stall, from its transcript in place of a pane: an error notice among the last
        entries (stall.scan_acp). A stall dict, None for no stall, False when the history could not be read
        (any failure of aoe), so that the caller keeps what it knew, as with a failed pane capture."""
        base = [*(["-p", prof] if prof else []), "acp", "history", sid, "--no-autostart"]
        code, notices, _err = self.run_aoe([*base, "--role", "notice"], timeout=20)
        if code != 0:
            return False
        limited = self.acp_rate_limit(sid, prof, base)
        if limited:  # a quota read that failed (False) falls through to the notice scan
            return limited
        # with no notice to show, a quota read that failed is an unread history, not a quiet one
        if not notices.strip():
            return None if limited is None else False
        code, recent, _err = self.run_aoe([*base, "--last", "10"], timeout=20)
        if code != 0:
            return False
        return stall.scan_acp(notices, recent) or (None if limited is None else False)

    def acp_rate_limit(self, sid, prof, base):
        """A quota stop of a structured session: aoe writes it as a RateLimit frame that the notice read does not list.
        The read starts at the last one raised (--since is exclusive, so a seq before it), else 40 events before the
        end. A stall dict, None for none, False when it could not be read."""
        since = self.acp_said.get(f"{sid}:rl")
        if since is not None:
            since = max(since - 1, 0)  # the frame itself must come back, or its stall would read as cleared
        else:
            code, out, _err = self.run_aoe([*(["-p", prof] if prof else []), "acp", "status", sid, "--no-autostart", "--json"], timeout=20)
            try:
                since = max(json.loads(out)["highest_seq"] - 40, 0) if code == 0 else None
            except (ValueError, KeyError, TypeError):
                since = None
            if not isinstance(since, int):
                return False
        code, out, _err = self.run_aoe([*base, "--json", "--since", str(since)], timeout=20)
        if code != 0:
            return False
        try:
            return stall.scan_rate_limit(out)
        except ValueError:
            return False

    def check_stall(self, sid, orch=False):
        """Stall alerts: the bottom of a stopped session's pane (a structured one's history), read for a quota or API error. A new one
        is a session_stalled event that wakes the orchestrator; the orchestrator's own is shown on the
        page instead, since a stalled orchestrator reads no events."""
        rec = None if orch else self.store.data["sessions"].get(sid)
        if not sid or (not orch and rec is None):
            return
        prof = (self.cfg.get("profile") or "") if orch else self.profile_of(sid)
        acp = self.orch_view() == "acp" if orch else self.is_acp(sid, prof)
        old = (self.store.data.get("orchStall") if orch else rec.get("stall")) or {}
        if orch and old.get("session") != sid:
            old = {}
        if acp:
            hit = self.acp_stall(sid, prof)
            if hit is False:
                return  # unread: keep what was raised, so the same notice is not new again
            if orch and self.orch.st["session"] != sid:
                return  # replaced while its history was read, without the lock: not the new session's failure
            # a notice's position and a quota frame's seq are different scales: each has its own marker
            mark, n = (f"{sid}:rl", hit["rl"]) if hit and "rl" in hit else (sid, hit and hit["pos"])
            if hit and n <= self.acp_said.get(mark, 0):
                return  # said already: the session recovered, and this is the old notice still in the history
            if orch and hit and hit["kind"] == "auth":
                self.orch.signed_out()
                return
        else:
            code, out, _err = self.run_aoe([*(["-p", prof] if prof else []), "session", "capture", sid,
                                            "-n", str(stall.CAPTURE_LINES), "--strip-ansi"], timeout=20)
            if code != 0:
                return
            hit = stall.scan(out)
        if not hit:
            if orch:
                self.store.data["orchStall"] = None
            else:
                rec.pop("stall", None)
            return
        if not acp and (old.get("kind"), old.get("line")) == (hit["kind"], hit["line"]):
            return  # told already
        at = iso(now())
        if orch:
            self.store.data["orchStall"] = {"session": sid, **hit, "at": at}
            if acp:
                self.acp_said[mark] = n
            log(f"orchestrator stalled ({hit['kind']}): {hit['line']}")
            return
        rec["stall"] = {**hit, "at": at}
        if acp:
            self.acp_said[mark] = n
        how = (f"acp history {sid} --last 20" if acp else f"session capture {sid} -n 40 --strip-ansi")
        self.event({"type": "session_stalled", "key": rec.get("key"), "session": sid, "stall": hit["kind"], "line": hit["line"],
                    "capture": f"aoe {self.spflag(sid)}{how}"}, urgent=True)

    def refresh(self, force, quiet=False):
        """About every 15 minutes: the projects, the GitHub quota, the sessions, the prune, and a
        refresh message that asks the orchestrator to look for new work. quiet: only when something
        changed or it had none for a while (look.py)."""
        if self.paused() or (not force and time.time() - self.last_refresh < 60):
            return
        self.last_refresh = time.time()
        st = self.store.data["status"]
        st.pop("github", None)  # from a version before host.reads_wait
        self.identify()
        self.list_projects()
        self.projects_read = True
        try:
            self.gh.read_rate()
        except GhError as e:
            log(f"gh api rate_limit: {short_reason(e)}")
        self.orch.ensure()
        self.sync_sessions()
        for sid, s in list(self.store.data["sessions"].items()):  # one that stopped on an error before
            if s.get("lastStatus") in ("Idle", "Waiting", "Error"):
                self.check_stall(sid)
        if self.orch_seen_status in ("Idle", "Waiting", "Error"):
            self.check_stall(self.store.data["orch"]["session"], orch=True)
        self.prune()
        if not self.setting_up():
            look.read_loose(self)
            go = look.due(self)
            if go or not quiet:
                self.orch.refresh(wait=quiet and go == "wait")
            else:
                self.orch.nudge()
        st["lastPass"] = iso(now())
        self.save()
        self.push()

    def loose_prs(self):
        """The maintainer's open PRs that no live item names (look.py)."""
        return [look.loose_line(x) for x in look.not_named(self, self.store.data["look"].get("loose") or {})]

    def prune(self):
        """Items that ended go ENDED_KEEP after they closed."""
        for key, it in list(self.store.items.items()):
            if it.get("state") in ENDED and it.get("closedAt") \
                    and (now() - ts(it["closedAt"])).total_seconds() > ENDED_KEEP:
                self.forget(key)

    def forget(self, key):
        self.store.items.pop(key, None)
        for f in self.final_path(key, 0).parent.glob(f"{media.copies(key)}-*.json"):
            with contextlib.suppress(OSError):
                f.unlink()
        o = self.store.data["orch"]
        o["order"] = [k for k in o["order"] if k != key]
        self.media.pop(key, None)
        media.drop(self.media_dir, key)
        attachments.forget(self, key)

    # sessions ------------------------------------------------------------------------------
    def session_lines(self):
        data, o = self.store.data, self.store.data["orch"]
        out = [{"id": sid, "title": s.get("title"), "key": s.get("key"), "role": s.get("role"), "since": s.get("created"),
                "state": state.session_state(s), "profile": self.profile_of(sid) or "default", "tool": s.get("tool") or "",
                "sandbox": bool(s.get("sandbox")), "purge": self.purge_cmd(sid),
                **({"live": True} if s.get("lastStatus") == WORKS and self.session_is_live(s) else {}),
                **({"archived": True} if s.get("archived") else {})} for sid, s in data["sessions"].items()]
        if o["session"]:
            out.append({"id": o["session"], "title": o.get("title") or self.desk.orch_title,
                        "state": "running" if o["status"] == "thinking" else "idle", "role": "orchestrator"})
        for sid in o["old"]:
            out.append({"id": sid, "title": "Earlier orchestrator session", "state": "idle", "role": "orchestrator",
                        "retired": True, "awaitingRemoval": True})
        for x in out:
            for f in self.parked.get(x["id"], []):
                x[f] = True
        return out

    def counted_sessions(self):
        """Sessions the orchestrator counts when its instructions name a number: every one the desk started until
        it is purged, trashed ones too; archived and snoozed ones and the orchestrator do not count."""
        n = sum(1 for sid in self.store.data["sessions"] if not self.parked.get(sid))
        return n + len(self.store.data["trashed"])

    def purge_cmd(self, sid):
        """The purge line for a session: --delete-worktree only for a worktree aoe made for it, never
        for a session in a project's own checkout (a taken-on one), where it would remove that checkout."""
        rec = self.store.data["sessions"].get(sid) or self.store.data["trashed"].get(sid) or {}
        return f"aoe {self.spflag(sid)}remove --purge {'--delete-worktree ' if rec.get('worktree') else ''}{sid}"

    def to_purge(self):
        """The sessions to purge as things stand, never kept as an order: those in aoe's trash, those of an
        item that ended, unless the maintainer took the session back from the trash since, and earlier
        orchestrator sessions (one that failed, or was replaced) still in aoe. Trashing one of those by hand
        takes it off "old" for good, so one restored is not listed."""
        out = [(sid, t, t.get("at"), "in aoe's trash, its container still holds the disk")
               for sid, t in self.store.data["trashed"].items()]
        for sid, s in self.store.data["sessions"].items():
            it = self.store.items.get(s.get("key")) or {"state": "done"}  # an ended item goes after a while
            if it.get("state") in ENDED and not s.get("restored"):
                out.append((sid, s, it.get("closedAt"), "its work ended"))
        out += [(sid, {}, None, "an earlier orchestrator session, replaced since")
                for sid in self.store.data["orch"]["old"] if sid not in self.store.data["sessions"]]
        return [{"id": sid, "key": s.get("key"), "since": at, "run": self.purge_cmd(sid), "why": why}
                for sid, s, at, why in out if sid not in self.host.listing.away]  # nothing there to purge

    def disk_free_gb(self):
        return self.host.disk_free_gb()  # one disk for every desk

    def disk(self):
        free = self.disk_free_gb()
        if free is None:
            return None
        return {"freeGB": int(free), "floorGB": int(DISK_FLOOR_GB), "low": free < DISK_FLOOR_GB}

    def pflag(self):
        return f"-p {self.cfg['profile']} " if self.cfg.get("profile") else ""

    # sessions in any aoe profile -----------------------------------------------------------
    # The orchestrator starts each session in the profile the desk instructions say and names it
    # at attach. The host lists and messages only its own profile's sessions; another profile's
    # go through the aoe CLI. A session stored with no profile is in the plugin's own.
    def profile_of(self, sid):
        rec = self.store.data["sessions"].get(sid) or self.store.data["trashed"].get(sid) or {}
        return rec.get("profile") or self.cfg.get("profile") or ""

    def foreign(self, profile):
        own = self.cfg.get("profile") or ""
        if not profile or profile == own:
            return False
        # with none configured the plugin's own is aoe's default, which a session may name: its list is the host's
        return bool(own) or profile != self.default_profile()

    def default_profile(self):
        """The name of aoe's default profile, or None while aoe can't say."""
        if self.default_name is None and time.time() - self.default_asked >= DEFAULT_PROFILE_RETRY:
            self.default_asked = time.time()  # before run_aoe, which gives the lock up: no second lookup meanwhile
            code, out, _err = self.run_aoe(["profile", "list"])
            m = re.search(r"^\s*\*?\s*([A-Za-z0-9._-]+)\s+\(default\)\s*$", out, re.M) if code == 0 else None
            self.default_name = m and m.group(1)
        return self.default_name

    def spflag(self, sid):
        """The -p flag of a session's own profile, for the lines the orchestrator runs about it."""
        profile = self.profile_of(sid)
        return f"-p {profile} " if profile else ""

    def run_aoe(self, args, timeout=60):
        """The aoe CLI, with the state lock given up; (code, stdout, stderr)."""
        with self.lock.released():
            try:
                r = subprocess.run([self.cfg.get("aoe") or aoe_bin(), *args], capture_output=True, text=True,
                                   timeout=timeout, stdin=subprocess.DEVNULL)
                return r.returncode, r.stdout, r.stderr
            except (OSError, subprocess.TimeoutExpired) as e:
                return -1, "", str(e)

    def profiles(self):
        """aoe's profile names, or None when aoe can't say."""
        code, out, err = self.run_aoe(["profile", "list"])
        if code != 0:
            log(f"aoe profile list: {clip(err or out, 200)}")
            return None
        return {m.group(1) for m in re.finditer(r"^\s*\*?\s*([A-Za-z0-9._-]+)(?:\s+\(default\))?\s*$", out, re.M)
                if m.group(1) not in ("Profiles", "Total")}

    def profile_rows(self, profile):
        """Another profile's sessions in sessions.list's shape (trashed ones too), with the status of each live one the desk
        tracks ("shown": as aoe shows it now, for a structured one too); None when aoe can't say."""
        code, out, err = self.run_aoe(["-p", profile, "list", "--json"])
        try:
            rows = json.loads(out) if code == 0 else None
        except ValueError:
            rows = None
        if not isinstance(rows, list):
            log(f"aoe -p {profile} list: {clip(err or out, 200)}")
            return None
        tracked = self.store.data["sessions"]
        out_rows = []
        for r in rows:
            if not isinstance(r, dict) or not r.get("id"):
                continue
            state = r.get("state") or "live"
            row = {"id": r["id"], "title": r.get("title") or "", "tool": r.get("tool") or "", "profile": profile,
                   "trashed": state == "trashed", "archived": state == "archived",
                   "snoozed": bool(r.get("snoozed_until")),  # aoe fills it only while the snooze lasts
                   **({"worktree": r["worktree"]} if isinstance(r.get("worktree"), dict) else {})}
            if r["id"] in tracked and state == "live":
                code, shown, _ = self.run_aoe(["-p", profile, "session", "show", r["id"], "--json"])
                try:
                    st = (json.loads(shown) or {}).get("status") if code == 0 else None
                except ValueError:
                    st = None
                if st:
                    row.update(status=SHOW_STATUS.get(str(st).lower(), str(st)[:1].upper() + str(st)[1:]), shown=True)
            out_rows.append(row)
        return out_rows

    def all_rows(self):
        """sessions.list's rows, and the rows of every other profile a tracked session is in. A
        profile aoe can't list keeps its sessions as the desk last knew them. None while the list is not to be trusted (listing.py),
        also when that began or ended while the other profiles were listed."""
        rows, turn = self.host.listing.rows(), self.host.listing.turn
        if self.host.listing.holds(self):
            return None
        data = self.store.data
        others = {}
        for sid in [*data["sessions"], *data["trashed"]]:
            p = self.profile_of(sid)
            if self.foreign(p):
                others.setdefault(p, []).append(sid)
        for p, sids in others.items():
            got = self.profile_rows(p)
            if got is None:
                got = [{"id": sid, "trashed": sid in data["trashed"], "stale": True} for sid in sids]
            rows = [*rows, *got]
        return rows if self.host.listing.turn == turn else None

    def session_row(self, sid, profile=None):
        """The listed row for sid in its profile (the stored one, or the one given), trashed
        included; {} when gone, None when aoe can't say."""
        profile = profile if profile is not None else self.profile_of(sid)
        if self.foreign(profile):
            rows = self.profile_rows(profile)
            if rows is None:
                return None
        else:
            try:
                rows = self.host.listing.asked()
            except HostError as e:
                log(f"sessions.list: {e}")
                return None
        return next((x for x in rows if isinstance(x, dict) and x.get("id") == sid), {})

    def sync_sessions(self):
        self.last_sync = time.time()
        # as it was before the listing: a session added while aoe lists is not one that is gone
        o = self.store.data["orch"]
        listed_then = {"session": o["session"], "old": set(o["old"]), "sessions": set(self.store.data["sessions"])}
        try:
            sessions = self.all_rows()
        except HostError as e:
            log(f"sessions.list: {e}")
            return
        if sessions is None:
            return
        data, o, turn = self.store.data, self.store.data["orch"], self.host.listing.turn
        pending = []  # statuses wait until forget_gone reconciles the archived flags
        for s in sessions:
            sid = s.get("id")
            if s.get("trashed"):
                continue
            if sid in data["sessions"] and not s.get("stale"):
                data["sessions"][sid]["worktree"] = aoe_worktree(s)
            # sessions.list reads the disk, and aoe never stores a structured session's live status there: only
            # session.status.changed tells it, or another profile's row
            if sid in data["sessions"] and s.get("status") and (s.get("shown") or not self.structured_row(sid, o)):
                pending.append((sid, s["status"], s))
            if sid and sid == o["session"] and s.get("status") and self.orch_view() != "acp":
                self.orch_status(s["status"])
            elif sid and sid == o["session"] and self.orch_view() == "acp" and self.orch.host_status is None:
                # the read at start failed, and an idle session says nothing more: try its history again
                if st := self.acp_orch_status():
                    self.orch_status(st)
            elif sid and sid == o["session"] and self.orch_view() == "acp" and self.orch.overdue():
                # its Idle may not have reached the desk, and an idle session says nothing more
                if self.acp_orch_status() == "Idle" and self.orch.overdue():
                    log("orchestrator: its history says Idle while the desk held it as Running; a message was due")
                    # only the message: a background command may still run, so a session to replace waits for aoe's own Idle
                    self.orch.host_status, self.orch.assumed = "Idle", False
                    self.orch.nudge()
        self.forget_gone(sessions, listed_then, turn)
        for sid, status, row in pending:
            if row.get("shown") and sid not in self.read_at:
                self.first_status(sid, self.at_start.get(sid, status), row=row)
            self.session_status(sid, status, row)
            self.tell_resumed(sid)

    def read_statuses(self):
        """Once after a start: the status of each structured work session of the plugin's own profile, as aoe shows it now. Its
        events tell only a change, and none from while the desk was away. One that comes meanwhile is a later job, and counts if it is newer."""
        try:
            got = self.call("sessions.status.list", {}) or {}
        except HostError as e:
            return log(f"sessions.status.list: {e}")
        for sid, status in [(r.get("session_id"), r.get("status")) for r in got.get("sessions") or []]:
            if sid not in self.store.data["sessions"] or not status or not self.is_acp(sid, self.profile_of(sid)):
                continue
            s = self.store.data["sessions"].get(sid)  # both calls give up the lock: what the session is now
            if not s or not self.session_is_live(s) or sid in self.host.listing.away:
                continue
            self.first_status(sid, status, ts(got["at"]))
            self.tell_resumed(sid)

    def first_status(self, sid, status, at=None, row=None):
        """A session's first live status since the start: unlike a later one, it can show that the session went on while the desk was away."""
        s, self.read_at[sid] = self.store.data["sessions"].get(sid) or {}, at
        if status == WORKS and s.get("lastStatus") not in (None, WORKS):
            s["resumed"] = True  # still to be told, also after another restart
        self.session_status(sid, status, row)

    def tell_resumed(self, sid):
        """That a structured session went on while the desk was away, once. While aoe can't say its view, it is asked again at the next listing."""
        if not (self.store.data["sessions"].get(sid) or {}).get("resumed"):
            return
        working = lambda: (s := self.store.data["sessions"].get(sid)) and s.get("lastStatus") == WORKS and self.session_is_live(s) and s
        acp = self.is_acp(sid, self.profile_of(sid)) if working() else False
        if acp is None:
            return
        self.store.data["sessions"].get(sid, {}).pop("resumed", None)  # is_acp gives up the lock: what the session is now
        if acp and (s := working()):
            self.event({"type": "session_status", "session": sid, "status": WORKS, "key": s.get("key")}, wake=False)

    def structured_row(self, sid, o):
        """Whether sid is a structured session by what is known: the ACP orchestrator, a work session
        is_acp found (also kept in its record), or one whose stall was read from a history.
        No probe: that spawns aoe once per row."""
        if sid == o["session"] and self.orch_view() == "acp":
            return True
        rec = self.store.data["sessions"].get(sid) or {}
        return ((self.profile_of(sid), sid) in self.acp_known or bool(rec.get("acp"))
                or any(k in (rec.get("stall") or {}) for k in ("pos", "rl")))

    def forget_gone(self, sessions, listed_then, turn):
        """turn: Listing.turn when this list was judged. What it says is over once that moved, also in the middle: an event can
        wake the orchestrator, which gives up the lock."""
        data, o, listing = self.store.data, self.store.data["orch"], self.host.listing
        if listing.turn != turn:
            return
        stale = {s.get("id") for s in sessions if s.get("stale")}
        parked = {}
        for s in sessions:
            sid, flags = s.get("id"), [f for f in ("archived", "snoozed") if s.get(f)]
            if sid in stale:  # a listing that failed keeps what the desk last knew
                flags = list(self.parked.get(sid, []))
            if flags:
                parked[sid] = flags
        self.parked = parked
        self.parked_known = True
        live = {s.get("id") for s in sessions if not s.get("trashed")}
        self.reconcile_sessions(live - stale)
        in_trash = {s.get("id") for s in sessions if s.get("trashed")}
        hidden = lambda sid: sid not in in_trash and listing.keeps(self, sid)
        for sid in [sid for sid in data["sessions"] if sid not in live and sid in listed_then["sessions"] and not hidden(sid)]:
            if listing.turn != turn:
                return
            if sid not in data["sessions"]:
                continue
            self.gone(sid, "in aoe's trash" if sid in in_trash else "missing from sessions.list", trashed=sid in in_trash)
        for sid in [sid for sid in data["trashed"] if sid in live or sid not in in_trash and not hidden(sid)]:
            if listing.turn != turn:
                return
            if sid not in data["trashed"]:
                continue
            if sid in live:
                self.restored(sid, archived="archived" in self.parked.get(sid, []))
            else:
                del data["trashed"][sid]  # purged: it stops counting
        if listing.turn != turn:
            return
        if o["session"] and o["session"] not in live and o["session"] == listed_then["session"]:
            if o["session"] not in in_trash and (listing.before is not None or listing.unread):
                pass  # one a desk made anew meanwhile: it stays until the list can be trusted
            elif o["session"] in listing.away:  # this desk was off: listed for removal should it come back
                self.orch.retire("the maintainer started new ones while aoe did not list it")
            else:
                self.orch.gone("missing from sessions.list")
        elif o["session"] and "archived" in self.parked.get(o["session"], []):
            self.orch.gone("archived")
        o["old"] = [sid for sid in o["old"] if sid in live or sid not in listed_then["old"] or hidden(sid)]
        for sid in [sid for sid in data["sessions"] if sid not in live and sid in listing.away]:
            self.session_status(sid, "Stopped")  # last: it reads the session's pane

    def forget_gone_at_start(self):
        o = self.store.data["orch"]
        then = {"session": o["session"], "old": set(o["old"]), "sessions": set(self.store.data["sessions"])}  # not one attached meanwhile
        try:
            sessions = self.all_rows()
        except HostError as e:
            log(f"sessions.list: {e}")
            return
        if sessions is None:
            return
        self.forget_gone(sessions, then, self.host.listing.turn)
        self.at_start = {s["id"]: s["status"] for s in sessions if s.get("shown")}
        row = next((s for s in sessions if o["session"] and s.get("id") == o["session"] and not s.get("trashed")), None)
        # sessions.list reads the disk, where aoe keeps no live status of a structured session: read its history
        st = (self.acp_orch_status() if self.orch_view() == "acp" else row.get("status")) if row else None
        if st:
            self.orch_status(st)

    def acp_orch_status(self):
        """The structured orchestrator's status from the tail of its history (stall.acp_status), or None when
        aoe can not be read: its status then stays unknown until the next session.status.changed. An Idle that
        a second read a second later does not repeat is unknown too: a turn that began meanwhile (a restart
        can read a history a prompt behind) must not read as idle, since an idle one may be retired. Nor is an Idle
        whose history grew between the two reads: a fresh session still settling its startup frames."""
        sid = self.store.data["orch"]["session"]
        st, seq = self.acp_orch_read()
        if st != "Idle":
            return st
        with self.lock.released():
            self.orch.sleep(1)
        if self.store.data["orch"]["session"] != sid:
            return None
        return st if self.acp_orch_read() == (st, seq) else None

    def acp_orch_read(self):
        """(status, highest_seq) of the orchestrator's history (its last 60 frames, all of a fresh session's), (None, None) when aoe can
        not be read, or another session took its place meanwhile."""
        sid, prof = self.store.data["orch"]["session"], self.cfg.get("profile")
        base = [*(["-p", prof] if prof else []), "acp"]
        code, out, _err = self.run_aoe([*base, "status", sid, "--no-autostart", "--json"], timeout=20)
        try:
            seq = json.loads(out)["highest_seq"] if code == 0 else None
        except (ValueError, KeyError, TypeError):
            seq = None
        if not isinstance(seq, int):
            return None, None
        o = self.store.data["orch"]
        # a fresh session is read from its first frame: only then can its startup count as Idle (stall.acp_status)
        since = 0 if not o["turns"] and not o["briefed"] else max(seq - 60, 0)
        code, out, _err = self.run_aoe([*base, "history", sid, "--no-autostart", "--json", "--since", str(since)], timeout=20)
        if self.store.data["orch"]["session"] != sid:
            return None, None
        try:
            return (stall.acp_status(out, whole=since == 0) if code == 0 else None), seq
        except ValueError:
            return None, None

    def gone(self, sid, how, trashed=False):
        """A session left aoe's listing or its trash. A trashed one is kept in "trashed", its record
        whole, until purged or restored: its container still holds the disk, so it counts and
        to_purge lists it."""
        s = self.store.data["sessions"].pop(sid, None)
        self.orch.over("session_restored", [sid])
        self.acp_said.pop(sid, None)
        self.acp_said.pop(f"{sid}:rl", None)
        trash = self.store.data["trashed"]
        if trashed and s:
            trash[sid] = {**s, "at": iso(now())}
        elif not trashed:
            trash.pop(sid, None)
        self.items_lose(sid, how)

    def restored(self, sid, archived=None):
        """A session back from aoe's trash: tracked as it was, and not one to purge. `archived`: the
        current listing's archived flag, when it comes from one."""
        t = self.store.data["trashed"].pop(sid, None)
        if t is None:
            return
        ev = {"type": "session_restored", "key": t.get("key"), "session": sid}
        if not t.get("session"):  # trashed before the desk kept the whole record
            self.event({**ev, "why": "back from the trash and not tracked: attach it again if its work goes on"})
            return
        del t["at"]
        rec = {**t, "restored": True}
        if archived is not None:
            if archived:
                rec["archived"] = True
            else:
                rec.pop("archived", None)
        self.store.data["sessions"][sid] = rec
        self.refresh_session_state(sid)
        it = self.store.items.get(t.get("key"))
        if it:
            self.point_item_session(it)
        self.event({**ev, "why": "back from the trash and tracked again" + (", still archived" if rec.get("archived") else "")})

    def items_lose(self, sid, how, only=None):
        """The items a gone session worked on: another session on the item takes its place, else
        the item notes it went. `only(item)`: the items to look at."""
        for it in self.store.items.values():
            if only and not only(it):
                continue
            if it.get("session") == sid:
                newest = self.newest_live_session(it)  # another live session on the item takes its place
                it["session"] = newest["session"] if newest else None
                it["updatedAt"] = stamp()
                if it.get("state") not in ENDED:
                    if newest:  # it opens a live session again: no marker
                        it.pop("sessionGone", None)
                    else:
                        it["sessionGone"] = {"at": iso(now()), "how": clip(how, 200)}
                    self.event({"type": "session_closed", "key": it["key"], "session": sid, "why": clip(how, 200)},
                               wake=sid in self.store.data["trashed"])  # one to purge holds disk

    def on_lifecycle(self, params):
        sid, kind = params.get("session_id"), params.get("kind")
        if kind in ("archived", "unarchived"):
            self.set_session_archived(sid, kind == "archived")
            if kind == "archived" and sid == self.store.data["orch"]["session"]:
                self.orch.gone("session archived")  # archived by hand: a new one starts with the full brief
            self.save()
            self.push()
            return
        if kind == "restored":
            self.restored(sid)
            self.save()
            self.push()
            return
        if kind not in ("deleted", "trashed"):
            return
        o = self.store.data["orch"]
        known = sid == o["session"] or any(sid in x for x in (o["old"], self.store.data["sessions"], self.store.data["trashed"]))
        if kind == "deleted" and known and self.host.listing.missing(self, sid):
            return
        self.gone(sid, f"session {kind} at {params.get('at') or '?'}", trashed=kind == "trashed")
        o["old"] = [x for x in o["old"] if x != sid]
        if sid == o["session"]:
            self.orch.gone(f"session {kind}")
        self.save()
        self.push()
