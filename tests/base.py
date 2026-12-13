"""A Build desk worker with a fake host and a fake GitHub, and the steps of a decision as the
page and the orchestrator take them."""
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from desks.build import DESK
from desk_core import commands
from desk_core.config import Config
from desk_core.store import Store
from desk_core.worker import Worker
from tests.helpers import REPO, FakeGh, sha

BRANCH = "build/w1-add-a-thing"


def issue_of(n, state="open", title=None):
    return {"number": n, "title": title or f"Issue {n}", "state": state, "user": {"login": "grace"},
            "html_url": f"https://github.com/{REPO}/issues/{n}"}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh({f"repos/{REPO}": {"default_branch": "main", "permissions": {"admin": True}},
                          f"repos/{REPO}/issues/7": issue_of(7, title="Add a thing")})
        self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"maintainer": "alice", "group": DESK.group})
        self.calls = []
        self.listed = []  # sessions.list rows
        self.refuse = {}  # host method -> a HostError to raise

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m in self.refuse:
                raise self.refuse[m]
            if m == "sessions.list":
                return {"sessions": self.listed}
            return {}
        self.w.call = call
        self.w.orch = self.w.make_orch()
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO, "permission": "admin"}]
        self.w.store.data["watch"] = [REPO]
        self.w.aoe_dir = Path(self.tmp.name) / "aoe"
        self.w.disk_free_gb = lambda: 500.0

    def run_(self, name, **p):
        return commands.run(self.w, f"build.{name}", p)

    def item(self, key="w1"):
        return self.w.store.items[key]

    def click(self, action, key="w1", **kw):
        it = self.item(key)
        self.w.msgs.pop(key, None)
        seen = {"updatedAt": it.get("updatedAt"), "head7": ((it.get("card") or {}).get("head") or "")[:7]}
        self.w.decide({"key": key, "action": action, "origin": "dashboard", "reason": kw.pop("note", ""),
                       "seen": seen, **kw})
        return self.w.msgs.get(key, ("",))[0]

    def events(self):
        return self.w.orch.take()

    def write_file(self, name, body, sid="S1"):
        d = self.w.aoe_dir / "artifacts" / sid
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{name}.json"
        path.write_text(json.dumps(body))
        self.writes = getattr(self, "writes", 0) + 1
        at = time.time() + self.writes  # a distinct mtime each write, whatever the clock's grain
        os.utime(path, (at, at))
        return path

    # the steps up to a running work session ---------------------------------------------
    def start_card(self, **kw):
        out = self.run_("card.put", kind="start", repo=REPO, issue=7, body="Start #7?", slug="add-a-thing", **kw)
        self.assertTrue(out.get("ok"), out)
        return out

    def started(self, sid="S1"):
        """w1 started: Start clicked, taken, planned and attached as session sid."""
        self.start_card()
        self.assertEqual(self.click("start"), "")
        self.run_("decision.take", key="w1")
        plan = self.run_("work.start", key="w1")
        self.assertTrue(plan.get("pending"), plan)
        self.listed.append({"id": sid, "title": "w1: Add a thing", "status": "Running"})
        out = self.run_("session.attach", **{**plan["plan"]["attach"], "session": sid})
        self.assertTrue(out.get("ok"), out)
        return plan, out

    def branch_at(self, c):
        self.gh[f"repos/{REPO}/branches/{BRANCH}"] = {"commit": {"sha": sha(c)}}
