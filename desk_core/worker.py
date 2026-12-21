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
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from . import card as cards
from . import commands, due, facts, folder as folders, look, media, requests, rules, stall, watch
from .commands import ENDED, add_feed, aoe_worktree
from .config import (DISK_FLOOR_GB, ORCH_SETTINGS, QUOTA_FLOOR, Config, aoe_app_dir, aoe_bin, aoe_profile,
                     orch_settings, repo_from_remote)
from .desk import File
from .errors import CommandError
from .gh import GhError, short_reason
from .orchestrator import Orchestrator, clip, folder_name
from .rpc import HostError, log
from .state import GROUPS, WORDS_ID, asks_note, waits_note, build, clip, group_of, latest, ordered, own_words, words_id
from .store import HISTORY_MAX, Store, write_text
from .times import iso, ts

DAY = 86400
ENDED_KEEP = 14 * DAY  # an item that ended stays this long after it closed
RECENT = 6  # recently opened items, sent in full along with the focused one
NO_PROJECTS = "No registered projects in this aoe profile"
FOLD_GROUPS = tuple(GROUPS)
LOOSE_SHOWN = 8  # open PRs on no item the page lists
POSTED_KEEP = 50  # links a session reported posting, kept so a rewritten posted.json adds only new ones
REFRESH_MINUTES = 15
# aoe session show's status words, as sessions.list writes them
WORKS = "Running"  # a session's aoe status while its agent works
SHOW_STATUS = {"idle": "Idle", "waiting": "Waiting", "stopped": "Stopped", "error": "Error", "running": "Running",
               "starting": "Starting"}
LIST_WIDTH = (224, 960)  # the card list's width bounds in px; the page also keeps it under half the frame
DESIGN_ACTIONS = ("design.start", "design.show", "design.change", "design.redo", "design.drop", "design.approve")
# a question from the page: how long, and how the orchestrator answers it (the event carries it)
ASK_REPLY = ("not an answer: the card stays open. Answer on the item's feed with item.update {key, card, text}; "
             "anything to decide is a new card")
# one asked of the desk: it is an item of its own, at this stage until the orchestrator moves it
ASKED, ASK_TITLE = "asked", 80
ASK_DESK_REPLY = ('asked of you, not about a card. Answer it with card.put {key, body: the answer first, in plain words, '
                  'buttons: ["Got it"] or the choices to decide}. If it asks for work, that card asks before anything starts')
PAGE_ACTIONS = {"desk.open", "desk.rename", "desk.list", "desk.add", "desk.remove", "desk.restore", *DESIGN_ACTIONS, "focus", "answer", "undo", "ask", "media.refs", "desk.pause", "notify.set", "instructions.restore", "instructions.approve", "instructions.discard", "folds.set", "layout.set", "voice.send", "voice.end", "voice.auto"}
VOICE_TEXT_MAX = 4000
VOICE_REPLY_MAX = 8000
PLUGIN_ID = "agent-of-empires.desks"


def now():
    return datetime.now(timezone.utc)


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

