"""Images and videos in a PR or issue: its description, comments, reviews and review comments,
each marked with who posted it, bots' left out. Downloaded in full for the review session that
looks at it, which picks the few that show the change (results "media"); the page shows only
that pick, for the focused card (never the orchestrator).

GitHub's rendered bodies (body_html) carry signed, short-lived URLs on
*.githubusercontent.com, private repos included, so a download needs no token. The page
can only show data: and blob: images: aoe's page CSP is default-src 'none' with img-src data:
blob: and no media-src, so no video can play there, not even a data: or blob: one. An image
is fetched, shrunk with macOS sips when too big, cached on disk by asset id, and sent as a
data: URL; a video gets a poster frame (ffmpeg, when installed) and its link; an image that
will not fit becomes a link with the reason."""
import base64
import json
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlparse

ITEMS_MAX = 8
DOWNLOAD_MAX = 10 * 1024 * 1024
VIDEO_MAX = 25 * 1024 * 1024  # a video downloaded for a poster frame or for the review session
REVIEW_MAX = 40 * 1024 * 1024  # all the files one review session gets
VIDEO_TYPES = {"video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov"}
IMAGE_MAX = 36 * 1024  # raw bytes; base64 makes it about 48 KB of the 63 KB page payload
CACHE_MAX = 40 * 1024 * 1024
SHRINK_SIDES = (960, 720, 480, 360)
TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
VIDEO_EXT = (".mp4", ".mov", ".webm", ".m4v")
ASSET_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ATTACH_RE = re.compile(r"https://github\.com/user-attachments/assets/[0-9a-f-]{36}")


def allowed(url):
    u = urlparse(url or "")
    return u.scheme == "https" and (u.hostname or "").endswith(".githubusercontent.com")


def asset_id(url):
    m = ASSET_RE.search(urlparse(url).path)
    return m.group(0) if m else hashlib.sha1(url.split("?")[0].encode()).hexdigest()[:24]


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "img" and a.get("src") and "emoji" not in (a.get("class") or ""):
            self.found.append({"kind": "image", "src": a["src"], "alt": a.get("alt") or ""})
        elif tag == "video" and a.get("src"):
            self.found.append({"kind": "video", "src": a["src"], "alt": ""})
        elif tag == "a" and urlparse(a.get("href") or "").path.lower().endswith(VIDEO_EXT):
            self.found.append({"kind": "video", "src": a["href"], "alt": ""})


def find(html, markdown=""):
    """[{kind, src, link, alt, id}] in the order they appear, at most ITEMS_MAX. link is the
    lasting github.com/user-attachments URL from the markdown when there is one: the src
    in body_html expires in minutes."""
    p = _Parser()
    p.feed(html or "")
    lasting = {asset_id(u): u for u in ATTACH_RE.findall(markdown or "")}
    out, seen = [], set()
    for f in p.found:
        aid = asset_id(f["src"])
        if aid in seen:
            continue
        seen.add(aid)
        link = lasting.get(aid) or ("" if "jwt=" in f["src"] else f["src"])
        out.append({**f, "id": aid, "link": link})
    return out[:ITEMS_MAX]


def is_bot(user):
    """An account of type Bot, or a login ending in [bot] (CodeRabbit, Dependabot and the like)."""
    u = user or {}
    return u.get("type") == "Bot" or str(u.get("login") or "").lower().endswith("[bot]")


def url_of(f):
    """The URL a pick names an item by: the lasting user-attachments link, else the source
    without its signed query."""
    return f.get("link") or str(f.get("src") or "").split("?")[0]


def source(raw, where):
    """One place media can come from: a description, comment, review or review comment, as
    GitHub's full+json answer has it. bot: posted by a bot account, never downloaded."""
    return {"where": where, "by": ((raw or {}).get("user") or {}).get("login") or "",
            "bot": is_bot((raw or {}).get("user")),
            "at": (raw or {}).get("submitted_at") or (raw or {}).get("created_at") or "",
            "html": (raw or {}).get("body_html") or "", "markdown": (raw or {}).get("body") or ""}


def collect(sources):
    """[{kind, src, link, url, alt, id, by, where, at}] from every source by a person (bots'
    are skipped), newest last. The first source is the description: its items are kept first
    when there are more than ITEMS_MAX, and the newest of the rest fill what is left."""
    sources = [x for x in sources or [] if not x.get("bot")]
    if not sources:
        return []
    seen = set()

    def items(src):
        out = []
        for f in find(src["html"], src["markdown"]):
            if f["id"] not in seen:
                seen.add(f["id"])
                out.append({**f, "url": url_of(f), "by": src["by"], "where": src["where"], "at": src["at"]})
        return out
    head = [f for src in sources if src["where"] == "description" for f in items(src)]
    rest = [f for src in sorted((x for x in sources if x["where"] != "description"), key=lambda x: x["at"])
            for f in items(src)]
    room = max(0, ITEMS_MAX - len(head))
    return head[:ITEMS_MAX] + (rest[-room:] if room else [])


