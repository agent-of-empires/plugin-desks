"""The plugin's one worker process (docs/framework.md "Desks"): the transport to aoe, the job and
action queues, the state lock, the page sender and the GitHub client, shared by one Worker per
desk that is on. The host limits are shared too: one GitHub quota and one disk floor, whichever
desk asks.

Which desks are on: one bool setting per desk ("Build desk on", key desk_build), on unless set
off. A desk that is off has no Worker: no orchestrator, no sessions, its commands refuse, and
its page says how to turn it on. desks.json records which old plugin folders were imported."""
import contextlib
import json
import os
import queue
import shutil
import sys
import threading
from pathlib import Path

from . import slots
from .config import PLUGIN_ID, aoe_app_dir
from .facts import iso
from .gh import Gh
from .rpc import NAME, HostError, Transport, log
from .store import data_dir
from .worker import PAGE_ACTIONS, StateLock, Worker, now

CHOICE_FILE = "desks.json"  # the import record
TICK = float(os.environ.get("DESK_TICK", "30"))
OFF_WORDS = {"false", "0", "off", "no"}


def setting_key(desk):
    """The bool setting that turns a desk on or off: desk_build."""
    return f"desk_{desk.id}"


def setting_label(desk):
    return f"{desk.title} on"


def off_body(desk):
    """A desk's page entry while it is off: the page shows one line naming the setting."""
    return {"v": 1, "off": True, "title": desk.title, "setting": setting_label(desk)}


def off_reason(desk):
    return f"The {desk.title} is off: nothing done. Turn it on in the plugin's settings ({setting_label(desk)})."


@contextlib.contextmanager
def as_desk(did):
    """Log lines say which desk wrote them while one desk's work runs."""
    before = NAME[0]
    NAME[0] = f"desks/{did}"
    try:
        yield
    finally:
        NAME[0] = before


def legacy_root():
    """Where other plugins keep their data, for importing a desk's old plugin folder."""
    env = os.environ.get("DESK_LEGACY_DIR")
    return Path(env) if env else Path.home() / ".agent-of-empires" / "plugin-data"


