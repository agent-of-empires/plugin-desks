"""One desk that is on, inside the plugin's worker process (host.py owns the stdio JSON-RPC 2.0
transport, the queues and the lock, shared by every desk).

A terminal aoe session (the orchestrator) finds the work, writes the cards and starts the sessions
from its shell with the commands in commands.py; this process is the relay plus guardrails. It
creates that session, types short messages into it, keeps the events it reads, reads the GitHub
facts the desk declares, watches the result files of the sessions it tracks, pushes the page
state, and writes to GitHub only through a desk's effect commands, carrying out a click.

The host's reader thread owns stdin (rpc.Transport). Its one job thread runs everything else in
order, so each store has a single writer; page clicks and commands take the same lock.
"""
import contextlib
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from . import commands, flow, media, rules
from .config import (DISK_FLOOR_GB, ORCH_SETTINGS, QUOTA_FLOOR, Config,
                     aoe_app_dir, aoe_bin, aoe_profile, orch_settings, repo_from_remote)
from .desk import Refused, Role
from .facts import iso, ts
from .gh import GhError, RateLimited, short_reason
from .orchestrator import QUOTA_NOTE, Orchestrator, clip
from .rpc import HostError, log
from .state import build
from .store import Store

DAY = 86400
ENDED_KEEP = 14 * DAY  # an item that ended stays this long after it closed
RECENT = 6  # recently opened items, sent in full along with the focused one
NO_PROJECTS = "No registered projects in this aoe profile"
NO_READABLE = "No registered project in this aoe profile has a GitHub repository your gh login can read"
PERMISSIONS = ("admin", "maintain", "push", "triage", "pull")  # strongest first; push is "write"
FOLD_GROUPS = ("need", "task", "wait", "done")
CACHE_FILE = "github-cache.json"  # next to the store: ETags and facts across restarts
CACHE_BYTES = 8 * 1024 * 1024
PERMISSION_TTL = 3600
INTAKE_MAX = 4000
# the page's clicks: their own thread, never queued behind the main loop's GitHub reads
# aoe list --json's state, and session show's status, in sessions.list's words
SHOW_STATUS = {"idle": "Idle", "waiting": "Waiting", "stopped": "Stopped", "error": "Error", "running": "Running",
               "starting": "Starting"}
PAGE_ACTIONS = {"focus", "decide", "intake", "desk.pause", "instructions.restore", "folds.set"}


def now():
    return datetime.now(timezone.utc)


_last_stamp = ""


