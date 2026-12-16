"""The plugin's one worker process (docs/framework.md "Desks"): the transport to aoe, the job and
action queues, the state lock, the page sender and the GitHub client, shared by one Worker per
desk that is on. The host limits are shared too: one GitHub quota and one disk floor, whichever
desk asks.

Which desks are on: each desk's definition.json says (definition.py), and the desk's page turns it
on and off. A desk that is off has no Worker: no orchestrator, no sessions, its commands refuse,
and its page turns it on. One whose definition can't be read is held the same way, and its page
says why."""
import contextlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import definition, slots, state
from .commands import CORE
from .config import PLUGIN_ID, aoe_app_dir
from .fields import shown
from .gh import Gh
from .rpc import NAME, HostError, Transport, log
from .store import data_dir
from .worker import PAGE_ACTIONS, StateLock, Worker, not_signed_in

TICK = float(os.environ.get("DESK_TICK", "30"))
OFF_WORDS = {"false", "0", "off", "no"}
LIST_BYTES = 6 * 1024  # of the page's payload for the switcher's desks, however many there are


def setting_key(desk):
    """The plugin setting that turned a desk on or off before its definition did: desk_build."""
    return f"desk_{desk.id}"


def off_body(desk, held=None, msg=None):
    """The page on a desk with no Worker: off, or held back ("why"), with the last refusal of a click."""
    return {"v": 1, "off": True, "id": desk.id, "title": desk.title, "turnOn": not held or held[1],
            **({"why": held[0]} if held else {}), **(msg or {})}


def off_reason(desk, held=None):
    if held:
        return f"The {desk.title} has not started: nothing done. {held[0]}"
    return f"The {desk.title} is off: nothing done. The maintainer turns it on on its page."


@contextlib.contextmanager
def as_desk(did):
    """Log lines say which desk wrote them while one desk's work runs."""
    before = NAME[0]
    NAME[0] = f"desks/{did}"
    try:
        yield
    finally:
        NAME[0] = before


