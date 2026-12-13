"""The plugin worker: JSON-RPC 2.0 over newline-delimited stdio.

A terminal aoe session (the orchestrator) finds the work, decides what the desk shows, starts
the review sessions from its shell and writes their cards with the commands in commands.py;
this process is the relay plus guardrails. It creates that session, types short messages into
it, keeps the events it reads, reads the GitHub facts its own cards need, tracks the review
sessions attached to items, pushes the page state, and posts only on a click.

A reader thread owns stdin (rpc.Transport). One job thread runs everything else in order,
so the store has a single writer.
"""
import contextlib
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from .config import (DISK_FLOOR_GB, INSTRUCTIONS_MAX, ORCH_SETTINGS, ORCH_TITLE, REPO_RE, Config, aoe_app_dir,
                     aoe_bin, aoe_profile, orch_settings, repo_from_remote)
from .decisions import EVENTS
from .drafts import diff_lines
from .facts import Facts, iso, latest_reviews, login, merge_facts, ts
from .keys import card_key
from .gh import Gh, GhError, RateLimited, short_reason
from .media import Media
from .media import collect as media_collect
from .media import source as media_source
from .orchestrator import QUOTA_NOTE, Orchestrator, clip, session_title
from .prompts import issue_prompt, media_section, pr_prompt, style_of
from . import commands, rules
from .rpc import HostError, Transport, log
from .slots import PAGE_ID, build_slots
from .state import build, section_of
from .store import LEGACY_INSTRUCTIONS, LEGACY_REPO, Store

DAY = 86400
DONE_KEEP = 14 * DAY  # a done card stays this long after its item is merged or closed
RECENT = 6  # recently opened cards, sent in full along with the focused one
NO_PROJECTS = "No registered projects in this aoe profile"


class LookupFailed(Exception):
    """An item GitHub cannot give: not found, closed, or the read failed."""


NO_READABLE = "No registered project in this aoe profile has a GitHub repository your gh login can read"


def not_signed_in(params, what):
    """The refusal for a click whose host-set origin is not a signed-in dashboard login. With
    aoe's default token auth every browser click is a token holder's, so say how to fix it."""
    why = {"token": "it came with the access token (aoe's default token auth, or a script), not a "
                    "signed-in login: serve aoe with --auth passphrase and sign in",
           "socket": "it came from a process on the daemon's socket, not a person"}.get(
        str(params.get("origin") or ""), "aoe did not mark it as a signed-in dashboard click")
    return f"Refused: {what} only from a signed-in dashboard click; {why}."


# decisions that can write to GitHub: the click must come from the card as it is now
POSTS = {"approve", "approve_over", "approve_queue", "merge_admin", "request_changes", "comment", "dismiss_stale", "post_decline", "merge",
         "ci_approve", "issue_reply", "issue_ready", "issue_close", "stale_nudge", "stale_close"}
REVIEW_OF = {"APPROVE": "approve", "REQUEST_CHANGES": "request_changes", "COMMENT": "comment"}
REWRITES = ("approve", "request_changes", "comment", "decline")  # what Send back can rewrite a review as
AS_WORDS = {"approve": "an approval", "request_changes": "a change request", "comment": "a comment",
            "decline": "a decline"}
TICK = float(__import__("os").environ.get("REVIEW_DESK_TICK", "30"))
ACTIVE = ("running",)  # an attached review session with no card yet
PERMISSIONS = ("admin", "maintain", "push", "triage", "pull")  # strongest first; push is "write"
FOLD_GROUPS = ("need", "wait", "done")
SESSION_CAP = re.compile(r"at most (\d+) desk sessions", re.I)
REVIEW_MEDIA_SECONDS = 30  # downloads for a review's brief; desk.review.start answers within 60 s
QUOTA_FLOOR = 1500  # the periodic read stops below this many core requests left (the account's other tools share them)
CACHE_FILE = "github-cache.json"  # next to the store: ETags, facts and permissions across restarts
CACHE_BYTES = 8 * 1024 * 1024  # the file's bound; the least recently used answers go first
ITEM_PATH = re.compile(r"^repos/([^/]+/[^/]+)/(?:pulls|issues)/(\d+)(?:[/?]|$)")
HEAD_PATH = re.compile(r"(?:/commits/|head_sha=)([0-9a-f]{40})")
PERMISSION_TTL = 3600  # seconds a repo permission is trusted before it is read again


def now():
    return datetime.now(timezone.utc)


_last_stamp = ""


def short_repo(repo, watched):
    """repo as a few characters for a session title: "" when it is the only one watched; else
    its name without the owner spelled at either end ("Acme-Corp-API" of AcmeCorp: "api")
    or a prefix every watched name shares, in lower case."""
    owner, _, name = (repo or "").partition("/")
    others = {r.lower() for r in watched or ()}
    if not name or others <= {repo.lower()}:
        return ""
    flat = lambda xs: re.sub(r"[^a-z0-9]", "", "".join(xs).lower())

    def tokens(nm):
        t = [x for x in re.split(r"[-_.]+", nm) if x]
        for i in range(1, len(t)):
            if flat(t[:i]) == flat([owner]):
                return t[i:]
            if flat(t[-i:]) == flat([owner]):
                return t[:-i]
        return t
    mine = tokens(name)
    names = [tokens(r.split("/", 1)[-1]) for r in watched or () if "/" in r] + [mine]
    shared = 0
    while all(len(n) > shared + 1 and n[shared].lower() == mine[shared].lower() for n in names) and len(names) > 1:
        shared += 1
    return "-".join(mine[shared:]).lower() or name.lower()


def untitled(x):
    """A card or session named only "#N": made while the facts lacked its item."""
    t = str(x.get("title") or "").strip()
    return not t or bool(re.fullmatch(r"#\d+", t))


def moved_text(was, live):
    return (f"New commits: the PR is at {live[:7]}, and the draft reviewed {was[:7] or 'an older head'}. "
            "The draft can't be posted.")


def stack_of(open_prs, repo, num):
    """Where a PR sits in a stack of the repository's own branches: the PR its base branch is
    the head of ("on"), the PRs based on its head ("next"), and its base when that is not the
    default branch. None for a PR on the default branch with nothing on top."""
    p = open_prs.get(f"{repo}#{num}") or {}
    if not p:
        return None
    own = lambda x: ((x.get("head") or {}).get("repo") or {}).get("full_name", repo).lower() == repo.lower()
    mine = [x for k, x in open_prs.items() if k.startswith(f"{repo}#") and own(x)]
    base = (p.get("base") or {}).get("ref") or ""
    head = (p.get("head") or {}).get("ref") or ""
    default = ((p.get("base") or {}).get("repo") or {}).get("default_branch")
    on = next((x["number"] for x in mine if (x.get("head") or {}).get("ref") == base and x["number"] != p.get("number")), None)
    nxt = sorted(x["number"] for k, x in open_prs.items() if k.startswith(f"{repo}#") and own(p) and head
                 and (x.get("base") or {}).get("ref") == head)
    out = {}
    if on:
        out["on"] = on
    if nxt:
        out["next"] = nxt[:5]
    if on or (default and base and base != default):
        out["base"] = base
    return out or None


def wait_on(fact, me):
    """Whom an open PR waits on, from its facts: "author" while a change request stands at its
    head (no push since), "review" while someone other than the maintainer is asked to review."""
    if not fact:
        return None
    if any(r.get("state") == "CHANGES_REQUESTED" and r.get("atHead") for r in fact.get("reviews") or []):
        return "author"
    if [u for u in fact.get("requested") or [] if u != me] or any(fact.get("teams") or {}):
        return "review"
    return None


def cant_text(c, state):
    """Why a click can't act on a card, in its own words."""
    if state not in ("decided", "working", "with_reviewer", "done", "set_aside", "closed"):
        if c.get("headMoved") and c.get("kind") == "issue":
            return "Nothing posted: someone commented after this draft. Review it again, or set it aside."
        if c.get("headMoved"):
            return "Nothing posted: the PR has new commits since this draft. Review it again, or set it aside."
        if c.get("noDraft"):
            return "Nothing posted: this card has no draft. Open the review session, or review it again."
    return {"decided": "Nothing done: it is decided and queued for the orchestrator; Undo it first to change it.",
            "working": "Nothing done: the orchestrator is carrying out your decision now.",
            "with_reviewer": "Nothing done: it is with the reviewer; wait for it to come back.",
            "set_aside": "Nothing done: it is set aside. Bring it back first.",
            "closed": "Nothing done: its review session is closed. Bring it back first.",
            "done": "Nothing done: it is decided already."}.get(state, f"Nothing done: that does not apply to a card that is {state}.")


