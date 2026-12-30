"""One Desks program for a data folder: each keeps the desks in memory, so two would save over each other. The lock is the
system's, which frees it however the program ends; the file stays, and holds nobody off by itself."""
import fcntl
import os

from .rpc import log

FILE = "in-use.lock"
LOOK_EVERY = 0.5  # seconds between two tries for the folder
SAY_AFTER = 10  # seconds until the page says so: a program that outlived its aoe ends before that, most of the time
# A program whose aoe is gone ends with the job at hand, or after END_AFTER while that one waits (for a GitHub that can't be reached),
# or END_MOST later when something keeps the desks' lock. So whoever has the folder for GIVE_UP has an aoe that lives.
END_AFTER = 45
END_MOST = 30
GIVE_UP = 90  # until it is left to the other: one that waited on would have the desks as soon as the other one is stopped or updated

SAID = "Desks is already running in another aoe on this computer. To use it here, stop the other aoe, then restart this one."
STARTING = "the desks are still starting; try again in a few seconds"


def leave():
    os._exit(0)


def take(root):
    """The folder for this program, until it ends: the open file, or None while another program has it."""
    path = root / FILE
    try:
        root.mkdir(parents=True, exist_ok=True)
        # made first and opened again: in a folder mounted into a container, a lock on the handle that made the file is seen by nobody
        open(path, "a").close()
        f = open(path, "a")
    except OSError as e:
        log(f"{FILE} not made, so another Desks program would not be noticed: {e}")
        return True
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    except OSError as e:
        log(f"this folder has no locks, so another Desks program would not be noticed: {e}")
    return f
