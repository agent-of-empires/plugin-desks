"""The media a card shows: the session's pick of files it wrote in its own artifact folder
(screenshots, a recording), each with its caption. The desk copies them into its store when the card
is written, so they outlive the session, and deletes them with the item.

The page can only show data: and blob: images: aoe's page CSP is default-src 'none' with img-src
data: blob: and no media-src, so no video plays there (aoe issue #6911). An image goes as a
data: URL, shrunk when too big (ffmpeg, or macOS sips); a video goes as a poster frame (ffmpeg,
when installed) with its caption and, when the session gave one, the link to the recording."""
import base64
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import folder as folders
from .rpc import log

IMAGE_MAX = 36 * 1024  # raw bytes; base64 makes it about 48 KB of the 63 KB page payload
READ_MAX = 25 * 1024 * 1024
KEEP_MAX = 200 * 1024 * 1024  # all the copies of one desk
SHRINK_SIDES = (960, 720, 480, 360)
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
VIDEOS = (".mp4", ".mov", ".webm", ".m4v")


def run(argv):
    try:
        return subprocess.run(argv, capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def small(path):
    """A file the desk made itself, when it fits."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return data if len(data) <= IMAGE_MAX else None


def shrink(src):
    """A JPEG of the image no larger than IMAGE_MAX, else None."""
    with tempfile.TemporaryDirectory() as d:
        dst = os.path.join(d, "out.jpg")
        for side in SHRINK_SIDES:
            if shutil.which("ffmpeg"):
                ok = run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf", f"scale='min({side},iw)':-2",
                          "-q:v", "7", dst])
            elif shutil.which("sips"):
                ok = run(["sips", "-Z", str(side), "-s", "format", "jpeg", "-s", "formatOptions", "60", str(src),
                          "--out", dst])
            else:
                return None
            got = small(dst) if ok else None
            if got:
                return got
    return None


def poster(src):
    """A JPEG frame of a video no larger than IMAGE_MAX via ffmpeg, else None."""
    if not shutil.which("ffmpeg"):
        return None
    with tempfile.TemporaryDirectory() as d:
        dst = os.path.join(d, "out.jpg")
        for side in SHRINK_SIDES:
            for at in (["-ss", "0.5"], []):  # shorter than half a second: the first frame
                if run(["ffmpeg", "-y", "-loglevel", "error", *at, "-i", str(src), "-frames:v", "1",
                        "-vf", f"scale='min({side},iw)':-2", "-q:v", "7", dst]):
                    got = small(dst)
                    if got:
                        return got
                    break
    return None


def data_url(ctype, data):
    return f"data:{ctype};base64,{base64.b64encode(data).decode()}"


def copies(key):
    """The name of an item's folder of copies: its key, "/" and "#" as "~"."""
    return re.sub(r"[^A-Za-z0-9._-]", "~", key)


def room(root, size, shown):
    """Whether `size` more bytes fit under KEEP_MAX. Copies no open card shows make way, the oldest first."""
    files = sorted((f.stat().st_mtime, f.stat().st_size, f) for f in Path(root).glob("*/*"))
    total = size + sum(n for _, n, _ in files)
    for _, n, f in files:
        if total > KEEP_MAX and f"{f.parent.name}/{f.name}" not in shown:
            f.unlink()
            total -= n
    return total <= KEEP_MAX


def keep(root, key, card, folder, shown):
    """Copy the card's pick into <root>/<item>/<card>-<i>.<ext>, each copy's name on its pick ("kept").
    One that does not copy is read from the session's folder, as before. shown(): the copies the
    open cards show."""
    for i, p in enumerate(card["media"], 1):
        ext = os.path.splitext(p["file"])[1].lower()
        if p.get("kept") or ext not in IMAGES and ext not in VIDEOS:
            continue
        rel = f"{copies(key)}/{card['n']}-{i}{ext}"
        try:
            data = folders.read(folder, p["file"], READ_MAX)
            os.makedirs(root, mode=0o700, exist_ok=True)
            if not room(root, len(data), shown()):
                log(f"media: no room for a copy of {p['file']} ({key}); the card reads it from the session's folder")
                continue
            folders.write(root, rel, data)
        except OSError as e:
            log(f"media: {p['file']} ({key}) not copied: {e}")
            continue
        p["kept"] = rel


def drop(root, key):
    """The item went: its copies too."""
    shutil.rmtree(Path(root) / copies(key), ignore_errors=True)


def load(folder, picks, shrink_=shrink, poster_=poster, root=None):
    """[{kind, name, caption, link, src | poster | why}] for the page, in the pick's order, from the
    desk's copies in `root`, else the session's folder. ffmpeg and sips get a copy of their own,
    never a path in either."""
    def read(p):
        if root and p.get("kept") and folders.is_file(root, p["kept"]):
            return folders.read(root, p["kept"], READ_MAX)
        if folder is None:
            raise FileNotFoundError(p["file"])
        return folders.read(folder, p["file"], READ_MAX)

    def made(fn, name, data):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "in" + os.path.splitext(name)[1].lower())
            with open(src, "wb") as f:
                f.write(data)
            return fn(src)

    out = []
    for p in picks:
        ext = os.path.splitext(p["file"])[1].lower()
        item = {"name": os.path.basename(p["file"]), **({"caption": p["caption"]} if p.get("caption") else {}),
                **({"link": p["link"]} if p.get("link") else {})}
        try:
            raw = read(p) if ext in IMAGES or ext in VIDEOS else None
        except folders.TooLarge:
            raw = None
        except OSError:
            out.append({**item, "kind": "file", "why": "the session's file is gone"})
            continue
        if ext in IMAGES:
            if raw and len(raw) <= IMAGE_MAX:
                out.append({**item, "kind": "image", "src": data_url(IMAGES[ext], raw)})
                continue
            data = made(shrink_, p["file"], raw) if raw else None
            out.append({**item, "kind": "image", **({"src": data_url("image/jpeg", data)} if data
                                                    else {"why": "too large to show, and it would not shrink"})})
        elif ext in VIDEOS:
            frame = made(poster_, p["file"], raw) if raw else None
            out.append({**item, "kind": "video", **({"poster": data_url("image/jpeg", frame)} if frame else {}),
                        "why": "the page cannot play video; " + ("open the recording" if p.get("link")
                                                                 else "the session has the file")})
        else:
            out.append({**item, "kind": "file", "why": "not an image or a video"})
    return out
