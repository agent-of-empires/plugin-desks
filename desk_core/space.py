"""The disk the desks' data is on. Almost full, nothing new is taken, so that what is under way can still be saved."""
import errno
import os

FLOOR = 100 * 1024 * 1024  # or a tenth of a smaller volume; one that does not tell its size is never short
FULL = "the disk is full"


def short(folder):
    """The MB left on a disk that is almost full; else None."""
    try:
        st = os.statvfs(folder)
    except OSError:
        return None
    left = st.f_bavail * st.f_frsize
    return left // (1024 * 1024) if left < min(FLOOR, st.f_blocks * st.f_frsize // 10) else None


def why(e):
    """Why a save failed, in words."""
    return FULL if e.errno in (errno.ENOSPC, errno.EDQUOT) else f"the desk can't save right now ({e.strerror or type(e).__name__})"


def refused(what, why):
    """The sentence for a click; what: "Not sent" or "Nothing changed"."""
    if what == "Not sent":
        return f"Not sent: {why}. What you typed is still here. " + ("Free some space, then send it again." if why == FULL else "Send it again later.")
    return f"{what}: {why}. " + ("Free some space, then try again." if why == FULL else "Try again later.")