def stamp():
    """An item's version, set on every change: the UTC time to the millisecond, strictly
    increasing within the worker. A click is refused unless it names the version on the screen."""
    global _last_stamp
    t = now()
    if _last_stamp:
        last = datetime.strptime(_last_stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        t = max(t, last + timedelta(milliseconds=1))
    _last_stamp = t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"
    return _last_stamp


def not_signed_in(params, what):
    """The refusal for a click whose host-set origin is not a signed-in dashboard login."""
    why = {"token": "it came with the access token (aoe's default token auth, or a script), not a "
                    "signed-in login: serve aoe with --auth passphrase and sign in",
           "socket": "it came from a process on the daemon's socket, not a person"}.get(
        str(params.get("origin") or ""), "aoe did not mark it as a signed-in dashboard click")
    return f"Refused: {what} only from a signed-in dashboard click; {why}."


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
    """One desk that is on: its store, its orchestrator, its cards and sessions. The plumbing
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
            host = Host({desk.id: desk}, inp, out, gh=gh,
                        root=store.path.parent if store else None)
            host.fixed = True
            host.workers[desk.id] = self
        self.host = host
        self.handlers = commands.handlers(desk)
        self.commands = desk.commands()
        self.deciding = set()  # item keys an effect command is running on
        self.store = store or Store(host.root / desk.id / "desk.json")
        if desk.upgrade:  # an older store's items and cards in today's shape; nothing is dropped
            desk.upgrade(self.store.data)
        self.media = {}  # the focused card's media for the page, in memory only
        self.cfg = Config({"desk_instructions": self.instructions(), "group": desk.group})
        self.projects = []
        self.no_projects = None
        self.projects_read = False
        self.settings = {}
        self.refresh_minutes = 15
        self.last_refresh = 0.0
        self.progress_at = 0.0
        self.last_sync = 0.0
        self.msgs = {}
        self.rev = 0
        self.facts = {}  # repo -> the desk's facts of its last read
        self.read_repos = set()
        self.aoe_dir = aoe_app_dir()
        self.parked = {}
        self.perms = {}
        self.quota_reset = 0.0
        self.orch = self.make_orch()

    # what a desk's code uses (docs/framework.md) ------------------------------------------
    @property
    def maintainer(self):
        return self.cfg["maintainer"]

    def item(self, p):
        key = str((p or {}).get("key") or "")
        it = self.store.items.get(key)
        if not it:
            raise flow.CommandError(f"no item {key!r}")
        return it

    def next_id(self):
        n = self.store.data["nextId"]
        self.store.data["nextId"] = n + 1
        return n

    def event(self, ev, wake=True, urgent=False):
        self.orch.event(ev, wake=wake, urgent=urgent)

    def complete(self, item, effect, line):
        """A pending effect done (a session start, at its attach)."""
        d = item.get("decision") or {}
        if item.get("state") != "working" or (effect, None) not in flow.plan_of(self.desk, d):
            return None
        from .desk import Done
        return flow.complete(self, item, d, effect, Done(line))

    def session_dir(self, sid):
        return self.aoe_dir / "artifacts" / sid if sid and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid) else None

    def item_sessions(self, item):
        """The tracked sessions working on an item, its first one first."""
        out = [s for s in self.store.data["sessions"].values() if s.get("key") == item.get("key")]
        return sorted(out, key=lambda s: (s["session"] != item.get("session"), s.get("created") or ""))

    def source(self, item, name, sid=None):
        """The result file a card answers, as it is now: the answer guard compares it later. With
        several sessions on the item: the one named, else the one that wrote the file last."""
        mine = [s for s in self.item_sessions(item) if name in {f.name for f in (self.desk.role(s.get("role") or "")
                                                                                 or Role("", [])).files}]
        if sid:
            mine = [s for s in mine if s["session"] == sid]
            if not mine:
                raise flow.CommandError(f"session: {sid} is not a session of {item.get('key')} that writes {name}")
        if not mine:
            raise flow.CommandError(f"from: no session of {item.get('key')} writes a {name} file")
        found = []
        for s in mine:
            try:
                found.append((os.path.getmtime(self.session_dir(s["session"]) / f"{name}.json"), s["session"]))
            except OSError:
                pass
        if not found:
            raise flow.CommandError(f"from: the session has not written {name}.json")
        at, sid = max(found)
        return {"session": sid, "file": name, "at": at}

    def card_session(self, item):
        """The session a card's answer and media go to: the one named on it, the one whose file it
        answers, else the item's."""
        c = item.get("card") or {}
        return c.get("session") or (c.get("source") or {}).get("session") or item.get("session")

    def still_open(self, item, d):
        """The card's question is still the session's open one: its session is live and has not
        written that file again since the card."""
        src = (d.get("card") or {}).get("source") or {}
        if not src:
            return
        s = self.store.data["sessions"].get(src["session"])
        if not s or s.get("state") != "running":
            raise Refused("Nothing sent: the card's session is gone.")
        try:
            at = os.path.getmtime(self.session_dir(src["session"]) / f"{src['file']}.json")
        except OSError:
            at = None
        if at != src.get("at"):
            raise Refused(f"Nothing sent: the session wrote a new {src['file']} since the card; read it first.")

    def tell(self, sid, text, tag):
        """An answer into a session: written to a file in its artifact folder, then one line
        pointing it there (sessions.message.send). Raises Retry for a busy or starting session."""
        from .desk import Retry
        s = self.store.data["sessions"].get(sid) or {}
        folder = self.session_dir(sid)
        if not s or folder is None:
            raise Refused("Nothing sent: the item has no session the desk tracks.")
        n = len(list((folder / "answers").glob("*.md"))) + 1 if (folder / "answers").is_dir() else 1
        path = folder / "answers" / f"{n}-{tag}.md"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text.rstrip() + "\n")
        except OSError as e:
            raise Retry(f"could not write the answer file: {e}") from None
        inside = f"/aoe/artifacts/answers/{path.name}" if s.get("sandbox") else str(path)
        message = f"The maintainer answered: read {inside} and go on as it says."
        profile = self.profile_of(sid)
        if self.foreign(profile):  # the host reaches its own profile's sessions; aoe send any
            code, _out, err = self.run_aoe(["-p", profile, "send", sid, message])
            if code != 0:
                why = clip(" ".join((err or "").split()) or f"exit {code}", 200)
                if re.search(r"not found|no session|trash|archived", why, re.I):
                    raise Refused(f"Nothing sent: the session can't take it ({why}).")
                raise Retry(f"aoe send did not take it ({why})")
            return str(path)
        try:
            self.call("sessions.message.send", {"session_id": sid, "message": message})
        except HostError as e:
            if e.kind in ("session_not_found", "session_trashed", "session_archived", "ignored"):
                raise Refused(f"Nothing sent: the session can't take it ({e.kind}).") from None
            raise Retry(f"the session did not take the message ({e.kind or e.message})") from None
        return str(path)

    def session_guard(self):
        """Refused when no session may start: paused, the cap, the disk floor, the quota floor."""
        if self.paused():
            raise Refused("Not started: the desk is paused; the maintainer resumes it.")
        disk = self.disk()
        if disk and disk["low"]:
            raise Refused(f"Not started: disk low, {disk['freeGB']} GB free (the floor is {disk['floorGB']} GB); "
                          f"{self.host.disk_sessions()} sessions across the desks hold disk until purged: "
                          "purge finished ones first.")
        cap, counted = self.session_cap(), self.counted_sessions()
        if cap is None:
            raise Refused('Not started: the desk instructions name no session cap (a line such as "Keep at most 3 '
                          'work sessions at a time"); add one with the maintainer first.')
        if counted >= cap:
            raise Refused(f"Not started: session limit, {counted} sessions count toward the cap of {cap}; a session "
                          "counts until it is purged.")
        r = self.gh.rate
        if r and r.get("remaining", QUOTA_FLOOR) < QUOTA_FLOOR and r.get("reset", 0) > time.time():
            raise Refused(f"Not started: GitHub quota low, {r['remaining']} requests left until "
                          f"{iso(datetime.fromtimestamp(r['reset'], timezone.utc))}.")

    def start_plan(self, item, role, title, project, brief, slug, branch=None, base=None, opts=None):
        """What the desk owns of a start: the item, the project, the branch and base, the brief
        written, and the attach params. How the session is started (profile, sandbox, agent,
        model, any aoe add flag) is the orchestrator's choice, from the desk instructions; the
        `aoe add` line here is only a suggestion."""
        opts = opts or {}
        path = self.store.path.parent / "briefs" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(brief)
        return {"key": item["key"], "project": project, "title": title, "group": self.desk.group,
                **({"branch": branch} if branch else {}), **({"base": base} if branch and base else {}),
                "brief": str(path),
                "attach": {"key": item["key"], "session": "<id>", "role": role, "brief": slug},
                "suggestion": self.suggest_add(project, title, branch=branch, base=base, opts=opts)}

    def suggest_add(self, project, title, branch=None, base=None, opts=None):
        """An example `aoe add` for a start, marked as one: the orchestrator builds its own."""
        opts = opts or {}
        sandbox = opts["sandbox"] if "sandbox" in opts else self.cfg["sandbox"]
        add = ["aoe", *(["-p", self.cfg["profile"]] if self.cfg.get("profile") else []), "add", project,
               "-t", title, "-g", self.desk.group, "--terminal-view", *(["--tool", opts.get("tool") or opts["agent"]] if opts.get("tool") or opts.get("agent") else []),
               *(["-s"] if sandbox else []), "-y",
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
        o.home = str(self.store.path.parent / "orchestrator")
        o.wake = self.wake
        return o

    def wake(self):
        if self.threaded and threading.get_ident() != self.main_thread:
            self.jobs.put(("__nudge__", {"desk": self.desk.id}))
        else:
            self.orch.nudge()

    def spawn(self, argv, done):
        """Run the aoe CLI with the lock given up; done(code, out, err) runs on the main loop."""
        def go():
            try:
                r = subprocess.run(argv, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
                res = (r.returncode, r.stdout, r.stderr)
            except (OSError, subprocess.TimeoutExpired) as e:
                res = (-1, "", str(e))
            if self.threaded:
                self.jobs.put(("__spawned__", {"done": done, "res": res, "desk": self.desk.id}))
            else:
                done(*res)
        if self.threaded:
            threading.Thread(target=go, daemon=True).start()
        else:
            go()

    def paused(self):
        return self.store.data.get("paused")

    def call(self, method, params=None, **kw):
        return self.host.call(method, params, **kw)

    def save(self):
        self.store.save()

    def send_state(self, slot, sid, payload):
        self.host.send_state(slot, sid, payload)

    stamp = staticmethod(stamp)
    now = staticmethod(now)

    def queue_read(self):
        self.last_refresh = 0.0
        if self.threaded:
            self.jobs.put(("__refresh__", {"desk": self.desk.id}))

    def provider_call(self, method, params):
        name = method[len("provider."):]
        if name not in self.commands:
            raise LookupError(name)
        if self.threaded and not self.started.wait(max(self.commands[name] / 1000 - 3, 1)):
            return {"ok": False, "error": "the desk is still starting; try again in a few seconds"}
        t0 = time.monotonic()
        with self.lock:
            self.orch.seen()
            out = commands.run(self, name, params if isinstance(params, dict) else {})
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
        elif method == "desk.pause":
            self.set_paused(params)
        elif method == "folds.set":
            self.set_folds(params)
        elif method == "instructions.restore":
            self.restore_instructions(params)
        elif method == "orch.retry":
            self.retry_orchestrator(params)
        elif method == "plugin.settings.changed":
            self.settings_changed(params)
        elif method == "session.status.changed":
            sid, to = params.get("session_id"), params.get("to")
            if sid and sid == self.store.data["orch"]["session"]:
                self.orch.on_status(to)
                self.save()
                self.push()
            elif sid:
                self.session_status(sid, to, params)
        elif method == "session.lifecycle.changed":
            self.on_lifecycle(params)
        elif method == "focus":
            self.focus(params)
        elif method == "decide":
            self.decide(params)
        elif method == "intake":
            self.intake(params)

    # startup ------------------------------------------------------------------------------
    def start(self):
        o = self.store.data["orch"]
        if o.get("blocked"):
            log("orchestrator was blocked; the plugin restarted, so creates may start again")
            o.update({"blocked": None, "fails": 0, "status": "starting", "reason": "", "lastCreate": None})
        self.cfg["profile"] = aoe_profile()
        self.cfg["aoe"] = aoe_bin()
        os.makedirs(self.orch.home, exist_ok=True)
        log(f"aoe profile: {self.cfg['profile'] or 'default'}; aoe CLI: {self.cfg['aoe']}")
        self.load_cache()
        self.read_settings()
        self.identify()
        self.forget_gone_at_start()
        self.save()
        self.push()
        if not self.threaded:
            self.refresh(force=True)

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
        keys = [k for k in params.get("changed_keys") or list(ORCH_SETTINGS) if k in ORCH_SETTINGS]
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
            log(f"gh api user: {e}")

    def git_remote(self, path, name):
        try:
            with self.lock.released():
                r = subprocess.run(["git", "-C", path, "remote", "get-url", name], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout.strip() if r.returncode == 0 else ""

    def permission(self, repo):
        """The maintainer's strongest permission on repo, read once an hour; a failed read keeps
        the last answer, or "unknown"."""
        at, last = self.perms.get(repo, (0.0, None))
        if at and time.time() - at < PERMISSION_TTL:
            return last
        try:
            perms = (self.gh.get(f"repos/{repo}") or {}).get("permissions") or {}
        except GhError as e:
            log(f"gh api repos/{repo}: {short_reason(e)}")
            return last if at else "unknown"
        top = next((p for p in PERMISSIONS if perms.get(p)), None)
        top = {"push": "write", "pull": "read"}.get(top, top)
        self.perms[repo] = (time.time(), top)
        return top

    def list_projects(self):
        """Registered aoe projects, each with its GitHub repo (upstream before origin) and the
        maintainer's permission there."""
        try:
            projects = (self.call("projects.list") or {}).get("projects", [])
        except HostError as e:
            log(f"projects.list: {e}")
            return self.projects
        perms, out = {}, []
        for p in projects:
            path = p.get("path") or ""
            repo = None
            for remote in ("upstream", "origin"):
                repo = repo_from_remote(self.git_remote(path, remote)) if path else None
                if repo:
                    break
            if repo and repo not in perms:
                perms[repo] = self.permission(repo)
            out.append({"name": p.get("name") or path.rstrip("/").rsplit("/", 1)[-1], "path": path,
                        "repo": repo, "permission": perms.get(repo) if repo else None})
        self.projects = out
        readable = [p for p in out if p["repo"] and p["permission"] and p["permission"] != "none"]
        self.no_projects = None if readable else NO_PROJECTS if not out else NO_READABLE
        return out

    def project_for(self, repo):
        hits = [p for p in self.projects if p["repo"] and p["repo"].lower() == (repo or "").lower()]
        named = [p for p in hits if p["name"].lower() == repo.split("/")[-1].lower()]
        return ((named or hits) or [{}])[0].get("path")

    def watched(self):
        return list(self.store.data.get("watch") or [])

    def save_rules(self, text, by, kind, why):
        old = self.instructions()
        if text == old:
            return None
        data = self.store.data
        data["instructions"] = text
        self.cfg["desk_instructions"] = text
        if not old.strip():
            data["orch"]["briefed"] = False  # set up: the full brief, then the first read and refresh
            self.queue_read()
        v = rules.add(data["rulesHistory"], old=old, new=text, by=by, kind=kind, why=why, at=iso(now()))
        log(f"instructions: version {v['id']} by {by} ({kind}){': ' + why if why else ''}")
        if by != "orchestrator":
            self.event({"type": "rules_changed", "kind": kind, "why": why, "version": v["id"],
                        "diff": rules.clip_diff(v["diff"])})
        return v

    def restore_instructions(self, params):
        if params.get("origin") != "dashboard":
            self.msg("instructions", not_signed_in(params, "Restore"))
            return self.push()
        v = rules.find(self.store.data["rulesHistory"], params.get("id"))
        if not v:
            self.msg("instructions", "Nothing restored: that version is no longer in the history.")
            return self.push()
        reason = str(params.get("why") or "").strip()[:300]
        why = f"Restored version {v['id']}" + (f": {reason}" if reason else "")
        if self.save_rules(v["text"], "you", "restore", why) is None:
            self.msg("instructions", "That version is the text in use: nothing changed.")
        else:
            self.msg("instructions", "Restored. The orchestrator hears of it now.")
        self.save()
        self.push()

    def retry_orchestrator(self, params):
        if params.get("origin") != "dashboard":
            self.msg("retry", not_signed_in(params, "Retry"))
            return self.push()
        if self.orch.retry():
            log("orchestrator: Retry clicked; creates may start again")
        self.save()
        self.push()

    def set_paused(self, params):
        """Paused: no orchestrator messages, no new session, no GitHub read; decisions still run.
        Resume sends one catch-up refresh."""
        if params.get("origin") != "dashboard":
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

    def set_folds(self, params):
        f = dict(self.store.data["listFolds"])
        for g, v in (params.get("folded") or {}).items():
            if g in FOLD_GROUPS and isinstance(v, bool):
                f[g] = v
        self.store.data["listFolds"] = f
        self.save()
        self.push()

    # the page ------------------------------------------------------------------------------
    def push(self):
        self.rev += 1
        cutoff = time.time() - 120
        self.msgs = {k: v for k, v in self.msgs.items() if v[1] > cutoff}
        data = self.store.data
        ctx = {"rev": self.rev, "repos": self.watched(), "paused": self.paused(), "noProjects": self.no_projects,
               "setup": self.setting_up(), "maintainer": self.cfg["maintainer"] or None, "folds": data["listFolds"],
               "msgs": {k: v[0] for k, v in self.msgs.items()}, "msgAt": {k: round(v[1], 3) for k, v in self.msgs.items()}}
        extra = {"orch": self.orch.public(), "sessions": self.session_lines(), "desk": self.desk.schema(),
                 # the items the orchestrator chose not to look at, listed under Done with Bring back
                 **({"skips": [{**x, "key": commands.skip_key(x)} for x in data["skips"]]}
                    if self.desk.skip_kinds else {})}
        if data.get("focus") == "instructions":
            hist = data["rulesHistory"]
            extra["instructions"] = {"text": self.instructions(), "custom": bool(data.get("instructions")),
                                     "history": rules.listing(hist)}
            v = rules.find(hist, data.get("focusVersion"))
            if v:
                extra["instructions"]["version"] = {"id": v["id"], "diff": rules.clip_diff(v["diff"])}
        status = dict(data.get("status") or {})
        status["disk"] = self.disk()
        if not self.paused() and self.last_refresh:
            nxt = self.last_refresh + self.refresh_minutes * 60
            status["nextPass"] = iso(datetime.fromtimestamp(max(nxt, self.quota_reset or 0), timezone.utc))
        focus = data.get("focus")
        m = self.media.get(focus)
        payload = build(self.desk, {**data, "items": self.page_items(), "status": status}, focus, ctx=ctx, extra=extra,
                        recent=data.get("recent") or (), media=m and {"key": focus, "items": m["items"]},
                        buttons=self.page_buttons)
        self.send_state("page", self.desk.id, payload)
        self.host.push_home()

    def page_items(self):
        """The items as the page gets them: the desk's own, unless a desk's worker projects them."""
        return self.store.items

    def page_buttons(self, it):
        """The buttons an item's card offers now, as the page shows them."""
        return flow.buttons(self.desk, it)

    def msg(self, key, text):
        self.msgs[key or "_"] = (text, time.time())

    def needs_you(self):
        """The items that need the maintainer, in the orchestrator's order (the home pane counts
        and lists them across desks)."""
        from .slots import needs_you
        return needs_you(self.store.items, self.store.data["orch"]["order"])

    def watch_changed(self, old, new):
        """The orchestrator changed the watch list (view.set "watch"); a desk may follow it."""

    def focus(self, params):
        key = params.get("key")
        if key == "instructions":
            self.store.data["focusVersion"] = params.get("version") if isinstance(params.get("version"), int) else None
        if key is None or key in self.store.items or key == "instructions":
            self.store.data["focus"] = key
            if key in self.store.items:
                recent = [k for k in self.store.data["recent"] if k != key and k in self.store.items]
                self.store.data["recent"] = (recent + [key])[-RECENT:]
            self.save()
        self.push()
        if key in self.store.items:
            self.show_media(key)

    def show_media(self, key):
        """The open card's media pick, read from its session's folder for the page."""
        it = self.store.items.get(key) or {}
        picks = (it.get("card") or {}).get("media") or []
        if not picks:
            self.media.pop(key, None)
            return
        stamp_ = json.dumps(picks)
        if (self.media.get(key) or {}).get("for") == stamp_:
            return
        folder = self.session_dir(self.card_session(it))
        self.media[key] = {"for": stamp_, "items": media.load(folder, picks) if folder else []}
        while len(self.media) > RECENT:
            self.media.pop(next(iter(self.media)))
        if self.store.data.get("focus") == key:
            self.push()

    def decide(self, params):
        key = str(params.get("key") or "")
        action = str(params.get("action") or "")
        if params.get("origin") != "dashboard":
            self.msg(key, not_signed_in(params, "Decisions run"))
            return self.push()
        it = self.store.items.get(key)
        skip = next((x for x in self.store.data["skips"] if commands.skip_key(x) == key), None) \
            if action == "bring_back" and not it else None
        if skip:
            self.event({"type": "bring_back", "repo": skip["repo"], "kind": skip["kind"], "num": skip["num"],
                        "note": "an item you skipped: the maintainer wants it looked at"})
            self.msg(key, "Asked the orchestrator to look at it.")
        elif not it:
            self.msg(key, "That item is gone.")
        elif key in self.deciding:
            self.msg(key, "A command on this item is running now; try again in a moment.")
        elif action == "undo":
            why = flow.undo(self, it)
            if why:
                self.msg(key, why)
        elif action == "bring_back":
            if it.get("state") != "set_aside":
                self.msg(key, "Nothing to bring back.")
            else:
                it.update({"state": "open" if it.get("card") else "active", "updatedAt": stamp()})
                self.event({"type": "bring_back", "key": key})
        else:
            why = (self.desk.why_not and self.desk.why_not(self, it, params)) or flow.why_not(self.desk, it, params)
            b = flow.button(self.desk, it, action)
            if why:
                self.msg(key, why)
            elif b.aside:
                it.update({"state": "set_aside", "setAsideAt": iso(now()), "updatedAt": stamp()})
                self.event({"type": "set_aside", "key": key, "action": action,
                            **({"note": str(params.get("reason")).strip()[:600]} if str(params.get("reason") or "").strip() else {})},
                           wake=False)
            else:
                flow.record(self, it, params)
        self.save()
        self.push()

    def intake(self, params):
        """The page's new work box: an item at the desk's first stage, and the orchestrator told at
        once. Nothing starts: the orchestrator writes its first card."""
        if params.get("origin") != "dashboard":
            self.msg("intake", not_signed_in(params, "New work"))
            return self.push()
        text = str(params.get("text") or "").strip()
        if not self.desk.intake:
            self.msg("intake", "This desk takes no new work from the page.")
        elif not text:
            self.msg("intake", "Write what to work on first.")
        elif self.setting_up():
            self.msg("intake", "Set the desk up with the orchestrator first.")
        else:
            key = f"{self.desk.item_prefix}{self.next_id()}"
            first = " ".join(text.split())
            self.store.items[key] = {"key": key, "title": clip(first, 120), "idea": text[:INTAKE_MAX],
                                     "origin": "Your New work: " + clip(first, 300),
                                     "stage": self.desk.intake.stage, "state": "active", "history": [],
                                     "createdAt": iso(now()), "updatedAt": stamp(), "by": "you", "job": True}
            self.event({"type": "intake", "key": key, "text": text[:INTAKE_MAX]})
            self.msg("intake", f"Added {key}; the orchestrator writes its card.")
        self.save()
        self.push()

    # periodic work -------------------------------------------------------------------------
    def tick(self):
        if not self.paused() and (time.time() - self.last_refresh >= self.refresh_minutes * 60
                                  or (self.quota_reset and time.time() >= self.quota_reset + 5)):
            self.refresh(force=True)
            return
        if time.time() - self.last_sync >= (15 if self.orch.held() else 120):
            self.sync_sessions()
        self.watch_files()
        self.orch.ensure()
        self.orch.nudge()
        self.save()
        self.push()

    def watch_files(self, only=None):
        """A result file a session wrote, new or rewritten since last told, is an event; a question
        file (an urgent one) wakes the orchestrator at once. `only(record)`: the sessions to look at."""
        for sid, s in list(self.store.data["sessions"].items()):
            if only and not only(s):
                continue
            role = self.desk.role(s.get("role") or "")
            folder = self.session_dir(sid)
            if not role or folder is None or s.get("state") != "running":
                continue
            for f in role.files:
                path = folder / f"{f.name}.json"
                try:
                    at = os.path.getmtime(path)
                except OSError:
                    continue
                if s["files"].get(f.name) == at:
                    continue
                s["files"][f.name] = at
                self.event({"type": "session_file", "key": s.get("key"), "session": sid, "file": f.name,
                            "path": str(path)}, urgent=f.urgent)

    def session_status(self, sid, status, row=None):
        s = self.store.data["sessions"].get(sid)
        if not s or s.get("lastStatus") == status:
            return
        s["lastStatus"] = status
        if status not in ("Idle", "Waiting", "Stopped", "Error"):
            return
        self.watch_files()  # a file written just before the Idle comes first
        ev = {"type": "session_status", "session": sid, "status": status, "key": s.get("key")}
        if status == "Error":
            ev["why"] = clip(str((row or {}).get("error") or (row or {}).get("reason") or "Error status"), 300)
        self.event(ev, wake=status != "Idle")
        self.save()

    def refresh(self, force):
        if self.paused():
            return
        if not force and time.time() - self.last_refresh < 60:
            return
        self.last_refresh, self.quota_reset = time.time(), 0.0
        data = self.store.data
        self.gh.floor = QUOTA_FLOOR
        try:
            self.identify()
            self.list_projects()
            self.projects_read = True
            self.orch.ensure()
            errors, limited = ([], None) if self.setting_up() else self.read_github()
        finally:
            self.gh.floor = 0
        self.save_cache()
        st = data["status"]
        st["readErrors"] = errors
        st["github"] = None
        if limited:
            self.quota_reset = float(limited.reset)
            st["github"] = {"state": "low" if limited.kind == "floor" else "used_up",
                            "resetAt": iso(datetime.fromtimestamp(limited.reset, timezone.utc)),
                            "detail": clip(limited.detail, 600)}
            log(f"GitHub read stopped until {st['github']['resetAt']}: {limited.detail}")
            self.orch.note(f"The desk's GitHub reads stopped for the quota until {st['github']['resetAt']}.")
        if errors:
            self.orch.note(clip("GitHub read failed: " + "; ".join(f"{e['repo']}: {e['reason']}" for e in errors), 500))
        self.sync_sessions()
        self.prune()
        if not self.quota_hold() and not self.setting_up():
            self.orch.refresh()
        st["lastPass"] = iso(now())
        self.save()
        self.push()

    def read_github(self):
        """One read per watched repo through the desk's facts. A repo whose read fails keeps its
        last facts and is reported; a rate limit, or the floor, stops the pass."""
        errors, self.read_repos, limited = [], set(), None
        watch = self.watched()
        st = self.store.data["status"]
        st["reading"] = {"since": iso(now()), "repos": len(watch), "done": 0, "requests": 0}
        base = self.gh.stats["requests"] + self.gh.stats.get("graphql", 0)
        self.gh.progress = lambda: self.read_progress(base)
        self.push()
        try:
            for i, repo in enumerate(watch):
                try:
                    self.facts[repo] = self.desk.facts.read(self, repo)
                    self.read_repos.add(repo)
                except RateLimited as e:
                    limited = e
                    break
                except Exception as e:  # never half-applied: this repo's items stay as they were
                    errors.append({"repo": repo, "reason": short_reason(e),
                                   "detail": clip(getattr(e, "detail", None) or str(e), 1000)})
                st["reading"]["done"] = i + 1
        finally:
            self.gh.progress = None
            st["reading"] = None
        self.facts = {r: f for r, f in self.facts.items() if r in watch}
        try:
            self.desk.facts.apply(self, {r: self.facts[r] for r in self.read_repos})
        except RateLimited as e:
            limited = limited or e
        if self.read_repos and not limited and not errors:
            self.clear_quota_notes()
        return errors, limited

    def read_progress(self, base):
        r = self.store.data["status"].get("reading")
        if not r:
            return
        r["requests"] = self.gh.stats["requests"] + self.gh.stats.get("graphql", 0) - base
        if time.monotonic() - self.progress_at >= 2:
            self.progress_at = time.monotonic()
            self.push()

    def quota_hold(self):
        return bool(self.quota_reset) and time.time() < self.quota_reset

    def clear_quota_notes(self):
        for it in self.store.items.values():
            if it.get("note") and QUOTA_NOTE.search(it["note"]):
                it["note"] = ""

    def prune(self):
        """Items that ended go ENDED_KEEP after they closed."""
        for key, it in list(self.store.items.items()):
            if it.get("state") in flow.ENDED and it.get("closedAt") \
                    and (now() - ts(it["closedAt"])).total_seconds() > ENDED_KEEP:
                self.forget(key)

    def forget(self, key):
        self.store.items.pop(key, None)
        o = self.store.data["orch"]
        o["order"] = [k for k in o["order"] if k != key]
        self.media.pop(key, None)

    def end(self, item, state, result):
        """The item ended: done or dropped, its card closed, its session for the orchestrator to purge."""
        if item.get("card"):
            flow.close_card(self, item, item.get("decision"), result)
        item.update({"state": state, "stage": state, "result": result, "closedAt": iso(now()), "updatedAt": stamp()})
        for s in self.item_sessions(item):
            sid = s["session"]
            self.event({"type": "purge", "key": item["key"], "session": sid, "run": self.purge_cmd(sid),
                        "why": f"the work {state}: purge its session"}, wake=False)

    # kept GitHub answers ------------------------------------------------------------------
    def cache_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(self.store.path)), CACHE_FILE)

    def load_cache(self):
        """ETags and permissions from the last run, so a restart is not a full read."""
        try:
            with open(self.cache_path()) as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict) or d.get("v") != 1:
            return
        self.gh.load_etags(d.get("etags"))
        self.perms.update({r: tuple(v) for r, v in (d.get("perms") or {}).items() if isinstance(v, list) and len(v) == 2})

    def save_cache(self):
        out = {"v": 1, "perms": self.perms, "etags": self.gh.dump_etags()}
        text = json.dumps(out, separators=(",", ":"))
        while len(text) > CACHE_BYTES and out["etags"]:
            out["etags"] = out["etags"][len(out["etags"]) // 2 + 1:]  # the older half goes first
            text = json.dumps(out, separators=(",", ":"))
        if len(text) > CACHE_BYTES:
            return
        tmp = self.cache_path() + ".tmp"
        try:
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, self.cache_path())
        except OSError as e:
            log(f"saving {CACHE_FILE}: {e}")

    # sessions ------------------------------------------------------------------------------
    def session_lines(self):
        data, o = self.store.data, self.store.data["orch"]
        out = [{"id": sid, "title": s.get("title"), "key": s.get("key"), "role": s.get("role"), "since": s.get("created"),
                "state": s.get("state"), "profile": self.profile_of(sid) or "default", "tool": s.get("tool") or "",
                "sandbox": bool(s.get("sandbox")), "purge": self.purge_cmd(sid)} for sid, s in data["sessions"].items()]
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
                "id": sid, "key": s.get("key") or s.get("card"), "profile": self.profile_of(sid) or "default",
                "since": s.get("created"), "status": status or None}.items() if v})
        return out

    def counted_sessions(self):
        """Sessions toward the cap: every one the desk started until it is purged, trashed ones
        too; archived and snoozed ones and the orchestrator do not count."""
        n = sum(1 for sid in self.store.data["sessions"] if not self.parked.get(sid))
        return n + len(self.store.data["trashed"])

    def session_cap(self):
        """The instructions' "at most N <...> sessions", or None when they name none."""
        m = re.search(r"at most (\d+) (?:[a-z]+ )?sessions", self.instructions(), re.I)
        return int(m.group(1)) if m else None

    def purge_cmd(self, sid):
        return f"aoe {self.spflag(sid)}remove --purge --delete-worktree {sid}"

    def to_purge(self):
        return [{"id": sid, "key": t.get("key"), "since": t.get("at"), "run": self.purge_cmd(sid)}
                for sid, t in self.store.data["trashed"].items()]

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
                   "trashed": state == "trashed", "archived": state == "archived"}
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
                got = [{"id": sid, "trashed": sid in data["trashed"]} for sid in sids]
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
            if sid in data["sessions"] and s.get("status"):
                self.session_status(sid, s["status"], s)
            if sid and sid == o["session"] and s.get("status"):
                self.orch.on_status(s["status"])
        self.forget_gone(sessions, listed_then)

    def forget_gone(self, sessions, listed_then):
        data, o = self.store.data, self.store.data["orch"]
        self.parked = {s.get("id"): [f for f in ("archived", "snoozed") if s.get(f)] for s in sessions
                       if s.get("archived") or s.get("snoozed")}
        live = {s.get("id") for s in sessions if not s.get("trashed")}
        in_trash = {s.get("id") for s in sessions if s.get("trashed")}
        for sid in [sid for sid in data["sessions"] if sid not in live and sid in listed_then["sessions"]]:
            self.gone(sid, "in aoe's trash" if sid in in_trash else "missing from sessions.list", trashed=sid in in_trash)
        for sid in [sid for sid in data["trashed"] if sid not in in_trash and sid not in live]:
            del data["trashed"][sid]  # purged: it stops counting
        if o["session"] and o["session"] not in live and o["session"] == listed_then["session"]:
            self.orch.gone("missing from sessions.list")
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
        if row and row.get("status"):
            self.orch.on_status(row["status"])

    def gone(self, sid, how, trashed=False):
        """A session left aoe's listing or its trash. A trashed one is kept in "trashed" until
        purged: its container still holds the disk, so it counts and state lists it to purge."""
        s = self.store.data["sessions"].pop(sid, None)
        trash = self.store.data["trashed"]
        if trashed and s:
            trash[sid] = {"at": iso(now()), "key": s.get("key"), "title": s.get("title") or "",
                          **({"profile": s["profile"]} if s.get("profile") else {})}
            self.event({"type": "purge", "session": sid, "key": s.get("key"), "run": self.purge_cmd(sid),
                        "why": "in aoe's trash, its container still holds the disk"}, wake=False)
        elif not trashed:
            trash.pop(sid, None)
        self.items_lose(sid, how)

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
                if it.get("state") not in flow.ENDED:
                    it["sessionGone"] = {"at": iso(now()), "how": clip(how, 200)}
                    self.event({"type": "session_closed", "key": it["key"], "session": sid, "why": clip(how, 200)},
                               wake=False)

    def on_lifecycle(self, params):
        sid, kind = params.get("session_id"), params.get("kind")
        if kind in ("archived", "unarchived"):
            flags = [f for f in self.parked.get(sid, []) if f != "archived"] + (["archived"] if kind == "archived" else [])
            if flags:
                self.parked[sid] = flags
            else:
                self.parked.pop(sid, None)
            return
        if kind == "restored":
            self.store.data["trashed"].pop(sid, None)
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

