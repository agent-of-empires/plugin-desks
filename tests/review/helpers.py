"""The Review desk's test builders: the shared fake GitHub and objects (tests/helpers.py), a
config with one watched repository, and GqlGh, a FakeGh that answers the facts' GraphQL batch."""
import re

from desk_core.config import Config
from tests.helpers import FakeGh as CoreFakeGh
from tests.helpers import NOW, REPO, comment, issue, norm, pr, review, sha, t, user  # noqa: F401


class FakeGh(CoreFakeGh):
    """The shared FakeGh without GraphQL, as the review desk's tests were written: the facts read
    over REST (GqlGh below answers the GraphQL batch)."""

    @property
    def graphql(self):
        raise AttributeError("graphql")


def cfg(**kw):
    """The worker's config with the repository a facts read is for (Facts reads cfg["repo"])."""
    c = Config({"maintainer": "alice", "group": "Review desk"})
    c.update({"repo": REPO, **kw})
    return c


def empty_data():
    from desk_core.store import empty
    d = empty()
    d["orch"] = None
    return d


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
