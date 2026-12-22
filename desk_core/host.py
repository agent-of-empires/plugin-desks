"""The plugin's one worker process (docs/framework.md "Desks"): the transport to aoe, the job and
action queues, the state lock, the page sender and the GitHub client, shared by one Worker per
desk that is on. The host limits are shared too: one GitHub quota and one disk floor, whichever
desk asks.

Which desks there are: registry.json says (roster.py), and the maintainer chooses them on the page. Which
are on: each desk's definition.json says (definition.py), and the page turns it on and off. A desk that is off has no Worker: no orchestrator, no sessions, its commands refuse,
and its page turns it on. One whose definition can't be read is held the same way, and its page
says why."""
import base64
import contextlib
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import definition, roster, slots, state, view
from .commands import CORE
from .config import OLD_PLUGIN_ID, PLUGIN_ID, aoe_app_dir, aoe_bin, aoe_profile
from .designer import Designer, No, form
from .fields import shown
from .gh import Gh
from .orchestrator import archive_argv
from .phone import Phone
from .pieces import Pieces, number
from .rpc import NAME, HostError, Transport, log
from .sandbox_disk import SandboxDisk
from .seal import REFUSED, Seal
from .store import data_dir
from .broadcast import Broadcast
from .worker import DESIGN_ACTIONS, DONE, PAGE_ACTIONS, TERMINAL, StateLock, Worker, by_hand, not_signed_in

TICK = float(os.environ.get("DESK_TICK", "30"))
SAID_FOR = 120  # seconds a refused click on the homepage is told there
OFF_WORDS = {"false", "0", "off", "no"}
# in place of a desk's id, which no desk may have:
ALL = "all"  # the overview: what waits on every desk, and the desks
MANAGE = "manage"  # where desks are chosen, added and removed
REMOVED_BYTES = 6 * 1024  # of the page's payload for the removed desks
LIST_BYTES = 8 * 1024  # of the page's payload for the list of desks, however many there are
SLICE = 2 * 1024 * 1024  # bytes of a picture in one reply; in base64 it stays under max_bytes of desks.media in aoe-plugin.toml
DRAFTS_SHOWN = 5  # of the desks being designed, on the overview
WAITING_BYTES = 12 * 1024  # and for the cards that wait on them all
# and for what is in progress on them: bytes in all, and the characters of a title and of a note, the fullest first.
# The last one is always sent; a longer one only when no desk's body has to make way for it.
PROGRESS = ((10 * 1024, 120, 140), (6 * 1024, 90, 70), (3 * 1024, 60, 0))
PROGRESS_ROWS = 8  # of a desk, at most
DONE_SHOWN = 3  # titles of what a desk finished today
STUCK = ("stopped", "waits", "setup", "held")  # what a desk itself needs the maintainer for
PAGES = 8  # open pages the worker keeps in mind
VIEWED_FOR = 10 * 60  # seconds a page counts as open after it last said so


def setting_key(desk):
    """The plugin setting that turned a desk on or off before its definition did: desk_build."""
    return f"desk_{desk.id}"


NO_DESKS = "There is no desk yet: nothing done. The maintainer chooses them on the Desks page."


def off_body(desk, held=None, msg=None):
    """The page on a desk with no Worker: off, or held back ("why"), with the last refusal of a click."""
    return {"v": 1, "off": True, "id": desk.id, "title": desk.name, "turnOn": not held or held[1],
            **({"why": held[0]} if held else {}), **(msg or {})}


def off_reason(desk, held=None):
    if held:
        return f"The {desk.name} has not started: nothing done. {held[0]}"
    return f"The {desk.name} is off: nothing done. The maintainer turns it on on its page."


@contextlib.contextmanager
def as_desk(did):
    """Log lines say which desk wrote them while one desk's work runs."""
    before = NAME[0]
    NAME[0] = f"desks/{did}"
    try:
        yield
    finally:
        NAME[0] = before


def last(d, token, v):
    """Keep it as the newest, with the few before it."""
    d.pop(token, None)
    d[token] = v
    for old in list(d)[:-PAGES]:
        del d[old]