class Host:
    def __init__(self, registry, inp=sys.stdin, out=sys.stdout, gh=None, root=None, legacy=None):
        NAME[0] = "desks"
        self.registry = dict(registry)  # desk id -> Desk, in the page's order
        self.by_prefix = {d.prefix: d for d in self.registry.values()}
        self.jobs = queue.Queue()
        self.actions = queue.Queue()
        self.lock = StateLock()
        self.threaded = False
        self.main_thread = None
        self.started = threading.Event()
        self.outbox = {}
        self.out_ready = threading.Condition()
        self.t = Transport(inp, out, self.route, self.provider_call)
        self.gh = gh or Gh()
        self.gh.waiting = self.lock.released
        self.root = Path(root) if root else data_dir(PLUGIN_ID)
        self.legacy = Path(legacy) if legacy else legacy_root()
        self.workers = {}  # desk id -> Worker, the desks that are on
        self.fixed = False  # one desk always on (a Worker made on its own, in tests)
        self.enabled = {did: True for did in self.registry}  # each desk's setting; on by default
        self.choice = {"v": 1, "imported": {}}
        self.slot_sent = {}
        self.off_counts = {}  # desk id -> (mtime, sessions holding disk) for desks that are off

    # which desks are on --------------------------------------------------------------------
    def choice_path(self):
        return self.root / CHOICE_FILE

    def load_choice(self):
        try:
            d = json.loads(self.choice_path().read_text())
        except (OSError, ValueError):
            return
        if isinstance(d, dict):
            self.choice["imported"] = d.get("imported") if isinstance(d.get("imported"), dict) else {}

    def save_choice(self):
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.choice_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(self.choice, indent=1))
        os.replace(tmp, self.choice_path())

    def read_settings(self):
        """Each desk's on setting. Unset is on (the manifest's default); a read that fails keeps
        what was read before."""
        for did, desk in self.registry.items():
            key = setting_key(desk)
            try:
                v = (self.call("config.get", {"key": key}) or {}).get("value")
            except HostError as e:
                log(f"config.get {key}: {e}")
                continue
            self.enabled[did] = not (v is False or str(v).strip().lower() in OFF_WORDS)

    def wanted(self):
        if self.fixed:
            return list(self.workers)
        return [did for did in self.registry if self.enabled.get(did, True)]

    def apply(self):
        """Start a Worker for each desk turned on, drop the one of each desk turned off. A desk
        turned off keeps its data; its orchestrator session is left alone, and no message
        reaches it while the desk is off."""
        want = [d for d in self.registry if d in self.wanted()]
        for did in list(self.workers):
            if did not in want:
                log(f"{did}: turned off")
                del self.workers[did]
        for did in self.registry:
            if did not in want and self.slot_sent.get(("page", did)) != off_body(self.registry[did]):
                self.send_state("page", did, off_body(self.registry[did]))
        for did in want:
            if did not in self.workers:
                log(f"{did}: turned on")
                w = (self.registry[did].worker or Worker)(self.registry[did], host=self)
                self.workers[did] = w
                with as_desk(did):
                    w.start()
                if self.threaded:
                    self.jobs.put(("__refresh__", {"desk": did}))
                else:
                    w.refresh(force=True)
        self.push_home()

    def import_legacy(self):
        """A desk's data from the plugin it used to be (its Desk.imports), once, before it first
        starts here. The old folder stays as it was."""
        for did, desk in self.registry.items():
            if did in self.choice["imported"] or (self.root / did / "desk.json").exists():
                continue
            for old in desk.imports:
                src = self.legacy / old
                if not (src / "desk.json").is_file():
                    continue
                dst = self.root / did
                try:
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                    store = json.loads((dst / "desk.json").read_text())
                    if desk.convert:  # an old store of another shape: the desk's own conversion
                        store = desk.convert(store, old)
                    # its orchestrator was briefed with the old plugin's commands: brief it again
                    if isinstance(store.get("orch"), dict):
                        store["orch"]["briefed"] = False
                    (dst / "desk.json").write_text(json.dumps(store, indent=1))
                except (OSError, ValueError) as e:
                    log(f"{did}: importing {src} failed: {e}")
                    break
                self.choice["imported"][did] = {"from": str(src), "at": iso(now())}
                log(f"{did}: imported {src}")
                self.save_choice()
                break

    # host limits shared by every desk ----------------------------------------------------
    def disk_sessions(self):
        """Sessions holding disk until purged, across every desk: the running desks' own counts,
        and for a desk that is off, the sessions its store last knew."""
        n = sum(len(w.store.data["sessions"]) + len(w.store.data["trashed"]) for w in self.workers.values())
        for did in self.registry:
            if did in self.workers:
                continue
            p = self.root / did / "desk.json"
            try:
                at = p.stat().st_mtime
            except OSError:
                continue
            if self.off_counts.get(did, (None,))[0] != at:
                try:
                    d = json.loads(p.read_text())
                    self.off_counts[did] = (at, len(d.get("sessions") or {}) + len(d.get("trashed") or {}))
                except (OSError, ValueError):
                    self.off_counts[did] = (at, 0)
            n += self.off_counts[did][1]
        return n

    def disk_free_gb(self):
        """GB free on the volume of aoe's data folder, where every desk's sessions build."""
        p = aoe_app_dir()
        while not p.exists() and p != p.parent:
            p = p.parent
        try:
            st = os.statvfs(p)
        except OSError as e:
            log(f"statvfs {p}: {e}")
            return None
        return st.f_bavail * st.f_frsize / 1e9

    # plumbing -----------------------------------------------------------------------------
    def call(self, method, params=None, **kw):
        w = next(iter(self.workers.values()), None) if self.fixed else None
        if w is not None and "call" in vars(w):  # a desk on its own whose calls a test answers
            return w.call(method, params, **kw)
        with self.lock.released():
            return self.t.call(method, params, **kw)

    def route(self, method, params):
        (self.actions if method in PAGE_ACTIONS else self.jobs).put((method, params))

    def provider_call(self, method, params):
        name = method[len("provider."):]
        desk = self.by_prefix.get(name.split(".", 1)[0])
        if not desk or name not in desk.commands():
            raise LookupError(name)
        if self.threaded and not self.started.wait(max(desk.commands()[name] / 1000 - 3, 1)):
            return {"ok": False, "error": "the desks are still starting; try again in a few seconds"}
        w = self.workers.get(desk.id)
        if not w:
            return {"ok": False, "error": off_reason(desk)}
        with as_desk(desk.id):
            return w.provider_call(method, params)

    def run(self):
        self.threaded, self.main_thread = True, threading.get_ident()
        self.jobs.put(("__start__", {}))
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
        with self.lock:
            try:
                self.handle(method, params)
            except Exception as e:  # a failed job never takes the worker down
                log(f"{method} failed: {type(e).__name__}: {e}")

    def serve_actions(self):
        self.started.wait()
        while True:
            method, params = self.actions.get()
            self.job(method, params)

    def sender(self):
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
            if slot != "page" or payload.get("off"):
                self.slot_sent[(slot, sid)] = payload
            else:
                self.slot_sent.pop((slot, sid), None)
        except HostError as e:
            log(f"ui.state.set {slot} {sid}: {e}")

    def ticker(self):
        while not self.t.closed.wait(TICK):
            self.jobs.put(("__tick__", {}))

    def each(self, fn, what):
        for did, w in list(self.workers.items()):
            with as_desk(did):
                try:
                    fn(w)
                except Exception as e:  # one desk's failure leaves the others running
                    log(f"{what} failed: {type(e).__name__}: {e}")

    def handle(self, method, params):
        if method == "__start__":
            self.start()
        elif method == "__tick__":
            self.each(lambda w: w.tick(), "tick")
            self.push_home()
        elif method in ("__nudge__", "__spawned__", "__refresh__"):
            w = self.workers.get(params.get("desk"))
            if w:
                with as_desk(w.desk.id):
                    w.handle(method, params)
        elif method == "plugin.settings.changed":
            keys = params.get("changed_keys")
            ours = {setting_key(d) for d in self.registry.values()}
            if not params.get("project_path") and (not keys or ours & set(keys)):
                self.read_settings()
                self.apply()
            self.each(lambda w: w.handle(method, params), method)
        elif method in ("session.status.changed", "session.lifecycle.changed"):
            self.each(lambda w: w.handle(method, params), method)
        elif method in PAGE_ACTIONS or method == "orch.retry":
            self.page_action(method, params)

    def page_action(self, method, params):
        did = params.get("desk")
        if method == "desk.pause" and did == "*":
            self.each(lambda w: w.handle(method, {**params, "desk": w.desk.id}), method)
            return
        if did is None and len(self.workers) == 1:
            did = next(iter(self.workers))
        w = self.workers.get(did)
        if w:
            with as_desk(did):
                w.handle(method, params)
            return
        desk = self.registry.get(did)
        log(off_reason(desk) if desk else f"{method}: no desk {did!r}")

    def start(self):
        if self.fixed:
            self.each(lambda w: w.start(), "start")
            return
        self.root.mkdir(parents=True, exist_ok=True)
        self.load_choice()
        self.import_legacy()
        self.read_settings()
        self.apply()

    # the home pane -------------------------------------------------------------------------
    def push_home(self):
        """The dashboard overview's section: Needs you across the desks that are on."""
        sections = [{"desk": w.desk, "need": w.needs_you(),
                     "orch": w.orch.public(), "paused": w.paused(), "no_projects": w.no_projects,
                     "setup": w.setting_up()} for w in self.workers.values()]
        for slot, sid, payload in slots.build_slots(sections):
            if self.slot_sent.get((slot, sid)) == payload or self.outbox.get((slot, sid)) == payload:
                continue
            self.send_state(slot, sid, payload)


def main(registry):
    sys.stdout.reconfigure(line_buffering=True)
    try:
        code = Host(registry).run()
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)