def stamp():
    """A card's version, set on every change: the UTC time to the millisecond, and strictly
    increasing within the worker. Two changes in one second are two versions: the page clears a
    pending click by it, and a decision is refused unless it names the version on the screen."""
    global _last_stamp
    t = now()
    if _last_stamp:
        last = datetime.strptime(_last_stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        t = max(t, last + timedelta(milliseconds=1))
    _last_stamp = t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"
    return _last_stamp


class StateLock:
    """The worker's state lock: held while a job touches the store, given up while the job
    waits on gh or the host (released), so a page action never waits behind a GitHub read or
    a host call, only behind the few milliseconds another job spends in Python.
    Reentrant; released() gives up every level the thread holds and takes them back."""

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


# the page's clicks: their own thread, never queued behind the main loop's GitHub reads and
# session syncs (a decision runs on a thread of its own: its post takes seconds)
PAGE_ACTIONS = {"focus", "decide", "desk.pause", "instructions.restore", "folds.set"}


class Worker:
    def __init__(self, inp=sys.stdin, out=sys.stdout, gh=None, store=None):
        self.jobs = queue.Queue()
        self.actions = queue.Queue()
        self.lock = StateLock()
        self.threaded = False  # run() started the action and sender threads
        self.main_thread = None
        self.started = threading.Event()
        self.deciding = set()  # card keys a guarded GitHub write (commands.act) is running on
        self.outbox = {}  # (slot, id) -> the newest payload the sender has not sent yet
        self.out_ready = threading.Condition()
        self.t = Transport(inp, out, self.route, self.provider_call)
        self.gh = gh or Gh()
        self.gh.waiting = self.lock.released
        self.store = store or Store()
        # the focused card's images, in memory only: never in the store
        self.media, self.media_loading = {}, set()
        self.media_box = Media(os.path.join(os.path.dirname(os.path.abspath(self.store.path)), "media"))
        self.cfg = Config({"desk_instructions": self.instructions()})
        self.projects = []  # registered projects with their GitHub repo and the maintainer's permission
        # the line the page and home pane show when no registered project has a GitHub repo gh
        # can read; no orchestrator session starts while it is set
        self.no_projects = None
        self.projects_read = False
        self.settings = {}  # the orchestrator's settings as config.get last returned them (raw)
        self.refresh_minutes = 15
        self.last_refresh = 0.0
        self.progress_at = 0.0  # when read_progress last pushed
        self.last_sync = 0.0
        self.msgs = {}
        self.rev = 0
        self.slot_sent = {}  # (slot, id) -> the last payload the host took
        self.facts = {"prs": [], "ci": {}, "open_prs": {}, "open_issues": {}}
        self.aoe_dir = aoe_app_dir()
        self.read_repos = set()  # watched repos whose facts are current (a failed read keeps the last)
        self.by_repo = {}  # repo -> its last facts
        self.parked = {}  # session id -> ["archived"] / ["snoozed"], from sessions.list
        self.cache = {}
        self.perms = {}  # repo -> (time read, permission)
        self.quota_reset = 0.0  # epoch: read again then, after a quota stop
        self.orch = self.make_orch()

    def make_orch(self):
        o = Orchestrator(self.store.data["orch"], self.call, self.cfg, self.spawn)
        o.paused = self.paused
        o.save = self.save
        o.nothing_to_watch = lambda: self.no_projects if self.projects_read else "the desk has not listed the projects yet"
        o.session_settings = lambda: orch_settings(self.settings)
        o.title = lambda: session_title(self.settings.get(ORCH_TITLE))
        o.home = str(self.store.path.parent / "orchestrator")
        o.wake = self.wake
        return o

    def wake(self):
        """A message to the orchestrator asked for off the main loop (a click's thread) goes to
        the main loop, so two threads never type into its session at once."""
        if self.threaded and threading.get_ident() != self.main_thread:
            self.jobs.put(("__nudge__", {}))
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
                self.jobs.put(("__spawned__", {"done": done, "res": res}))
            else:
                done(*res)
        if self.threaded:
            threading.Thread(target=go, daemon=True).start()
        else:
            go()

    def paused(self):
        """When the maintainer paused the desk (an ISO time), or None."""
        return self.store.data.get("paused")

    # plumbing -------------------------------------------------------------------
    def call(self, method, params=None, **kw):
        with self.lock.released():
            return self.t.call(method, params, **kw)

    def save(self):
        self.store.save()

    def route(self, method, params):
        (self.actions if method in PAGE_ACTIONS else self.jobs).put((method, params))

    LookupFailed = LookupFailed
    stamp = staticmethod(stamp)
    now = staticmethod(now)


    def queue_read(self):
        """A read of every watched repository, on the main loop at once."""
        self.last_refresh = 0.0
        if self.threaded:
            self.jobs.put(("__refresh__", {}))

    def diff_lines_at(self, repo, n, head):
        """{path: [new-side lines a review comment can sit on]} for the PR's diff at head."""
        key = f"difflines:{repo}#{n}:{head}"
        if key not in self.cache:
            try:
                files = self.gh.get_all(f"repos/{repo}/pulls/{n}/files", etag=False)
            except GhError as e:
                raise commands.CommandError(f"GitHub could not list {repo}#{n}'s files: {short_reason(e)}") from None
            self.cache[key] = {f.get("filename"): sorted(diff_lines(f.get("patch"))) for f in files if f.get("filename")}
        return {k: set(v) for k, v in self.cache[key].items()}

    def provider_call(self, method, params):
        """A command the orchestrator (or anyone with the aoe CLI) runs: `aoe plugin call
        dev.njbrake.review-desk <name> --params <json>`. Runs on its own thread, under the state
        lock like any job; nothing it can do writes to GitHub."""
        name = method[len("provider."):]
        if name not in commands.COMMANDS:
            raise LookupError(name)
        # the host gives up at the command's timeout_ms; answer before it rather than time out
        if self.threaded and not self.started.wait(max(commands.COMMANDS[name] / 1000 - 3, 1)):
            log(f"{name}: refused, the desk is still starting")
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

    def run(self):
        # __start__ (store migration) is queued before the reader can queue
        # a host notification, and page actions wait for it, so nothing runs against an
        # unmigrated store
        self.threaded, self.main_thread = True, threading.get_ident()
        self.jobs.put(("__start__", {}))
        # the first GitHub read is a job of its own: commands and clicks wait for __start__ only
        self.jobs.put(("__refresh__", {}))
        threading.Thread(target=self.sender, daemon=True).start()
        threading.Thread(target=self.serve_actions, daemon=True).start()
        threading.Thread(target=self.t.reader, daemon=True).start()
        if TICK > 0:
            threading.Thread(target=self.ticker, daemon=True).start()
        while True:
            method, params = self.jobs.get()
            if method == "__eof__":
                return 0
            self.job(method, params)
            if method == "__start__":
                self.started.set()

    def job(self, method, params):
        t0 = time.monotonic()
        with self.lock:
            try:
                self.handle(method, params)
            except Exception as e:  # a failed job never takes the worker down
                log(f"{method} failed: {type(e).__name__}: {e}")
        if method in PAGE_ACTIONS and time.monotonic() - t0 > 2:
            log(f"{method} took {time.monotonic() - t0:.1f}s")

    def serve_actions(self):
        self.started.wait()
        while True:
            method, params = self.actions.get()
            if method == "decide":
                threading.Thread(target=self.job, args=(method, params), daemon=True).start()
            else:
                self.job(method, params)

    def sender(self):
        """Sends ui.state.set for each slot, the newest payload only and one at a time, so a
        push built later never lands before one built earlier."""
        while True:
            with self.out_ready:
                while not self.outbox:
                    self.out_ready.wait()
                (slot, sid), payload = next(iter(self.outbox.items()))
                del self.outbox[(slot, sid)]
            self.set_state(slot, sid, payload)

    def send_state(self, slot, sid, payload):
        if not self.threaded:
            self.set_state(slot, sid, payload)
            return
        with self.out_ready:
            self.outbox[(slot, sid)] = payload
            self.out_ready.notify()

    def set_state(self, slot, sid, payload):
        try:
            self.call("ui.state.set", {"slot": slot, "id": sid, "payload": payload})
            if slot != "page":
                self.slot_sent[(slot, sid)] = payload
        except HostError as e:
            log(f"ui.state.set {slot}: {e}")

    def ticker(self):
        while not self.t.closed.wait(TICK):
            self.jobs.put(("__tick__", {}))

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
                self.review_status(sid, to, params)
        elif method == "session.lifecycle.changed":
            self.on_lifecycle(params)
        elif method == "focus":
            self.focus(params)
        elif method == "decide":
            self.decide(params)
        # anything else: a notification this worker does not handle; never reply

    # startup ------------------------------------------------------------------------
    def start(self):
        o = self.store.data["orch"]
        if o.get("blocked"):
            # a plugin restart is a Retry: the maintainer may have fixed the machine meanwhile
            log("orchestrator was blocked; the plugin restarted, so creates may start again")
            o.update({"blocked": None, "fails": 0, "status": "starting", "reason": "", "lastCreate": None})
        self.cfg["profile"] = aoe_profile()
        self.cfg["aoe"] = aoe_bin()
        os.makedirs(self.orch.home, exist_ok=True)
        log(f"aoe profile: {self.cfg['profile'] or 'default'}; aoe CLI: {self.cfg['aoe']}")
        self.import_legacy()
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
        """No instructions saved yet: the orchestrator sets the desk up with the maintainer, and
        the desk reads no repository and starts no review until it saves them."""
        return not self.instructions().strip()

    def read_settings(self, keys=None):
        """The orchestrator settings, with config.get. A read the host refuses keeps the value
        read before, so a passing error never looks like a change."""
        for key in keys or (*ORCH_SETTINGS, ORCH_TITLE):
            try:
                self.settings[key] = (self.call("config.get", {"key": key}) or {}).get("value")
            except HostError as e:
                log(f"config.get {key}: {e}")

    def settings_changed(self, params):
        """plugin.settings.changed: re-read the keys it names. A change to what the orchestrator
        runs with replaces its session at its next quiet moment (Idle)."""
        ours = (*ORCH_SETTINGS, ORCH_TITLE)
        keys = [k for k in params.get("changed_keys") or list(ours) if k in ours]
        if not keys or params.get("project_path"):
            return  # none of ours, or a per-project value (the orchestrator settings are global)
        if ORCH_TITLE in keys:
            # no new session for a title: the running one keeps its own until it is replaced
            was = session_title(self.settings.get(ORCH_TITLE))
            self.read_settings([ORCH_TITLE])
            if session_title(self.settings.get(ORCH_TITLE)) != was:
                log(f"orchestrator title: {was!r} -> {session_title(self.settings.get(ORCH_TITLE))!r}, "
                    "from the next session")
            keys = [k for k in keys if k != ORCH_TITLE]
            if not keys:
                return
        before = orch_settings(self.settings)
        self.read_settings(keys)
        if orch_settings(self.settings) == before:
            return
        log(f"orchestrator settings changed: {before or 'defaults'} -> {orch_settings(self.settings) or 'defaults'}")
        if (self.store.data["orch"].get("blocked") or {}).get("code") == "create_failed":
            self.orch.retry()  # the refused settings may be what changed
        self.orch.ensure()
        self.save()
        self.push()

    def import_legacy(self):
        """Once, from a version that had settings: the saved desk_instructions value becomes
        the stored instructions, and a version 2 store's keys get its one repository (the old
        repo setting, or its default). Neither is declared now, so the host may refuse these
        reads; then there is nothing to import. Only these two keys are read here: the
        orchestrator_* settings are current, never legacy."""
        data = self.store.data
        if data.get("instructionsImported") and not self.store.needs_migration:
            return

        def old(key):
            try:
                return (self.call("config.get", {"key": key}) or {}).get("value")
            except HostError as e:
                log(f"config.get {key} (a setting earlier versions had): {e}")
                return None
        if not data.get("instructionsImported"):
            text = old("desk_instructions")
            if isinstance(text, str) and text.strip() and data.get("instructions") in (None, LEGACY_INSTRUCTIONS):
                data["instructions"] = text[:INSTRUCTIONS_MAX]
            data["instructionsImported"] = True
        if self.store.needs_migration:
            repo = old("repo")
            self.store.migrate(repo if isinstance(repo, str) and "/" in repo else LEGACY_REPO)
        self.cfg["desk_instructions"] = self.instructions()
        self.save()

    def identify(self):
        """The maintainer is the login gh is signed in as."""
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
        """The maintainer's strongest permission on repo, or None when GitHub says none.
        Read once an hour. A read that fails (the quota, a network error) is no answer: it keeps
        the last one, or "unknown" with none, and never makes the repo unreadable."""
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
        """Registered aoe projects, each with its GitHub repo (upstream before origin, for a
        fork checkout) and the maintainer's permission there."""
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
        # aoe 1.27.0's projects.list does not name the profile, so the line cannot either
        readable = [p for p in out if p["repo"] and p["permission"] and p["permission"] != "none"]
        self.no_projects = None if readable else NO_PROJECTS if not out else NO_READABLE
        if self.no_projects:
            log(f"{self.no_projects} ({len(out)} registered)")
        return out

    def project_for(self, repo):
        """The registered project whose remote is repo: the one named like the repo when
        several are (worktrees, forks), else the first."""
        hits = [p for p in self.projects if p["repo"] and p["repo"].lower() == repo.lower()]
        named = [p for p in hits if p["name"].lower() == repo.split("/")[-1].lower()]
        return ((named or hits) or [{}])[0].get("path")

    def watched(self):
        return list(self.store.data.get("watch") or [])

    def save_rules(self, text, by, kind, why):
        """A new version of the desk instructions. The maintainer's Restore goes to the
        orchestrator as a rules_changed event with its diff; desk.events carries the text."""
        old = self.instructions()
        if text == old:
            return None
        data = self.store.data
        data["instructions"] = text
        self.cfg["desk_instructions"] = text
        if not old.strip():
            data["orch"]["briefed"] = False  # set up: the full brief, then the first read and refresh
            self.queue_read()
        hist = data.setdefault("rulesHistory", [])
        v = rules.add(hist, old=old, new=text, by=by, kind=kind, why=why, at=iso(now()))
        log(f"instructions: version {v['id']} by {by} ({kind}){': ' + why if why else ''}")
        if by != "orchestrator":
            self.orch.event({"type": "rules_changed", "kind": kind, "why": why, "version": v["id"],
                             "diff": rules.clip_diff(v["diff"])})
        return v

    def restore_instructions(self, params):
        """History's Restore: that version's text as a new version; the orchestrator hears of
        it, with the maintainer's reason when they typed one."""
        if params.get("origin") != "dashboard":
            self.msg("instructions", not_signed_in(params, "Restore"))
            self.push()
            return
        v = rules.find(self.store.data.get("rulesHistory") or [], params.get("id"))
        if not v:
            self.msg("instructions", "Nothing restored: that version is no longer in the history.")
            self.push()
            return
        reason = str(params.get("why") or "").strip()[:300]
        why = f"Restored version {v['id']}" + (f": {reason}" if reason else "")
        if self.save_rules(v["text"], "you", "restore", why) is None:
            self.msg("instructions", "That version is the text in use: nothing changed.")
        else:
            self.msg("instructions", "Restored. The orchestrator hears of it now.")
        self.save()
        self.push()

    def retry_orchestrator(self, params):
        """The banner's Retry on a blocked desk: creates may start again."""
        if params.get("origin") != "dashboard":
            self.msg("retry", not_signed_in(params, "Retry"))
            self.push()
            return
        if self.orch.retry():
            log("orchestrator: Retry clicked; creates may start again")
        self.save()
        self.push()

    def set_paused(self, params):
        """The page's Pause or Resume (or the home pane row). Paused: the desk sends the
        orchestrator no messages and creates no session, no review session starts and GitHub is
        not read; the page keeps its last view and cards, and decisions on them still run.
        Resume sends one catch-up refresh."""
        if params.get("origin") != "dashboard":
            self.msg("pause", not_signed_in(params, "Pause and resume work"))
            self.push()
            return
        want = bool(params.get("paused"))
        if want == bool(self.paused()):
            self.push()
            return
        if want:
            self.store.data["paused"] = iso(now())
            log("desk paused")
            self.save()
            self.push()
            return
        self.store.data["paused"] = None
        log("desk resumed: one catch-up refresh")
        self.orch.note("The maintainer paused the desk for a while and resumed it; this refresh catches up.")
        self.save()
        self.push()
        if self.threaded:
            self.jobs.put(("__refresh__", {}))  # a GitHub pass: the main loop's, not the click's
        else:
            self.refresh(force=True)

    def set_folds(self, params):
        """The card list's sections the maintainer opened or closed, kept per desk (the page
        frame has no storage of its own). Changes only what the page shows."""
        f = self.store.data.get("listFolds")
        f = dict(f) if isinstance(f, dict) else {}
        for g, v in (params.get("folded") or {}).items():
            if g in FOLD_GROUPS and isinstance(v, bool):
                f[g] = v
        self.store.data["listFolds"] = f
        self.save()
        self.push()

    # state push ---------------------------------------------------------------------
    def push(self):
        self.rev += 1
        cutoff = time.time() - 120
        self.msgs = {k: v for k, v in self.msgs.items() if v[1] > cutoff}
        data = self.store.data
        o = data["orch"]
        ctx = {"rev": self.rev, "repos": self.watched(),
               "paused": self.paused(), "noProjects": self.no_projects, "setup": self.setting_up(),
               # the list leaves out the author on the maintainer's own items
               "maintainer": self.cfg["maintainer"] or None,
               "folds": self.store.data.get("listFolds") if isinstance(self.store.data.get("listFolds"), dict) else {},
               "msgs": {k: v[0] for k, v in self.msgs.items()},
               # when each was written: a refusal repeated word for word still answers the new click
               "msgAt": {k: round(v[1], 3) for k, v in self.msgs.items()}}
        extra = {"orch": self.orch.public(), "skips": o["view"]["skips"], "sessions": self.desk_sessions()}
        if data.get("focus") == "instructions":
            # only while the page shows them: the text can be 32 KB of the 64 KiB payload
            hist = data.get("rulesHistory") or []
            extra["instructions"] = {"text": self.instructions(), "custom": bool(data.get("instructions")),
                                     "history": rules.listing(hist)}
            v = rules.find(hist, data.get("focusVersion"))
            if v:
                extra["instructions"]["version"] = {"id": v["id"], "diff": rules.clip_diff(v["diff"])}
        cards = {k: self.page_card(c) for k, c in data["cards"].items()}
        status = dict(data.get("status") or {})
        status["disk"] = self.disk()
        if not self.paused() and self.last_refresh:
            nxt = self.last_refresh + self.refresh_minutes * 60
            status["nextPass"] = iso(datetime.fromtimestamp(max(nxt, self.quota_reset or 0), timezone.utc))
        m = self.media.get(data.get("focus"))
        payload = build({**data, "cards": cards, "status": status}, data.get("focus"), ctx=ctx, view=o["view"], extra=extra,
                        recent=data.get("recent") or (), media=m and {"key": data["focus"], "items": m["items"]})
        self.send_state("page", PAGE_ID, payload)
        self.push_slots()

    def again_of(self, c):
        """What the desk is doing about a card whose draft can't be used as is (new commits, no
        draft): a new review running, held up by the pause, asked for by the maintainer, or
        waiting on the orchestrator."""
        if c.get("kind") not in ("pr", "stale", "issue") or c.get("state") in ("done", "closed"):
            return None
        if not (c.get("headMoved") or c.get("noDraft")):
            return None
        data = self.store.data
        kind, repo, n = ("issue" if c["kind"] == "issue" else "pr"), c.get("repo") or "", str(c.get("num"))
        same = lambda i: (i.get("repo") or "") == repo and i.get("kind") == kind and str(i.get("num")) == n
        running = [w for w in data["workers"].values() if same(w) and w["state"] in ACTIVE
                   and w["session"] != c.get("session")]
        if running:
            w = max(running, key=lambda w: w.get("created") or "")
            return {"state": "running", "session": w["session"], "head7": (w.get("head") or "")[:7],
                    "since": w.get("created")}
        if self.paused():
            return {"state": "paused"}
        if c.get("reviewAgain"):
            return {"state": "asked", "since": c["reviewAgain"]}
        return {"state": "waiting"}


    def page_card(self, c):
        """A card as the page gets it: what the desk does about a draft that can't be used, and
        a closed session's record without its kept session record."""
        extra = {}
        if (a := self.again_of(c)):
            extra["again"] = a
        if c.get("closed"):
            extra["closed"] = {k: v for k, v in c["closed"].items() if k != "worker"}
        return {**c, **extra} if extra else c

    def push_slots(self):
        """The home pane, sent when it changes."""
        data = self.store.data
        for slot, sid, payload in build_slots(data["cards"], data["orch"]["view"], self.orch.public(),
                                              paused=self.paused(), no_projects=self.no_projects,
                                              setup=self.setting_up()):
            if self.slot_sent.get((slot, sid)) == payload or self.outbox.get((slot, sid)) == payload:
                continue
            self.send_state(slot, sid, payload)

    def section(self, key):
        return section_of(self.store.cards.get(key) or {}, self.store.data["orch"]["view"]["cards"].get(key))

    def msg(self, key, text):
        self.msgs[key or "_"] = (text, time.time())

    # periodic work ------------------------------------------------------------------------
    def tick(self):
        if not self.paused() and (time.time() - self.last_refresh >= self.refresh_minutes * 60
                                  or (self.quota_reset and time.time() >= self.quota_reset + 5)):
            self.refresh(force=True)
            return
        # aoe sends no status event for a turn too short for its poll to see Running
        if time.time() - self.last_sync >= (15 if self.orch.held() else 120):
            self.sync_sessions()
        self.watch_results()
        self.orch.ensure()
        self.orch.nudge()
        self.save()
        self.push()

    def sync_sessions(self):
        """Catch missed status events, take back revived sessions, and forget sessions that are
        gone."""
        self.last_sync = time.time()
        try:
            sessions = (self.call("sessions.list", {}) or {}).get("sessions", [])  # trashed rows too
        except HostError as e:
            log(f"sessions.list: {e}")
            return
        data, o = self.store.data, self.store.data["orch"]
        workers = data["workers"]
        # only sessions tracked when the host listed can be "gone" from the listing
        listed_then = {"session": o["session"], "old": set(o["old"]), "workers": set(workers)}
        for s in sessions:
            sid = s.get("id")
            if s.get("trashed"):
                continue
            if sid in workers and s.get("status"):
                self.review_status(sid, s["status"], s)
            if sid and sid == o["session"] and s.get("status"):
                self.orch.on_status(s["status"])
        listed = {s.get("id"): s for s in sessions if not s.get("trashed")}
        for c in list(self.store.cards.values()):
            r = c.get("closed") or {}
            if r.get("revive") == "asked" and r.get("session") in listed:
                self.restore_card(c, listed[r["session"]])
        self.forget_gone(sessions, listed_then)

    def forget_gone(self, sessions, listed_then):
        """Sessions gone from the listing (deleted, or trashed: the listing excludes those, and a
        row still marked trashed counts as gone too) leave the workers, the cards and the
        orchestrator's lists. listed_then: what the desk tracked when the host listed."""
        data, o = self.store.data, self.store.data["orch"]
        workers = data["workers"]
        # archived and snoozed sessions are parked: they never count toward the session cap
        self.parked = {s.get("id"): [f for f in ("archived", "snoozed") if s.get(f)] for s in sessions
                       if s.get("archived") or s.get("snoozed")}
        live = {s.get("id") for s in sessions if not s.get("trashed")}
        in_trash = {s.get("id") for s in sessions if s.get("trashed")}
        for sid in [sid for sid in workers if sid not in live and sid in listed_then["workers"]]:
            self.gone(sid, "in aoe's trash" if sid in in_trash else "missing from sessions.list",
                      trashed=sid in in_trash)
        # a trashed review session the listing no longer has was purged: it stops counting
        trash = data.setdefault("trashed", {})
        for sid in [sid for sid in trash if sid not in in_trash and sid not in live]:
            del trash[sid]
            self.drop_media(sid)
        # a card can outlive its session's record (a lifecycle event the host never sent): a session
        # neither listed nor tracked is gone
        for c in self.store.cards.values():
            if c.get("session") and c["session"] not in live and c["session"] not in workers:
                self.session_gone_from_card(c, "missing from sessions.list")
        if o["session"] and o["session"] not in live and o["session"] == listed_then["session"]:
            self.orch.gone("missing from sessions.list")
        o["old"] = [sid for sid in o["old"] if sid in live or sid not in listed_then["old"]]

    def forget_gone_at_start(self):
        """At startup, before the first read: sessions removed while no worker listened (the
        plugin disabled or restarted; lifecycle events are never replayed) leave the cards and
        workers now, not after the read, which can take minutes on a first read."""
        try:
            sessions = (self.call("sessions.list", {}) or {}).get("sessions", [])  # trashed rows too
        except HostError as e:
            log(f"sessions.list: {e}")
            return
        o = self.store.data["orch"]
        self.forget_gone(sessions, {"session": o["session"], "old": set(o["old"]),
                                    "workers": set(self.store.data["workers"])})
        row = next((s for s in sessions if o["session"] and s.get("id") == o["session"] and not s.get("trashed")), None)
        if row and row.get("status"):
            self.orch.on_status(row["status"])

    def gone(self, sid, how, trashed=False):
        """A session left aoe's listing, or its trash. A trashed review session is kept in
        data["trashed"] until it is purged: its container and volumes still hold the disk, so it
        counts toward the session cap and desk.state lists it to purge."""
        w = self.store.data["workers"].pop(sid, None)
        trash = self.store.data.setdefault("trashed", {})
        if not trashed and (w or sid in trash):
            self.drop_media(sid)
        if trashed and w:
            trash[sid] = {"at": iso(now()), "repo": w.get("repo"), "kind": w.get("kind"), "num": w.get("num"),
                          "title": w.get("sessionTitle") or w.get("title") or ""}
            self.orch.event({"type": "purge", "session": sid, "run": self.purge_cmd(sid),
                             "why": "in aoe's trash, its container still holds the disk"}, wake=False)
        elif not trashed:
            trash.pop(sid, None)
        for c in list(self.store.cards.values()):
            if c.get("session") == sid:
                self.session_gone_from_card(c, how, w)

    @staticmethod
    def usable(c):
        """The card holds a draft that can still be posted (a review session's carded result)."""
        return not (c.get("noDraft") or c.get("headMoved"))

    def drop_media(self, sid):
        """A review session's media files (its brief's media/, moved there at attach) go with
        the session: aoe's purge leaves the artifact folder. The brief and results stay; they
        are small."""
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid or ""):
            shutil.rmtree(self.aoe_dir / "artifacts" / sid / "media", ignore_errors=True)

    def session_gone_from_card(self, c, how, w=None):
        """Its review session was removed (trashed or deleted in aoe, or forgotten). A card never
        moves for that: a card with a usable draft stays as it is, since the draft and everything
        a click needs are on the card (the orchestrator removes finished sessions). One whose
        draft can't be used (a new review whose session went before it wrote one) stays where it
        is too, marked, with Review again. A card waiting on its session's answer to a Send back
        comes back to Needs you, as nothing will answer. A decided card stays as it is."""
        sid = c.pop("session", None)
        if c.get("state") in ("done", "decided", "working", "closed") or c.get("key") in self.deciding:
            return
        st = c.get("state") or "open"
        if st == "with_reviewer":
            c.update({"state": "open", "decision": None, "pinned": True,
                      "result": "Its review session closed before it answered your note; the draft stands. Send it "
                                "back again or review it again."})
        if not self.usable(c):
            c["sessionClosed"] = {"at": iso(now()), "session": sid, "how": clip(how, 200)}
            log(f"review session {sid} of {c.get('key')} is gone ({how}) before it wrote a usable draft; the card "
                "stays, marked, for a new review")
        else:
            log(f"review session {sid} of {c.get('key')} is gone ({how}); its draft is on the card, which stays")
        c["updatedAt"] = stamp()
        self.orch.event({"type": "session_closed", "key": c.get("key"), "session": sid, "why": clip(how, 200),
                         "draft": "on the card" if self.usable(c) else "none usable: start a new review if it still "
                                                                            "matters"}, wake=False)

    def session_row(self, sid):
        """sessions.list's row for sid, trashed included; {} when the host no longer has it
        (purged), None when the host cannot say."""
        try:
            rows = (self.call("sessions.list", {}) or {}).get("sessions") or []
        except HostError as e:
            log(f"sessions.list: {e}")
            return None
        return next((x for x in rows if isinstance(x, dict) and x.get("id") == sid), {})

    def revive(self, c, by):
        """Bring a closed card's session back: restored already (listed, not trashed), the card
        returns; trashed, only the aoe CLI can restore it (no plugin or page API does), so the
        maintainer's click asks the orchestrator to run it and the card returns when the session
        is listed again; purged, a new review replaces it."""
        r = c.get("closed") or {}
        sid = r.get("session")
        if self.usable(c) and r.get("was") != "with_reviewer":
            # closed by an earlier version although its draft was carded: the draft is all a click
            # needs, so the card comes back at once without its session
            self.reopen(c, by)
            return {"ok": True, "state": c.get("state"), "card": c["key"], "note": "back without its session"}
        row = self.session_row(sid) if sid else {}
        cmd = f"aoe {self.pflag()}session restore {sid}"
        if row is None:
            return {"ok": False, "error": "aoe did not list its sessions; try again"}
        if not row:
            self.renew(c, "Its review session was permanently deleted")
            return {"ok": False, "state": "purged", "error": "the session was permanently deleted; a new review is asked for"}
        if row.get("trashed"):
            if by == "maintainer":
                r["revive"] = "asked"
                c["updatedAt"] = stamp()
                self.orch.event({"type": "revive", "key": c["key"], "session": sid, "run": cmd,
                                 "then": "the desk takes the session back when aoe lists it again"})
            return {"ok": False, "state": "trashed", "error": f"the session is in aoe's trash: run {cmd}, then revive again",
                    "run": cmd}
        self.restore_card(c, row)
        return {"ok": True, "state": c.get("state"), "session": sid, "card": c["key"]}

    def reopen(self, c, by):
        r = c.pop("closed", None) or {}
        c.update({"state": "failed" if r.get("was") == "failed" else "open", "updatedAt": stamp()})
        if r.get("was") == "set_aside":
            c["decision"] = None
        if by == "maintainer":
            c["pinned"] = True  # the maintainer's Bring back
        log(f"{c['key']}: back without its review session {r.get('session')}; its draft is on the card")
        self.orch.event({"type": "revived", "key": c["key"], "session": None, "note": "back without its session"},
                        wake=False)

    def renew(self, c, why):
        """A closed card whose session can't come back: the orchestrator starts a new review."""
        c.pop("closed", None)
        c.update({"state": "failed", "noDraft": True, "result": f"{why}; a new review replaces this draft.",
                  "updatedAt": stamp()})
        self.ask_review(c, why.lower())

    def restore_card(self, c, row=None):
        r = c.pop("closed", None) or {}
        self.msgs.pop(c["key"], None)  # "asked the orchestrator to restore it" is done now
        sid = r.get("session")
        w = r.get("worker")
        if sid and sid not in self.store.data["workers"]:
            if not w:
                item = {"repo": c.get("repo"), "kind": "issue" if c.get("kind") == "issue" else "pr", "num": c.get("num"),
                        "title": c.get("title") or "", "author": c.get("author") or "", "url": c.get("url") or "",
                        "head": c.get("head")}
                w = self.worker_record(item, sid, (row or {}).get("title") or "")
            w.update({"card": c["key"], "state": "carded"})
            self.store.data["workers"][sid] = w
        c.update({"state": "failed" if r.get("was") == "failed" else "open", "session": sid, "updatedAt": stamp()})
        if r.get("was") in ("with_reviewer", "set_aside"):
            c["decision"] = None
        if r.get("revive"):
            c["pinned"] = True  # the maintainer's Bring back
        log(f"{c['key']}: its review session {sid} is back; the card returns")
        self.orch.event({"type": "revived", "key": c["key"], "session": sid}, wake=False)
        if c.get("kind") in ("pr", "stale", "issue") and c.get("repo"):
            try:
                self.read_one(c["repo"], "issue" if c["kind"] == "issue" else "pr", c["num"])  # the usual head check
            except LookupFailed as e:
                log(f"{c['key']}: {e}")

    def pflag(self):
        return f"-p {self.cfg['profile']} " if self.cfg.get("profile") else ""

    def on_lifecycle(self, params):
        sid = params.get("session_id")
        kind = params.get("kind")
        if kind in ("archived", "unarchived"):
            flags = [f for f in self.parked.get(sid, []) if f != "archived"] + (["archived"] if kind == "archived" else [])
            if flags:
                self.parked[sid] = flags
            else:
                self.parked.pop(sid, None)
            return
        if kind == "restored":
            self.store.data.setdefault("trashed", {}).pop(sid, None)
            c = next((c for c in self.store.cards.values() if (c.get("closed") or {}).get("session") == sid), None)
            if c:
                self.restore_card(c, params.get("summary"))
                self.save()
                self.push()
            return
        if kind not in ("deleted", "trashed"):
            return
        o = self.store.data["orch"]
        self.gone(sid, f"session.lifecycle.changed {kind} at {params.get('at') or '?'}", trashed=kind == "trashed")
        o["old"] = [x for x in o["old"] if x != sid]
        if sid == o["session"]:
            self.orch.gone(f"session {kind}")
        self.save()
        self.push()

    # refresh --------------------------------------------------------------------------
    def refresh(self, force):
        if self.paused():
            return  # paused: no GitHub read and no orchestrator message; Resume catches up
        if not force and time.time() - self.last_refresh < 60:
            return  # never more often than once a minute
        self.last_refresh, self.quota_reset = time.time(), 0.0
        data = self.store.data
        self.gh.floor = QUOTA_FLOOR  # this read never takes the account's last requests
        try:
            self.identify()
            self.list_projects()
            self.projects_read = True
            self.orch.ensure()  # its create runs beside the read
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
            unread = [r for r in self.watched() if r not in self.read_repos]
            self.orch.note(f"The desk's GitHub reads stopped for the quota until {st['github']['resetAt']}"
                           + (f"; {', '.join(unread)} keep their last facts." if unread else "."))
        if errors:
            summary = "GitHub read failed: " + "; ".join(f"{e['repo']}: {e['reason']}" for e in errors)
            self.orch.note(clip(summary, 500))
        self.sync_sessions()
        self.apply_cards(self.facts)
        if not self.quota_hold() and not self.setting_up():
            self.orch.refresh()
        data["status"]["lastPass"] = iso(now())
        self.save()
        self.push()

    def read_github(self):
        """One pass per watched repo. A repo whose read fails keeps its last facts and is
        reported (one short reason each); a rate limit, or the quota floor, stops the pass and
        every repo not yet read keeps its last facts. Returns (errors, RateLimited or None)."""
        data = self.store.data
        errors, self.read_repos, limited, used = [], set(), None, set()
        watch = self.watched()
        st = data["status"]
        st["reading"] = {"since": iso(now()), "repos": len(watch), "done": 0, "requests": 0}
        base = self.gh.stats["requests"] + self.gh.stats.get("graphql", 0)
        self.gh.progress = lambda: self.read_progress(base)
        self.push()
        try:
            for i, repo in enumerate(watch):
                on = (data.get("factCards") or {}).get(repo.lower()) or {}
                f = Facts(self.gh, self.cfg.for_repo(repo), cache=self.cache,
                          ci_cards=on.get("ci", True), pinned=self.pinned(repo))
                # a repo the desk has no facts for shows its listing while the rest is read
                listed = None if repo in self.by_repo else (lambda part, repo=repo: self.read_step(repo, part))
                try:
                    self.by_repo[repo] = f.run(on_listed=listed)
                    self.read_repos.add(repo)
                except RateLimited as e:
                    limited = e
                    break
                except Exception as e:  # never half-applied: this repo's cards stay as they were
                    errors.append({"repo": repo, "reason": short_reason(e),
                                   "detail": clip(getattr(e, "detail", None) or str(e), 1000)})
                finally:
                    used |= f.used
                st["reading"]["done"] = i + 1
                if i + 1 < len(watch):
                    self.read_step()
        finally:
            self.gh.progress = None
            st["reading"] = None
        self.by_repo = {r: f for r, f in self.by_repo.items() if r in watch}
        self.facts = merge_facts(self.by_repo.values())
        if self.read_repos and not limited and not errors:
            # a full pass: keep only what open items use, here and in the kept answers
            for k in [k for k in self.cache if k not in used]:
                del self.cache[k]
            self.gh.etags = type(self.gh.etags)((p, v) for p, v in self.gh.etags.items() if self.open_path(p))
            self.clear_quota_notes()
        return errors, limited

    def read_step(self, repo=None, listed=None):
        """Mid-read: after a repo is read, or a first read's listing (listed), what is known so
        far reaches the page; a repo not read yet keeps its last facts and its cards."""
        if listed is not None:
            self.by_repo[repo] = listed
        watch = self.watched()
        self.facts = merge_facts(f for r, f in self.by_repo.items() if r in watch)
        self.apply_cards(self.facts)
        self.save()
        self.push()

    def read_progress(self, base):
        """After each GitHub request of a read: its count, on the page every 2 s."""
        r = self.store.data["status"].get("reading")
        if not r:
            return
        r["requests"] = self.gh.stats["requests"] + self.gh.stats.get("graphql", 0) - base
        if time.monotonic() - self.progress_at >= 2:
            self.progress_at = time.monotonic()
            self.push()

    def pinned(self, repo):
        """Numbers of the repo's items that get full facts whatever their age: a live card (not
        decided), a running review session, or one the orchestrator put in its Needs you order.
        Decided cards and finished sessions do not count: a store keeps every session record it
        ever made, and pinning those gave a first read full facts, commits and check runs for
        PRs untouched for months."""
        mine = lambda x: (x.get("repo") or "").lower() == repo.lower()
        out = {str(c.get("num")) for c in self.store.cards.values() if mine(c) and c.get("state") != "done"}
        out |= {str(w.get("num")) for w in self.store.data["workers"].values() if mine(w) and w.get("state") in ACTIVE}
        for key in self.store.data["orch"]["view"].get("order") or []:
            m = re.match(r"^(.+)#[msi]?(\d+)$", str(key))
            if m and m.group(1).lower() == repo.lower():
                out.add(m.group(2))
        return {int(n) for n in out if n.isdigit()}

    def open_path(self, path):
        """A kept answer still worth keeping: not about one PR, issue or head, or about an open one."""
        m = ITEM_PATH.match(path)
        if m:
            return f"{m.group(1)}#{m.group(2)}" in self.facts["open_prs"] or f"{m.group(1)}#{m.group(2)}" in self.facts["open_issues"]
        h = HEAD_PATH.search(path)
        return not h or h.group(1) in {p["head"]["sha"] for p in self.facts["open_prs"].values()}

    def quota_hold(self):
        """True while the desk's reads are stopped for GitHub's quota."""
        return bool(self.quota_reset) and time.time() < self.quota_reset

    def clear_quota_notes(self):
        """Card notes the orchestrator wrote about GitHub's quota go once reads work again, so
        the card shows its next note about the card itself."""
        for key, v in self.store.data["orch"]["view"]["cards"].items():
            if v.get("note") and QUOTA_NOTE.search(v["note"]):
                log(f"{key}: dropped the note {v['note']!r}: GitHub reads work again")
                v["note"] = ""

    # the kept GitHub answers ------------------------------------------------------------
    def cache_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(self.store.path)), CACHE_FILE)

    def load_cache(self):
        """ETags, facts and permissions from the last run, so a restart is not a full read."""
        try:
            with open(self.cache_path()) as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict) or d.get("v") != 1:
            return
        self.gh.load_etags(d.get("etags"))
        self.cache.update(d.get("facts") or {})
        self.perms.update({r: tuple(v) for r, v in (d.get("perms") or {}).items() if isinstance(v, list) and len(v) == 2})

    def save_cache(self):
        etags = self.gh.dump_etags()
        out = {"v": 1, "facts": self.cache, "perms": self.perms, "etags": etags}
        text = json.dumps(out, separators=(",", ":"))
        while len(text) > CACHE_BYTES and out["etags"]:
            out["etags"] = out["etags"][len(out["etags"]) // 2 + 1:]  # the older half goes first
            text = json.dumps(out, separators=(",", ":"))
        if len(text) > CACHE_BYTES:
            return  # the facts alone are too big to keep: the next start reads afresh
        tmp = self.cache_path() + ".tmp"
        try:
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, self.cache_path())
        except OSError as e:
            log(f"saving {CACHE_FILE}: {e}")

    def apply_cards(self, facts):
        """Fork CI cards from facts; drop cards of closed items and old decided ones; mark PR
        cards whose head moved (the click would be refused) and drop merge cards whose head moved
        (the orchestrator writes a new one if the PR is still ready)."""
        cards = self.store.cards
        open_prs, open_issues = facts["open_prs"], facts["open_issues"]
        self.name_cards(open_prs, open_issues)
        computed = dict(facts["ci"])
        read = self.read_repos
        # a review or stale card shows CI at its PR's head, from the facts
        ci_at = {(p["repo"], str(p["num"])): p for p in facts.get("prs") or [] if p.get("ci")}
        facts_at = {(p["repo"], str(p["num"])): p for p in facts.get("prs") or []}
        for c in cards.values():
            p = ci_at.get((c.get("repo"), str(c.get("num"))))
            if c.get("kind") in ("pr", "stale") and p and p.get("head") == c.get("head7"):  # CI at the card's head
                c["checks"] = {k: p["ci"].get(k) for k in ("state", "failing", "pending")}
            if c.get("kind") in ("pr", "stale") and c.get("repo") in read:
                w = wait_on(facts_at.get((c.get("repo"), str(c.get("num")))), self.cfg["maintainer"])
                if w:
                    c["waitOn"] = w
                else:
                    c.pop("waitOn", None)
        for key in [k for k, c in cards.items() if c.get("kind") == "ci" and c.get("repo") in read]:
            if key not in computed and cards[key].get("state") not in ("decided", "working", "done") and key not in self.deciding:
                del cards[key]
        for key, new in computed.items():
            old = cards.get(key)
            if (old and old.get("state") in ("decided", "working")) or key in self.deciding:
                continue
            if old and old.get("state") == "done" and old.get("head") == new.get("head") and new.get("kind") != "ci":
                continue
            if old and self.same(old, new):
                continue
            new.update({"key": key, "state": "open", "updatedAt": stamp()})
            cards[key] = new
        for key, c in list(cards.items()):
            kind, repo = c.get("kind"), c.get("repo") or ""
            n = f"{repo}#{c.get('num')}"
            if c.get("state") in ("decided", "working") or key in self.deciding:
                continue  # the orchestrator's re-check and the guarded commands see a move or a close
            if c.get("state") == "done" and kind == "ci":
                if c.get("doneAt") and (now() - ts(c["doneAt"])).total_seconds() > DAY:
                    del cards[key]  # a repository's CI card has no item to close
            elif c.get("state") == "done":
                # the record of what was decided at which head: kept while the item is open
                if repo in read:
                    self.done_item(key, c, open_prs if kind != "issue" else open_issues, n)
            elif repo not in read:
                continue  # not watched (a card it started or wrote there), or this pass could not read it
            elif kind in ("pr", "stale", "merge") and n not in open_prs:
                del cards[key]
            elif kind == "issue" and n not in open_issues:
                del cards[key]
            elif kind == "merge" and c.get("state") in ("open", "set_aside", "failed") \
                    and (open_prs.get(n) or {}).get("head", {}).get("sha") not in (None, c.get("head")):
                live = open_prs[n]["head"]["sha"]
                del cards[key]
                self.orch.event({"type": "head_moved", "key": key, "head": live[:7],
                                 "note": "its merge card is gone; write a new one with desk.card.put kind merge "
                                         "if it is still ready and the instructions want it"}, wake=False)
            elif kind in ("pr", "stale") and c.get("state") in ("open", "set_aside", "failed"):
                if c.get("offer") and (open_prs.get(n) or {}).get("head", {}).get("sha") not in (None, c.get("head")):
                    c.pop("offer", None)  # Approve and queue was offered at the old head
                live = (open_prs.get(n) or {}).get("head", {}).get("sha")
                if live and live != c.get("head") and (not c.get("headMoved") or c.get("movedTo") != live[:7]):
                    self.moved(c, live)
        view = self.store.data["orch"]["view"]
        reads = {r.lower() for r in read}
        open_items = {k.lower() for k in open_prs} | {f"i:{k.lower()}" for k in open_issues}

        def still(s):
            k = f"{s.get('repo')}#{s.get('num')}".lower()
            return (str(s.get("repo") or "").lower() not in reads
                    or (f"i:{k}" if s.get("kind") == "issue" else k) in open_items)
        view["skips"] = [s for s in view.get("skips") or [] if still(s)]  # a merged or closed item's skip goes
        for c in cards.values():
            if c.get("kind") in ("pr", "stale") and c.get("repo") in read:
                stack = stack_of(open_prs, c["repo"], c.get("num"))
                if stack:
                    c["stack"] = stack
                else:
                    c.pop("stack", None)

    def done_item(self, key, c, open_now, n, closed_at=None):
        """A done card's item, read now: while it is open the card stays; once it is merged or
        closed the card goes DONE_KEEP after that."""
        if n in open_now:
            c.pop("itemClosedAt", None)  # reopened
            return
        c.setdefault("itemClosedAt", closed_at or iso(now()))
        if (now() - ts(c["itemClosedAt"])).total_seconds() > DONE_KEEP:
            self.forget(key)

    def forget(self, key):
        """A card gone, with its place in the orchestrator's view and its review session's binding."""
        self.store.cards.pop(key, None)
        o = self.store.data["orch"]
        o["view"]["cards"].pop(key, None)
        o["view"]["order"] = [k for k in o["view"]["order"] if k != key]
        for ws in self.store.data["workers"].values():
            if ws.get("card") == key:
                ws["card"] = None

    def moved(self, c, live, result=None):
        """The PR has new commits (or the issue a new comment): the draft can't post. The card waits
        in In progress for a new review unless the orchestrator places it again."""
        c.update({"state": "failed", "headMoved": True, "updatedAt": stamp(),
                  "result": result or moved_text(c.get("head") or "", live), **({"movedTo": live[:7]} if live else {})})
        for k in ("back", "pinned", "setAsideAt"):
            c.pop(k, None)
        v = self.store.data["orch"]["view"]["cards"].get(c.get("key")) or {}
        if v.get("section") in ("needs_you", "waiting"):
            del v["section"]

    @staticmethod
    def same(a, b):
        if a.get("kind") == "ci":
            ha = sorted((i["num"], i["head"]) for i in a.get("items") or [])
            hb = sorted((i["num"], i["head"]) for i in b.get("items") or [])
            return ha == hb
        return a.get("head") == b.get("head")

    # the orchestrator's view of the desk ---------------------------------------------------
    def desk_sessions(self):
        """Every desk session that still exists: review sessions and the orchestrator(s)."""
        data, o = self.store.data, self.store.data["orch"]
        out = []
        for sid, w in data["workers"].items():
            key = w.get("card")
            state = w["state"]
            out.append({"id": sid, "title": w.get("sessionTitle"), "repo": w.get("repo"), "kind": w["kind"],
                        "num": int(w["num"]), "item": w.get("title") or "", "author": w.get("author") or "",
                        "since": w.get("created"), "state": state, "card": key, "role": "review",
                        **({"awaitingRemoval": True} if w["state"] == "replaced" else {})})
        if o["session"]:
            out.append({"id": o["session"], "title": o.get("title") or "Orchestrator",
                        "state": "running" if o["status"] == "thinking" else "idle", "role": "orchestrator"})
        for sid in o["old"]:
            out.append({"id": sid, "title": "Earlier orchestrator session", "state": "idle",
                        "role": "orchestrator", "retired": True, "awaitingRemoval": True})
        for x in out:
            for f in self.parked.get(x["id"], []):
                x[f] = True
        return out

    def counted_sessions(self):
        """Desk sessions toward the cap. A review session counts until it is purged: finished,
        replaced and trashed ones hold their container's disk. Archived and snoozed ones do not
        count (the desk instructions say so), nor earlier orchestrator sessions waiting for
        removal (no container)."""
        n = sum(1 for x in self.desk_sessions() if not (x.get("archived") or x.get("snoozed"))
                and not (x["role"] == "orchestrator" and x.get("awaitingRemoval")))
        return n + len(self.store.data.get("trashed") or {})

    def session_cap(self):
        """The desk instructions' "at most N desk sessions", or None when they name none."""
        m = SESSION_CAP.search(self.instructions())
        return int(m.group(1)) if m else None

    def purge_cmd(self, sid):
        return f"aoe {self.pflag()}remove --purge {sid}"

    def to_purge(self):
        """Trashed desk review sessions, still holding their disk, for the orchestrator to purge."""
        return [{"id": sid, "repo": t.get("repo"), "num": t.get("num"), "since": t.get("at"), "run": self.purge_cmd(sid)}
                for sid, t in (self.store.data.get("trashed") or {}).items()]

    def disk_free_gb(self):
        """Free GB on the volume of aoe's data folder (where its sessions and containers live), or
        None when it can't be read."""
        p = self.aoe_dir
        while not p.exists() and p != p.parent:
            p = p.parent
        try:
            st = os.statvfs(p)
        except OSError as e:
            log(f"statvfs {p}: {e}")
            return None
        return st.f_bavail * st.f_frsize / 1e9

    def disk(self):
        free = self.disk_free_gb()
        if free is None:
            return None
        return {"freeGB": int(free), "floorGB": int(DISK_FLOOR_GB), "low": free < DISK_FLOOR_GB}

    @staticmethod
    def card_sig(c):
        """What a card body is about: its body is outdated once this changes."""
        checks = c.get("checks") or {}
        return json.dumps([c.get("head"), c.get("state"), c.get("verdict"), c.get("rec"), c.get("draftFor"),
                           checks.get("state"), sorted(checks.get("failing") or []),
                           [(i.get("num"), i.get("head7")) for i in c.get("items") or []]])

    # review sessions -------------------------------------------------------------------
    def item(self, repo, kind, num, focus="", raw=None):
        src = (self.facts.get("open_prs") if kind == "pr" else self.facts.get("open_issues")) or {}
        x = raw or src.get(f"{repo}#{num}") or {}
        head = (x.get("head") or {}).get("sha", "")
        old = self.store.cards.get(card_key(repo, kind, num)) or {}
        title = x.get("title") or ("" if untitled(old) else old.get("title")) or f"#{num}"
        return {"repo": repo, "kind": kind, "num": int(num), "title": title, "author": login(x) or old.get("author") or "",
                "url": x.get("html_url") or f"https://github.com/{repo}/{'pull' if kind == 'pr' else 'issues'}/{num}",
                "head": head, "focus": focus, "created": x.get("created_at")}


    def name_cards(self, open_prs, open_issues):
        """Cards and review sessions made while the facts lacked their item get its title and
        author from the facts once they have them."""
        for x in [*self.store.cards.values(), *self.store.data["workers"].values()]:
            if x.get("kind") not in ("pr", "stale", "issue") or not (untitled(x) or not x.get("author")):
                continue
            src = open_issues if x["kind"] == "issue" else open_prs
            f = src.get(f"{x.get('repo') or ''}#{x.get('num')}")
            if not f:
                continue
            if untitled(x) and f.get("title"):
                x["title"] = f["title"]
            if not x.get("author") and login(f):
                x["author"] = login(f)

    def draft_title(self, i):
        """A review session's title, with what tells it apart first, since aoe's sidebar cuts it
        at about 24 characters: "widgets#317 Fix the upload retry", or "#317 ..." with one
        repository watched. No head: the desk knows its sessions by id, from the attach."""
        short = short_repo(i.get("repo") or "", self.watched())
        t = " ".join(str(i.get("title") or "").split())
        head = f"{short}#{i['num']}"
        return clip(f"{head} {t}" if t and not re.fullmatch(r"#\d+", t) else head, 80)


    def start_one(self, st):
        """What starting a review of one PR or issue takes: the orchestrator runs it from its
        shell. {ok, state: "plan", title, project, brief, run, attach}, or
        {ok, state: "running", session} when an attached session already reviews the item at
        its head (unless st["replace"]), or {ok: False, error}. An item the facts lack is read
        from GitHub now."""
        repo, kind, n = str(st.get("repo") or ""), st.get("kind"), st.get("num")
        if self.paused():
            return {"ok": False, "error": "the desk is paused; the maintainer resumes it"}
        disk = self.disk()
        if disk and disk["low"]:
            purge = self.to_purge()
            return {"ok": False, "error": f"disk low: {disk['freeGB']} GB free", "disk": disk,
                    "note": f"no new review below {disk['floorGB']} GB free; purge finished review sessions "
                            "(aoe remove --purge) to make room" + (f": {len(purge)} in aoe's trash" if purge else ""),
                    **({"purge": purge} if purge else {})}
        cap, counted = self.session_cap(), self.counted_sessions()
        if cap is not None and counted >= cap:
            return {"ok": False, "error": f"session limit: {counted} desk sessions count toward the cap of {cap}",
                    "note": "a review session counts until it is purged; purge finished, replaced or trashed ones "
                            "(desk.state sessions and purge) before starting more",
                    **({"purge": self.to_purge()} if self.to_purge() else {})}
        try:
            raw = self.lookup(repo, kind, n)
        except LookupFailed as e:
            return {"ok": False, "error": str(e)}
        i = self.item(repo, kind, int(n), st.get("focus") or "", raw)
        key = card_key(i["repo"], i["kind"], i["num"])
        running = [w for w in self.store.data["workers"].values() if w.get("repo") == i["repo"]
                   and w["kind"] == i["kind"] and int(w["num"]) == i["num"] and w["state"] in ACTIVE
                   and (w.get("head") or "") == i["head"]]
        if running and not st.get("replace"):
            w = max(running, key=lambda w: w.get("created") or "")
            return {"ok": True, "state": "running", "session": w["session"], "head": i["head"], "card": key,
                    "note": "an attached session reviews this item at this head; send replace: true for another"}
        project = st.get("project_path") or self.project_for(i["repo"])
        if not project:
            return {"ok": False, "error": f"no registered aoe project has {i['repo']} as its GitHub remote, and a "
                                          "review session needs a checkout: pass project_path, or register one "
                                          "with aoe project add"}
        slug = f"{i['repo'].split('/')[-1].lower()}-{i['kind']}-{i['num']}" + (f"-{i['head'][:7]}" if i["head"] else "")
        cfg = self.cfg.for_repo(i["repo"])
        # the maintainer's posting style: what the orchestrator passed, else the instructions' own section
        style = st.get("style") or style_of(self.cfg["desk_instructions"])
        brief = (pr_prompt if i["kind"] == "pr" else issue_prompt)(cfg, i["num"], i.get("focus"), slug, style)
        path = self.store.path.parent / "briefs" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        brief += media_section(self.review_media(i, path.parent / f"{slug}-media"))
        path.write_text(brief)
        title = self.draft_title(i)
        sandbox = st["sandbox"] if "sandbox" in st else self.cfg["worker_sandbox"]
        claude = [f"--permission-mode {st.get('mode') or self.cfg['review_mode']}",
                  *([f"--model {st['model']}"] if st.get("model") else [])]
        add = ["aoe", *(["-p", self.cfg["profile"]] if self.cfg.get("profile") else []), "add", project,
               "-t", title, "-g", self.cfg["worker_group"], "--terminal-view", "--tool", st.get("agent") or self.cfg["worker_agent"],
               *(["-s"] if sandbox else []), "--extra-args", " ".join(claude), "-l"]
        return {"ok": True, "state": "plan", "card": key, "head": i["head"], "title": title, "project": project,
                "brief": str(path), "run": [shlex.join(add)],
                "attach": {"session": "<id>", "repo": i["repo"], "kind": i["kind"], "num": i["num"], "brief": slug,
                           "sandbox": bool(sandbox)}}

    def review_media(self, i, folder):
        """The item's media, downloaded in full for its review session (moved into the
        session's artifact folder at attach). Brief folders left by plans never attached go
        after a day. Nothing when GitHub can't be read: the review goes on without them."""
        for old in folder.parent.glob("*-media"):
            try:
                if old.is_dir() and time.time() - old.stat().st_mtime > 86400:
                    shutil.rmtree(old, ignore_errors=True)
            except OSError:
                pass
        try:
            sources = self.media_sources(i["repo"], i["kind"], i["num"])
        except GhError as e:
            log(f"{i['repo']}#{i['num']}: no media for the review: {short_reason(e)}")
            return []
        if not any(f for f in media_collect(sources)):
            return []
        shutil.rmtree(folder, ignore_errors=True)
        with self.lock.released():
            return self.media_box.for_review(sources, str(folder), until=time.monotonic() + REVIEW_MEDIA_SECONDS)

    def lookup(self, repo, kind, n):
        """The open PR or issue as GitHub's REST answer: from the facts, else read now."""
        if not REPO_RE.match(repo) or kind not in ("pr", "issue"):
            raise LookupFailed("needs repo (owner/repo) and kind (pr or issue)")
        try:
            n = int(n)
        except (TypeError, ValueError):
            raise LookupFailed(f"num {n!r} is not a number") from None
        src = (self.facts.get("open_prs") if kind == "pr" else self.facts.get("open_issues")) or {}
        if f"{repo}#{n}" in src:
            return src[f"{repo}#{n}"]
        return self.read_one(repo, kind, n)

    def read_one(self, repo, kind, n):
        """Read one PR or issue from GitHub now and keep it in the facts, so its card, head check
        and title follow GitHub without waiting for the next read of the whole watched set."""
        try:
            raw = self.gh.get(f"repos/{repo}/{'pulls' if kind == 'pr' else 'issues'}/{n}") or {}
        except GhError as e:
            raise LookupFailed(f"GitHub could not read {repo} {kind} {n}: {short_reason(e)}") from e
        if not raw.get("number"):
            raise LookupFailed(f"GitHub has no {kind} {n} in {repo}")
        if kind == "issue" and raw.get("pull_request"):
            raise LookupFailed(f"{repo}#{n} is a pull request; start it with kind pr")
        open_key = "open_prs" if kind == "pr" else "open_issues"
        parts = [self.facts] + ([self.by_repo[repo]] if repo in self.by_repo else [])
        for f in parts:
            if raw.get("state") == "open":
                f.setdefault(open_key, {})[f"{repo}#{n}"] = raw
            else:
                f.setdefault(open_key, {}).pop(f"{repo}#{n}", None)
        self.item_changed(repo, kind, n, raw)
        if raw.get("state") != "open":
            raise LookupFailed(f"{repo} {kind} {n} is {raw.get('state') or 'not open'}")
        return raw

    def item_changed(self, repo, kind, n, raw):
        """One item read now: its cards follow it (a moved head, a close, a title)."""
        live = (raw.get("head") or {}).get("sha") if kind == "pr" else None
        for key, c in list(self.store.cards.items()):
            if c.get("repo") != repo or str(c.get("num")) != str(n) or key in self.deciding \
                    or c.get("state") in ("decided", "working"):
                continue
            if (c.get("kind") == "issue") != (kind == "issue"):
                continue
            if c.get("state") == "done":
                n_key = f"{repo}#{n}"
                self.done_item(key, c, {n_key} if raw.get("state") == "open" else set(), n_key,
                               closed_at=raw.get("merged_at") or raw.get("closed_at"))
                continue
            if raw.get("state") != "open":
                del self.store.cards[key]
                continue
            if untitled(c) and raw.get("title"):
                c["title"] = raw["title"]
            if live and c.get("kind") in ("pr", "stale") and c.get("state") in ("open", "set_aside", "failed") \
                    and c.get("head") and live != c["head"] and c.get("movedTo") != live[:7]:
                self.moved(c, live)
        if raw.get("state") != "open":  # its skip goes too
            v = self.store.data["orch"]["view"]
            v["skips"] = [s for s in v.get("skips") or [] if not (
                str(s.get("repo") or "").lower() == repo.lower() and str(s.get("num")) == str(n)
                and (s.get("kind") == "issue") == (kind == "issue"))]


    def worker_record(self, item, sid, title):
        return {"session": sid, "sessionTitle": title, "repo": item.get("repo") or "",
                "kind": item["kind"], "num": str(item["num"]), "title": item["title"], "author": item["author"],
                "url": item["url"], "head": item.get("head"), "created": iso(now()), "state": "running", "card": None}


    def results_written(self, w):
        """The mtime of a session's results file when it is new or rewritten since last told,
        else None. A written file is the signal a review is done: aoe's Idle alone is not, as
        it also reports Idle between a session's turns."""
        path = w.get("results")
        if not path:
            return None
        try:
            at = os.path.getmtime(path)
        except OSError:
            return None
        return at if at != w.get("resultsAt") else None

    def review_done(self, sid, w, at):
        w["resultsAt"] = at
        self.orch.event({k: v for k, v in {"type": "review_done", "session": sid, "repo": w.get("repo"), "kind": w["kind"],
                                           "num": int(w["num"]), "key": w.get("card"), "results": w.get("results")}.items()
                         if v is not None})

    def watch_results(self):
        """Each tick: a review session that wrote its results file is done; the orchestrator
        hears it with the next batch."""
        changed = False
        for sid, w in list(self.store.data["workers"].items()):
            if w.get("state") in ("running", "carded"):
                at = self.results_written(w)
                if at is not None:
                    self.review_done(sid, w, at)
                    changed = True
        if changed:
            self.save()

    def review_status(self, sid, status, row=None):
        """A review session went Idle, Waiting, Stopped or Error: the orchestrator hears it once
        per change, with the next batch, and reads the session's result file or pane itself. An
        Idle with a results file just written is a review_done; any other Idle (aoe also reports
        one between turns, or after a send-back's answer) stays a review_status."""
        w = self.store.data["workers"].get(sid)
        if not w or w.get("lastStatus") == status:
            return
        w["lastStatus"] = status
        if status not in ("Idle", "Waiting", "Stopped", "Error") or w["state"] == "replaced":
            return
        if status == "Idle":
            at = self.results_written(w)
            if at is not None:
                self.review_done(sid, w, at)
                self.save()
                return
        ev = {"type": "review_status", "session": sid, "status": status, "repo": w.get("repo"), "kind": w["kind"],
              "num": int(w["num"]), "key": w.get("card"), "results": w.get("results")}
        if status == "Error":
            ev["why"] = clip(str((row or {}).get("error") or (row or {}).get("reason") or "Error status"), 300)
        self.orch.event({k: v for k, v in ev.items() if v is not None})
        self.save()


    def review_blockers(self, card, repo, n, author):
        """For display: whose change request stands, and whether only a dismissal is left."""
        blocked, dismiss_only = "", False
        try:
            latest = latest_reviews([r for r in self.gh.get_all(f"repos/{repo}/pulls/{n}/reviews")
                                     if login(r) != author])
            cr = sorted(u for u, r in latest.items()
                        if r["state"] == "CHANGES_REQUESTED" and u != self.cfg["maintainer"])
            blocked = " and ".join(f"{u}'s change request" for u in cr)
            mine = latest.get(self.cfg["maintainer"])
            dismiss_only = bool(mine and mine.get("commit_id") == card["head"] and card.get("stale"))
        except GhError as e:
            log(f"reviews for #{n}: {e}")
        card.update({"blocked": blocked, "dismissOnly": dismiss_only})


    # page actions ---------------------------------------------------------------------------
    def focus(self, params):
        key = params.get("key")
        if key == "instructions":
            # History shows one version's diff at a time
            self.store.data["focusVersion"] = params.get("version") if isinstance(params.get("version"), int) else None
        if key is None or key in self.store.cards or key == "instructions":
            self.store.data["focus"] = key
            if (self.store.cards.get(key) or {}).get("back"):
                self.store.cards[key]["back"]["seen"] = True  # first in Needs you only until opened
            if key in self.store.cards:
                # the cards opened lately ride along in later pushes, so going back is instant
                recent = [k for k in self.store.data.get("recent") or [] if k != key and k in self.store.cards]
                self.store.data["recent"] = (recent + [key])[-RECENT:]
            self.save()
        self.push()
        if key in self.store.cards:
            self.want_media(key)

    def want_media(self, key):
        """The focused card's picked media (the review session's pick, or the orchestrator's):
        nothing to show before a review picks some, and never the rest of what was posted."""
        c = self.store.cards[key]
        if c.get("kind") not in ("pr", "stale", "issue") or key in self.media_loading:
            return
        if not c.get("media"):
            self.media.pop(key, None)
            return
        stamp = json.dumps([(m.get("id"), m.get("caption")) for m in c["media"]])
        if (self.media.get(key) or {}).get("for") == stamp:
            return
        self.media_loading.add(key)
        args = (key, c.get("repo") or "", c.get("num"), stamp)
        if self.threaded:
            threading.Thread(target=self.load_media, args=args, daemon=True).start()
        else:
            self.load_media(*args)

    def media_sources(self, repo, kind, num):
        """The rendered description, comments and, for a PR, its reviews and review comments
        (their image URLs are signed for minutes, so never a kept answer): the places media
        can come from, description first. One page of 100 each."""
        full = "application/vnd.github.full+json"
        get = lambda path: self.gh.get(path, etag=False, accept=full)
        out = [media_source(get(f"repos/{repo}/issues/{num}") or {}, "description")]
        lists = [(f"repos/{repo}/issues/{num}/comments?per_page=100", "comment")]
        if kind != "issue":
            lists += [(f"repos/{repo}/pulls/{num}/reviews?per_page=100", "review"),
                      (f"repos/{repo}/pulls/{num}/comments?per_page=100", "review comment")]
        for path, where in lists:
            try:
                rows = get(path) or []
            except RateLimited:
                raise
            except GhError as e:  # the description's media still show
                log(f"{repo}#{num}: no {where} media: {short_reason(e)}")
                continue
            out += [media_source(x, where) for x in rows if isinstance(x, dict)]
        return out

    def load_media(self, key, repo, num, stamp):
        """The card's picked media for the page: cached files at once; for the rest, the
        rendered item read once for fresh URLs, and the files fetched with the lock released."""
        c = self.store.cards.get(key) or {}
        kind, picks = c.get("kind") or "pr", list(c.get("media") or [])
        with self.lock:
            try:
                got = {}

                def sources():
                    if "s" not in got:
                        with self.lock:
                            got["s"] = self.media_sources(repo, "issue" if kind == "issue" else "pr", num)
                    return got["s"]
                with self.lock.released():
                    items = self.media_box.show(picks, sources)
            except (GhError, OSError) as e:
                log(f"{key}: no media: {short_reason(e)}")
                return
            finally:
                self.media_loading.discard(key)
            self.media.pop(key, None)
            self.media[key] = {"for": stamp, "items": items}
            while len(self.media) > RECENT:
                self.media.pop(next(iter(self.media)))
            if items and self.store.data.get("focus") == key:
                self.push()

    def written_for(self, c):
        """The decide button a PR card's draft was written for: the verdict it was rewritten as,
        else the review's."""
        return c.get("draftFor") or REVIEW_OF.get(c.get("draftVerdict") or c.get("verdict") or "")

    def decide(self, params):
        key = str(params.get("key") or "")
        action = params.get("action") or ""
        reason = (params.get("reason") or "").strip()
        if params.get("origin") != "dashboard":
            self.msg(key, not_signed_in(params, "Decisions run"))
            self.push()
            return
        if key in self.deciding:
            # each click runs on a thread of its own: a second one waits for nothing and posts nothing
            self.msg(key, "The last click on this card is still on its way.")
            self.push()
            return
        if action == "bring_back":
            self.bring_back(params, key)
            return
        c = self.store.cards.get(key)
        if not c:
            self.msg(key, "That card is gone.")
            self.push()
            return
        state = c.get("state") or "open"
        if action == "set_aside":
            self.set_aside(c, key, state)
        elif action == "send_back":
            self.send_back(c, key, state, reason, params.get("rewrite"))
        elif action == "review_again":
            self.review_again(c, key, state, reason)
        elif action == "undo":
            self.undo(c, key, state)
        elif action not in POSTS:
            self.msg(key, f"Nothing done: the desk has no {action or 'such'} button any more; reload the page.")
        elif not self.seen_current(c, params.get("seen"), params.get("picks")):
            self.msg(key, "The card changed since you read it; read it again before you click.")
        elif state not in ("open", "failed") or c.get("noDraft") or c.get("headMoved"):
            self.msg(key, cant_text(c, state))
        elif action == "approve_queue" and "approve_queue" not in (c.get("offer") or []):
            self.msg(key, "Nothing done: the orchestrator did not offer Approve and queue on this card.")
        elif action == "merge_admin" and (c.get("kind") != "merge" or "merge_admin" not in (c.get("offer") or [])
                                          or not (c.get("admin") or {}).get("why")):
            self.msg(key, "Nothing done: the orchestrator did not offer an admin merge on this card, with its reason.")
        elif action == "merge" and c.get("kind") == "merge" and c.get("ready") is False:
            self.msg(key, "Nothing done: GitHub would not merge it as it is; only the admin merge is offered.")
        elif c.get("kind") == "pr" and (action in EVENTS or action == "post_decline") \
                and {"approve_over": "approve", "approve_queue": "approve",
                     "post_decline": "decline"}.get(action, action) != self.written_for(c):
            own = self.written_for(c)
            self.msg(key, f"Nothing done: the draft was written {f'as {AS_WORDS[own]}' if own else 'for no verdict'}. "
                          "Send it back to rewrite it first.")
        elif action == "post_decline" and not c.get("declineDraft"):
            self.msg(key, "Nothing done: the card has no decline comment.")
        elif action == "ci_approve" and not [x for x in params.get("picks") or [] if x]:
            self.msg(key, "Tick a pull request first.")
        elif action == "dismiss_stale" and not [x for x in params.get("dismiss") or [] if x]:
            self.msg(key, "Tick a review to dismiss first.")
        else:
            self.record_decision(c, key, action, state, reason, params)
        self.save()
        self.push()

    def record_decision(self, c, key, action, state, note, params):
        """The click is a decision, recorded on the card ("decided") with what it showed: the text,
        the head, the ticks. Nothing reaches GitHub here: the orchestrator carries it out with the
        guarded commands (commands.py), told at once."""
        d = {"action": action, "at": iso(now()), "version": c.get("updatedAt"), "head": c.get("head"), "was": state,
             "effects": []}
        for k in ("dismiss", "picks"):
            if isinstance(params.get(k), list):
                d[k] = [str(x) for x in params[k] if x][:50]
        if note:
            d["note"] = clip(note, 2000)
        shown = {}
        if action in EVENTS:
            shown.update({"body": c.get("body") or "", "inline": c.get("inline") or []})
        elif action == "post_decline":
            shown["body"] = c.get("declineDraft") or ""
        elif action in ("issue_reply", "issue_ready", "issue_close", "stale_nudge", "stale_close"):
            shown["body"] = c.get("body") or ""
        if d.get("dismiss"):
            shown["dismiss"] = {x["login"]: x.get("message") or "" for x in c.get("stale") or []
                                if x.get("login") in d["dismiss"]}
        if action == "merge_admin":
            shown["admin"] = dict(c.get("admin") or {})
        if action == "ci_approve":
            shown["items"] = [{"num": i["num"], "head": i["head"]} for i in c.get("items") or []
                              if str(i.get("num")) in (d.get("picks") or [])]
        d["shown"] = shown
        c.update({"state": "decided", "decision": d, "result": None, "updatedAt": stamp()})
        c.pop("back", None)
        self.orch.event({"type": "decided", "key": key, "action": action, **({"note": clip(note, 600)} if note else {})})

    def undo(self, c, key, state):
        """Undo: only while the decision waits for the orchestrator; once it took it, it runs."""
        if state != "decided":
            self.msg(key, "Too late to undo: the orchestrator is carrying it out." if state == "working"
                     else "Nothing to undo.")
            return
        was = (c.get("decision") or {}).get("was") or "open"
        c.update({"state": was if was in ("open", "failed") else "open", "decision": None, "updatedAt": stamp()})
        self.orch.event({"type": "undone", "key": key}, wake=False)

    @staticmethod
    def seen_current(c, seen, picks=None):
        """The click names the card version it came from (updatedAt, head, and for fork CI
        the head of each PR); a refresh, a moved head or a redraft since makes it stale."""
        if not isinstance(seen, dict):
            return False
        if str(seen.get("updatedAt") or "") != str(c.get("updatedAt") or ""):
            return False
        if str(seen.get("head7") or "") != (c.get("head7") or (c.get("head") or "")[:7]):
            return False
        if c.get("kind") == "ci":
            heads = seen.get("heads") if isinstance(seen.get("heads"), dict) else {}
            items = {str(i.get("num")): i for i in c.get("items") or []}
            for n in picks or []:
                it = items.get(str(n))
                if it and str(heads.get(str(n)) or "") != (it.get("head7") or (it.get("head") or "")[:7]):
                    return False
        return True

    def set_aside(self, c, key, state):
        """Set aside: nothing posts and nothing runs; the card waits in Done and set aside until
        Bring back or new commits."""
        if state in ("decided", "working", "done", "set_aside", "closed"):
            self.msg(key, cant_text(c, state))
        else:
            c.update({"state": "set_aside", "setAsideAt": iso(now()), "decision": {"action": "set_aside"},
                      "updatedAt": stamp()})
            for k in ("back", "pinned"):
                c.pop(k, None)
            self.orch.event({"type": "set_aside", "key": key}, wake=False)
        self.save()
        self.push()

    def send_back(self, c, key, state, note, rewrite):
        """Send back: the note goes to the card's reviewer (through the orchestrator), with the
        verdict to rewrite the draft as when one was chosen. Nothing posts; the card waits with the
        reviewer and returns to Needs you with the answer."""
        rewrite = rewrite if rewrite in REWRITES else None
        if c.get("kind") not in ("pr", "issue", "stale"):
            self.msg(key, "Nothing sent: this card has no reviewer; tell the orchestrator instead.")
        elif state not in ("open", "failed") or c.get("noDraft") or c.get("headMoved"):
            self.msg(key, cant_text(c, state))
        elif rewrite and c.get("kind") != "pr":
            self.msg(key, "Nothing sent: only a pull request review is rewritten as another verdict.")
        elif not note and not rewrite:
            self.msg(key, "Write your note to the reviewer first.")
        else:
            c.update({"state": "with_reviewer", "result": None, "updatedAt": stamp(),
                      "decision": {"action": "send_back", "reason": note, "at": iso(now()),
                                   **({"rewrite": rewrite} if rewrite else {})}})
            c.pop("back", None)
            # purpose: what an orchestrator briefed before Send back existed answers
            self.orch.event({"type": "followup", "key": key, "session": c.get("session"), "fix": "desk.card.put",
                             "purpose": "decline" if rewrite == "decline" else "redraft" if rewrite else "ask",
                             **({"note": clip(note, 600)} if note else {}), **({"rewrite": rewrite} if rewrite else {})})
        self.save()
        self.push()

    def review_again(self, c, key, state, note):
        """A new review at the current head, the note its focus: the orchestrator starts it."""
        if c.get("kind") not in ("pr", "issue", "stale"):
            self.msg(key, "Only a pull request or issue card can get a new review.")
        elif state in ("decided", "working", "with_reviewer", "done", "closed"):
            self.msg(key, cant_text(c, state))
        else:
            self.ask_review(c, "the maintainer asked for a fresh look", note)
            self.msg(key, "Asked the orchestrator to start a new review at the current head.")
        self.save()
        self.push()

    def ask_review(self, c, why, note=""):
        ev = {"type": "review_again", "key": c["key"], "repo": c.get("repo"), "kind": "issue" if c.get("kind") == "issue" else "pr",
              "num": c.get("num"), "head": c.get("head7") or (c.get("head") or "")[:7], "why": why}
        if note:
            ev["note"] = clip(note, 600)
        self.orch.event(ev)
        c["reviewAgain"] = iso(now())

    def bring_back(self, params, key):
        """Bring back, the one way back for a card that is set aside (by the maintainer or the
        orchestrator), waiting, or closed with its session, and for an item the orchestrator skipped."""
        c = self.store.cards.get(key)
        state = (c or {}).get("state") or "open"
        if not c:
            if params.get("kind") in ("pr", "issue") and params.get("num"):
                self.orch.event({"type": "bring_back", "key": key, "repo": params.get("repo"), "kind": params["kind"],
                                 "num": params["num"], "note": "an item you skipped: the maintainer wants it looked at"})
                self.msg(key, "Asked the orchestrator to look at it.")
            else:
                self.msg(key, "That card is gone.")
        elif state == "closed":
            out = self.revive(c, "maintainer")
            if not out.get("ok"):
                self.msg(key, {"trashed": "Asked the orchestrator to restore its review session from aoe's trash.",
                               "purged": "Its review session can't come back; asked the orchestrator for a new review."}
                         .get(out.get("state"), out.get("error") or "Not brought back."))
        elif state in ("decided", "working", "with_reviewer", "done"):
            self.msg(key, cant_text(c, state))
        else:
            if state == "set_aside":
                c.update({"state": "open", "decision": None})
                c.pop("setAsideAt", None)
            c.update({"pinned": True, "updatedAt": stamp()})
            self.orch.event({"type": "bring_back", "key": key})
        self.save()
        self.push()


def main():
    sys.stdout.reconfigure(line_buffering=True)
    try:
        code = Worker().run()
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)