class Host:
    def __init__(self, registry, inp=sys.stdin, out=sys.stdout, gh=None, root=None):
        NAME[0] = "desks"
        self.templates = dict(registry)  # desk id -> the Desk its module declares, in the page's order
        self.registry = dict(registry)  # desk id -> the Desk its definition gives, for the desks there are
        self.by_prefix = {d.prefix: did for did, d in self.templates.items()}
        self.settled = True  # False: aoe has not said yet whether this is a new install, so nothing starts
        self.said = {}  # what Manage desks answers to its last click, {msg, msgAt}
        self.home_said = {}  # {desk: (why its last click on the homepage did nothing, when)}
        self.moving = False  # the data was under the old id at start, so its designs are read once it is moved
        self.designer = Designer(self)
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
        self.seal = Seal(self.root)
        self.broadcast = Broadcast(self)
        self.workers = {}  # desk id -> Worker, the desks that are on
        self.fixed = False  # one desk always on (a Worker made on its own, in tests)
        self.enabled = {}  # desk id -> on or off, as its definition says
        self.held = {}  # desk id -> (why it has not started, whether its page can turn it on)
        self.refused = {}  # desk id -> its page's last refused click, {msg, msgAt}
        self.unnamed = {}  # desk id -> why its last new name was not taken, {msg}
        self.named = {}  # the token of a page's rename or message to the desks -> why not, or ""; the last few
        self.pages = {}  # an open page's token -> (the desk it shows, when it last said so), the latest last
        self.acks = {}  # the token of a page's click -> the desk it led to, the last few
        self.built = {}  # desk id -> (its Worker, its part of the page as last built, that as packed, with and without `latest`)
        self.list_from = 0  # the first desk in the page's part of the list
        self.front_sent = None
        self.progress_seen = None  # what is in progress at its fullest, whichever was sent
        self.page_last = None  # the last payload given to the sender, and how many there were
        self.page_rev = 0
        self.slot_sent = {}
        self.pieces = Pieces(self.picture, lambda did: slots.PAGE_ID, lambda did: self.jobs.put(("__again__", {"desk": did})), self.wake_sender)
        self.making = queue.Queue()  # (desk id, item) whose card's media has large forms to make
        self.phone = Phone(self)
        self.off_counts = {}  # desk id -> (mtime, roster.counts) for desks that are off
        self.sandbox_disk = SandboxDisk(aoe_bin, lambda: self.jobs.put(("__disk__", {})))

    # which desks there are -------------------------------------------------------------------
    def read_roster(self):
        """The desks of this install. One from before registry.json has both starters; a new one has none until
        the maintainer chooses."""
        if self.unmoved():
            self.settled, self.registry, self.moving = False, {}, True
            return
        if self.moving:
            self.moving = False
            self.designing("load")
        ids = roster.read(self.root)
        if ids is None:
            try:
                new = self.new_install()
            except HostError as e:
                if self.settled:
                    log(f"aoe did not say yet whether a desk was set up here before: {e}")
                self.settled, self.registry = False, {}
                return
            ids = [] if new else list(dict.fromkeys([*self.templates, *roster.found(self.root)]))
            self.settled, self.registry = True, {did: None for did in ids}
            if not new:
                self.save_roster()
        self.registry = {did: self.templates.get(did) or definition.blank(did) for did in ids}
        self.read_definitions(ids)

    def unmoved(self):
        """The data under the old id, while there is none under this one. Nothing is written until it is moved,
        so that a move by hand does not land inside a fresh folder."""
        old = self.root.parent / OLD_PLUGIN_ID
        return old if old.is_dir() and not self.root.exists() else None

    def wait_text(self):
        old = self.unmoved()
        if old:
            return (f"Your desks are in {old}, the folder of this plugin's old id. Disable the old plugin, then move "
                    f"that folder to {self.root}; the desks start within a minute.")
        return "aoe has not said yet whether desks were set up here before. It is asked again every minute."

    def new_install(self):
        """No starter has data here, and neither setting from before definitions was ever saved."""
        if any(roster.has_data(self.root, did) for did in self.templates):
            return False
        return all(self.old_setting(did) is None for did in self.templates)

    def save_roster(self):
        try:
            roster.save(self.root, self.registry)
        except OSError as e:  # the folders say which desks there are
            log(f"registry.json not written: {e}")

    def say(self, why):
        self.said = {"msg": why, "msgAt": time.time()}
        log(why)
        self.push_page()

    def add_desks(self, params):
        """The page's Start on the desks the maintainer chose: each starter begins with no data, turned on."""
        want, forms = params.get("starters"), params.get("forms") or []
        ids = [did for did in self.templates if did not in self.registry and isinstance(want, list) and did in want]
        if not by_hand(params):
            return self.say(not_signed_in(params, "Choose desks"))
        if not self.settled or not (ids or forms):
            return self.say("Nothing added: choose a desk that is not there yet.")
        try:
            forms = [form(f) for f in forms]
        except No as e:
            return self.say(f"Nothing added. {e}")
        for did in ids:
            try:
                definition.save(self.root, did, definition.starter(did, True))
            except OSError as e:
                return self.say(f"The {self.templates[did].title} was not added: {e}.")
            self.registry[did], self.enabled[did] = self.templates[did], True
            log(f"{did}: added")
            self.save_roster()
        self.said = {}
        self.show(MANAGE if forms else ids[0] if len(ids) == 1 else ALL, params)
        for f in forms:
            self.designer.new(f)
        self.apply()

    def design(self, method, params):
        """A click on a desk being designed (designer.py)."""
        if not by_hand(params):
            return self.say(not_signed_in(params, "Design a desk"))
        if self.unmoved():
            return self.say(self.wait_text())
        n, go = params.get("n"), None
        try:
            if method == "design.start":
                self.designer.edit(params.get("desk"), params.get("note"))
            elif method == "design.show":
                self.designer.open = self.designer.find(n)["n"]
            elif method != "design.approve" and "rev" in params and params["rev"] != self.designer.find(n).get("rev"):
                raise No("The draft changed since you opened it: read it again.")
            elif method == "design.change":
                self.designer.change(n, params.get("text"))
            elif method == "design.approve":
                go = self.approved(*self.designer.approve(n, params.get("rev"), params["origin"] == TERMINAL))
                self.designer.drop(n)
            else:
                getattr(self.designer, method[7:])(n)
        except (No, OSError) as e:
            return self.say(f"Nothing done. {e}")
        self.said = {}
        self.show(go or MANAGE, params)
        self.apply()

    def designing(self, what, *args):
        """Something the designer does beside the desks: when it fails, they go on."""
        try:
            return getattr(self.designer, what)(*args)
        except Exception as e:
            log(f"designer: {what} failed: {type(e).__name__}: {e}")
            return None

    def approved(self, did, data):
        """The definition is the desk's now: a new desk starts, and one there was goes on from its own store."""
        there = did in self.registry
        data["enabled"] = not there or bool(self.enabled.get(did))
        definition.save(self.root, did, data)
        desk = definition.desk_of(data, did, self.templates)
        was = self.registry.get(did)
        if was and was.renamed:  # a change that names the desk anew is the later word
            desk = definition.rename(self.root, desk, was.renamed if was.title == desk.title else desk.title)
        self.registry[did] = desk
        if did in self.workers:
            with as_desk(did):
                self.workers[did].redefine(desk)
        self.enabled[did] = data["enabled"]
        log(f"{did}: {'changed' if there else 'added'}")
        self.save_roster()
        return did if not there else None

    def show(self, did, params):
        """The page that asked goes on to this desk."""
        by = params.get("by")
        if not isinstance(by, str) or not 0 < len(by) <= 40:
            return
        page = by.split(".")[0]
        last(self.pages, page, (did, time.time()))
        last(self.acks, by, did)

    def remove_desk(self, params):
        """The desk goes: its orchestrator session is archived, its folder is kept under removed/. Sessions its
        orchestrator started go on as they are."""
        did = params.get("desk")
        if not by_hand(params):
            return self.say(not_signed_in(params, "Remove a desk"))
        if did not in self.registry:
            return self.say("Nothing removed: that desk is gone already.")
        desk, w = self.registry[did], self.workers.get(did)
        try:
            if w:
                w.save()
                w.store.closed = True
            away = roster.put_away(self.root, did)
        except OSError as e:
            if w:
                w.store.closed = False
            return self.say(f"The {desk.name} was not removed: {e}.")
        for x in (self.registry, self.enabled, self.held, self.refused, self.unnamed, self.off_counts):
            x.pop(did, None)
        self.save_roster()
        self.broadcast.forget(did)
        log(f"{did}: removed")
        try:
            sids = roster.retire(self.root / roster.REMOVED, away)
        except OSError as e:  # brought back, the desk finds its session archived and makes another
            log(f"{did}: {e}")
            sids = []
        cfg = {"aoe": aoe_bin(), "profile": aoe_profile()}
        self.said, left = {}, []

        def archived(sid, code, why):
            if code:
                left.append(f"{sid} ({state.clip(' '.join(why.split()), 120)})")
                self.say(f"Removing the {desk.name} did not archive its orchestrator session, which may still run: {', '.join(left)}. "
                         "Archive it in aoe: the desk starts a new one when it is brought back.")
        for sid in sids:
            self.spawn(archive_argv(cfg, sid), lambda code, out, err, sid=sid: archived(sid, code, err or out))
        self.show(MANAGE, params)
        self.apply()

    def restore_desk(self, params):
        """A removed desk is back as it was, on or off, with a new orchestrator session."""
        name = params.get("folder")
        did = roster.desk_id(name)
        if not by_hand(params):
            return self.say(not_signed_in(params, "Bring a desk back"))
        if did in self.registry:
            return self.say(f"Not brought back: the {self.registry[did].name} has its place. Remove that one first.")
        title = next((r["title"] for r in roster.removed(self.root, self.templates) if r["folder"] == name), "")
        if title.casefold() in definition.names(self.templates, self.registry, did):
            return self.say(f"Not brought back: another desk is called {title} now. Rename that one first.")
        try:
            if did is None:
                raise OSError("no removed desk by that name")
            roster.bring_back(self.root, name)
        except OSError as e:
            return self.say(f"Not brought back: {e}.")
        self.registry[did] = self.templates.get(did) or definition.blank(did)
        self.read_definitions([did])
        self.save_roster()
        log(f"{did}: brought back")
        self.said = {}
        self.show(did, params)
        self.apply()

    # which desks are on --------------------------------------------------------------------
    def read_definitions(self, dids):
        """What each desk is and whether it is on. One that can't be known is held back, and read again at
        every tick."""
        for did in dids:
            try:
                desk, saved = definition.load(self.root, did, self.templates) or self.adopt(did)
            except definition.Bad as e:
                or_new = ", or delete it and the plugin writes a new one" if did in self.templates else ""
                self.hold(did, f"{definition.path(self.root, did)} can't be used: {e}. The file is left as it is, and the "
                               f"desk's data is kept. Correct the file{or_new}; the desk then starts within a minute.", False)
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

    def old_setting(self, did):
        """What the setting that turned a starter on or off before definitions still holds; None: never saved."""
        answer = self.call("config.get", {"key": setting_key(self.templates[did])})
        if not isinstance(answer, dict) or "value" not in answer:
            raise HostError({"message": "no value in the answer", "code": "config.get"})
        return answer["value"]

    def adopt(self, did):
        """The first definition of a starter: on unless the setting from before definitions says off. Nothing is
        written until aoe has answered (a null value is a setting never saved)."""
        if did not in self.templates:
            raise definition.Bad("it is not there")
        v = self.old_setting(did)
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
        if not by_hand(params):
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

    def rename_desk(self, params):
        """Another name for a desk, on the page and in the terminal view; its orchestrator goes on as it was."""
        did, name, by = params.get("desk"), params.get("name"), params.get("by")
        desk = self.registry.get(did)
        self.unnamed.pop(did, None)
        name = " ".join(name.split()) if isinstance(name, str) else ""
        why = None
        if not desk:
            why = "That desk is gone."
        elif not by_hand(params):
            why = not_signed_in(params, "Rename a desk")
        elif not definition.named(name):
            why = f'A name has 1 to {definition.LABEL_MAX} characters, all of them visible, and does not start with "-".'
        elif name.casefold() in definition.names(self.templates, self.registry, did):
            why = "Another desk has that name."
        else:
            try:
                desk = self.registry[did] = definition.rename(self.root, desk, name)
            except OSError as e:
                why = f"The name could not be saved: {e}."
        if why:
            log(f"{did}: not renamed: {why}")
            if desk:
                self.unnamed[did] = {"msg": why}
        elif did in self.workers:
            w = self.workers[did]
            w.desk = w.orch.desk = desk
        if isinstance(by, str) and 0 < len(by) <= 40:
            last(self.named, by, why or "")
        self.built.pop(did, None)
        self.apply()

    def message_desks(self, params):
        """The page's message to the desks it names. Never from the terminal, whose call an agent could make."""
        by = params.get("by")
        if not isinstance(by, str) or not 0 < len(by) <= 40:
            return log("desks.message: no token, nothing sent")
        if self.named.get(by) == "" or by == (self.broadcast.last or {}).get("id"):  # the page did not get the answer, and asks again
            why = None
        elif params.get("origin") != "dashboard":
            why = not_signed_in(params, "A message to the desks goes")
        else:
            why = self.broadcast.send(by, params.get("text"), params.get("desks"))
        if why:
            log(f"desks.message: {why}")
        last(self.named, by, why or "")
        self.push_page()
        if not why:
            self.each(lambda w: w.wake() if self.broadcast.state(w.desk.id) else None, "desks.message")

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
            if did not in self.workers:
                n += self.counts(did)["disk"]
        return n

    def counts(self, did):
        """roster.counts of a desk, for one that is off from its file, read again when it changed."""
        if did in self.workers:
            return roster.counts(self.workers[did].store.data)
        try:
            at = (self.root / did / "desk.json").stat().st_mtime
        except OSError:
            return roster.counts({})
        if self.off_counts.get(did, (None,))[0] != at:
            self.off_counts[did] = (at, roster.counts(roster.store(self.root, did) or {}))
        return self.off_counts[did][1]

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

    def soon(self, method):
        """A job of the desks' own, after the one at hand."""
        if self.threaded:
            self.jobs.put((method, {}))
        else:
            self.handle(method, {})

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
        if method in ("media.want", "media.stop"):  # at once, not behind a job: they change no state
            if isinstance(params, dict) and isinstance(params.get("desk"), str):
                (self.pieces.want if method == "media.want" else self.pieces.stop)(params)
            return
        (self.actions if method in PAGE_ACTIONS else self.jobs).put((method, params))

    def provider_call(self, method, params):
        """build.state is the Build desk's; desk.state {"desk": "build"} is the same command, for the desk it names."""
        name = method[len("provider."):]
        if name == "desks.media":
            return self.media_part(params)
        if name == "desks.view":
            if self.threaded and not self.started.wait(7):
                return {"ok": False, "error": "the desks are still starting"}
            with self.lock:
                if not self.unmoved():
                    self.seal.ready()
                return view.view(self, params)
        if name == "desks.act":
            if self.threaded and not self.started.wait(7):
                return {"ok": False, "error": "Nothing sent: the desks are still starting."}
            with self.lock:
                p = self.seal.opened(params)
                return {"ok": False, "error": REFUSED} if p is None else self.act(p)
        prefix, _, cmd = name.partition(".")
        if cmd not in CORE or not (prefix == definition.SHARED or prefix in self.by_prefix):
            raise LookupError(name)
        if self.threaded and not self.started.wait(max(CORE[cmd][1] / 1000 - 3, 1)):
            return {"ok": False, "error": "the desks are still starting; try again in a few seconds"}
        did = self.by_prefix.get(prefix)
        if prefix == definition.SHARED:
            did = params.get("desk") if isinstance(params, dict) else None
            if not isinstance(did, str) or did not in self.registry:
                ids = list(self.registry)
                some = ", ".join(ids[:20]) + (f" and {len(ids) - 20} more" if len(ids) > 20 else "")
                return {"ok": False, "error": f'{name}: "desk" is the desk it is for, one of {some}, '
                                              f"not {shown(did)}; nothing changed" if ids else NO_DESKS}
            method = f"provider.{self.registry[did].prefix}.{cmd}"
            params = {k: v for k, v in params.items() if k != "desk"}
        desk = self.registry.get(did)
        if not desk:
            return {"ok": False, "error": f"There is no {self.templates[did].title}: nothing done. The maintainer adds it on "
                                          "the Desks page."}
        w = self.workers.get(desk.id)
        if not w:
            return {"ok": False, "error": off_reason(desk, self.held.get(desk.id))}
        with as_desk(desk.id):
            return w.provider_call(method, params)

    def act(self, params):
        """What the maintainer sends in the terminal {method, desk, and what the page sends}: the same action as a click
        on the page, with its refusal, or what it says when done, as the reply."""
        p = params if isinstance(params, dict) else {}
        method, did = p.get("method"), p.get("desk")
        if not (isinstance(method, str) and isinstance(did, str) and method in view.ACTS):
            return {"ok": False, "error": "Nothing sent: the desks do not know this. Restart the Desks session."}
        if method in view.AT_WORK and did not in self.workers and not (method == "desk.pause" and did == "*"):
            desk = self.registry.get(did)
            return {"ok": False, "error": off_reason(desk, self.held.get(did)) if desk else "Nothing sent: that desk is gone."}
        if method in ("desk.set", "desk.rename") and did not in self.registry:
            return {"ok": False, "error": "Nothing sent: that desk is gone."}
        before = self.told(did)
        try:
            self.handle(method, {**view.typed(p), "origin": TERMINAL})
        except Exception as e:  # it may have been taken before that: no refusal
            log(f"{method} failed: {type(e).__name__}: {e}")
            return {"ok": False, "lost": True, "error": f"the desk failed on it ({type(e).__name__})"}
        new = next((text for m, text in self.told(did) if text and not any(m is x for x, _ in before)), None)
        if new and not new.startswith(DONE):
            return {"ok": False, "error": new}
        return {"ok": True, **({"note": new} if new else {})}

    def told(self, did):
        """What a page is told now of a click on the desk: each message, and its words."""
        w = self.workers.get(did)
        return [*((m, m[0]) for m in (w.msgs.values() if w else ())),
                *((x, x.get("msg")) for x in (self.said, self.refused.get(did, {}), self.unnamed.get(did, {})))]

    def run(self):
        self.threaded, self.main_thread = True, threading.get_ident()
        self.jobs.put(("__start__", {}))
        threading.Thread(target=self.sender, daemon=True).start()
        threading.Thread(target=self.serve_actions, daemon=True).start()
        threading.Thread(target=self.maker, daemon=True).start()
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
            try:
                self.send_next()
            except Exception as e:  # one thing that can't go never stops what comes after it
                log(f"sending to the page failed: {type(e).__name__}: {e}")
                time.sleep(1)

    def send_next(self):
        with self.out_ready:
            again = None
            while not self.outbox and (again := self.pieces.step()) is None:
                self.out_ready.wait(self.pieces.wait())
            if self.outbox:  # state goes before a piece, and takes the one that is up along
                (slot, sid), payload = next(iter(self.outbox.items()))
                del self.outbox[(slot, sid)]
            else:
                slot, sid, payload = "page", again, self.pieces.sent.get(again)
        if payload is not None:
            self.set_state(slot, sid, payload)

    def wake_sender(self):
        if self.threaded:
            with self.out_ready:
                self.out_ready.notify()
            return
        while (sid := self.pieces.step()) is not None and sid in self.pieces.sent:
            self.set_state("page", sid, self.pieces.sent[sid])

    # a card's pictures ---------------------------------------------------------------------
    def picture(self, did, fid):
        w = self.workers.get(did)
        return w.picture(fid) if w else None

    def media_part(self, params):
        """What a page's request gets of a card's picture {desk, id, at}: its bytes from `at` on, SLICE at most."""
        q = params if isinstance(params, dict) else {}
        did, fid, at = q.get("desk"), q.get("id"), number(q.get("at"))
        w = self.workers.get(did) if isinstance(did, str) else None
        got = w.picture_part(fid, at, SLICE) if w and isinstance(fid, str) and at is not None else None
        if not got or not got[1]:
            return {"gone": True}
        return {"at": at, "size": got[0], "b": base64.b64encode(got[1]).decode()}

    def make(self, did, key):
        if self.threaded:
            self.making.put((did, key))
        elif did in self.workers:
            self.workers[did].make_media(key)

    def maker(self):
        """The large forms of the cards' pictures, one file at a time and beside everything else."""
        while True:
            did, key = self.making.get()
            w = self.workers.get(did)
            try:
                if w:
                    w.make_media(key)
            except Exception as e:  # one card's media never stops the next one's
                log(f"{did}: media of {key}: {type(e).__name__}: {e}")

    def send_state(self, slot, sid, payload):
        if not self.threaded:
            self.set_state(slot, sid, payload)
            return
        with self.out_ready:
            self.outbox[(slot, sid)] = payload
            self.out_ready.notify()

    def set_state(self, slot, sid, payload):
        try:
            self.call("ui.state.set", {"slot": slot, "id": sid, "payload": self.pieces.add(sid, payload) if slot == "page" else payload})
            self.slot_sent[(slot, sid)] = payload
        except Exception as e:  # aoe keeps what it has
            log(f"ui.state.set {slot} {sid}: {type(e).__name__}: {e}")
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
            self.designing("tick")
            if not self.settled:
                self.read_roster()
                self.apply()
            elif self.held:
                self.read_definitions(list(self.held))
                self.apply()
            self.each(lambda w: w.tick(), "tick")
            self.phone.tell()
            self.sandbox_disk.watch(any(s.get("sandbox") for w in self.workers.values() for s in w.store.data["sessions"].values()))
            self.push_home()
        elif method == "__phone__":
            self.phone.tell()
        elif method == "__disk__":
            self.each(lambda w: w.push(), "push")
        elif method == "__spawned__":
            self.spawned(**params)
        elif method in ("__nudge__", "__release__", "__refresh__", "__relay__", "__media__", "__again__"):
            w = self.workers.get(params.get("desk"))
            if w:
                with as_desk(w.desk.id):
                    w.handle(method, params)
        elif method == "desk.set":
            self.set_enabled(params)
        elif method == "desk.rename":
            self.rename_desk(params)
        elif method == "desk.add":
            self.add_desks(params)
        elif method == "desk.remove":
            self.remove_desk(params)
        elif method in DESIGN_ACTIONS:
            self.design(method, params)
        elif method == "desk.restore":
            self.restore_desk(params)
        elif method == "desks.message":
            self.message_desks(params)
        elif method == "desk.open":
            self.open_desk(params)
        elif method == "desk.list":
            at = params.get("from")
            self.list_from = at if isinstance(at, int) and not isinstance(at, bool) else 0
            self.push_page()
        elif method == "session.status.changed" and self.designing("status", params.get("session_id"), params.get("to")):
            pass
        elif method in ("plugin.settings.changed", "session.status.changed", "session.lifecycle.changed"):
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
            before = self.told(did)
            with as_desk(did):
                w.handle(method, params)
            if params.get("home"):  # a refusal shows where the click was
                new = next((text for m, text in self.told(did) if text and not any(m is x for x, _ in before)), None)
                self.home_said = {did: (new, time.time())} if new else {}
                self.push_home()
            return
        desk = self.registry.get(did)
        log(off_reason(desk, self.held.get(did)) if desk else f"{method}: no desk {did!r}")

    def start(self):
        if self.fixed:
            self.each(lambda w: w.start(), "start")
            return
        if self.unmoved():
            log(self.wait_text())
        else:
            self.root.mkdir(parents=True, exist_ok=True)
            self.seal.ready()
            with contextlib.suppress(OSError):  # the compile line's, of 0.7
                (self.root / "compile-line.json").unlink()
            self.designing("load")
        self.broadcast.load()
        self.read_roster()
        self.apply()

    # the page: what waits on every desk, the list of them, and each desk as far as it fits ------
    def open_desk(self, params):
        """A page shows this desk: its body comes first. The page finds its token in "acks", with where it led
        (the overview, when there is no desk by that id any more)."""
        did = params.get("desk")
        self.built.pop(did, None)
        self.show(did if did in self.registry or did == MANAGE else ALL, params)
        self.push_page()

    def viewed(self):
        """The desks on the open pages, the one last opened first. A page says again that it is there when its
        desk is no longer among them (store.ts)."""
        since = time.time() - VIEWED_FOR
        dids = [did for did, at in reversed(self.pages.values()) if at > since and (did in self.registry or did == MANAGE)]
        return list(dict.fromkeys(dids)) or ([] if self.registry else [MANAGE])

    def desk_row(self, did):
        """A desk on its tab and on the overview: how many cards need the maintainer, what is under way, and in a
        word what else is to say ("why" a desk does not work)."""
        desk, w = self.registry[did], self.workers.get(did)
        told = self.broadcast.state(did)
        row = {"id": did, "title": desk.name, "icon": desk.icon, **({"own": True} if desk.own else {}), **({"told": told} if told else {})}
        if not w:
            return {**row, **({"state": "held", "why": state.clip(self.held[did][0], 200)} if did in self.held else {"state": "off"})}
        need, way, st = [] if w.setting_up() else w.needs_you(), w.under_way(), w.orch.st
        late = sum(bool((it.get("due") or {}).get("late")) for it in way)
        word = ("stopped" if st["status"] == "blocked" else "waits" if st["status"] == "waiting" else "setup" if w.setting_up()
                else "paused" if w.paused() else "busy" if st["status"] in ("thinking", "starting") else None)
        why = word == "stopped" and (w.orch.public().get("failure") or {}).get("reason")
        return {**row, **({"need": len(need)} if need else {}), **({"state": word} if word else {}),
                **({"paused": True} if w.paused() else {}),  # also while the word says that it stopped or waits
                **({"why": state.clip(why, 200)} if why else {}),
                **({"way": len(way), "first": slots.at_word(way[0].get("title") or way[0]["key"], 60)} if way else {}),
                **({"late": late} if late else {})}

    def waiting(self, whole=False):
        """The cards that wait for the maintainer, on every desk, the longest waiting first: in one line each, and
        without the question when they are many, so that none is missing while other desks' bodies do not fit.
        whole: all of them as they are, for the terminal view, which has no such limit."""
        rows = [state.waiting(did, it) for did, w in self.workers.items() if not w.setting_up() for it in w.needs_you()]
        rows.sort(key=lambda r: r.get("at") or "~")
        if whole or state.size(rows) <= WAITING_BYTES:
            return rows
        out, room = [], WAITING_BYTES
        for r in rows:
            r = {**{k: v for k, v in r.items() if k != "ask"}, "title": state.clip(r["title"], 60)}
            room -= state.size(r) + 2
            if room < 0:
                break
            out.append(r)
        return out

    def front(self):
        """What every page gets, whichever desk it shows: the list of desks, or as many from `list_from` on as fit in
        LIST_BYTES, with how many cards (`cards`) and what in all (`need`) waits for the maintainer; the cards
        that wait; the desks being designed that need the maintainer; and the count for aoe's sidebar."""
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
        drafts = self.designing("waiting") or []
        cards = sum(r.get("need", 0) for r in rows)
        need = cards + sum(r.get("state") in STUCK for r in rows) + len(drafts)
        message = self.broadcast.public()
        return {"desks": {"rows": shown, "from": at, "total": len(rows), "cards": cards, "need": need,
                          **({"message": message} if message else {}),
                          **({"named": dict(self.named)} if self.named else {}),
                          **({"drafts": len(drafts), "designs": [{k: x[k] for k in ("title", "icon", "state") if x.get(k)}
                                                                 for x in drafts[:DRAFTS_SHOWN]]} if drafts else {})},
                "waiting": self.waiting(), "aoe": {"count": need, "label": slots.need_text(need)}}

    def progress(self, room, title, note):
        """What is in progress on each desk of the list, and what it finished today, for the boxes on the overview:
        every desk's first item, then what is done, then each one's next item, while they fit."""
        dids = [r["id"] for r in self.front_sent["desks"]["rows"] if r["id"] in self.workers]
        lines = {did: self.workers[did].progress() for did in dids}
        out = {}

        def put(did, what, v):
            nonlocal room
            room -= state.size({did: {what: v}}) + 2
            if room < 0:
                return False
            box = out.setdefault(did, {})
            if what == "rows":
                box.setdefault("rows", []).append(v)
            else:
                box[what] = v
            return True

        def row(r):
            r = {**r, "title": slots.at_word(r["title"], title), "stage": state.clip(r["stage"], 40),
                 "note": note and slots.at_word(r["note"], note)}
            return {k: v for k, v in r.items() if v}

        for n in range(PROGRESS_ROWS):
            for did in dids:
                if n < len(lines[did][0]) and not put(did, "rows", row(lines[did][0][n])):
                    return out
            for did in dids if n == 0 else ():
                done = lines[did][1]
                if done and not put(did, "done", {"n": len(done), "titles": [slots.at_word(t, 60) for t in done[:DONE_SHOWN]]}):
                    return out
        return out

    def fitted(self, viewed, room):
        """The progress and the desks' bodies in one entry: the fullest progress that costs no desk any of its body."""
        *longer, least = (self.progress(*p) for p in PROGRESS)
        bodies = self.bodies(viewed, room - state.size(least))
        if any(self.pieces.reserve(did) for did in viewed):
            return least, bodies
        largest = max((state.size(had[1]) for had in self.built.values()), default=0)
        for progress in longer:
            left = room - state.size(progress)
            if largest > left - 100:
                continue
            same = self.bodies(viewed, left)
            if same.keys() == bodies.keys() and same.get(MANAGE) == bodies.get(MANAGE):
                return progress, same
        return least, bodies

    def manage_body(self, limit):
        """Manage desks: the ones to add, what removing each listed one would leave (its open cards
        and its sessions), and the ones removed before, the last ones as far as they fit."""
        away = roster.removed(self.root, self.templates)
        fit, room = [], REMOVED_BYTES
        for r in away:
            room -= state.size(r) + 2
            if room < 0:
                break
            fit.append(r)
        counts = {r["id"]: self.counts(r["id"]) for r in self.front_sent["desks"]["rows"]}
        body = {"v": 1, "manage": True,
                "starters": [{"id": did, "title": d.title, "icon": d.icon, "about": d.about}
                             for did, d in self.templates.items() if did not in self.registry],
                "counts": {did: [n["cards"], n["sessions"]] for did, n in counts.items() if n["cards"] or n["sessions"]},
                "removed": fit, **({"older": len(away) - len(fit), "where": str(self.root / roster.REMOVED)} if fit != away else {}),
                **({} if self.settled else {"wait": self.wait_text()}),
                **(self.designing("public") or {}),
                **(self.said if time.time() - self.said.get("msgAt", 0) < 120 else {})}
        return {**body, **(self.designing("full", limit - state.size(body) - 100) or {})}

    def pushed(self, w):
        """A desk changed: the page, when one shows that desk, or its tab changed."""
        did = w.desk.id
        if self.workers.get(did) is not w:  # a command that outlived Turn off leaves the page alone
            return
        self.built.pop(did, None)
        viewed = self.viewed()  # none: the pages are on the overview, from where any desk opens at once
        if not viewed or did in viewed or self.front() != self.front_sent or self.progress(*PROGRESS[0]) != self.progress_seen:
            self.push_page()
        self.push_home()

    def body(self, did, room):
        """A desk's part of the page, built again once the desk changed."""
        if did == MANAGE:
            return self.manage_body(room)
        w = self.workers.get(did)
        if not w:
            return off_body(self.registry[did], self.held.get(did), self.refused.get(did))
        had = self.built.get(did)
        if not had or had[0] is not w or state.size(had[1]) > room:
            with as_desk(did):
                self.built[did] = had = [w, w.payload(room), {}]
        return had[1]

    def packed(self, did, body, lean):
        """The body, packed when that is smaller; lean: without its `latest`."""
        had = self.built.get(did)
        made = had[2] if had and had[1] is body else {}
        if lean not in made:
            if lean:
                body = {k: v for k, v in body.items() if k != "latest"}
            made[lean] = min(body, state.pack(body), key=state.size)
        return made[lean]

    def bodies(self, viewed, room):
        """The desks the open pages show, and the others while they fit, so that a page has them at once. All as
        they are when that fits, with the room a piece of a picture asked for, else packed, without their `latest` when
        that leaves one out. One that does not fit even so is left out: its page asks for it, and so the two take turns."""
        spare = max((self.pieces.reserve(did) for did in viewed), default=0)
        plain = {did: self.body(did, room - 100) for did in dict.fromkeys([*viewed, *self.registry])}
        if state.size(plain) <= room - spare:
            return plain
        for lean in (False, True):
            out, left = {}, room
            for did, body in plain.items():
                best = self.packed(did, body, lean)
                size = state.size({did: best})
                if size <= left:
                    out[did] = best
                    left -= size
            if len(out) == len(plain):
                break
        return out

    def push_page(self):
        self.front_sent = self.front()
        self.progress_seen = self.progress(*PROGRESS[0])
        viewed = self.viewed()
        frame = {"v": 1, **self.front_sent, "viewed": viewed, "acks": dict(self.acks)}
        progress, bodies = self.fitted(viewed, state.LIMIT - state.MARGIN - state.size(frame) - 20)
        payload = {**frame, "progress": progress, "bodies": bodies}
        if payload != self.page_last:
            self.page_last = payload
            self.page_rev += 1
            self.send_state("page", slots.PAGE_ID, {**payload, "rev": self.page_rev})

    # the home pane -------------------------------------------------------------------------
    def push_home(self):
        """The dashboard overview's section: a box per desk that is on."""
        said = {did: text for did, (text, at) in self.home_said.items() if at > time.time() - SAID_FOR}
        sections = [{"desk": w.desk, "need": w.needs_you(),
                     "orch": w.orch.public(), "paused": w.paused(), "no_projects": w.no_projects, "setup": w.setting_up(),
                     "answered": w.answered(), "said": said.get(w.desk.id), "way": way, "done": done}
                    for w in self.workers.values() for way, done in [w.progress()]]
        for slot, sid, payload in slots.build_slots(sections, bool(self.registry) or not self.settled,
                                                    self.designing("waiting") or []):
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