def ffmpeg_poster(data, ext):
    """A JPEG frame of a video no larger than IMAGE_MAX via ffmpeg, else None."""
    if not shutil.which("ffmpeg"):
        return None
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, f"in.{ext}"), os.path.join(d, "out.jpg")
        with open(src, "wb") as f:
            f.write(data)
        for side in SHRINK_SIDES:
            if os.path.exists(dst):
                os.remove(dst)
            r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.5", "-i", src, "-frames:v", "1",
                                "-vf", f"scale='min({side},iw)':-2", "-q:v", "7", dst], capture_output=True, timeout=60)
            if r.returncode != 0 or not os.path.exists(dst):  # shorter than half a second: the first frame
                r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-frames:v", "1",
                                    "-vf", f"scale='min({side},iw)':-2", "-q:v", "7", dst], capture_output=True, timeout=60)
            if r.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) <= IMAGE_MAX:
                with open(dst, "rb") as f:
                    return f.read()
    return None


def label(f):
    """Who posted it and where: "@alice in a comment"."""
    where = {"description": "the description", "comment": "a comment", "review": "a review",
             "review comment": "a review comment"}.get(f.get("where"), f.get("where") or "")
    return " ".join(x for x in (f"@{f['by']}" if f.get("by") else "", f"in {where}" if where else "") if x)


def download(url, cap=DOWNLOAD_MAX):
    """(content type, bytes) or raises ValueError with the reason for the page."""
    req = urllib.request.Request(url, headers={"User-Agent": "review-desk"})
    with urllib.request.urlopen(req, timeout=15 if cap <= DOWNLOAD_MAX else 60) as r:
        if not allowed(r.geturl()):
            raise ValueError("redirected off GitHub")
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        body = r.read(cap + 1)
    if len(body) > cap:
        raise ValueError(f"over {max(1, cap // (1024 * 1024))} MB")
    return ctype, body


def sips_shrink(data, ext):
    """A JPEG of data no larger than IMAGE_MAX via macOS sips, else None."""
    if not shutil.which("sips"):
        return None
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, f"in.{ext}"), os.path.join(d, "out.jpg")
        with open(src, "wb") as f:
            f.write(data)
        for side in SHRINK_SIDES:
            r = subprocess.run(["sips", "-Z", str(side), "-s", "format", "jpeg", "-s", "formatOptions", "60",
                                src, "--out", dst], capture_output=True, timeout=30)
            if r.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) <= IMAGE_MAX:
                with open(dst, "rb") as f:
                    return f.read()
    return None


