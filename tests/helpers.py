"""Shared test fixtures: a fake GitHub (no network, no gh) and object builders."""
import base64
import contextlib
import json
import os
import random
import struct
import subprocess
import threading
import zlib
from datetime import datetime, timedelta, timezone
from unittest import mock

from desk_core.config import Config
from desk_core.gh import Gh
from desk_terminal import aoe

REPO = "acme/widgets"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def png(w=4, h=3, noise=0):
    """A real PNG; with noise, about that many bytes of it."""
    if noise:
        w = h = max(4, int((noise / 3) ** 0.5))
    rows = b"".join(b"\0" + (random.Random(y).randbytes(w * 3) if noise else b"\x20\x60\xa0" * w) for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def t(days=0, hours=0, base=NOW):
    return (base - timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeGh:
    """The desk's own reads: who is signed in and the quota left."""

    def __init__(self, user="alice", rate=None):
        self.user = user
        self.rate, self.refused, self.fast = rate or {}, {}, None
        self.reads = []
        self.lists = {}

    get_shared = Gh.get_shared

    def get(self, path):
        self.reads.append(path)
        return {"login": self.user} if path == "user" else None

    def read_rate(self):
        self.reads.append("rate_limit")
        return self.rate

    def get_cached(self, path, etag=None):  # the GitHub watch's reads: nothing there
        return 200, self.get(path), None


def an_aoe(path, *flags):
    """A stand-in for the aoe CLI at `path`, whose `add --help` lists `flags`."""
    path.write_text("#!/bin/sh\n" + "".join(f"echo '      {f}'\n" for f in flags))
    path.chmod(0o755)
    return str(path)


@contextlib.contextmanager
def while_asked(lock, do):
    """While aoe is asked for its view flags, another thread has the state lock and runs `do`. Yields how often that was."""
    run, asked = subprocess.run, []

    def other():
        if lock.lock.acquire(timeout=5):
            lock.lock.release()
            with lock:
                do()
            asked.append(True)

    def ask(argv, *a, **kw):
        if argv[-1] != "--help":
            return run(argv, *a, **kw)
        t = threading.Thread(target=other)
        t.start()
        t.join()
        return subprocess.CompletedProcess(argv, 0, "      --structured-view\n      --terminal-view\n", "")
    with mock.patch("subprocess.run", ask):
        yield asked


def aoe_add(argv, answer):
    """(code, out, err) of an `aoe add`, with the line that aoe 1.32.0 ends with for a session in the structured view."""
    code, out, err = answer
    return code, f"{out}\nStructured session lifecycle is managed by the Daemon.\n" if code == 0 and "--agent" in argv else out, err


def by_terminal(host, params):
    """What the terminal view sends, signed as it does."""
    with mock.patch.dict(os.environ, DESK_DATA_DIR=str(host.root)):
        return host.provider_call("provider.desks.act", aoe.signed(params))


def cfg(**kw):
    return Config({"maintainer": "alice", **kw})


def empty_data():
    from desk_core.store import empty
    return empty()


def page_of(payload, did=None):
    """What a page shows of the desk it has open (the one last opened, else the first): that desk's body and the frame's fields."""
    frame = {k: v for k, v in payload.items() if k != "bodies"}
    body = payload["bodies"][did or (frame["viewed"] or list(payload["bodies"]))[0]]
    return {**(json.loads(zlib.decompress(base64.b64decode(body["z"]))) if "z" in body else body), **frame}
