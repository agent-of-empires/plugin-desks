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


def ask(header, question, *options, rec=None, multi=False):
    """A question of a question card: options are labels or {"label", "description"}."""
    return {"header": header, "question": question, "options": [o if isinstance(o, dict) else {"label": o} for o in options],
            **({"rec": rec} if rec else {}), **({"multi": True} if multi else {})}


def answers(*each):
    """Submit's params: per question a label, a list of labels, or {"other": text} (and "picks")."""
    return {"answers": {f"q{i}": a if isinstance(a, dict) else {"picks": [a] if isinstance(a, str) else list(a)}
                        for i, a in enumerate(each, 1)}}


PLAN_Q = ask("Plan", "Approve the plan?", {"label": "Approve plan", "description": "Build it as planned."}, "Send back",
             rec="Approve plan")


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
        # the aoe CLI, for sessions in another profile: {profile: [aoe list --json rows]}
        self.aoe = {}
        self.aoe_calls = []
        self.aoe_status = {}  # session id -> aoe session show's status
        self.w.run_aoe = lambda args, timeout=60: Case.fake_aoe(self, args, timeout)

    def fake_aoe(self, args, timeout=60):
        self.aoe_calls.append(list(args))
        if args == ["profile", "list"]:
            names = ["main", *self.aoe]
            return 0, "Profiles:\n" + "".join(f"  {'* ' if n == 'main' else '  '}{n}{' (default)' if n == 'main' else ''}\n"
                                              for n in names) + f"\nTotal: {len(names)} profiles\n", ""
        if args[0] == "-p" and args[1] not in self.aoe:
            return 1, "", f"Error: profile '{args[1]}' does not exist"
        if args[0] == "-p" and args[2:4] == ["list", "--json"]:
            return 0, json.dumps(self.aoe[args[1]]), ""
        if args[0] == "-p" and args[2:4] == ["session", "show"]:
            row = next((r for r in self.aoe[args[1]] if r["id"] == args[4]), None)
            if not row:
                return 1, "", "Error: session not found"
            return 0, json.dumps({**row, "status": self.aoe_status.get(args[4], "running")}), ""
        if args[0] == "-p" and args[2] == "send":
            if not any(r["id"] == args[3] for r in self.aoe[args[1]]):
                return 1, "", "Error: session not found"
            return 0, "Sent", ""
        return 1, "", "unexpected aoe call"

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

    def started(self, sid="S1", profile=None, tool="claude", sandbox=True):
        """w1 started: Start clicked, taken, planned and attached as session sid (sandboxed, in the
        plugin's own profile unless another is named)."""
        self.start_card()
        self.assertEqual(self.click("start"), "")
        self.run_("decision.take", key="w1")
        plan = self.run_("work.start", key="w1")
        self.assertTrue(plan.get("pending"), plan)
        row = {"id": sid, "title": "w1: Add a thing", "tool": tool}
        if profile:
            self.aoe.setdefault(profile, []).append({**row, "profile": profile, "state": "live"})
        else:
            self.listed.append({**row, "status": "Running"})
        out = self.run_("session.attach", **{**plan["plan"]["attach"], "session": sid, "sandbox": sandbox,
                                             **({"profile": profile} if profile else {}), "tool": tool})
        self.assertTrue(out.get("ok"), out)
        return plan, out

    def branch_at(self, c):
        self.gh[f"repos/{REPO}/branches/{BRANCH}"] = {"commit": {"sha": sha(c)}}