DONE = ("Approved", "Discarded", "Restored")  # what a message starts with that is no refusal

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
        self.store = store or Store(host.root / desk.id / "desk.json", desk.convert)
        if store is not None and desk.convert and not store.converted:
            store.convert(desk.convert)
        self.media = {}  # item -> its open card's media for the page, {for, n, items, files}: the last RECENT shown
        self.media_dir = self.store.path.parent / "media"  # the desk's copies of what its cards show
        self.cfg = Config({"desk_instructions": self.instructions(), "group": desk.group})
        self.projects = []
        self.no_projects = None
        self.projects_read = False
        self.settings = {}
        self.last_refresh = 0.0
        self.last_sync = 0.0
        self.msgs = {}
        self.questions_taken = collections.deque(maxlen=100)  # the ids of the last ones
        self.rev = 0
        self.aoe_dir = aoe_app_dir()
        self.parked = {}
        self.orch_seen_status = None  # the orchestrator's last aoe status, for its stall check
        self.acp_known = {}  # (profile, session id) -> True for a structured session (`aoe acp status` shows events); a no is not kept
        self.voice = None  # the current voice command, while the page's voice panel waits for its reply
        self.orch = self.make_orch()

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

    def item_sessions(self, item):
        """The tracked sessions working on an item, its first one first."""
        out = [s for s in self.store.data["sessions"].values() if s.get("key") == item.get("key")]
        return sorted(out, key=lambda s: (s["session"] != item.get("session"), s.get("created") or ""))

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
                     "stageAt": at, "updatedAt": stamp()})  # from here on its stage has to be right (facts.py)
        if closed != "replaced" and " ".join(re.split(r"[\s_-]+", str(item.get("stage") or "").lower())) == GROUPS["need"].lower():
            item.pop("stage")  # an item needs you only while a card is open
        self.media.pop(item["key"], None)
        return rec

    def answered(self):
        """The items whose answer the orchestrator has not read, the oldest answer first. The items say
        so, not the queued events: those only wake it."""
        return sorted((it for it in self.store.items.values() if it.get("answer") and it.get("card")),
                      key=lambda it: it["answer"].get("at") or "")

    def take_answer(self, it):
        """The orchestrator read an item's answer: the card closes into its record, the answer waits to
        go into the card's session when it names one (relay), and its feed shows it."""
        c, a = it["card"], it["answer"]
        out = {"key": it["key"], "title": it.get("title"), "card": a["n"], "at": a["at"],
               **{k: a[k] for k in ("button", "answers", "text", "replies", "review") if a.get(k)},
               **{k: c[k] for k in ("head", "outdated") if c.get(k)}}
        sid = c.get("session")
        if sid:
            out.update({"session": sid, "relay": "goes to the session now; a relay_failed event says if it did not"})
            self.store.data["relays"].append({"session": sid, "key": it["key"], "card": a["n"],
                                              "text": cards.session_text(c, a)})
        self.close_card(it, "answered", {k: v for k, v in a.items() if k != "n"})
        line, words = "; ".join(cards.picked(a)), a.get("text")
        line = f"{line}\n\n{words}" if line and words else line or f"Reply: {words}"
        add_feed(it.setdefault("feed", []), {"at": iso(now()), "by": "you", "text": line, "card": a["n"]})
        it["lastFeed"] = iso(now())
        return out

    def relay_soon(self):
        """The waiting answers into their sessions, after the reply that gave them: a session can be
        slow to take one."""
        if self.threaded:
            self.jobs.put(("__relay__", {"desk": self.desk.id}))
        else:
            self.relay()

    def relay(self):
        """Each waiting answer into its card's session. One that does not arrive is an event, unless its
        item ended meanwhile; one a restart or a failed save left waiting goes at the next tick."""
        waiting = self.store.data["relays"]
        while waiting:
            self.save()  # the answer is read for good before its session hears of it
            r = waiting[0]
            try:
                self.tell(r["session"], r["text"], f"card-{r['card']}")
            except Exception as e:  # whatever went wrong, the orchestrator can still tell it
                if (self.store.items.get(r["key"]) or {}).get("state") in ENDED:  # its purge can be faster than this
                    log(f"{r['key']} ended before {r['session']} heard the answer to card {r['card']}: {clip(e, 300)}")
                else:
                    self.event({"type": "relay_failed", "key": r["key"], "card": r["card"], "session": r["session"],
                                "why": f"{clip(e, 300)}; tell it yourself"}, urgent=True)
            waiting.pop(0)

    def end(self, item, state, result):
        """The item ended: done or dropped, its card withdrawn, its sessions for the orchestrator to purge."""
        if item.get("card"):
            self.close_card(item, "ended")
        item.update({"state": state, "result": result, "closedAt": iso(now()), "updatedAt": stamp()})
        for slug in item.pop("briefs", None) or []:
            (self.store.path.parent / "briefs" / f"{slug}.md").unlink(missing_ok=True)
        for k in ("asks", "due", "waits"):
            item.pop(k, None)
        for s in self.item_sessions(item):
            s.pop("restored", None)

    def tell(self, sid, text, tag):
        """An answer into a session: written to a file in its artifact folder, then one line
        pointing it there (sessions.message.send); CommandError when it does not reach it."""
        s = self.store.data["sessions"].get(sid) or {}
        folder = self.session_dir(sid)
        if not s or folder is None:
            raise CommandError("the card's session is not one the desk tracks")
        n = sum(f.endswith(".md") for f in folders.names(folder, "answers")) + 1
        path = folder / "answers" / f"{n}-{tag}.md"
        try:
            folders.write(folder, f"answers/{path.name}", (text.rstrip() + "\n").encode())
        except OSError as e:
            raise CommandError(f"could not write the answer file: {e}") from None
        inside = f"/aoe/artifacts/answers/{path.name}" if s.get("sandbox") else str(path)
        message = f"The maintainer answered: read {inside} and go on as it says."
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
        r = self.gh.rate
        if r and r.get("remaining", QUOTA_FLOOR) < QUOTA_FLOOR and r.get("reset", 0) > time.time():
            raise CommandError(f"Not started: GitHub quota low, {r['remaining']} requests left until "
                          f"{iso(datetime.fromtimestamp(r['reset'], timezone.utc))}.")

    def start_plan(self, item, role, title, project, brief, slug, branch=None, base=None, opts=None):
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
                "suggestion": self.suggest_add(project, title, branch=branch, base=base, opts=opts)}

    def sandboxed(self, opts):
        """Whether a start with these options is in a sandbox: as it says, else as the desk suggests."""
        return self.cfg["sandbox"] if opts.get("sandbox") is None else opts["sandbox"]

    def view(self, s=None):
        """"acp" or "terminal": the view of a session started with the settings `s`, else with the ones set now."""
        return "acp" if (orch_settings(self.settings) if s is None else s).get("acp") else "terminal"

    def view_now(self):
        """The view that runs now: the running orchestrator's, else the one set globally."""
        return self.orch_view() if self.store.data["orch"].get("session") else self.view()

    def suggest_add(self, project, title, branch=None, base=None, opts=None):
        """An example `aoe add` for a start, marked as one: the orchestrator builds its own."""
        opts = opts or {}
        sandbox = self.sandboxed(opts)
        tool = opts.get("tool") or opts.get("agent")
        acp = self.view() == "acp"
        add = ["aoe", *(["-p", self.cfg["profile"]] if self.cfg.get("profile") else []), "add", project,
               "-t", title, "-g", self.desk.group, "--structured-view" if acp else "--terminal-view",
               *(["--tool", tool] if tool else []), *(["-s"] if sandbox else []),
               # never -y: in the terminal view every session runs in a mode that judges each action
               *(["--extra-args", "--permission-mode auto"] if tool in (None, "claude") and not acp else []),
               *(["-w", branch, "-b"] if branch else []), *(["--base-branch", base] if branch and base else []), "-l"]
        return {"aoe add": shlex.join(add),
                "note": ("a suggestion only: start the session the way the desk instructions say (profile, sandbox, "
                         "agent, model, any aoe add flag), then attach it with the profile you used and whether "
                         "it is sandboxed")}

    # plumbing -------------------------------------------------------------------------------
    def make_orch(self):
        o = Orchestrator(self.store.data["orch"], self.call, self.cfg, self.spawn, desk=self.desk)
        o.paused = self.paused
        o.save = self.save
        o.nothing_to_watch = lambda: self.no_projects if self.projects_read else "the desk has not listed the projects yet"
        o.session_settings = lambda: orch_settings(self.settings)
        o.title = lambda: self.desk.orch_title
        data = self.store.path.parent
        if not o.st["home"]:  # every desk's was "orchestrator" once: one that has it keeps it until its next session (migrate_home)
            o.st["home"] = "orchestrator" if (data / "orchestrator").is_dir() else folder_name(self.desk)
        o.home = str(data / o.st["home"])
        o.prompted = self.orch_prompted
        o.voice_pending = self.voice_pending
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

    def paused(self):
        return self.store.data.get("paused")

    def call(self, method, params=None, **kw):
        return self.host.call(method, params, **kw)

    def save(self):
        self.store.save()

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
            out = commands.run(self, name, {} if params is None else params)
            self.save()
            self.push()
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
        elif method == "__spawned__":
            params["done"](*params["res"])
            self.save()
            self.push()
        elif method == "__refresh__":
            self.refresh(force=True)
        elif method == "__relay__":
            self.relay()
            self.save()
            self.push()
        elif method == "__media__":
            self.media_made(**params["made"])
        elif method == "__again__":
            self.push()
        elif method == "media.refs":
            self.media_refs(params)
        elif method == "desk.pause":
            self.set_paused(params)
        elif method == "notify.set":
            self.set_notify(params)
        elif method == "folds.set":
            self.set_folds(params)
        elif method == "layout.set":
            self.set_layout(params)
        elif method == "voice.send":
            self.voice_send(params)
        elif method == "voice.end":
            self.voice_end(params)
        elif method == "voice.auto":
            self.voice_auto(params)
        elif method == "instructions.restore":
            self.restore_instructions(params)
        elif method in ("instructions.approve", "instructions.discard"):
            self.decide_proposal(params, method == "instructions.approve")
        elif method == "orch.retry":
            self.retry_orchestrator(params)
        elif method == "plugin.settings.changed":
            self.settings_changed(params)
        elif method == "session.status.changed":
            sid, to = params.get("session_id"), params.get("to")
            if sid and sid == self.store.data["orch"]["session"]:
                self.orch_status(to)
                self.save()
                self.push()
            elif sid:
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
        self.orch.upgrade()
        if self.desk.own:
            self.orch.redefined()
        self.save()
        self.push()
        if not self.threaded:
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
        before = orch_settings(self.settings)
        self.read_settings(keys)
        if orch_settings(self.settings) == before:
            return
        log(f"orchestrator settings changed: {before or 'defaults'} -> {orch_settings(self.settings) or 'defaults'}")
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
            out.append({"name": p.get("name") or path.rstrip("/").rsplit("/", 1)[-1], "path": path, "repo": repo})
        self.projects = out
        self.no_projects = None if out else NO_PROJECTS
        return out

    def project_for(self, repo):
        hits = [p for p in self.projects if p["repo"] and p["repo"].lower() == (repo or "").lower()]
        named = [p for p in hits if p["name"].lower() == repo.split("/")[-1].lower()]
        return ((named or hits) or [{}])[0].get("path")

    def save_rules(self, text, by, kind, why):
        old = self.instructions()
        if text == old:
            return None
        data = self.store.data
        data["instructions"] = text
        self.cfg["desk_instructions"] = text
        if not old.strip():
            data["orch"]["briefed"] = False  # set up: the full brief, then a refresh
        v = rules.add(data["rulesHistory"], old=old, new=text, by=by, kind=kind, why=why, at=iso(now()))
        log(f"instructions: version {v['id']} by {by} ({kind}){': ' + why if why else ''}")
        if by != "orchestrator":
            self.event({"type": "rules_changed", "kind": kind, "why": why, "version": v["id"],
                        "diff": rules.clip_diff(v["diff"])})
        return v

    def propose_rules(self, text, why):
        """A change from a desk command, which any agent on the machine can run: it waits for the page's
        Approve. True when it replaced one that waited."""
        data = self.store.data
        replaced = bool(data.get("proposed"))
        data["proposed"] = {"id": secrets.token_hex(6), "at": iso(now()), "why": why, "text": text}
        log(f"instructions: a change proposed{': ' + why if why else ''}")
        return replaced

    def decide_proposal(self, params, approve):
        what = "Approve" if approve else "Discard"
        if not by_hand(params):
            self.msg("instructions", not_signed_in(params, what))
            return self.push()
        prop = self.store.data.get("proposed")
        if not prop or prop["id"] != params.get("id"):
            self.msg("instructions", "Nothing changed: the change you saw is no longer the one waiting. Look at it again.")
            return self.push()
        if approve and not rules.whole(rules.diff(self.instructions(), prop["text"])):
            self.msg("instructions", "Not approved: the change is too long to show here whole. Discard it and have the "
                                     "orchestrator send it in smaller steps.")
            return self.push()
        self.store.data["proposed"] = None
        if approve:
            why = "Approved" + (f": {prop['why']}" if prop["why"] else "")
            self.save_rules(prop["text"], chosen(params), "approved", why)
            self.msg("instructions", "Approved. The orchestrator hears of it now.")
        else:
            self.event({"type": "rules_discarded", "why": prop["why"]})
            self.msg("instructions", "Discarded. The orchestrator hears of it now.")
        self.save()
        self.push()

    def restore_instructions(self, params):
        if not by_hand(params):
            self.msg("instructions", not_signed_in(params, "Restore"))
            return self.push()
        v = rules.find(self.store.data["rulesHistory"], params.get("id"))
        if not v:
            self.msg("instructions", "Nothing restored: that version is no longer in the history.")
            return self.push()
        reason = str(params.get("why") or "").strip()[:300]
        self.store.data["focusBefore"] = False
        why = f"Restored version {v['id']}" + (f": {reason}" if reason else "")
        if self.save_rules(v["text"], chosen(params), "restore", why) is None:
            self.msg("instructions", "That version is the text in use: nothing changed.")
        else:
            self.msg("instructions", "Restored. The orchestrator hears of it now.")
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
        folder = self.session_dir(c.get("session") or it.get("session"))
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

    def media_refs(self, params):
        """What a page asks of a card it shows while another page's card is the one in focus."""
        key = str(params.get("key") or "")
        self.show_media(key)
        m = self.media.get(key) or {"n": None, "items": []}
        self.host.pieces.say(str(params.get("page") or ""), self.desk.id, {"key": key, "n": m["n"], "items": m["items"]})

    def picture(self, fid):
        """The bytes of a form one of the shown cards names by this id, or of a long text (state.folded), else None.
        The page never names a file."""
        if words := self.words(fid):
            return words
        f = self.picture_file(fid)
        with contextlib.suppress(OSError):
            return f and folders.read(self.media_dir, f, media.PLAY_MAX)
        return None

    def picture_part(self, fid, at, n):
        """(the file's size, its bytes from `at` on), else None: as picture(), and of an original too."""
        if words := self.words(fid):
            return len(words), words[at:at + n]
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
        folder = self.session_dir(c.get("session") or it.get("session"))
        items, files = media.load(folder, picks, root=self.media_dir)
        self.media[key] = {"for": stamp_, "n": c.get("n"), "items": items, "files": files}
        while len(self.media) > RECENT:
            self.media.pop(next(iter(self.media)))
        if self.store.data.get("focus") == key:
            self.push()

    def answer(self, params):
        """The maintainer's answer to a card: kept (Undo while the orchestrator has not read it)
        and the orchestrator woken. Code reads no meaning into it."""
        key = str(params.get("key") or "")
        it = self.store.items.get(key)
        if not by_hand(params):
            self.msg(key, not_signed_in(params, "Answers go"))
        elif not it or not it.get("card"):
            self.msg(key, "That card is gone.")
        elif it.get("answer"):
            self.msg(key, "You answered this card already; Undo first to change the answer.")
        elif params.get("card") != it["card"].get("n"):
            self.msg(key, "Nothing sent: the card changed since you opened it; read it again.")
        else:
            a, why = cards.answer_of(it["card"], params)
            if why:
                self.msg(key, why)
            else:
                it["answer"] = {"n": it["card"]["n"], "at": iso(now()), **a,
                                **({"from": TERMINAL} if params["origin"] == TERMINAL else {})}
                it.update({"state": "answered", "updatedAt": stamp()})
                self.event({"type": "answer", "key": key, "card": it["card"]["n"]})
        self.save()
        self.push()

    def ask(self, params):
        """A question about an item or its card: on the item's feed, and to the orchestrator at once. It is
        no answer: the card stays open, and the reply comes on the feed (update_item). With no key it is asked of the
        desk: an item of its own, so that it shows at once, and the reply is its card (put_card). A browser repeats a
        request whose answer was cut off: a question already taken, by the page's id for it, is not added again, only
        saved and shown, which may have failed the first time."""
        if params.get("id") in self.questions_taken:
            self.save()
            return self.push()
        if not params.get("key"):
            return self.ask_desk(params)
        key = str(params["key"])
        it = self.store.items.get(key)
        text = str(params.get("text") or "").strip()
        n = params.get("card")
        self.msgs.pop(f"ask:{key}", None)
        if not by_hand(params):
            self.msg(f"ask:{key}", not_signed_in(params, "Questions go"))
        elif not it:
            self.msg(f"ask:{key}", "That item is gone.")
        elif not text:
            self.msg(f"ask:{key}", "Write the question first.")
        elif why := cards.too_long(text, "your question"):
            self.msg(f"ask:{key}", why)
        elif n is not None and n != (it.get("card") or {}).get("n") and not any(h.get("n") == n for h in it.get("history") or []):
            self.msg(f"ask:{key}", "Nothing sent: the card changed since you opened it; read it again.")
        else:
            self.take_question(params)
            at = iso(now())
            add_feed(it.setdefault("feed", []), {"at": at, "by": "you", "text": text, "ask": True, **({"card": n} if n else {})})
            it["lastFeed"] = at
            self.event({"type": "question", "key": key, "title": it.get("title"), **({"card": n} if n else {}), "text": text,
                        "reply": ASK_REPLY}, urgent=True)
        self.save()
        self.push()

    def take_question(self, params):
        if params.get("id"):
            self.questions_taken.append(params["id"])

    def ask_desk(self, params):
        self.msgs.pop("ask:", None)
        text = str(params.get("text") or "").strip()
        if not by_hand(params):
            self.msg("ask:", not_signed_in(params, "Questions go"))
        elif self.setting_up():
            self.msg("ask:", "The desk is not set up yet: its orchestrator asks you first, in its session.")
        elif not text:
            self.msg("ask:", "Write the question first.")
        elif why := cards.too_long(text, "your question"):
            self.msg("ask:", why)
        else:
            self.take_question(params)
            it = commands.new_item(self, {"title": clip(" ".join(text.split()), ASK_TITLE), "about": clip(text, commands.CONTEXT_MAX["about"]),
                                          "origin": "You asked " + ("in the terminal" if params["origin"] == TERMINAL else "on the Desks page"),
                                          "stage": ASKED})
            at = iso(now())
            it.update({"feed": [{"at": at, "by": "you", "text": text, "ask": True, "of": "desk"}], "lastFeed": at})
            self.store.items[it["key"]] = it
            self.event({"type": "question", "key": it["key"], "title": it["title"], "text": text, "reply": ASK_DESK_REPLY},
                       urgent=True)
        self.save()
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
            n = it["answer"]["n"]
            o = self.store.data["orch"]
            o["events"] = [e for e in o["events"] if not (e.get("type") == "answer" and e.get("key") == key
                                                          and e.get("card") == n)]
            it.update({"answer": None, "state": "open", "updatedAt": stamp()})
        self.save()
        self.push()

    def set_paused(self, params):
        """Paused: no orchestrator messages and no new session. Resume sends one catch-up refresh."""
        if not by_hand(params):
            self.msg("pause", not_signed_in(params, "Pause and resume work"))
            return self.push()
        want = bool(params.get("paused"))
        if want == bool(self.paused()):
            return self.push()
        self.store.data["paused"] = iso(now()) if want else None
        log("desk paused" if want else "desk resumed: one catch-up refresh")
        if not want:
            self.orch.note("The maintainer paused the desk for a while and resumed it; this refresh catches up.")
        self.save()
        self.push()
        if not want:
            if self.threaded:
                self.jobs.put(("__refresh__", {"desk": self.desk.id}))
            else:
                self.refresh(force=True)

    def set_notify(self, params):
        """Whether each new card on this desk is told with a notification, on the phone too (phone.py)."""
        on = params.get("on")
        if not by_hand(params):
            self.msg("notify", not_signed_in(params, "Change the notifications"))
        elif isinstance(on, bool):
            self.store.data["notify"] = on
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
        """The card list's width in px (null: back to the default) and whether it is hidden (the
        page's desktop layout)."""
        lay = dict(self.store.data["listLayout"])
        width = params.get("listWidth")
        if "listWidth" in params and width is None:
            lay.pop("listWidth", None)
        elif isinstance(width, (int, float)) and not isinstance(width, bool) and width == width:
            lay["listWidth"] = int(min(max(width, LIST_WIDTH[0]), LIST_WIDTH[1]))
        if isinstance(params.get("listCollapsed"), bool):
            lay["listCollapsed"] = params["listCollapsed"]
        if lay != self.store.data["listLayout"]:
            self.store.data["listLayout"] = lay
            self.save()
        self.push()

    # voice mode ------------------------------------------------------------------------------------
    def voice_pending(self):
        return bool(self.voice and self.voice.get("phase") == "waiting")

    def voice_public(self):
        v = self.voice
        if not v:
            return None
        out = {"id": v["id"], "phase": v["phase"], "at": v["at"]}
        if v.get("reply") is not None:
            out["reply"] = v["reply"]
        if v.get("cut"):
            out["cut"] = True
        if v.get("error"):
            out["error"] = v["error"]
        return out

    def voice_fail(self, vid, why):
        self.voice = {"id": str(vid or (self.voice or {}).get("id") or ""), "phase": "error", "error": why, "at": iso(now())}
        self.push()

    def voice_end(self, params):
        if not by_hand(params):
            return
        vid = params.get("id")
        if not self.voice:
            return
        if isinstance(vid, str) and vid and self.voice.get("id") != vid:
            return
        self.voice = None
        self.push()

    def voice_auto(self, params):
        if not by_hand(params):
            return
        auto = params.get("autoSend")
        if not isinstance(auto, bool):
            return
        if self.store.data.get("voiceAutoSend", True) != auto:
            self.store.data["voiceAutoSend"] = auto
            self.save()
        self.push()

    def voice_highest_seq(self, sid):
        prof = self.cfg.get("profile")
        code, out, _err = self.run_aoe([*(["-p", prof] if prof else []), "acp", "status", sid, "--no-autostart", "--json"], timeout=20)
        try:
            seq = json.loads(out)["highest_seq"] if code == 0 else None
        except (ValueError, KeyError, TypeError):
            seq = None
        return seq if isinstance(seq, int) else None

    def voice_frames(self, sid, since):
        prof = self.cfg.get("profile")
        base = [*(["-p", prof] if prof else []), "acp", "history", sid, "--no-autostart", "--json", "--since", str(max(since, 0))]
        try:
            code, out, _err = self.run_aoe(base, timeout=20)
        except Exception:
            return None
        if code != 0:
            return None
        frames = []
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                frame = json.loads(line)
            except ValueError:
                continue
            if isinstance(frame, dict):
                frames.append(frame)
        return frames

    def voice_send(self, params):
        vid, text = params.get("id"), params.get("text")
        vid = vid if isinstance(vid, str) and 1 <= len(vid) <= 128 else ""
        if not by_hand(params):
            return self.voice_fail(vid, not_signed_in(params, "Voice mode"))
        if not vid or not isinstance(text, str) or not text.strip() or len(text) > VOICE_TEXT_MAX:
            return self.voice_fail(vid, "Nothing was sent: say a shorter command.")
        text = text.strip()
        if self.paused():
            return self.voice_fail(vid, "This desk is paused, so voice cannot send.")
        if self.setting_up():
            return self.voice_fail(vid, "Set up the desk before using voice.")
        if self.orch_view() != "acp":
            return self.voice_fail(vid, "Voice mode needs the orchestrator in its ACP view.")
        sid = self.store.data["orch"]["session"]
        if not sid:
            return self.voice_fail(vid, "The orchestrator session is not running.")
        baseline = None
        try:
            got = self.call("sessions.last_turn.get", {"session_id": sid})
            if isinstance(got, dict) and got.get("turn_id"):
                baseline = got["turn_id"]
        except HostError as e:
            if e.kind == "capability_missing":
                return self.voice_fail(vid, "Voice mode needs permission to read the orchestrator's reply. Approve the plugin update first.")
            if e.kind == "not_structured":
                return self.voice_fail(vid, "Voice mode needs the orchestrator in its ACP view.")
            if e.kind == "session_not_found":
                return self.voice_fail(vid, "The orchestrator session is not running.")
            # no_completed_turn or an unread history: continue with no baseline
        base_seq = self.voice_highest_seq(sid)
        self.voice = {"id": vid, "phase": "waiting", "text": text, "baseline": baseline, "baseSeq": base_seq,
                      "session": sid, "at": iso(now()), "promptSeen": False}
        try:
            out = self.call("sessions.message.send", {
                "session_id": sid, "message": text, "idempotency_key": f"desk-voice-{self.desk.id}-{vid}"[:180]})
        except HostError as e:
            why = e.message or e.kind or "the orchestrator did not answer"
            return self.voice_fail(vid, f"Could not send the command: {clip(str(why), 300)}")
        except Exception as e:
            return self.voice_fail(vid, f"Could not send the command: {clip(str(e), 300)}")
        if isinstance(out, dict) and out.get("disposition"):
            self.voice["disposition"] = out["disposition"]
        self.push()

    def voice_on_status(self, status):
        v = self.voice
        if not v or v.get("phase") != "waiting":
            return
        vid = v.get("id") or ""
        if self.store.data["orch"]["session"] != v.get("session"):
            return self.voice_fail(vid, "The orchestrator session changed, so voice mode stopped.")
        if self.paused():
            return self.voice_fail(vid, "This desk is paused, so voice mode stopped.")
        if self.setting_up():
            return self.voice_fail(vid, "The desk needs setting up before voice mode can continue.")
        if self.orch_view() != "acp":
            return self.voice_fail(vid, "Voice mode needs the orchestrator in its ACP view.")
        if status in ("Error", "Stopped"):
            return self.voice_fail(vid, f"The orchestrator {status.lower()} before answering.")
        if status != "Idle":
            return
        self.voice_check()

    def voice_check(self):
        v = self.voice
        if not v or v.get("phase") != "waiting":
            return
        vid, sid, text = v.get("id") or "", v.get("session"), v.get("text") or ""
        frames = None
        if v.get("baseSeq") is not None:
            frames = self.voice_frames(sid, v["baseSeq"])
        if frames is not None:
            own, own_seq, rejected = None, None, False
            for frame in frames:
                ev = frame.get("event") if isinstance(frame.get("event"), dict) else {}
                if "PromptRejected" in ev or "PromptHandoffFailed" in ev:
                    rejected = True
                if "UserPromptSent" in ev and own is None:
                    sent = ev.get("UserPromptSent") if isinstance(ev.get("UserPromptSent"), dict) else {}
                    said = str(sent.get("text") or "")
                    origin = str(sent.get("origin_plugin") or "")
                    if said == text or (origin == PLUGIN_ID and text and text in said):
                        own, own_seq = frame, frame.get("seq")
            if own is None:
                if rejected:
                    return self.voice_fail(vid, "The orchestrator refused the spoken command.")
                return
            v["promptSeen"] = True
            stopped = False
            for frame in frames:
                seq = frame.get("seq")
                if not isinstance(seq, int) or (isinstance(own_seq, int) and seq <= own_seq):
                    continue
                ev = frame.get("event") if isinstance(frame.get("event"), dict) else {}
                if "PromptRejected" in ev or "PromptHandoffFailed" in ev:
                    return self.voice_fail(vid, "The orchestrator refused the spoken command.")
                if "PromptRuntimeError" in ev:
                    return self.voice_fail(vid, "The orchestrator could not finish the spoken command.")
                if "Stopped" in ev:
                    stopped = ev["Stopped"] if isinstance(ev["Stopped"], dict) else {}
                    if stopped.get("reason") == "prompt_rejected":
                        return self.voice_fail(vid, "The orchestrator refused the spoken command.")
                    stopped = True
            if not stopped:
                # The prompt is in the history but its turn has not stopped yet; an Idle read now
                # can still be the earlier queued turn's, so wait for our own Stopped frame.
                return
        elif v.get("disposition") == "queued":
            # Without the history we cannot tell our queued prompt's turn from the one ahead of it.
            return
        try:
            got = self.call("sessions.last_turn.get", {"session_id": sid})
        except HostError as e:
            if e.kind == "no_completed_turn":
                return
            if e.kind == "capability_missing":
                return self.voice_fail(vid, "Voice mode needs permission to read the orchestrator's reply. Approve the plugin update first.")
            if e.kind in ("not_structured", "session_not_found"):
                return self.voice_fail(vid, "The orchestrator session is no longer available.")
            return
        except Exception:
            return
        if not isinstance(got, dict) or not got.get("turn_id"):
            return
        if got.get("mid_turn"):
            return
        if v.get("baseline") and got["turn_id"] == v["baseline"]:
            return
        reply = str(got.get("text") or "")
        cut = len(reply) > VOICE_REPLY_MAX
        self.voice = {"id": vid, "phase": "reply", "reply": reply[:VOICE_REPLY_MAX], "at": iso(now()),
                      **({"cut": True} if cut else {})}

    # the page --------------------------------------------------------------------------------------
    def push(self):
        self.host.pushed(self)

    def payload(self, limit):
        """The desk's part of the page, within `limit` bytes."""
        self.rev += 1
        cutoff = time.time() - 120
        self.msgs = {k: v for k, v in self.msgs.items() if v[1] > cutoff}
        data = self.store.data
        ctx = {"rev": self.rev, "paused": self.paused(), "noProjects": self.no_projects,
               "setup": self.setting_up(), "maintainer": self.cfg["maintainer"] or None, "folds": data["listFolds"],
               "layout": data["listLayout"], "notify": data["notify"], "viewNow": self.view_now(), "aside": bool(data.get("aside")),
               "voiceAutoSend": bool(data.get("voiceAutoSend", True)),
               "msgs": {k: v[0] for k, v in self.msgs.items()}, "msgAt": {k: round(v[1], 3) for k, v in self.msgs.items()}}
        if data["notify"] and self.host.phone.unable:
            ctx["noPhone"] = True
        loose = self.loose_prs()
        if loose:
            ctx["loose"] = {"n": len(loose), "rows": [{"repo": x["repo"], "num": x["num"], "title": clip(x["untrusted"]["title"], 80)}
                                                      for x in loose[:LOOSE_SHOWN]]}
        extra = {"orch": self.orch.public(), "sessions": self.session_lines(), "desk": self.desk.schema()}
        voice = self.voice_public()
        if voice:
            extra["orch"]["voice"] = voice
        st = self.orch_stall()
        if st:
            extra["orch"]["stall"] = {k: st[k] for k in ("kind", "line", "at")}
        prop = data.get("proposed")
        if prop:
            ctx["proposed"] = {k: prop[k] for k in ("id", "at", "why")}
        if data.get("focus") == "instructions":
            hist = data["rulesHistory"]
            extra["instructions"] = {"text": self.instructions(), "custom": bool(data.get("instructions")),
                                     "history": rules.listing(hist)}
            if prop:  # against the text in use now, which approving it replaces
                d = rules.diff(self.instructions(), prop["text"])
                extra["instructions"]["proposed"] = {**ctx["proposed"], "diff": rules.clip_diff(d), **({} if rules.whole(d) else {"cut": True})}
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
        return build(data, focus, ctx=ctx, limit=limit, spare=self.host.pieces.reserve(self.desk.id), extra=extra, status=status,
                     recent=data.get("recent") or (), media=m and {"key": focus, "n": m["n"], "items": m["items"]}, desk=self.desk,
                     latest=latest(data["items"]))

    def msg(self, key, text):
        self.msgs[key or "_"] = (text, time.time())

    def needs_you(self):
        """The items that need the maintainer, in the orchestrator's order (the home pane counts
        and lists them across desks)."""
        from .slots import needs_you
        return needs_you(self.store.items, self.store.data["orch"]["order"])

    def under_way(self):
        """The items in progress, the late ones first: sent answers too; parked ones and those in a stage with a group
        of its own not."""
        mine = [(group_of(it, self.desk), it) for it in ordered(self.store.items, self.store.data["orch"]["order"])]
        return [it for g in ("late", "wait") for had, it in mine if had == g]

    def progress(self):
        """The desk's box on the overview: a line per item in progress, `live` while a session of it works, and the
        titles of what it finished today, the last one first."""
        live = {s.get("key") for s in self.store.data["sessions"].values() if s.get("lastStatus") == WORKS}
        labels = {s[0]: s[1] for s in self.desk.stages}
        rows = [{"key": it["key"], "title": it.get("title") or it["key"], "note": asks_note(it) or waits_note(it) or it.get("note"),
                 "late": it["due"]["at"] if (it.get("due") or {}).get("late") else None,
                 "stage": labels.get(str(it.get("stage") or "").lower(), it.get("stage")), "live": it["key"] in live}
                for it in self.under_way()]
        today = now().astimezone().date()
        done = [it for it in self.store.items.values() if it.get("state") == "done" and it.get("closedAt")
                and ts(it["closedAt"]).astimezone().date() == today]
        done.sort(key=lambda it: it["closedAt"], reverse=True)
        return rows, [it.get("title") or it["key"] for it in done]

    # periodic work -------------------------------------------------------------------------
    def tick(self):
        if not self.paused() and time.time() - self.last_refresh >= REFRESH_MINUTES * 60:
            self.refresh(force=True, quiet=True)
            return
        if time.time() - self.last_sync >= (15 if self.orch.held() else 120):
            self.sync_sessions()
        self.relay()
        self.watch_files()
        watch.tick(self)
        due.tick(self)
        self.orch.ensure()
        self.orch.nudge()
        if self.voice_pending():
            self.voice_on_status(self.orch_seen_status or self.orch.host_status or "Idle")
        self.save()
        self.push()

    def watch_files(self, only=None):
        """A result file a session wrote, new or rewritten since last told, is an event; a question
        file (an urgent one) wakes the orchestrator at once. `only(record)`: the sessions to look at."""
        for sid, s in list(self.store.data["sessions"].items()):
            if only and not only(s):
                continue
            folder = self.session_dir(sid)
            if folder is None or s.get("state") != "running":
                continue
            for f in self.watched(s):
                path = folder / f"{f.name}.json"
                try:
                    at = folders.stat(folder, path.name).st_mtime
                except OSError:
                    continue
                if s["files"].get(f.name) == at:
                    continue
                s["files"][f.name] = at
                ev = {"type": "session_file", "key": s.get("key"), "session": sid, "file": f.name, "path": str(path)}
                if f.name == "posted":
                    ev["posted"] = self.posted(sid, s, folder)
                self.event(ev, urgent=f.urgent)

    def watched(self, s):
        """The files of the session's role, and those it was started with: an edit of the desk may have renamed or dropped them."""
        role = self.desk.role(s.get("role") or "")
        files = {f["name"]: File(**f) for f in s.get("watch") or []}
        return {**files, **{f.name: f for f in (role.watched if role else [])}}.values()

    def posted(self, sid, s, folder):
        """Links from an optional posted.json: each new one goes on its item's feed, as a report
        on the latest answered card relayed to that session."""
        try:
            got = folders.read_json(folder, "posted.json")
        except (OSError, ValueError):
            return []
        rows = got.get("posted") if isinstance(got, dict) else got
        new, seen = [], s.setdefault("posted", [])
        for r in rows if isinstance(rows, list) else []:
            url = str((r or {}).get("url") or "").strip() if isinstance(r, dict) else ""
            if not re.fullmatch(r"https://[^\s]{1,500}", url) or url in seen:
                continue
            new.append({"what": clip(" ".join(str(r.get("what") or "").split()) or "posted", 120), "url": url})
            seen.append(url)
        del seen[:-POSTED_KEEP]
        it = self.store.items.get(s.get("key") or "")
        if new and it:
            line = clip("Posted: " + "; ".join(f"[{x['what']}]({x['url']})" for x in new), commands.LINE_MAX)
            rec = next((h for h in reversed(it.get("history") or []) if h.get("session") == sid and h.get("answer")), None)
            at = iso(now())
            if rec:
                rec["reports"] = [*(rec.get("reports") or []), {"at": at, "text": line}][-commands.REPORTS_MAX:]
            add_feed(it.setdefault("feed", []), {"at": at, "by": "orch", "text": line, **({"card": rec["n"]} if rec else {})})
            it["lastFeed"] = at
        return new

    def session_status(self, sid, status, row=None):
        s = self.store.data["sessions"].get(sid)
        if not s or s.get("lastStatus") == status:
            return
        turned = WORKS in (status, s.get("lastStatus"))
        s.update({"lastStatus": status, "statusAt": iso(now())})
        if status not in ("Idle", "Waiting", "Stopped", "Error"):
            s.pop("stall", None)  # working again
            it = self.store.items.get(s.get("key") or "")
            if it and (it.get("asks") or {}).get("session") == sid:
                it.pop("asks")
                turned = True
            if turned:
                self.push()
            return
        self.watch_files()  # a file written just before the Idle comes first
        ev = {"type": "session_status", "session": sid, "status": status, "key": s.get("key")}
        if status == "Error":
            ev["why"] = clip(str((row or {}).get("error") or (row or {}).get("reason") or "Error status"), 300)
        asked = self.asked(sid, s) if status in ("Idle", "Waiting") else None
        if asked:
            ev["untrusted"], turned = asked, True
        self.event(ev, wake=bool(asked) or status != "Idle")
        if status != "Stopped":
            self.check_stall(sid)
        self.save()
        if turned:
            self.push()

    def asked(self, sid, s):
        """The line in the session's state files that says why it stopped, new since the last one: on the event and
        on its item until it works again. Only shown: nothing acts on it."""
        got = requests.newest(self.session_dir(sid), s) if s.get("state") == "running" else None
        it = self.store.items.get(s.get("key") or "")
        if got and it and it.get("state") not in ENDED:
            it["asks"] = {"text": got["request"], "session": sid, "at": iso(now())}
        return got

    def orch_status(self, status):
        """The orchestrator's aoe status; a change to Idle, Waiting or Error reads its pane (or an ACP one's history) for a stall."""
        self.orch.on_status(status)
        if self.voice_pending():
            self.voice_on_status(status)
        if status == self.orch_seen_status:
            return
        self.orch_seen_status = status
        if status in ("Idle", "Waiting", "Error"):
            self.check_stall(self.store.data["orch"]["session"], orch=True)
        else:
            self.store.data["orchStall"] = None

    def orch_stall(self):
        """The orchestrator's stall to show: the current session's, and not an error one while a failed prompt is retried
        (the unavailable notice says so)."""
        st = self.store.data.get("orchStall")
        if not st or st.get("session") != self.store.data["orch"]["session"]:
            return None
        return None if st["kind"] == "error" and self.orch.retrying() else st

    def orch_view(self):
        """The view the running orchestrator was started in, from the settings it was started with."""
        return self.view(self.store.data["orch"].get("settings") or {})

    def orch_prompted(self):
        """Whether the orchestrator's pane shows a prompt or an error now, read afresh: aoe's status is up
        to a poll old. True too when aoe can't say, so that nothing is typed unseen. An ACP orchestrator has no
        pane: it is typed into while it runs (sessions.message.send sends, steers or queues). Only a Running status asks this
        (Orchestrator.nudge); a Waiting or Error status already holds the send back there, so it needs no pane read."""
        if self.orch_view() == "acp":
            return False
        prof = self.cfg.get("profile")
        code, out, err = self.run_aoe([*(["-p", prof] if prof else []), "session", "capture",
                                       self.store.data["orch"]["session"], "--json"], timeout=20)
        try:
            return json.loads(out)["status"] in ("waiting", "error")
        except (ValueError, KeyError, TypeError):
            log(f"orchestrator: its pane can't be read, so nothing is typed while it runs ({clip(err or out, 200)})")
            return True

    def is_acp(self, sid, prof):
        """Whether a work session is a structured (ACP) one. Neither sessions.list nor aoe session show names the
        view, and `aoe acp status` exits 0 for any id, so the probe reads its JSON: a structured session has a
        `highest_seq` above 0 (a terminal one, or one with no events yet, says 0). Only a yes is kept
        per session; a 0, a failed call or a text not understood is asked again at the next check, which then reads
        the pane as before."""
        known = self.acp_known.get((prof, sid))
        if known is None and (self.store.data["sessions"].get(sid) or {}).get("acp"):
            known = self.acp_known[(prof, sid)] = True  # its record says so: a failed probe after a restart must not read its pane
        if known is None:
            code, out, _err = self.run_aoe([*(["-p", prof] if prof else []), "acp", "status", sid, "--no-autostart", "--json"], timeout=20)
            try:
                seq = json.loads(out)["highest_seq"] if code == 0 else 0
            except (ValueError, KeyError, TypeError):
                seq = 0
            if not isinstance(seq, int) or seq <= 0:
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
                self.orch.signed_out(hit["line"])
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
        self.identify()
        self.list_projects()
        self.projects_read = True
        try:
            r = self.gh.read_rate()
            low = r and r.get("remaining", QUOTA_FLOOR) < QUOTA_FLOOR and r.get("reset", 0) > time.time()
            st["github"] = {"state": "low", "resetAt": iso(datetime.fromtimestamp(r["reset"], timezone.utc)),
                            "detail": f"{r['remaining']} of {r.get('limit') or '?'} requests left"} if low else None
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
            facts.check(self)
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

    def contradictions(self):
        return facts.contradictions(self)

    def prune(self):
        """Items that ended go ENDED_KEEP after they closed."""
        for key, it in list(self.store.items.items()):
            if it.get("state") in ENDED and it.get("closedAt") \
                    and (now() - ts(it["closedAt"])).total_seconds() > ENDED_KEEP:
                self.forget(key)

    def forget(self, key):
        self.store.items.pop(key, None)
        o = self.store.data["orch"]
        o["order"] = [k for k in o["order"] if k != key]
        self.media.pop(key, None)
        media.drop(self.media_dir, key)

    # sessions ------------------------------------------------------------------------------
    def session_lines(self):
        data, o = self.store.data, self.store.data["orch"]
        out = [{"id": sid, "title": s.get("title"), "key": s.get("key"), "role": s.get("role"), "since": s.get("created"),
                "state": s.get("state"), "profile": self.profile_of(sid) or "default", "tool": s.get("tool") or "",
                "sandbox": bool(s.get("sandbox")), "purge": self.purge_cmd(sid),
                **({"live": True} if s.get("lastStatus") == WORKS else {})} for sid, s in data["sessions"].items()]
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

    def by_tool(self):
        """The tracked sessions by harness (aoe's tool), for the orchestrator to spread work across
        them as the instructions say: per tool how many are running now and how many it tracks,
        and per session its profile, start time and last aoe status. Nothing here limits a tool."""
        out = {}
        for sid, s in self.store.data["sessions"].items():
            t = out.setdefault(s.get("tool") or "unrecorded", {"running": 0, "total": 0, "sessions": []})
            status = s.get("lastStatus") or ""
            t["total"] += 1
            t["running"] += status == "Running"
            t["sessions"].append({k: v for k, v in {
                "id": sid, "key": s.get("key"), "profile": self.profile_of(sid) or "default",
                "since": s.get("created"), "status": status or None}.items() if v})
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
                for sid, s, at, why in out]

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
        return bool(profile) and profile != (self.cfg.get("profile") or "")

    def spflag(self, sid):
        """The -p flag of a session's own profile, for the lines the orchestrator runs about it."""
        profile = self.profile_of(sid)
        return f"-p {profile} " if profile else ""

    def run_aoe(self, args, timeout=60):
        """The aoe CLI, with the state lock given up; (code, stdout, stderr)."""
        with self.lock.released():
            try:
                r = subprocess.run([self.cfg.get("aoe") or "aoe", *args], capture_output=True, text=True,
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
        """Another profile's sessions in sessions.list's shape (trashed ones too), with the status
        of each live one the desk tracks; None when aoe can't say."""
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
                   **({"worktree": r["worktree"]} if isinstance(r.get("worktree"), dict) else {})}
            if r["id"] in tracked and state == "live":
                code, shown, _ = self.run_aoe(["-p", profile, "session", "show", r["id"], "--json"])
                try:
                    st = (json.loads(shown) or {}).get("status") if code == 0 else None
                except ValueError:
                    st = None
                if st:
                    row["status"] = SHOW_STATUS.get(str(st).lower(), str(st)[:1].upper() + str(st)[1:])
            out_rows.append(row)
        return out_rows

    def all_rows(self):
        """sessions.list's rows, and the rows of every other profile a tracked session is in. A
        profile aoe can't list keeps its sessions as the desk last knew them."""
        rows = (self.call("sessions.list", {}) or {}).get("sessions", [])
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
        return rows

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
                rows = (self.call("sessions.list", {}) or {}).get("sessions") or []
            except HostError as e:
                log(f"sessions.list: {e}")
                return None
        return next((x for x in rows if isinstance(x, dict) and x.get("id") == sid), {})

    def sync_sessions(self):
        self.last_sync = time.time()
        try:
            sessions = self.all_rows()
        except HostError as e:
            log(f"sessions.list: {e}")
            return
        data, o = self.store.data, self.store.data["orch"]
        listed_then = {"session": o["session"], "old": set(o["old"]), "sessions": set(data["sessions"])}
        for s in sessions:
            sid = s.get("id")
            if s.get("trashed"):
                continue
            if sid in data["sessions"] and not s.get("stale"):
                data["sessions"][sid]["worktree"] = aoe_worktree(s)
            # sessions.list reads the disk, and aoe never stores a structured session's live status there:
            # only session.status.changed tells it
            if sid in data["sessions"] and s.get("status") and not self.structured_row(sid, o):
                self.session_status(sid, s["status"], s)
            if sid and sid == o["session"] and s.get("status") and self.orch_view() != "acp":
                self.orch_status(s["status"])
            elif sid and sid == o["session"] and self.orch_view() == "acp" and self.orch.host_status is None:
                # the read at start failed, and an idle session says nothing more: try its history again
                if st := self.acp_orch_status():
                    self.orch_status(st)
        self.forget_gone(sessions, listed_then)

    def structured_row(self, sid, o):
        """Whether sid is a structured session by what is known: the ACP orchestrator, a work session
        is_acp found (also kept in its record), or one whose stall was read from a history.
        No probe: that spawns aoe once per row."""
        if sid == o["session"] and self.orch_view() == "acp":
            return True
        rec = self.store.data["sessions"].get(sid) or {}
        return ((self.profile_of(sid), sid) in self.acp_known or bool(rec.get("acp"))
                or any(k in (rec.get("stall") or {}) for k in ("pos", "rl")))

    def forget_gone(self, sessions, listed_then):
        data, o = self.store.data, self.store.data["orch"]
        self.parked = {s.get("id"): [f for f in ("archived", "snoozed") if s.get(f)] for s in sessions
                       if s.get("archived") or s.get("snoozed")}
        live = {s.get("id") for s in sessions if not s.get("trashed")}
        in_trash = {s.get("id") for s in sessions if s.get("trashed")}
        for sid in [sid for sid in data["sessions"] if sid not in live and sid in listed_then["sessions"]]:
            self.gone(sid, "in aoe's trash" if sid in in_trash else "missing from sessions.list", trashed=sid in in_trash)
        for sid in [sid for sid in data["trashed"] if sid not in in_trash]:
            if sid in live:
                self.restored(sid)
            else:
                del data["trashed"][sid]  # purged: it stops counting
        if o["session"] and o["session"] not in live and o["session"] == listed_then["session"]:
            self.orch.gone("missing from sessions.list")
        elif o["session"] and "archived" in self.parked.get(o["session"], []):
            self.orch.gone("archived")
        o["old"] = [sid for sid in o["old"] if sid in live or sid not in listed_then["old"]]

    def forget_gone_at_start(self):
        try:
            sessions = self.all_rows()
        except HostError as e:
            log(f"sessions.list: {e}")
            return
        o = self.store.data["orch"]
        self.forget_gone(sessions, {"session": o["session"], "old": set(o["old"]),
                                    "sessions": set(self.store.data["sessions"])})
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
        """(status, highest_seq) of the orchestrator's history (its last 60 frames, all of a fresh session's), (None, None) when aoe can not be read."""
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
        try:
            return (stall.acp_status(out, whole=since == 0) if code == 0 else None), seq
        except ValueError:
            return None, None

    def gone(self, sid, how, trashed=False):
        """A session left aoe's listing or its trash. A trashed one is kept in "trashed", its record
        whole, until purged or restored: its container still holds the disk, so it counts and
        to_purge lists it."""
        s = self.store.data["sessions"].pop(sid, None)
        self.acp_said.pop(sid, None)
        self.acp_said.pop(f"{sid}:rl", None)
        trash = self.store.data["trashed"]
        if trashed and s:
            trash[sid] = {**s, "at": iso(now())}
        elif not trashed:
            trash.pop(sid, None)
        self.items_lose(sid, how)

    def restored(self, sid):
        """A session back from aoe's trash: tracked as it was, and not one to purge."""
        t = self.store.data["trashed"].pop(sid, None)
        if t is None:
            return
        ev = {"type": "session_restored", "key": t.get("key"), "session": sid}
        if not t.get("session"):  # trashed before the desk kept the whole record
            self.event({**ev, "why": "back from the trash and not tracked: attach it again if its work goes on"})
            return
        del t["at"]
        self.store.data["sessions"][sid] = {**t, "restored": True}
        it = self.store.items.get(t.get("key"))
        if it and not it.get("session"):
            it.update({"session": sid, "updatedAt": stamp()})
            it.pop("sessionGone", None)
        self.event({**ev, "why": "back from the trash and tracked again"})

    def items_lose(self, sid, how, only=None):
        """The items a gone session worked on: another session on the item takes its place, else
        the item notes it went. `only(item)`: the items to look at."""
        for it in self.store.items.values():
            if only and not only(it):
                continue
            if it.get("session") == sid:
                left = self.item_sessions(it)  # another session on the item takes its place
                it["session"] = left[0]["session"] if left else None
                it["updatedAt"] = stamp()
                if it.get("state") not in ENDED:
                    it["sessionGone"] = {"at": iso(now()), "how": clip(how, 200)}
                    self.event({"type": "session_closed", "key": it["key"], "session": sid, "why": clip(how, 200)},
                               wake=sid in self.store.data["trashed"])  # one to purge holds disk

    def on_lifecycle(self, params):
        sid, kind = params.get("session_id"), params.get("kind")
        if kind in ("archived", "unarchived"):
            flags = [f for f in self.parked.get(sid, []) if f != "archived"] + (["archived"] if kind == "archived" else [])
            if flags:
                self.parked[sid] = flags
            else:
                self.parked.pop(sid, None)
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
        self.gone(sid, f"session {kind} at {params.get('at') or '?'}", trashed=kind == "trashed")
        o["old"] = [x for x in o["old"] if x != sid]
        if sid == o["session"]:
            self.orch.gone(f"session {kind}")
        self.save()
        self.push()

