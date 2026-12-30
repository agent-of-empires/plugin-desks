"""The media a card shows: the session's pick of files it wrote in its own artifact folder
(screenshots, a recording), each with its caption. The desk copies them into its store when the card
is written, so they outlive the session, and deletes them with the item.

A page's state is at most 64 KiB, and some browsers play no H.264. So each
file is kept in up to five forms, beside its copy:
- small: a preview of at most PREVIEW_MAX bytes, in the card's payload itself;
- full: the picture, sharp enough to read a desktop screenshot's text;
- still and film: a frame of a video, and the video itself, with its sound;
- play: the video as a silent animated image, for a browser that plays no MP4.
The payload names all but the first by an id ("ref"), and the page asks for them with the worker request
`desks.media`, and for the copy itself ("orig") to zoom into.
ffmpeg makes them; macOS sips can make a still picture's; with neither, a picture goes as it is when
it is at most PLAY_MAX, and a video is a plain sentence."""
import base64
import contextlib
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import folder as folders
from .rpc import log
from .space import short

READ_MAX = 25 * 1024 * 1024  # a session's file
KEEP_MAX = 200 * 1024 * 1024  # all the copies of one desk
PIXELS_MAX = 50_000_000  # a picture's or a frame's width times height, checked before it is decoded
PREVIEW_MAX = 2 * 1024  # raw bytes; four are about 11 KB of the payload
FULL_MAX = 600 * 1024  # a picture or a still frame
PLAY_MAX = 1536 * 1024  # a moving picture, or a file sent as it is
FILM_MAX = 12 * 1024 * 1024  # a video as MP4
AS_IS = 200 * 1024  # a picture this small is sent as it is
ORIG_MAX = 12 * 1024 * 1024  # a picture's original, for the page that zooms in
SECONDS_MAX = 30  # of a video as a moving picture; the rest is cut off
FILM_SECONDS = 180  # and of one as MP4
LOOK_TIME = 6  # seconds for one file while card.put waits; four go side by side
STILL_TIME, PLAY_TIME = 20, 60  # seconds for one ffmpeg run after that, and PLAY_TIME for a look that was too slow
FILM_TIME = 240  # and for one that makes an MP4

IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
VIDEOS = (".mp4", ".mov", ".webm", ".m4v")
TYPES = {"webp": "image/webp", "jpg": "image/jpeg", "avif": "image/avif", "gif": "image/gif", "png": "image/png",
         "mp4": "video/mp4"}
LOOKED = ("kind", "w", "h", "at", "secs", "note")  # what look() says of a file that a card's pick keeps
FORMS = ("small", "full", "still", "film", "play")
FILM_SIDE, AUDIO_BITS = 1920, 96_000
SMALL = ((200, 35), (200, 15), (160, 10), (120, 5), (80, 5))  # (longest side, WebP quality), until it fits
FULL = ((1920, 8000, 75), (1920, 8000, 55), (1440, 6000, 55), (1080, 4500, 45), (720, 3000, 40))
NO_FFMPEG = "the desk has no ffmpeg, which makes the moving picture"
UNREADABLE = "the file could not be read as a picture or a video"


class Bad(Exception):
    """Why a file can't be shown, for the page and for card.put's reply; the forms that could be made all the same."""

    def __init__(self, why, forms=None):
        super().__init__(why)
        self.forms = forms or {}


class Slow(Bad):
    """Nothing known against the file: the machine was too busy to say in time."""


def mb(n):
    return f"{n / 1024 / 1024:.1f} MB"


# ffmpeg and sips --------------------------------------------------------------------------------

