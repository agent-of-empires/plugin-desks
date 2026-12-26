"""GB free on the disk sandboxes write to, where that is not the host's own. On a Mac, Docker and Podman keep
their containers in a virtual machine whose disk fills up on its own. On Linux containers share the host's disk,
and each of Apple's has a disk image on the Mac's: the check of the host's disk covers both."""
import json
import re
import subprocess
import sys
import threading
import time

from . import config
from .rpc import log

RUNTIMES = {"docker": "Docker", "podman": "Podman"}  # aoe's setting, also the CLI's name: what people call it
IMAGE = "ghcr.io/agent-of-empires/aoe-sandbox"
LABEL = f"{config.PLUGIN_ID}=sandbox-disk"  # finds a container that a timeout left behind
GONE = re.compile(r"no such image|unable to find image|image.*(not known|not found|does not exist)", re.I)
FULL = re.compile(r"no space left|enospc|not enough (free |disk )*space|insufficient (free |disk )*space|disk (is )?full", re.I)
FRESH = 60  # seconds a reading counts for a start
WATCHED = 5 * 60  # and for the page, while a sandbox is there and the disk is not low
OLD = 15 * 60  # past this it says nothing about the disk any more; until then a low one outlasts failed measurements
WAIT = 3  # seconds a start waits for a reading
TIMEOUT = 10  # for each command


class Unknown(Exception):
    """Why the disk could not be measured."""


class NoImage(Unknown):
    """The image is gone, maybe with the prune that made room, so an earlier low reading says nothing any more."""


def run(argv):
    """(exit code, stdout, stderr)"""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise Unknown(f"{argv[0]} did not answer in {TIMEOUT} seconds") from None
    except OSError as e:
        raise Unknown(f"{argv[0]}: {e.strerror or e}") from None
    return r.returncode, r.stdout, r.stderr


def free_gb(df):
    """The available column of `df -Pk /`, in the GB of Host.disk_free_gb."""
    m = re.search(r"\s(\d+)\s+\d+%\s+/\s*$", df)
    if not m:
        raise Unknown("df in the sandbox image gave no number")
    return int(m[1]) * 1024 / 1e9


def images(version):
    """The images aoe starts sandboxes from while its setting names none, as `aoe --version` tells them."""
    m = re.search(r"(\d+\.\d+)\.\d+(-[0-9A-Za-z.-]+)?", version)
    if not m:
        return [f"{IMAGE}:latest"]
    if (m[2] or "").startswith("-nightly"):
        return [f"{IMAGE}:nightly"]
    return [f"{IMAGE}:{m[0]}", *([] if m[2] else [f"{IMAGE}:{m[1]}"])]


class SandboxDisk:
    def __init__(self, aoe, changed=lambda: None):
        self.aoe, self.changed = aoe, changed  # the aoe CLI's path; called when the disk gets low or has room again
        self.lock = threading.Lock()
        self.at, self.free, self.runtime, self.why = 0, None, None, "not measured yet"
        self.separate = sys.platform == "darwin"
        self.reading = None  # an Event while a measurement runs

    def state(self):
        """{freeGB, floorGB, low, runtime?, unknown?}; None where the host's own disk is the one that counts."""
        floor = config.SANDBOX_DISK_FLOOR_GB
        if not self.separate or floor <= 0:
            return None
        with self.lock:
            free, runtime, why = self.free, self.runtime, self.why
            if free is not None and not self.younger(OLD):
                free, why = None, "the last reading is too old"
        out = {"freeGB": None if free is None else int(free), "floorGB": int(floor), "low": free is not None and free < floor}
        return {**out, **({"runtime": runtime} if runtime else {}), **({"unknown": why} if free is None else {})}

    def younger(self, age):
        return 0 <= time.time() - self.at < age

    def was_low(self):
        """By the last reading, however old."""
        return self.free is not None and self.free < config.SANDBOX_DISK_FLOOR_GB

    def refresh(self, age=FRESH, wait=0):
        """Measure again, beside everything else, when the last reading is older than `age` seconds. `wait`: how
        long to wait for it."""
        if sys.platform != "darwin" or config.SANDBOX_DISK_FLOOR_GB <= 0:
            return
        with self.lock:
            if self.younger(age):
                return
            done, start = self.reading, self.reading is None
            if start:
                done = self.reading = threading.Event()
        if start:
            try:
                threading.Thread(target=self.measure, args=(done,), daemon=True).start()
            except RuntimeError as e:
                self.settle(done, why=str(e))
        done.wait(wait)

    def watch(self, used):
        """Keep the reading the page shows current. `used`: a desk has a sandboxed session."""
        low = self.was_low()
        if used or low:
            self.refresh(FRESH if low else WATCHED)

    def measure(self, done):
        free = runtime = why = None
        separate = stands = True
        try:
            name = self.setting("sandbox.container_runtime")
            separate, runtime = name != "apple_container", RUNTIMES.get(name)
            if runtime:
                free = self.read(name)
            elif separate:
                why = "aoe did not say which container runtime it uses"
        except Exception as e:  # whatever went wrong, the disk is unknown
            why = str(e) if isinstance(e, Unknown) else f"{type(e).__name__}: {e}"
            stands = not isinstance(e, NoImage)
        self.settle(done, free, runtime, why, separate, stands)

    def settle(self, done, free=None, runtime=None, why=None, separate=True, stands=True):
        """Take what a measurement found. `why`: it failed, and where it `stands` a low reading of the same runtime
        counts until it is OLD."""
        with self.lock:
            low, said = self.was_low(), self.why
            if not (why and stands and low and self.younger(OLD) and runtime in (None, self.runtime)):
                self.at, self.free, self.runtime, self.separate = time.time(), free, runtime, separate
            self.why, self.reading = why, None
            changed = self.was_low() != low
        done.set()
        if why and why != said:
            log(f"free space for sandboxes not measured: {why}")
        if changed:
            self.changed()

    def setting(self, key):
        _code, out, _err = run([self.aoe(), "--no-autostart", "settings", "explain", key])
        line = next((x for x in out.splitlines() if x.startswith(f"{key} = ")), None)
        try:
            return json.loads(line.split(" = ", 1)[1]) if line else None
        except ValueError:
            return None

    def read(self, name):
        """From a container of its own, so that no session's is touched. --pull=never: aoe pulls the image, not the desk."""
        own = self.setting("sandbox.default_image")
        tags = [own.strip()] if isinstance(own, str) and own.strip() else images(run([self.aoe(), "--no-autostart", "--version"])[1])
        for image in tags:
            code, out, err = run([name, "run", "--rm", "--network=none", "--pull=never", f"--label={LABEL}", "--entrypoint=df", image, "-Pk", "/"])
            if code == 0:
                return free_gb(out)
            if FULL.search(err):  # no room left even for this container
                return 0.0
        said = (err.strip().splitlines() or [f"exit {code}"])[0]
        raise (NoImage if GONE.search(err) else Unknown)(f"{name} could not run {image}: {said[:200]}")
