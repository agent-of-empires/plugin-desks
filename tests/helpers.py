"""Shared test fixtures: a fake GitHub (no network, no gh) and object builders."""
import re
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

from desk_core.gh import GhError
from desk_core.config import Config

REPO = "acme/widgets"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def t(days=0, hours=0, base=NOW):
    return (base - timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(c):
    return (c * 40)[:40]


def norm(path):
    base, _, q = path.partition("?")
    parts = sorted(p for p in q.split("&") if p and not re.match(r"(per_page|page|sort|direction)=", p))
    return base + ("?" + "&".join(parts) if parts else "")


class FakeGh:
    """get/get_all answer from a dict keyed by normalized path; writes are recorded."""

    def __init__(self, routes=None):
        self.routes = {norm(k): v for k, v in (routes or {}).items()}
        self.reads, self.writes, self.merges = [], [], []
        self.write_errors = {}  # path -> the GhError a write there fails with (a message or a GhError)
        self.answers = {}  # path -> what a write there answers
        self.read_errors = {}  # path -> the GhError a read there fails with
        self.gql = None  # graphql(query, variables) -> data
        self.readied = []
        self.rate = {}
        self.etags = OrderedDict()  # kept answers, as Gh keeps them (FakeGh sends no conditional reads)
        self.stats = {"requests": 0, "not_modified": 0, "graphql": 0, "graphql_points": 0}
        self.progress = None

    def dump_etags(self):
        return [[p, e, b] for p, (e, b) in self.etags.items()]

    def load_etags(self, rows):
        for p, e, b in rows or []:
            self.etags[p] = (e, b)

    def __setitem__(self, k, v):
        self.routes[norm(k)] = v

    def __getitem__(self, k):
        return self.routes[norm(k)]

    def get(self, path, etag=True, accept=None):
        self.reads.append(path)
        self.stats["requests"] += 1
        if self.progress:
            self.progress()
        p = norm(path)
        if p in self.read_errors:
            raise self.read_errors[p]
        if p in self.routes:
            return self.routes[p]
        if p.endswith(("/check-runs", "/status")) or "/actions/runs" in p:
            return {}
        return None

    def get_all(self, path, key=None, etag=True):
        v = self.get(path)
        return list(v or [])

    def write(self, method, path, body=None):
        if path in self.write_errors:
            e = self.write_errors[path]
            raise e if isinstance(e, GhError) else GhError(e)
        self.writes.append((method, path, body))
        return self.answers.get(path, {"id": 99})

    def graphql(self, query, variables=None):
        self.stats["graphql"] += 1
        return self.gql(query, variables) if self.gql else {}

    def ready(self, repo, number):
        self.readied.append((repo, number))
        return ""

    def merge(self, repo, number, head, how=None, admin=False):
        self.merges.append((repo, str(number), head, *([how] if how else []), *(["admin"] if admin else [])))
        return ""


def user(login, bot=False):
    return {"login": login, "type": "Bot" if bot else "User"}


def pr(n, author="outsider", head="a", base="main", draft=False, created=None, fork=True,
       requested=(), teams=(), title=None, assoc="CONTRIBUTOR", updated=None):
    return {
        "number": n, "title": title or f"PR {n}", "user": user(author, author.endswith("[bot]")),
        "draft": draft, "created_at": created or t(days=3), "updated_at": updated or t(days=1),
        "html_url": f"https://github.com/{REPO}/pull/{n}",
        "head": {"sha": sha(head), "ref": f"branch-{n}",
                 "repo": {"full_name": f"{author}/widgets" if fork else REPO}},
        "base": {"ref": base}, "requested_reviewers": [user(r) for r in requested],
        "requested_teams": [{"slug": s} for s in teams], "author_association": assoc, "state": "open",
    }


def review(rid, login_, state, commit, at, body=""):
    return {"id": rid, "user": user(login_, login_.endswith("[bot]")), "state": state,
            "commit_id": sha(commit), "submitted_at": at, "body": body}


def comment(login_, at, body="", rid=1):
    return {"id": rid, "user": user(login_, login_.endswith("[bot]")), "created_at": at, "body": body}


def issue(n, author="stranger", created=None, comments=0, labels=(), assignees=(), body="", title=None,
          updated=None):
    return {"number": n, "title": title or f"Issue {n}", "user": user(author), "created_at": created or t(days=1),
            "updated_at": updated or t(hours=1), "html_url": f"https://github.com/{REPO}/issues/{n}",
            "comments": comments, "labels": [{"name": x} for x in labels],
            "assignees": [user(a) for a in assignees], "body": body, "state": "open"}


def cfg(**kw):
    return Config({"maintainer": "alice", **kw})


def empty_data():
    from desk_core.store import empty
    return empty()
