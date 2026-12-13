"""Shared test fixtures: a fake GitHub (no network, no gh) and object builders."""
import re
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

from review_desk.gh import GhError
from review_desk.config import Config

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
        self.write_errors = {}  # path -> the GhError message a write there fails with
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

    def get(self, path, etag=True, accept=None):
        self.reads.append(path)
        self.stats["requests"] += 1
        if self.progress:
            self.progress()
        p = norm(path)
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
            raise GhError(self.write_errors[path])
        self.writes.append((method, path, body))
        return {"id": 99}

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
    return Config({"repo": REPO, "maintainer": "alice", **kw})


def empty_data():
    from review_desk.store import empty
    return empty()


def footer(kind="review"):
    """A sign-off line some setups add to posted text: test data only; the desk requires none."""
    return f"_Drafted with an agent ({kind})._"


class GqlGh(FakeGh):
    """FakeGh with Gh.graphql: a batch of pullRequest(number: N) aliases answered from the same
    REST routes (reviews, issue comments, files, commits, CI at the listed head), so one fixture
    serves both paths. Each query is one point, as GitHub charges a batch this small."""

    def __init__(self, routes=None):
        super().__init__(routes)
        self.queries = []

    def graphql(self, query, variables=None):
        self.queries.append(query)
        self.stats["graphql"] += 1
        self.stats["graphql_points"] += 1
        owner, name = variables["owner"], variables["name"]
        base = f"repos/{owner}/{name}"
        heads = {}
        for k, v in self.routes.items():
            if k.startswith(f"{base}/pulls?") and isinstance(v, list):
                heads.update({p["number"]: p for p in v})
        user = lambda u: {"__typename": "Bot" if (u or {}).get("type") == "Bot" else "User",
                          "login": ((u or {}).get("login") or "").removesuffix("[bot]")}
        route = lambda p: self.routes.get(norm(p))
        out = {}
        for alias, n in re.findall(r"(p\d+): pullRequest\(number: (\d+)\)", query):
            n = int(n)
            p = heads.get(n)
            if not p:
                out[alias] = None
                continue
            head = p["head"]["sha"]
            runs = (route(f"{base}/commits/{head}/check-runs") or {}).get("check_runs", [])
            sts = (route(f"{base}/commits/{head}/status") or {}).get("statuses", [])
            detail = route(f"{base}/pulls/{n}") or {}
            out[alias] = {
                "state": "OPEN", "headRefOid": head,
                "mergeable": {True: "MERGEABLE", False: "CONFLICTING"}.get(detail.get("mergeable"), "UNKNOWN"),
                "mergeStateStatus": (detail.get("mergeable_state") or "unknown").upper(),
                "reviews": {"nodes": [{"databaseId": r.get("id"), "state": r.get("state"), "submittedAt": r.get("submitted_at"),
                                       "commit": {"oid": r.get("commit_id")}, "author": user(r.get("user"))}
                                      for r in route(f"{base}/pulls/{n}/reviews") or []]},
                "comments": {"nodes": [{"createdAt": c.get("created_at"), "authorAssociation": c.get("author_association"),
                                        "author": user(c.get("user"))} for c in route(f"{base}/issues/{n}/comments") or []]},
                "files": {"nodes": [{"path": f.get("filename")} for f in route(f"{base}/pulls/{n}/files") or []]},
                "commits": {"nodes": [{"commit": {"oid": c.get("sha"), "committedDate": ((c.get("commit") or {}).get("committer") or {}).get("date")}}
                                      for c in route(f"{base}/pulls/{n}/commits") or []]},
                "head": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"nodes": [
                    *({"__typename": "CheckRun", "name": c.get("name"), "status": (c.get("status") or "").upper(),
                       "conclusion": (c.get("conclusion") or "").upper() or None} for c in runs),
                    *({"__typename": "StatusContext", "context": x.get("context"), "state": (x.get("state") or "").upper()}
                      for x in sts)]}} if runs or sts else None}}]},
            }
        return {"rateLimit": {"cost": 1}, "repository": out}
