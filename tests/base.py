"""A Build desk worker with a fake host and a fake GitHub, and the steps the page and the
orchestrator take."""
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
from tests.helpers import REPO, FakeGh

BRANCH = "build/w1-add-a-thing"


def ask(header, question, *options, rec=None, multi=False):
    """A question of a card's form: options are labels or {"label", "description"}."""
    return {"header": header, "question": question, "options": [o if isinstance(o, dict) else {"label": o} for o in options],
            **({"rec": rec} if rec else {}), **({"multi": True} if multi else {})}


def answers(*each):
    """An answer's form part: per question a label, a list of labels, or {"other": text} (and "picks")."""
    return {"answers": {f"q{i}": a if isinstance(a, dict) else {"picks": [a] if isinstance(a, str) else list(a)}
                        for i, a in enumerate(each, 1)}}


CONTEXT = {"about": "A change the maintainer asked for, built in a session.", "origin": "Your message"}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh()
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
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO}]
        self.w.aoe_dir = Path(self.tmp.name) / "aoe"
        self.w.disk_free_gb = lambda: 500.0
        # the aoe CLI, for sessions in another profile: {profile: [aoe list --json rows]}
        self.aoe = {}
        self.aoe_calls = []
        self.aoe_status = {}  # session id -> aoe session show's status
        self.panes = {}  # session id -> what aoe session capture prints (--json: as a dict)
        self.w.run_aoe = lambda args, timeout=60: Case.fake_aoe(self, args, timeout)

    def purged(self):
        """The sessions are gone from aoe, which still lists one of the maintainer's own."""
        self.listed[:] = [{"id": "mine"}]
        self.w.host.listing.seen = {"mine"}

    def fake_aoe(self, args, timeout=60):
        self.aoe_calls.append(list(args))
        if args == ["profile", "list"]:
            names = ["main", *self.aoe]
            return 0, "Profiles:\n" + "".join(f"  {'* ' if n == 'main' else '  '}{n}{' (default)' if n == 'main' else ''}\n"
                                              for n in names) + f"\nTotal: {len(names)} profiles\n", ""
        if args[0] == "-p" and args[1] not in self.aoe:
            return 1, "", f"Error: profile '{args[1]}' does not exist"
        if "capture" in args:
            sid = args[args.index("capture") + 1]
            if sid not in self.panes:
                return 1, "", "Error: session not found"
            return 0, json.dumps(self.panes[sid]) if "--json" in args else self.panes[sid], ""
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

    def answer(self, key="w1", held=False, **kw):
        """The maintainer's answer from the page: {button?, answers?, text?} on the open card, past its hold
        unless `held`."""
        it = self.item(key)
        self.w.msgs.pop(key, None)
        self.w.answer({"key": key, "origin": "dashboard", "card": (it.get("card") or {}).get("n"), **kw})
        if not held:
            self.hold_ends(self.w)
        return self.w.msgs.get(key, ("",))[0]

    @staticmethod
    def hold_ends(w):
        """The answers' hold ran out: the orchestrator hears of them."""
        for it in w.store.items.values():
            if (it.get("answer") or {}).get("holdUntil"):
                it["answer"]["holdUntil"] = "2000-01-01T00:00:00.000Z"
        w.release()

    def events(self):
        return self.w.orch.take()

    def read(self):
        """The events command as the brief says it: the last reply acknowledged."""
        return self.run_("events", ack=self.w.store.data["orch"]["batch"])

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
    def work_item(self, **kw):
        out = self.run_("item.put", **{"title": "Add a thing", "repo": REPO, "issue": 7, **CONTEXT, **kw})
        self.assertTrue(out.get("ok"), out)
        return out["key"]

    def started(self, sid="S1", profile=None, tool="claude", sandbox=True, key=None, worktree=True):
        """w1 with a work session sid planned and attached (sandboxed, in the plugin's own profile
        unless another is named, in a worktree aoe made unless worktree is False)."""
        key = key or self.work_item()
        plan = self.run_("session.plan", key=key, role="work", slug="add-a-thing")
        self.assertTrue(plan.get("ok"), plan)
        row = {"id": sid, "title": f"{key}: Add a thing", "tool": tool,
               **({"worktree": {"branch": BRANCH, "main_repo_path": "/p", "managed_by_aoe": True}} if worktree else {})}
        if profile:
            self.aoe.setdefault(profile, []).append({**row, "profile": profile, "state": "live"})
        else:
            self.listed.append({**row, "status": "Running"})
        out = self.run_("session.attach", **{**plan["plan"]["attach"], "session": sid, "sandbox": sandbox,
                                             **({"profile": profile} if profile else {}), "tool": tool})
        self.assertTrue(out.get("ok"), out)
        return plan, out
