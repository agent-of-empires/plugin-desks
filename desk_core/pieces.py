"""The large pictures, sent to the page in pieces (docs/framework.md "Pictures").

The page has one entry of at most 64 KiB for every desk and gets no data back from an action. So a page asks
for a range of a file by its id (media.want), and the host's sender adds one piece of it to the page entry it
sends, beside the desk's state and never in it: {"piece": {id, at, size, b}}. The page reads the entry, and its
next media.want is also the word that it has this one. So nothing is sent that nobody asked for, and a page
that closes just stops asking.

Every open page reads the same entry. Each has its own want, they take turns, and a piece stays until each
page waiting for it has asked on, at most HOLD seconds: then it counts as gone, until it asks again.

State goes first: it is sent the moment it changes, with the piece that is up added to it, and a piece
only takes the room the state leaves: on a full desk the pieces are small and the pictures slow."""
import base64
import re
import threading
import time

from .state import LIMIT, bare, compact as size

HOLD = 1.0  # seconds a piece waits for the pages it is for
PAGES_MAX = 8  # pages asking at once
SMALL = 6 * 1024  # bytes of a file in a piece; with less room than that, the state is asked for some
LEAST = 512  # with less than that a piece waits
RESERVE = 12 * 1024  # of the entry, which the state then leaves free when it can (state.make_room)
MARGIN = 512  # for the host's own count of the entry
KEPT = 2  # files held in memory, each at most media.PLAY_MAX
ID = re.compile(r"[a-z0-9]{1,32}")


def number(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def lean(payload):
    """The entry with what its open pages show alone: the desks sent along, and the items sent along with each desk,
    so that a page opens them with no wait, make way for a piece. The page keeps those it has."""
    return {**payload, "bodies": {did: {k: v for k, v in body.items() if k != "details"}
                                  for did, body in payload["bodies"].items() if did in payload["viewed"]}}


class Pieces:
    """find(desk, id): the file's bytes, or None for one no open card of the desk shows. entry(desk): the page
    entry the desk is on. again(desk): have the desk's state built and sent again, with reserve() left free.
    wake(): have the sender look at step()."""

    def __init__(self, find, entry, again, wake, clock=time.monotonic):
        self.find, self.entry, self.again, self.wake, self.clock = find, entry, again, wake, clock
        self.lock = threading.Lock()
        self.wants = {}  # page -> {desk, id, at} or {desk, say}, the one asked longest ago first
        self.up = None  # the piece in the entry: {desk, entry, since, id, at, end} or {.., say}
        self.sent = {}  # entry -> its last payload, with no piece
        self.files = {}  # (desk, id) -> bytes
        self.tight = set()  # desks whose state was asked for RESERVE

    # what a page asks, on the thread that reads the host ---------------------------------------
    def want(self, params):
        page, fid, at = str(params.get("page") or ""), str(params.get("id") or ""), number(params.get("at"))
        if not ID.fullmatch(page) or not ID.fullmatch(fid) or at is None:
            return
        self.ask(page, {"desk": params.get("desk"), "id": fid, "at": at})

    def say(self, page, desk, what):
        """An answer for one page that is no part of a file: the media of a card it asked about."""
        if ID.fullmatch(page):
            self.ask(page, {"desk": desk, "say": {"page": page, "desk": desk, **what}})

    def ask(self, page, want):
        with self.lock:
            self.wants.pop(page, None)
            if len(self.wants) < PAGES_MAX:
                self.wants[page] = want
        self.wake()

    def stop(self, params):
        with self.lock:
            self.wants.pop(str(params.get("page") or ""), None)
        self.wake()

    def reserve(self, desk):
        """Bytes of the entry the desk's state should leave free: only while a page waits for a piece that had little."""
        with self.lock:
            return RESERVE if desk in self.tight else 0

    # what goes up, on the sender's thread --------------------------------------------------------
    def waiting(self):
        """The pages that still want what is up."""
        u = self.up
        return [p for p, w in self.wants.items() if u and w["desk"] == u["desk"] and (
            w.get("say") is u["say"] if "say" in u else w.get("id") == u["id"] and u["at"] <= w["at"] < max(u["end"], u["at"] + 1))]

    def step(self):
        """Another piece up when it is time, or none: the entry to send again, else None."""
        with self.lock:
            if self.up:
                late = self.waiting()
                if late and self.clock() - self.up["since"] < HOLD:
                    return None
                for p in late:
                    del self.wants[p]
            page = next(iter(self.wants), None)
            if page is None:
                was, self.up = self.up, None
                self.files.clear()
                tight, self.tight = self.tight, set()
                for desk in tight:  # its state whole again
                    self.again(desk)
                return was["entry"] if was else None
            w = self.wants[page]
            self.up = {**w, "entry": self.entry(w["desk"]), "since": self.clock(), "end": w.get("at", 0)}
            return self.up["entry"]

    def wait(self):
        """Seconds until step() has something to do with no page asking: None for never."""
        with self.lock:
            return max(0.01, HOLD - (self.clock() - self.up["since"])) if self.up else None

    def bytes_of(self, desk, fid):
        data = self.files.get((desk, fid))
        if data is None:
            data = self.find(desk, fid)
            if data is not None:
                while len(self.files) >= KEPT:
                    self.files.pop(next(iter(self.files)))
                self.files[(desk, fid)] = data
        return data

    def add(self, entry, payload):
        """The payload as it goes into the entry: with the piece that is up, in the room there is."""
        self.sent[entry] = payload
        with self.lock:
            u = self.up
        if not u or u["entry"] != entry:
            return payload
        shown = lean(payload)
        left = LIMIT - MARGIN - size(shown)
        if "say" in u:
            for what in (u["say"], bare(u["say"])):
                if size(what) + 10 <= left:
                    return {**shown, "piece": what}
            self.crowded(u["desk"])
            return payload
        data = self.bytes_of(u["desk"], u["id"])
        if data is None or u["at"] >= len(data):
            return {**shown, "piece": {"id": u["id"], "gone": True}}
        n = min((left - 150) // 4 * 3, len(data) - u["at"])
        if n < min(SMALL, len(data) - u["at"]):
            self.crowded(u["desk"])
        if n < min(LEAST, len(data) - u["at"]):
            return payload
        with self.lock:
            u["end"] = u["at"] + n
        return {**shown, "piece": {"id": u["id"], "at": u["at"], "size": len(data),
                                  "b": base64.b64encode(data[u["at"]:u["end"]]).decode()}}

    def crowded(self, desk):
        """Have the desk's state built again with what room it can make, once until the pages have their pictures."""
        if desk not in self.tight:
            self.tight.add(desk)
            self.again(desk)
