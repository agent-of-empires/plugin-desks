"""What GitHub holds on each PR the desks follow, read once for all of them (docs/framework.md "The GitHub watch"): a row a PR, in
memory and in a file of its own, so a restart reads only what changed. What is new to a desk is not told here: each keeps what it
has seen in its own store, with the tag GitHub gave it, so a row can go at any time and is read again."""
import contextlib
import json
import re
import time

from .gh import GhError
from .rpc import log
from .store import write_text

FOLDER = ".prs"  # no desk's folder: a desk id begins with a letter
VERSION = 1  # of a row; one of another version is read again
ROW_MAX, FOLDER_MAX = 4_000_000, 64_000_000  # bytes of one row's file, and of all
SWEEP = 3600
REPO = re.compile(r"[A-Za-z0-9-]{1,100}/[A-Za-z0-9._-]{1,100}")
PARTS = ("pr", "reviews", "rc", "ic")  # the PR, its reviews, its review comments, its conversation
SAID = ("id", "state", "submitted_at", "created_at", "updated_at", "commit_id", "html_url", "body", "author_association", "path", "line", "original_line", "in_reply_to_id")
PR = ("number", "state", "title", "body", "created_at", "merged_at", "html_url", "draft", "author_association", "additions", "deletions", "changed_files")


def paths(repo, n):
    """Where GitHub has each part; the conversation and the reviews have further pages."""
    return {"pr": f"repos/{repo}/pulls/{n}", "reviews": f"repos/{repo}/pulls/{n}/reviews?per_page=100",
            "rc": f"repos/{repo}/pulls/{n}/comments?per_page=100&sort=created&direction=desc",
            "ic": f"repos/{repo}/issues/{n}/comments?per_page=100"}


def slim(name, body):
    """The fields a desk uses: GitHub sends 25 KB for a PR alone, nearly all of it links."""
    def who(u):
        return {k: u[k] for k in ("login", "type") if k in u} if isinstance(u, dict) else None
    if name == "pr" and isinstance(body, dict):
        return {**{k: body[k] for k in PR if k in body}, **{k: who(body[k]) for k in ("user", "merged_by") if k in body},
                **{k: {x: body[k][x] for x in ("sha", "ref") if x in body[k]} for k in ("head", "base") if isinstance(body.get(k), dict)}}
    if isinstance(body, list):
        return [{**{k: r[k] for k in SAID if k in r}, "user": who(r.get("user"))} for r in body if isinstance(r, dict)]
    return body


