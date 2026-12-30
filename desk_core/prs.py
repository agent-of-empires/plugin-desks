"""What GitHub holds on each PR the desks follow, read once for all of them (docs/framework.md "The GitHub watch"): a row a PR, in
memory and in a file of its own, so a restart reads only what changed. What is new to a desk is not told here: each keeps what it
has seen in its own store, with the tag GitHub gave it, so a row can go at any time and is read again."""
import contextlib
import json
import re
import time

from . import picture
from .gh import GhError, short_reason
from .rpc import log
from .space import short
from .store import write_text

FOLDER = ".prs"  # no desk's folder: a desk id begins with a letter
VERSION = 1  # of a row; one of another version is read again
ROW_MAX, FOLDER_MAX = 4_000_000, 64_000_000  # bytes of one row's file, and of all
SWEEP = 3600
KEEP = 3600  # seconds a PR that no item follows stays after a desk asked for it
WHOLE_EVERY = 3600  # a PR whose updatedAt stands is read over REST again after this long: an edit in the code's threads may not move it
FRESH = 60  # an answer older than this is read anew first
THREADS_LATE = 300  # what is resolved is said only when it was read about when the texts were
SHOWN, BEGIN = 40, 200  # texts in one answer, and how much of each
TEXTS_MAX = 60_000  # characters of whole texts in one answer
FULL_PAGE, PAGES_MAX = 100, 10  # a list's page size, and how many of its pages are read
MEMBERS = ("OWNER", "MEMBER", "COLLABORATOR")  # author_association of someone with a role in the repository
MERGES = ("clean", "unstable", "has_hooks")  # GitHub's words for a PR that can merge now
NAME, NAMES = 100, 100  # characters of a check's name, and how many of one kind
REPO = re.compile(r"[A-Za-z0-9_-]{1,100}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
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
        """{v, parts: {name: {at, etag, body, new: when the body came}}, pic, picAt, threads, threadsAt, whole: [updatedAt, when], textsAt, textsOf: the state the PR
        was in then, usedAt, viewer: the login that read it}"""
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
                if e.status == 404:  # gone, or this login may not see it any more
                    self.forget(repo, n)
                raise
            self.failed.pop((key, name), None)
            now = row["parts"].get(name)  # a read begun later may have ended while this one ran
            if now is part or now["at"] <= began:
                if status == 304:
                    row["parts"][name] = {**part, "at": began, "etag": tag, "new": min(began, part.get("new", 0))}
                else:
                    row["parts"][name] = {"at": began, "new": began, "etag": tag, "body": slim(name.partition(":")[0], body)}
                    self.changed.add(key)
            part = row["parts"][name]
        return None if seen and part["etag"] == seen else part["body"], part["etag"]

    def note(self, repo, n, pic, at):
        """Its checks and merge state, as one GraphQL answer had them; its review threads when that asked for them."""
        row, viewer = self.row(repo, n), pic["viewer"]
        if at < row.get("picAt", 0) <= time.time():  # an older answer, maybe to another login
            return
        if row.get("viewer") != viewer:  # what another login may see says nothing about this one
            used = {k: row[k] for k in ("usedAt",) if k in row}
            self.forget(repo, n)
            row = self.row(repo, n)
            row.update({**used, "viewer": viewer})
        rest = {k: v for k, v in pic.items() if k not in ("threads", "threadsMore", "viewer")}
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

    def sure(self, repo, n, at):
        """Its texts are as the row has them, by a read of the parts or since its `updatedAt` stands."""
        row = self.row(repo, n)
        row.update({"textsAt": at, "textsOf": state_of(body_of(row))})

    def stands(self, repo, n, updated, now):
        """Whether nothing was written on it since all parts were read."""
        was = self.row(repo, n).get("whole")
        return bool(updated and was and was[0] == updated and 0 <= now - was[1] < WHOLE_EVERY and self.has(repo, n))

    def lists(self, repo, n, since):
        """Read all that was written on it."""
        at = paths(repo, n)
        self.get(repo, n, "rc", at["rc"], None, since)
        for name in ("reviews", "ic"):
            pages(lambda part, path: self.get(repo, n, part, path, None, since)[0], {}, name, at[name])

    def read(self, repo, n, every=False):
        """Read it now for a desk that asks; `every`: each part, also when nothing seems to have changed. Why something of it could not
        be read, or ""."""
        why = self.once(repo, n, every)
        if not why and not agree(self.row(repo, n)):  # it was pushed to, merged or closed in between
            why = self.once(repo, n, True)
        return why

    def once(self, repo, n, every):
        began, at = time.time(), paths(repo, n)
        pics, why = picture.read(self.host.gh, [(repo, n)], {(repo, n)})
        pic = pics.get((repo, n))
        if pic:
            self.note(repo, n, pic, began)
        elif not why:
            why = "GitHub gave no checks for it"
        since = time.time()  # younger than its `updated`, as in a round of the watch
        stood = not every and pic and self.stands(repo, n, pic["updated"], began)
        try:
            if stood:
                self.get(repo, n, "rc", at["rc"], None, since)  # in any case: an edit there may not move `updated`
            else:
                self.get(repo, n, "pr", at["pr"], None, since)
                self.lists(repo, n, since)
        except GhError as e:
            self.save()
            return short_reason(e)
        if not stood:
            if pic and pic["updated"] and agree(self.row(repo, n)):
                self.whole(repo, n, pic["updated"], since)
        self.sure(repo, n, began)
        self.save()
        return why or ""

    def age(self, repo, n):
        """{checks, texts}: how many seconds ago each was read, None when never or when the clock was set back since."""
        row, now = self.row(repo, n), time.time()
        since = lambda *of: round(now - min(row[k] for k in of)) if all(k in row and row[k] <= now for k in of) else None
        return {"checks": since("picAt"), "texts": since("textsAt", "threadsAt")}

    def use(self, repo, n):
        self.row(repo, n)["usedAt"] = time.time()

    def has(self, repo, n):
        """Whether every part is there, and the lists to their end."""
        row = self.row(repo, n)
        return all(k in row["parts"] for k in PARTS) and ended(row, "reviews") and ended(row, "ic")

    def known(self, repo, n):
        """Whether it can be given whole, with the times it was read: once it is over, as it was then or later."""
        row = self.row(repo, n)
        return self.has(repo, n) and row.get("viewer") == self.host.gh.viewer and agree(row) and row.get("textsOf") == state_of(body_of(row))

    def keep(self, followed):
        """The rows of PRs that no item follows any more go, their files too; one a desk asked for stays a while."""
        now = time.time()
        asked = lambda r: "usedAt" in r and 0 <= now - r["usedAt"] < KEEP
        for k in [k for k, r in self.rows.items() if k not in followed and not asked(r)]:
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
        if short(self.host.root) is not None:
            return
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
    return (all(isinstance(x, dict) and when(x.get("at")) and when(x.get("new", 0)) and "etag" in x and "body" in x
                and (x["body"] is None or isinstance(x["body"], dict) if name == "pr" else isinstance(x["body"], list) and all(isinstance(r, dict) for r in x["body"]))
                for name, x in row["parts"].items())
            and isinstance(row.get("pic", {}), dict) and all(when(row[k]) for k in ("picAt", "threadsAt", "textsAt", "usedAt") if k in row)
            and ("whole" not in row or (isinstance(row["whole"], list) and len(row["whole"]) == 2 and when(row["whole"][1]))))


def pages(get, st, name, path):
    """The rows of a list's pages that changed, or None when none did. Each page is a conditional
    read of its own: a new row lands on the last page, and the full ones before it stay a 304."""
    full, rows, n = st.setdefault("full", {}), None, 1
    read = []
    try:
        while n <= PAGES_MAX:
            page = name if n == 1 else f"{name}:{n}"
            body = get(page, path if n == 1 else f"{path}&page={n}")
            if isinstance(body, list):
                read.append(page)
                rows = (rows or []) + body
                full[page] = len(body) >= FULL_PAGE
            if not full.get(page):
                break
            n += 1
    except GhError:  # the pages read are not used, so the next poll must get them again
        for page in read:
            (st.get("etags") or {}).pop(page, None)  # slim may have taken them from an ended item
        raise
    return rows


def listed(row, name):
    """The rows of a list, from all its pages."""
    out = []
    for i in range(1, PAGES_MAX + 1):
        got = ((row["parts"].get(name if i == 1 else f"{name}:{i}") or {}).get("body")) or []
        out += got
        if len(got) < FULL_PAGE:
            break
    return out


def ended(row, name):
    """Whether a list was read to its last page: a page that follows one that changed was read after that."""
    page = row["parts"][name]
    for i in range(2, PAGES_MAX + 1):
        if len(page["body"]) < FULL_PAGE:
            break
        after = row["parts"].get(f"{name}:{i}")
        if not after or after["at"] < page.get("new", 0):
            return False
        page = after
    return True


def is_bot(user):
    """A GitHub bot: the account type, or the [bot] login GitHub gives an app."""
    login = str((user or {}).get("login") or "")
    return (user or {}).get("type") == "Bot" or login.endswith("[bot]")


def texts(row):
    """What was written on the PR, the oldest first: [(what a desk says of it, its whole text)]. "b" is its description, r1 a review, c1 a
    review comment, i1 a comment in the conversation."""
    pr, out = body_of(row), []
    current = row.get("threadsAt", 0) >= row.get("textsAt", 0) - THREADS_LATE
    solved = {t["id"]: t["resolved"] for t in (row.get("threads") or [[]])[0]} if current else {}

    def add(tid, what, r, at, **more):
        user = r.get("user") or {}
        out.append(({"id": tid, "what": what, "by": user.get("login") or "ghost", "at": at or "", **({"bot": True} if is_bot(user) else {}),
                     **({"member": True} if r.get("author_association") in MEMBERS else {}), **{k: v for k, v in more.items() if v not in (None, "")}},
                    str(r.get("path") or ""), str(r.get("body") or "")))
    for r in listed(row, "reviews"):
        if r.get("state") != "PENDING" and (r.get("body") or r.get("state") != "COMMENTED"):  # an empty one only holds its comments
            add(f"r{r.get('id')}", "review", r, r.get("submitted_at"), state=r.get("state"), commit=r.get("commit_id"))
    for c in (row["parts"].get("rc") or {}).get("body") or []:
        root = c.get("in_reply_to_id") or c.get("id")
        add(f"c{c.get('id')}", "review_comment", c, c.get("created_at"), line=c.get("line") or c.get("original_line"),
            inReplyTo=c.get("in_reply_to_id") and f"c{c['in_reply_to_id']}", resolved=solved.get(root))
    for c in listed(row, "ic"):
        add(f"i{c.get('id')}", "comment", c, c.get("created_at"))
    out.sort(key=lambda x: x[0]["at"])
    if pr.get("body"):
        add("b", "description", pr, pr.get("created_at"))
        out.insert(0, out.pop())
    return out


def fenced(about, path, text):
    return {**about, "untrusted": {**({"path": path} if path else {}), "text": text}}


def body_of(row):
    return (row["parts"].get("pr") or {}).get("body") or {}


def state_of(pr):
    return "merged" if pr.get("merged_at") else str(pr.get("state") or "open")


def agree(row):
    """Whether GitHub's two answers, the PR itself and its checks, are about the same head and state: they are read one after the other."""
    pr, pic = body_of(row), row.get("pic") or {}
    return ((pr.get("head") or {}).get("sha"), state_of(pr)) == (pic.get("head"), pic.get("state"))


def stands(row):
    """How the PR stands: the desk's and GitHub's own words, and under "untrusted" what the people on it named."""
    pr, pic = body_of(row), row.get("pic") or {}
    names = lambda k: [str(x)[:NAME] for x in pic[k][:NAMES]]
    checks = {k: names(k) for k in ("failed", "open", "passed", "optional") if pic.get(k)}
    return {"url": pr.get("html_url") or "", "author": (pr.get("user") or {}).get("login") or "ghost", "state": pic.get("state") or state_of(pr),
            "head": pic.get("head") or (pr.get("head") or {}).get("sha") or "", "createdAt": pr.get("created_at") or "",
            **({"ci": pic["ci"], "merge": pic["merge"] or "unknown", **({"canMerge": pic["merge"] in MERGES} if pic["merge"] not in ("", "unknown") else {}),
                **{k: True for k in ("conflict", "queued") if pic.get(k)}, **({"autoMerge": True} if pic.get("auto") else {}),
                **({"review": pic["review"]} if pic["review"] else {}), **({"requested": pic["requested"]} if pic.get("requested") else {})} if pic else {}),
            **{name: pr[k] for k, name in (("additions", "additions"), ("deletions", "deletions"), ("changed_files", "changedFiles")) if k in pr},
            "untrusted": {"title": str(pr.get("title") or "")[:300], "branch": str((pr.get("head") or {}).get("ref") or "")[:300],
                          "into": str((pr.get("base") or {}).get("ref") or "")[:300], **({"checks": checks} if checks else {})}}