class Host:
    def __init__(self, registry, inp=sys.stdin, out=sys.stdout, gh=None, root=None):
        NAME[0] = "desks"
        self.templates = dict(registry)  # desk id -> the Desk its module declares, in the page's order
        self.registry = dict(registry)  # desk id -> the Desk its definition gives
        self.by_prefix = {d.prefix: did for did, d in self.registry.items()}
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
        self.workers = {}  # desk id -> Worker, the desks that are on
        self.fixed = False  # one desk always on (a Worker made on its own, in tests)
        self.enabled = {}  # desk id -> on or off, as its definition says
        self.held = {}  # desk id -> (why it has not started, whether its page can turn it on)
        self.refused = {}  # desk id -> its page's last refused click, {msg, msgAt}
        self.open = None  # the desk the page shows, once one was opened on it
        self.opened_by = None  # the page (a browser tab) that opened it
        self.list_from = 0  # the first desk in the switcher's part of the list
        self.list_sent = None
        self.page_last = None  # the last payload given to the sender
        self.slot_sent = {}
        self.off_counts = {}  # desk id -> (mtime, sessions holding disk) for desks that are off

    # which desks are on --------------------------------------------------------------------
    def read_definitions(self, dids):
        """What each desk is and whether it is on. One that can't be known is held back, and read again at
        every tick."""
        for did in dids:
            try:
                desk, saved = definition.load(self.root, did, self.templates) or self.adopt(did)
            except definition.Bad as e:
                self.hold(did, f"{definition.path(self.root, did)} can't be used: {e}. The file is left as it is, and the "
                               "desk's data is kept. Correct the file, or delete it and the plugin writes a new one; the desk "
                               "then starts within a minute.", False)
            except HostError as e:
                self.hold(did, f"aoe did not say whether it was on in the plugin's settings ({e}). The desk asks again "
                               "every minute.", True)
            else:
                self.registry[did], self.enabled[did] = desk, saved["enabled"]
                self.held.pop(did, None)

    def hold(self, did, why, can_turn_on):
        if self.held.get(did) != (why, can_turn_on):
            log(f"{did}: not started: {why}")
        self.held[did] = (why, can_turn_on)
        self.enabled.pop(did, None)

    def adopt(self, did):
        """The first definition of a starter: on unless the setting from before definitions says off. Nothing is
        written until aoe has answered (a null value is a setting never saved)."""
        answer = self.call("config.get", {"key": setting_key(self.templates[did])})
        if not isinstance(answer, dict) or "value" not in answer:
            raise HostError({"message": "no value in the answer", "code": "config.get"})
        v = answer["value"]
        saved = definition.starter(did, not (v is False or str(v).strip().lower() in OFF_WORDS))
        try:
            definition.save(self.root, did, saved)
            log(f"{did}: definition.json written, {'on' if saved['enabled'] else 'off'}")
        except OSError as e:  # the setting is still there at the next start
            log(f"{did}: definition.json not written: {e}")
        return self.templates[did], saved

    def set_enabled(self, params):
        """The page's Turn on or Turn off."""
        did, on = params.get("desk"), params.get("enabled")
        if did not in self.registry or not isinstance(on, bool):
            log(f"desk.set: no desk {did!r}, or no enabled true or false")
            return
        why = None
        if params.get("origin") != "dashboard":
            why = not_signed_in(params, "Turn a desk on or off")
        else:
            try:
                desk, saved = definition.load(self.root, did, self.templates) or (
                    self.templates[did], definition.starter(did, on))
                definition.save(self.root, did, {**saved, "enabled": on})
            except (definition.Bad, OSError) as e:
                why = f"Not turned {'on' if on else 'off'}: {definition.path(self.root, did)}: {e}."
        self.refused.pop(did, None)
        if why:
            log(f"{did}: {why}")
            if did in self.workers:
                self.workers[did].msg("power", why)
                self.workers[did].push()
            else:
                self.refused[did] = {"msg": why, "msgAt": time.time()}
        else:
            self.registry[did], self.enabled[did] = desk, on
            self.held.pop(did, None)
        self.apply()

    def wanted(self):
        if self.fixed:
            return list(self.workers)
        return [did for did in self.registry if self.enabled.get(did)]

    def apply(self):
        """Start a Worker for each desk turned on, drop the one of each desk turned off. A desk
        turned off keeps its data; its orchestrator session is left alone, and no message
        reaches it while the desk is off."""
        want = [d for d in self.registry if d in self.wanted()]
        for did in list(self.workers):
            if did not in want:
                log(f"{did}: turned off")
                del self.workers[did]
        for did in want:
            if did not in self.workers:
                log(f"{did}: turned on")
                w = Worker(self.registry[did], host=self)
                self.workers[did] = w
                with as_desk(did):
                    w.start()
                if self.threaded:
                    self.jobs.put(("__refresh__", {"desk": did}))
                else:
                    w.refresh(force=True)
        self.push_page()
        self.push_home()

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

    def spawn(self, argv, done, worker=None):
        """Run the aoe CLI beside the jobs; done(code, out, err) is a job of its own, for the desk's worker when
        one asked."""
        def go():
            try:
                r = subprocess.run(argv, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
                res = (r.returncode, r.stdout, r.stderr)
            except (OSError, subprocess.TimeoutExpired) as e:
                res = (-1, "", str(e))
            if self.threaded:
                self.jobs.put(("__spawned__", {"done": done, "res": res, "worker": worker}))
            else:
                done(*res)
        if self.threaded:
            threading.Thread(target=go, daemon=True).start()
        else:
            go()

    def spawned(self, done, res, worker):
        """What the aoe CLI answered. The desk may have been turned off since, and on again with another worker:
        its store is not this one's to change, and an orchestrator session made for it would belong to nobody."""
        if worker is None:
            done(*res)
        elif self.workers.get(worker.desk.id) is worker:
            with as_desk(worker.desk.id):
                worker.handle("__spawned__", {"done": done, "res": res})
        elif done == worker.orch.created:
            with as_desk(worker.desk.id):
                worker.orch.unwanted(*res, self.spawn)

    def route(self, method, params):
        (self.actions if method in PAGE_ACTIONS else self.jobs).put((method, params))

    def provider_call(self, method, params):
        """build.state is the Build desk's; desk.state {"desk": "build"} is the same command, for the desk it names."""
        name = method[len("provider."):]
        prefix, _, cmd = name.partition(".")
        if cmd not in CORE or not (prefix == definition.SHARED or prefix in self.by_prefix):
            raise LookupError(name)
        if self.threaded and not self.started.wait(max(CORE[cmd][1] / 1000 - 3, 1)):
            return {"ok": False, "error": "the desks are still starting; try again in a few seconds"}
        did = self.by_prefix.get(prefix)
        if prefix == definition.SHARED:
            did = params.get("desk") if isinstance(params, dict) else None
            if not isinstance(did, str) or did not in self.registry:
                return {"ok": False, "error": f'{name}: "desk" is the desk it is for, one of {", ".join(self.registry)}, '
                                              f"not {shown(did)}; nothing changed"}
            method = f"provider.{self.registry[did].prefix}.{cmd}"
            params = {k: v for k, v in params.items() if k != "desk"}
        desk = self.registry[did]
        w = self.workers.get(desk.id)
        if not w:
            return {"ok": False, "error": off_reason(desk, self.held.get(desk.id))}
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
            self.slot_sent[(slot, sid)] = payload
        except HostError as e:
            log(f"ui.state.set {slot} {sid}: {e}")
            if slot == "page":
                self.page_last = None  # the next push sends it again, changed or not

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
            if self.held:
                self.read_definitions(list(self.held))
                self.apply()
            self.each(lambda w: w.tick(), "tick")
            self.push_home()
        elif method == "__spawned__":
            self.spawned(**params)
        elif method in ("__nudge__", "__refresh__", "__relay__"):
            w = self.workers.get(params.get("desk"))
            if w:
                with as_desk(w.desk.id):
                    w.handle(method, params)
        elif method == "desk.set":
            self.set_enabled(params)
        elif method == "desk.open":
            self.open_desk(params)
        elif method == "desk.list":
            at = params.get("from")
            self.list_from = at if isinstance(at, int) and not isinstance(at, bool) else 0
            self.push_page()
        elif method in ("plugin.settings.changed", "session.status.changed", "session.lifecycle.changed"):
            self.each(lambda w: w.handle(method, params), method)
        elif method in PAGE_ACTIONS or method in ("orch.retry", "orch.fresh"):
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
        log(off_reason(desk, self.held.get(did)) if desk else f"{method}: no desk {did!r}")

    def start(self):
        if self.fixed:
            self.each(lambda w: w.start(), "start")
            return
        self.root.mkdir(parents=True, exist_ok=True)
        self.read_definitions(self.registry)
        self.apply()

    # the page: one desk at a time, and the switcher's list of them all -----------------------
    def open_desk(self, params):
        """The page shows another desk. Every open page gets the same payload, so it says which one asked ("by"):
        another keeps what it had, and offers to take the page back."""
        did, by = params.get("desk"), params.get("by")
        if did in self.registry:
            self.open = did
        self.opened_by = by if isinstance(by, str) and len(by) <= 40 else None
        self.push_page()

    def shown(self):
        """The desk the page shows: the one last opened on it, else the first that is on."""
        if self.open in self.registry:
            return self.open
        return next((d for d in self.registry if d in self.workers), next(iter(self.registry), None))

    def desk_row(self, did):
        """A desk in the switcher: how many cards need the maintainer, and in a word what else is to say."""
        desk, w = self.registry[did], self.workers.get(did)
        row = {"id": did, "title": desk.title, "icon": desk.icon}
        if not w:
            return {**row, "state": "held" if did in self.held else "off"}
        need = 0 if w.setting_up() else len(w.needs_you())
        status = w.orch.st["status"]
        word = ("stopped" if status == "blocked" else "waits" if status == "waiting" else "setup" if w.setting_up()
                else "paused" if w.paused() else None)
        return {**row, **({"need": need} if need else {}), **({"state": word} if word else {})}

    def desk_list(self):
        """The switcher's list: every desk, or as many from `list_from` on as fit in LIST_BYTES, and how many
        need the maintainer in all."""
        rows = [self.desk_row(did) for did in self.registry]
        at = min(max(self.list_from, 0), max(len(rows) - 1, 0))
        if state.size(rows) <= LIST_BYTES:
            at, shown = 0, rows
        else:
            shown, room = [], LIST_BYTES
            for r in rows[at:]:
                room -= state.size(r) + 2
                if room < 0:
                    break
                shown.append(r)
        return {"rows": shown, "from": at, "total": len(rows), "need": sum(r.get("need", 0) for r in rows)}

    def pushed(self, w):
        """A desk changed: the page when it shows that desk, or its row in the switcher changed."""
        did = w.desk.id
        if self.workers.get(did) is not w:  # a command that outlived Turn off leaves the page alone
            return
        if self.shown() == did or self.desk_list() != self.list_sent:
            self.push_page()
        self.push_home()

    def push_page(self):
        did = self.shown()
        if did is None:
            return
        self.list_sent = self.desk_list()
        frame = {"desks": self.list_sent, **({"by": self.opened_by} if self.opened_by else {})}
        w = self.workers.get(did)
        if w:
            with as_desk(did):
                body = w.payload(state.LIMIT - state.MARGIN - state.size(frame))
        else:
            body = off_body(self.registry[did], self.held.get(did), self.refused.get(did))
        payload = {**body, **frame}
        if payload != self.page_last:
            self.page_last = payload
            self.send_state("page", slots.PAGE_ID, payload)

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