class Prs:
    def __init__(self, host):
        self.host, self.dir = host, host.root / FOLDER
        self.rows = {}  # (repository in small letters, number) -> its row
        self.failed = {}  # (row, part) -> (when, why): one failure is every desk's in the same round
        self.changed = set()
        self.swept = None  # when it last looked for files whose row is gone

    def path(self, key):
        return self.dir / f"{key[0].replace('/', '~')}~{key[1]}.json"  # GitHub has no "~" in either name

    def row(self, repo, n):
        """{v, parts: {name: {at, etag, body}}, pic, picAt, threads, threadsAt, whole: [updatedAt, when]}"""
        key = (repo.lower(), n)
        if key not in self.rows:
            try:
                row = json.loads(self.path(key).read_text(encoding="utf-8")) if REPO.fullmatch(repo) else None
            except (OSError, ValueError, RecursionError):
                row = None
            self.rows[key] = row if usable(row) else {"v": VERSION, "parts": {}}
        return self.rows[key]

    def forget(self, repo, n):
        """Read it all again: something in it could not be used."""
        key = (repo.lower(), n)
        self.rows[key] = {"v": VERSION, "parts": {}}
        self.changed.add(key)

    def get(self, repo, n, name, path, seen, since):
        """(the part's body, its tag), read from GitHub unless it was since `since`; None for the body when it still is what the
        tag `seen` stood for. GitHub is asked with the row's own tag, so an unchanged part costs no quota."""
        row, key = self.row(repo, n), (repo.lower(), n)
        part = row["parts"].get(name)
        if not part or not since <= part["at"] <= time.time():  # one from later: the clock was set back
            at, why = self.failed.get((key, name)) or (0, None)
            if why and since <= at <= time.time():
                raise why
            began = time.time()
            try:
                status, body, tag = self.host.gh.get_cached(path, part and part["etag"])
            except GhError as e:
                self.failed[key, name] = (began, e)
                if name == "pr" and e.status == 404:  # gone, or this login may not see it any more
                    self.forget(repo, n)
                raise
            self.failed.pop((key, name), None)
            now = row["parts"].get(name)  # a read begun later may have ended while this one ran
            if now is part or now["at"] <= began:
                if status == 304:
                    row["parts"][name] = {**part, "at": began, "etag": tag}
                else:
                    row["parts"][name] = {"at": began, "etag": tag, "body": slim(name.partition(":")[0], body)}
                    self.changed.add(key)
            part = row["parts"][name]
        return None if seen and part["etag"] == seen else part["body"], part["etag"]

    def note(self, repo, n, pic, at):
        """Its checks and merge state, as one GraphQL answer had them; its review threads when that asked for them."""
        row = self.row(repo, n)
        if at < row.get("picAt", 0) <= time.time():
            return
        rest = {k: v for k, v in pic.items() if k not in ("threads", "threadsMore")}
        now = {"pic": rest, **({"threads": [pic["threads"], pic["threadsMore"]]} if pic["threads"] is not None else {})}
        if any(row.get(k) != v for k, v in now.items()):
            self.changed.add((repo.lower(), n))
        row.update({**now, "picAt": at, **({"threadsAt": at} if "threads" in now else {})})

    def whole(self, repo, n, updated, at):
        """All parts were read, at the PR's `updatedAt`."""
        row = self.row(repo, n)
        if row.get("whole", ["", 0])[0] != updated:
            self.changed.add((repo.lower(), n))
        row["whole"] = [updated, at]

    def has(self, repo, n):
        """Whether every part is there."""
        return all(k in self.row(repo, n)["parts"] for k in PARTS)

    def keep(self, followed):
        """The rows of PRs that no item follows any more go, their files too."""
        now = time.time()
        for k in [k for k in self.rows if k not in followed]:
            del self.rows[k]
            self.changed.discard(k)
            drop(self.path(k))
        self.failed = {k: x for k, x in self.failed.items() if k[0] in self.rows}
        if self.swept is None or not 0 <= now - self.swept < SWEEP:  # and those of rows nobody asked for since the start
            self.swept = now
            names = {self.path(k).name for k in {*followed, *self.rows}}
            for f in self.dir.glob("*.json") if self.dir.is_dir() else ():
                if f.name not in names:
                    drop(f)

    def save(self):
        """The rows that changed. When a row was last looked at is not worth a write: after a restart it is only read again."""
        for key in sorted(self.changed):
            if REPO.fullmatch(key[0]) and key in self.rows:
                try:
                    self.write(self.path(key), self.rows[key])
                except OSError as e:  # it is in memory
                    log(f"PRs: {self.path(key).name} not saved: {e}")
                    return
            self.changed.discard(key)

    def write(self, path, row):
        """The row's file, or none when it is too long, or all of them would be: such a row is in memory, and read again after a restart."""
        self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        text = json.dumps(row, separators=(",", ":")) if length(row) <= ROW_MAX else ""
        others = sum(f.stat().st_size for f in self.dir.glob("*.json") if f != path)
        if text and len(text) <= ROW_MAX and others + len(text) <= FOLDER_MAX:
            write_text(path, text)
        else:
            drop(path)


def length(row):
    """About how many characters its texts have, to know a very long one without writing it out."""
    return sum(len(str(r.get("body") or "")) for x in row["parts"].values() for r in (x["body"] if isinstance(x["body"], list) else [x["body"] or {}]))


def drop(path):
    with contextlib.suppress(OSError):
        path.unlink()


def usable(row):
    """Whether a file holds a row of this version, with parts of the right kind."""
    if not isinstance(row, dict) or row.get("v") != VERSION or not isinstance(row.get("parts"), dict):
        return False
    when = lambda x: isinstance(x, (int, float))
    return (all(isinstance(x, dict) and when(x.get("at")) and "etag" in x and "body" in x
                and (x["body"] is None or isinstance(x["body"], dict) if name == "pr" else isinstance(x["body"], list) and all(isinstance(r, dict) for r in x["body"]))
                for name, x in row["parts"].items())
            and isinstance(row.get("pic", {}), dict) and all(when(row[k]) for k in ("picAt", "threadsAt", "textsAt", "usedAt") if k in row)
            and ("whole" not in row or (isinstance(row["whole"], list) and len(row["whole"]) == 2 and when(row["whole"][1]))))