class Media:
    def __init__(self, folder, fetch=download, shrink=sips_shrink, poster=ffmpeg_poster):
        self.folder, self.fetch, self.shrink, self.poster = folder, fetch, shrink, poster

    def cached(self, aid):
        for ext in TYPES.values():
            p = os.path.join(self.folder, f"{aid}.{ext}")
            if os.path.exists(p):
                os.utime(p)
                with open(p, "rb") as f:
                    return ext, f.read()
        return None

    def keep(self, aid, ext, data):
        os.makedirs(self.folder, exist_ok=True)
        with open(os.path.join(self.folder, f"{aid}.{ext}"), "wb") as f:
            f.write(data)
        files = sorted((os.path.join(self.folder, n) for n in os.listdir(self.folder)), key=os.path.getmtime)
        total = sum(os.path.getsize(p) for p in files)
        while files and total > CACHE_MAX:
            p = files.pop(0)
            total -= os.path.getsize(p)
            os.remove(p)

    def image(self, item):
        """(ext, bytes) that fit the page, or raises ValueError with the reason."""
        hit = self.cached(item["id"])
        if hit:
            return hit
        if not allowed(item["src"]):
            raise ValueError("not hosted on GitHub")
        try:
            ctype, data = self.fetch(item["src"])
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"download failed ({type(e).__name__})") from e
        ext = TYPES.get(ctype)
        if not ext:
            raise ValueError(f"{ctype or 'unknown type'} is not shown here")
        if len(data) > IMAGE_MAX:
            data, ext = self.shrink(data, ext), "jpg"
            if not data:
                raise ValueError("too large to show here")
        self.keep(item["id"], ext, data)
        return ext, data

    def video_poster(self, item):
        """(ext, bytes) of a poster frame for a video, or None: from the cache, else the video
        downloaded and ffmpeg's first frame."""
        pid = item["id"] + "-poster"
        hit = self.cached(pid)
        if hit:
            return hit
        if not allowed(item["src"]):
            return None
        try:
            _, data = self.fetch(item["src"], VIDEO_MAX)
        except Exception:
            return None
        ext = os.path.splitext(urlparse(item["src"]).path)[1].lstrip(".").lower() or "mp4"
        frame = self.poster(data, ext)
        if not frame:
            return None
        self.keep(pid, "jpg", frame)
        return "jpg", frame

    def show(self, picks, sources):
        """The page's media for a card: only the pick, in its order, each with its caption.
        Images as data: URLs where they fit, videos as a poster frame (when ffmpeg made one) and
        their link, the rest as links. A cached file needs no GitHub read; otherwise sources()
        reads the rendered item once (its image URLs are signed for minutes)."""
        fresh, failed = None, None
        out = []
        for pk in picks:
            item = {"kind": pk.get("kind") or "image", "link": pk.get("url") or "",
                    **{k: pk[k] for k in ("caption", "by", "where") if pk.get(k)}}
            hit = self.cached(pk["id"] + ("-poster" if item["kind"] == "video" else ""))
            if not hit and fresh is None:
                try:
                    fresh = {f["id"]: f for f in collect(sources())}
                except Exception as e:  # the links still show
                    fresh, failed = {}, f"could not read it from GitHub ({type(e).__name__})"
            f = (fresh or {}).get(pk["id"])
            if item["kind"] == "video":
                item["why"] = "videos can't play inside aoe"
                shot = hit or (self.video_poster(f) if f else None)
                if shot:
                    item["poster"] = f"data:image/jpeg;base64,{base64.b64encode(shot[1]).decode()}"
            elif hit or f:
                try:
                    ext, data = hit or self.image(f)
                    mime = "image/jpeg" if ext == "jpg" else f"image/{ext}"
                    item["src"] = f"data:{mime};base64,{base64.b64encode(data).decode()}"
                except ValueError as e:
                    item["why"] = str(e)
            else:
                item["why"] = failed or "no longer on the PR or issue"
            out.append(item)
        return out

    def for_review(self, sources, folder, budget=REVIEW_MAX, until=None):
        """Download every item in full into folder for a review session: [{file, kind, by,
        where, at, link}], at most budget bytes in all. A video also gets a poster frame next
        to it when ffmpeg is installed. Items that fail or do not fit are listed with why."""
        os.makedirs(folder, exist_ok=True)
        out, used = [], 0
        for n, f in enumerate(collect(sources), 1):
            row = {"kind": f["kind"], "id": f["id"], "url": f["url"], "by": f["by"], "where": f["where"],
                   "at": f["at"], "link": f["link"],
                   **({"alt": f["alt"][:200]} if f["alt"] else {})}
            out.append(row)
            if not allowed(f["src"]):
                row["why"] = "not hosted on GitHub"
                continue
            if until is not None and time.monotonic() > until:
                row["why"] = "no time left to download it"
                continue
            try:
                ctype, data = self.fetch(f["src"], min(VIDEO_MAX if f["kind"] == "video" else DOWNLOAD_MAX,
                                                     max(0, budget - used)))
            except ValueError as e:
                row["why"] = "over this review's media budget" if used else str(e)
                continue
            except Exception as e:
                row["why"] = f"download failed ({type(e).__name__})"
                continue
            ext = TYPES.get(ctype) or VIDEO_TYPES.get(ctype)
            if not ext:
                row["why"] = f"{ctype or 'unknown type'} is not kept"
                continue
            name = f"{n}-{f['where'].replace(' ', '-')}{'-' + f['by'] if f['by'] else ''}.{ext}"
            name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
            with open(os.path.join(folder, name), "wb") as fh:
                fh.write(data)
            used += len(data)
            row["file"] = name
            if ext in VIDEO_TYPES.values():
                frame = self.poster(data, ext)
                if frame:
                    with open(os.path.join(folder, name.rsplit(".", 1)[0] + "-frame.jpg"), "wb") as fh:
                        fh.write(frame)
                    row["frame"] = name.rsplit(".", 1)[0] + "-frame.jpg"
        with open(os.path.join(folder, "index.json"), "w") as fh:
            json.dump(out, fh, indent=1)
        return out