def run(argv, timeout):
    """The command's output, else None. It is nobody's foreground work: niced, with no stdin."""
    nice = ["nice", "-n", "10"] if shutil.which("nice") else []
    try:
        r = subprocess.run([*nice, *argv], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def has_ffmpeg():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


@functools.lru_cache(maxsize=1)
def _encoders():
    out = run(["ffmpeg", "-hide_banner", "-encoders"], 10)
    if out is None:
        raise OSError("ffmpeg did not name its encoders")  # not kept: asked again for the next file
    return set(out.decode(errors="replace").split())


def encoders():
    """The names of ffmpeg's encoders: which of WebP and AVIF it can write depends on its build."""
    try:
        return _encoders()
    except OSError:
        return set()


def sniff(data):
    """(kind, ffmpeg's format) by the file's first bytes, never by its name: ffmpeg would follow the paths a
    playlist names. None for anything else."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "png_pipe"
    if data.startswith(b"\xff\xd8\xff"):
        return "image", "jpeg_pipe"
    if data.startswith((b"GIF87a", b"GIF89a")):  # one that loops is a moving picture
        return ("video" if b"NETSCAPE2.0" in data[:4096] and has_ffmpeg() else "image"), "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image", "webp_pipe"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "video", "matroska"
    if data[4:8] in (b"moov", b"mdat", b"wide", b"free") or (
            data[4:8] == b"ftyp" and data[8:12] not in (b"avif", b"avis", b"heic", b"heix", b"mif1", b"msf1")):
        return "video", "mov"
    return None


def source(fmt, src):
    return ["-protocol_whitelist", "file", "-f", fmt, "-i", src]


def probe(fmt, src, timeout):
    """(width, height, seconds or None) of what ffmpeg reads in the file."""
    out = run(["ffprobe", "-v", "error", *source(fmt, src), "-select_streams", "v:0", "-of", "json",
               "-show_entries", "stream=width,height,duration:format=duration"], timeout)
    try:
        got = json.loads(out)
        s = got["streams"][0]
        w, h = int(s["width"]), int(s["height"])
    except (TypeError, ValueError, LookupError):
        raise Bad(UNREADABLE) from None
    if not 0 < w * h <= PIXELS_MAX:
        raise Bad(f"{w} by {h} pixels is too many (at most {PIXELS_MAX // 1_000_000} million)")
    for d in (s.get("duration"), (got.get("format") or {}).get("duration")):
        with contextlib.suppress(TypeError, ValueError):
            if float(d) > 0:
                return w, h, float(d)
    return w, h, None


def seconds(fmt, src, timeout):
    """A recording that does not say how long it is (a browser's WebM): its last packet's time."""
    out = run(["ffprobe", "-v", "error", *source(fmt, src), "-select_streams", "v:0",
               "-show_entries", "packet=pts_time", "-of", "csv=p=0"], timeout) or b""
    times = [float(x) for x in re.findall(rb"^([\d.]+)", out, re.M)]
    return max(times, default=0.0) or None


def duration(fmt, src):
    """Its seconds, else None."""
    with contextlib.suppress(Bad):
        return probe(fmt, src, STILL_TIME)[2] or seconds(fmt, src, STILL_TIME)
    return None


def made(argv, dst, most, timeout):
    """What the command wrote at dst, when it did and it fits."""
    if run([*argv, dst], timeout) is None:
        return None
    try:
        with open(dst, "rb") as f:
            data = f.read(most + 1)
    except OSError:
        return None
    return data if 0 < len(data) <= most else None


def frame(fmt, src, d, w, h, q, most, timeout, at=None):
    """(extension, bytes) of one frame, no larger than w by h pixels, else None."""
    webp = "libwebp" in encoders()
    ext = "webp" if webp else "jpg"
    # WebP's quality counts up to 100, the JPEG encoder's down to 2
    how = ["-c:v", "libwebp", "-quality", str(q)] if webp else ["-q:v", str(round(31 - q * 0.36))]
    data = made(["ffmpeg", "-y", "-loglevel", "error", *(["-ss", f"{at:.2f}"] if at else []), *source(fmt, src),
                 "-frames:v", "1", "-vf", fit(w, h), "-map_metadata", "-1", *how], os.path.join(d, f"out.{ext}"), most, timeout)
    return (ext, data) if data else None


def fit(w, h):
    return f"scale=w='min({w},iw)':h='min({h},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"


def sips(src, d, side, q, most, timeout):
    data = made(["sips", "-Z", str(side), "-s", "format", "jpeg", "-s", "formatOptions", str(q), src, "--out"],
                os.path.join(d, "out.jpg"), most, timeout)
    return ("jpg", data) if data else None


def moving(fmt, src, d):
    """(extension, bytes) of the video's first SECONDS_MAX seconds as an animated image, else None. AVIF is
    a video codec and the smallest by far; WebP and GIF are for an ffmpeg that can't write it."""
    have, tries = encoders(), []
    if "libsvtav1" in have:
        tries += [("avif", 8, side, ["-c:v", "libsvtav1", "-preset", "8", "-crf", crf, "-pix_fmt", "yuv420p"], "")
                  for side, crf in ((1280, "45"), (960, "52"))]
    if "libwebp_anim" in have:
        tries += [("webp", fps, side, ["-c:v", "libwebp_anim", "-quality", q], "")
                  for fps, side, q in ((8, 720, "50"), (5, 600, "30"))]
    tries += [("gif", fps, side, [], ",split[a][b];[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=none")
              for fps, side in ((5, 640), (3, 420))]
    for ext, fps, side, how, more in tries:
        data = made(["ffmpeg", "-y", "-loglevel", "error", "-t", str(SECONDS_MAX), *source(fmt, src), "-an",
                     "-vf", f"fps={fps},{fit(side, side)}{more}", "-map_metadata", "-1", *how, "-loop", "0"],
                    os.path.join(d, f"play.{ext}"), PLAY_MAX, PLAY_TIME)
        if data:
            return ext, data
    return None


def films(fmt):
    """Whether a video of this format becomes an MP4: a GIF that loops stays an image."""
    return fmt != "gif" and "libx264" in encoders()


def is_film(fmt, src):
    """Whether what is in the file plays everywhere as it is: H.264 up to FILM_SIDE, with AAC or no sound."""
    out = run(["ffprobe", "-v", "error", *source(fmt, src), "-of", "json",
               "-show_entries", "stream=codec_type,codec_name,pix_fmt,width,height"], STILL_TIME)
    try:
        streams = json.loads(out)["streams"]
        v = next(s for s in streams if s["codec_type"] == "video")
        a = next((s for s in streams if s["codec_type"] == "audio"), {"codec_name": "aac"})
        return (v["codec_name"], v["pix_fmt"], a["codec_name"]) == ("h264", "yuv420p", "aac") and max(v["width"], v["height"]) <= FILM_SIDE
    except (TypeError, ValueError, LookupError, StopIteration):
        return False


def film(fmt, src, d, secs):
    """("mp4", bytes) of the video's first FILM_SECONDS seconds with its sound, else None. Three minutes of a browser
    are 3 to 4 MB; text that scrolls all the time needs the second try, a camera's picture the third, which gets
    fewer pixels and only the bits a second that fit."""
    secs = min(secs or FILM_SECONDS, FILM_SECONDS)
    fits = int(FILM_MAX * 8 * 0.93 / secs) - AUDIO_BITS
    x264 = ["-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-pix_fmt", "yuv420p", "-fpsmax", "30"]
    sound = ["-c:a", "aac", "-b:a", str(AUDIO_BITS), "-ac", "2"]
    tries = [["-c", "copy"]] if is_film(fmt, src) else []
    tries += [[*x264, "-vf", fit(FILM_SIDE, FILM_SIDE), "-crf", crf, *sound] for crf in ("25", "29")]
    tries.append([*x264, "-vf", fit(1280, 1280), "-crf", "25", "-maxrate", str(fits), "-bufsize", str(fits * 4), *sound])
    for how in tries:
        data = made(["ffmpeg", "-y", "-loglevel", "error", "-t", str(FILM_SECONDS), *source(fmt, src), "-map", "0:v:0",
                     "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1", *how, "-movflags", "+faststart"],
                    os.path.join(d, "film.mp4"), FILM_MAX, FILM_TIME)
        if data:
            return "mp4", data
    return None


# one file ---------------------------------------------------------------------------------------

@contextlib.contextmanager
def alone(data, name):
    """A folder of its own holding the bytes: ffmpeg and sips never get a path in the session's folder or the store."""
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in" + os.path.splitext(name)[1].lower())
        with open(src, "wb") as f:
            f.write(data)
        yield d, src


def cut(secs, most):
    """What the page says of a video longer than it shows, else None."""
    return f"Shortened: the first {most} of {round(secs)} seconds." if secs and secs > most + 0.5 else None


def look(data, name, limit=LOOK_TIME):
    """What card.put has to know of a file while it waits: {kind, small: (extension, bytes), w, h, at, secs (of a video
    longer than its moving picture), note}. Making the
    preview decodes the file, so one that can't be shown is known now. Bad says why it can't, Slow that it took more
    than `limit` seconds."""
    got = sniff(data)
    if not got:
        raise Bad(UNREADABLE)
    kind, fmt = got
    until = time.monotonic() + limit

    def left():
        n = until - time.monotonic()
        if n <= 0:
            raise Slow(f"reading it took more than {limit} seconds")
        return n
    with alone(data, name) as (d, src):
        if not has_ffmpeg():
            if kind == "video":
                raise Bad(NO_FFMPEG)
            small = None
            if shutil.which("sips"):
                small = next(filter(None, (sips(src, d, s, q, PREVIEW_MAX, left()) for s, q in SMALL)), None)
                if not small:
                    left()
                    raise Bad(UNREADABLE)
            elif len(data) > PLAY_MAX:
                raise Bad(f"{mb(len(data))} is too large to show as it is (at most {mb(PLAY_MAX)}), and the desk has no "
                          "ffmpeg to make it smaller")
            return {"kind": kind, **({"small": small} if small else {})}

        def measured(fmt, path):
            try:
                return probe(fmt, path, left())
            except Bad:
                left()  # it ran out of time, which says nothing of the file
                raise
        w, h, secs = measured(fmt, src)
        out = {"kind": kind, "w": w, "h": h}
        if kind == "video":
            secs = secs or seconds(fmt, src, left())
            if secs and secs > SECONDS_MAX + 0.5:
                out["secs"] = round(secs)
            if note := cut(secs, FILM_SECONDS if films(fmt) else SECONDS_MAX):
                out["note"] = note
            out["at"] = round(min(secs or 0, SECONDS_MAX) / 2, 2)
        for side, q in SMALL:
            small = frame(fmt, src, d, side, side, q, PREVIEW_MAX, left(), out.get("at"))
            if small:
                # a phone keeps a picture on its side, with a note to turn it: ffmpeg does, and so do browsers, but
                # ffprobe gives the size it is kept in
                if w != h:
                    sw, sh, _ = measured({"webp": "webp_pipe", "jpg": "jpeg_pipe"}[small[0]], os.path.join(d, f"out.{small[0]}"))
                    if sw != sh and (sw > sh) != (w > h):
                        out.update(w=h, h=w)
                return {**out, "small": small}
        left()
    raise Bad(UNREADABLE)


def convert(data, name, at=None):
    """The large forms, {form: (extension, bytes)}: "full" of a picture, "still", "film" and "play" of a video.
    Bad when there is none to show."""
    kind, fmt = sniff(data) or (None, None)
    if not kind:
        raise Bad(UNREADABLE)
    if kind == "image" and len(data) <= (AS_IS if has_ffmpeg() or shutil.which("sips") else PLAY_MAX):
        return {"full": ({"png_pipe": "png", "jpeg_pipe": "jpg", "webp_pipe": "webp", "gif": "gif"}[fmt], data)}
    with alone(data, name) as (d, src):
        if not has_ffmpeg():
            got = next(filter(None, (sips(src, d, w, q, FULL_MAX, STILL_TIME) for w, _h, q in FULL)), None)
            if kind == "video" or not got:
                raise Bad(NO_FFMPEG if kind == "video" else UNREADABLE)
            return {"full": got}
        still = next(filter(None, (frame(fmt, src, d, w, h, q, FULL_MAX, STILL_TIME, at) for w, h, q in FULL)), None)
        if kind == "image":
            if not still:
                raise Bad("no sharp picture could be made of it")
            return {"full": still}
        forms_ = {"still": still} if still else {}
        if films(fmt) and (mp4 := film(fmt, src, d, duration(fmt, src))):
            forms_["film"] = mp4
        play = moving(fmt, src, d)
        if not play and "film" in forms_:
            return forms_
        if not play:
            raise Bad("no moving picture could be made of it; only a frame of it shows", forms_)
        return {**forms_, "play": play}


# a card's pick ----------------------------------------------------------------------------------

def shortened(note):
    """What the orchestrator hears of a recording that is cut off."""
    return f"{note[0].lower()}{note[1:]} Cut the recording to what matters, or say in the body what the rest shows"


def prepare(folder, picks):
    """look() at each picked file, side by side: card.put waits for it. Returns (what each showed, None for one that is
    no picture or video; what the orchestrator has to hear about each)."""
    def one(p):
        ext = os.path.splitext(p["file"])[1].lower()
        if ext not in IMAGES and ext not in VIDEOS:
            return None, f"it shows as a name only: not a picture ({', '.join(IMAGES)}) or a video ({', '.join(VIDEOS)})"
        try:
            got = look(folders.read(folder, p["file"], READ_MAX), p["file"])
        except folders.TooLarge:
            return {"why": f"over {mb(READ_MAX)}, the most the desk takes"}, f"can't be shown: over {mb(READ_MAX)}"
        except OSError:
            return {"why": UNREADABLE}, f"can't be shown: {UNREADABLE}"
        except Slow as e:  # looked at again beside the jobs, with more time (worker.make_media)
            return {}, f"{e}; the desk goes on with it, and an event says so if it can't be shown or is shortened"
        except Bad as e:
            return {"why": str(e)}, f"can't be shown: {e}"
        return got, shortened(got["note"]) if got.get("note") else None
    with ThreadPoolExecutor(max_workers=4) as pool:
        got = list(pool.map(one, picks))
    return [g for g, _ in got], [f"media: {p['file']}: {w}" for p, (_, w) in zip(picks, got) if w]


def data_url(ctype, data):
    return f"data:{ctype};base64,{base64.b64encode(data).decode()}"


def copies(key):
    """The name of an item's folder of copies: its key, "/" and "#" as "~"."""
    return re.sub(r"[^A-Za-z0-9._-]", "~", key)


def room(root, size, shown):
    """Whether `size` more bytes fit under KEEP_MAX. Copies no open card shows make way, the oldest first; the forms
    of a copy stay as long as it does."""
    files = sorted((f.stat().st_mtime, f.stat().st_size, f) for f in Path(root).glob("*/*"))
    total = size + sum(n for _, n, _ in files)
    for _, n, f in files:
        if total > KEEP_MAX and not any(f"{f.parent.name}/{f.name}.".startswith(f"{s}.") for s in shown if s):
            f.unlink()
            total -= n
    return total <= KEEP_MAX and short(root) is None


def put(root, rel, data, shown):
    """A file into the store, when there is room."""
    os.makedirs(root, mode=0o700, exist_ok=True)
    if not room(root, len(data), shown):
        return False
    folders.write(root, rel, data)
    return True


def keep(root, key, card, folder, shown, looked=None):
    """Copy the card's pick into <root>/<item>/<card>-<i>.<ext>, each copy's name on its pick ("kept"), with what
    look() found: its preview beside it, the rest on the pick. One that does not copy shows from the session's
    folder, small only. shown(): the copies the open cards show."""
    for i, p in enumerate(card["media"], 1):
        ext = os.path.splitext(p["file"])[1].lower()
        if p.get("kept") or ext not in IMAGES and ext not in VIDEOS:
            continue
        got = looked[i - 1] if looked else None
        if got:
            p.update({k: got[k] for k in (*LOOKED, "why") if got.get(k)})
        if p.get("why"):
            continue
        rel = f"{copies(key)}/{card['n']}-{i}{ext}"
        try:
            data = folders.read(folder, p["file"], READ_MAX)
            if not put(root, rel, data, {*shown(), rel}):
                log(f"media: no room for a copy of {p['file']} ({key}); the card reads it from the session's folder")
                continue
            if got and got.get("small"):
                put(root, f"{rel}.small.{got['small'][0]}", got["small"][1], {*shown(), rel})
        except OSError as e:
            log(f"media: {p['file']} ({key}) not copied: {e}")
            continue
        p["kept"] = rel


def drop(root, key):
    """The item went: its copies too."""
    shutil.rmtree(Path(root) / copies(key), ignore_errors=True)


# what the page gets -----------------------------------------------------------------------------

def forms(root, rel):
    """The forms of a copy that are in the store: {form: (its file, extension, stat)}."""
    out = {}
    for form in FORMS:
        for ext in TYPES:
            f = f"{rel}.{form}.{ext}"
            with contextlib.suppress(OSError):
                out[form] = (f, ext, folders.stat(root, f))
                break
    return out


def ref(f, ctype, st):
    """What the page asks for a file by: an id that says nothing of where it is, its type and its size."""
    return {"id": hashlib.sha256(f"{f}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16],
            "type": ctype, "size": st.st_size}


def original(root, p, full):
    """The copy of a picture, when it shows more than the form made of it and is not too large for the page."""
    ctype = IMAGES.get(os.path.splitext(p["kept"])[1])
    with contextlib.suppress(OSError):
        st = folders.stat(root, p["kept"])
        if ctype and full["size"] != st.st_size <= ORIG_MAX:  # the same size: sent as it is already
            return ref(p["kept"], ctype, st)
    return None


def todo(root, p):
    """Whether the copy's large forms are still to be made."""
    return bool(p.get("kept")) and not p.get("why") and not p.get("failed") \
        and not {"full", "film", "play"} & set(forms(root, p["kept"]))


def load(folder, picks, root=None):
    """(the items for the page in the pick's order, {id: file in the store} of what it may ask for). An item is
    {kind, name, caption, link, src | poster (the preview), w, h, full and orig | film, play, still, secs, note, why, wait}."""
    out, files = [], {}
    for p in picks:
        ext = os.path.splitext(p["file"])[1].lower()
        item = {"name": os.path.basename(p["file"]), **{k: p[k] for k in ("caption", "link", "note") if p.get(k)}}
        out.append(item)
        if ext not in IMAGES and ext not in VIDEOS:
            item.update(kind="file", why="not an image or a video")
            continue
        kind = p.get("kind") or ("image" if ext in IMAGES else "video")
        item.update(kind=kind, **{k: p[k] for k in ("w", "h") if p.get(k)})
        got = forms(root, p["kept"]) if root and p.get("kept") else {}
        small = None
        with contextlib.suppress(OSError):
            if got.get("small"):
                small = data_url(TYPES[got["small"][1]], folders.read(root, got["small"][0], PREVIEW_MAX))
        if not p.get("kept") and not p.get("why"):
            try:  # no room for a copy, or a card from before there were copies
                if folder is None:
                    raise FileNotFoundError(p["file"])
                s = look(folders.read(folder, p["file"], READ_MAX), p["file"]).get("small")
                small = s and data_url(TYPES[s[0]], s[1])
                item["why"] = ("only a small picture: " if s else "") + "the desk had no room for a copy"
            except Bad as e:
                item["why"] = str(e)
            except OSError:
                item.update(kind="file", why="the session's file is gone")
        if small:
            item["src" if kind == "image" else "poster"] = small
        for form in ("full", "still", "film", "play"):
            if form in got:
                f, ext_, st = got[form]
                item[form] = ref(f, TYPES[ext_], st)
                files[item[form]["id"]] = f
        if kind == "image" and "full" in item and (orig := original(root, p, item["full"])):
            item["orig"] = orig
            files[orig["id"]] = p["kept"]
        if "film" in item and p.get("secs"):
            item["secs"] = p["secs"]
        if p.get("why") or p.get("failed"):
            item["why"] = p.get("why") or p["failed"]
        elif root and todo(root, p):
            item["wait"] = True  # being made
    return out, files
