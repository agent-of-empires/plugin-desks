"""Worker contract: build the plugin with the manifest's own build steps, launch the
manifest's runtime command, play the host over stdio and the orchestrator through its commands,
and assert the requests the worker makes: the orchestrator's create and messages, new work from
the page, a Start click, a work session it started, a plan relayed into it, an Open PR click.
gh and the aoe CLI are faked; gh refuses every write."""
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "acme/widgets"
HEAD = "c0ffee" + "0" * 34
BRANCH = "build/w1-add-a-thing"

# field set of the aoe-plugin-api request struct, which denies unknown fields


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%SZ")


def routes():
    return {"user": {"login": "alice"}, f"repos/{REPO}": {"permissions": {"maintain": True, "push": True},
                                                          "default_branch": "main"},
            f"repos/{REPO}/pulls?state=open": [],
            f"repos/{REPO}/issues/17": {"number": 17, "title": "Add a thing", "state": "open", "user": {"login": "grace"},
                                        "html_url": f"https://github.com/{REPO}/issues/17"},
            f"repos/{REPO}/branches/{BRANCH}": {"commit": {"sha": HEAD}},
            f"repos/{REPO}/pulls?head=acme:{BRANCH}&state=open": []}


FAKE_AOE = """#!{py}
import json, os, sys
with open(os.environ["FAKE_AOE_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
print("Created a session\\n  ID: orch-1")
"""


class FakeHost:
    """Answers the worker's host calls; a session is listed once the worker types into it."""

    def __init__(self, proc, project):
        self.proc, self.project = proc, project
        self.created = []
        self.requests = queue.Queue()
        self.lines = []
        threading.Thread(target=self.read, daemon=True).start()

    def send(self, obj):
        if self.proc.stdin.closed:
            return  # the test closed stdin (EOF): late replies have nowhere to go
        try:
            self.proc.stdin.write(json.dumps(obj) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            pass

    def read(self):
        for line in self.proc.stdout:
            msg = json.loads(line)
            self.lines.append(msg)
            if msg.get("method") and msg.get("id") is not None:
                self.send({"jsonrpc": "2.0", "id": msg["id"], "result": self.answer(msg["method"], msg["params"])})
            self.requests.put(msg)

    def answer(self, method, p):
        if method == "config.get":  # only the Build desk is on; every orchestrator setting is blank
            return {"value": False if p.get("key") == "desk_review" else None, "scope": None, "revision": 1}
        if method == "sessions.list":
            return {"sessions": [{"id": sid, "title": "x", "status": "Running"} for sid in self.created]}
        if method == "projects.list":
            return {"projects": [{"name": "widgets", "path": self.project}]}
        if method == "sessions.message.send" and p["session_id"] not in self.created:
            self.created.append(p["session_id"])
        return {"ok": True}

    def command(self, name, params, rid):
        """What `aoe plugin call` sends: the worker's provider.<name> request, answered by id."""
        self.send({"jsonrpc": "2.0", "id": rid, "method": f"provider.{name}", "params": params})
        return self.wait_reply(rid)["result"]

    def wait_for(self, method, pred=lambda p: True, timeout=20, slot="page"):
        """The next request for `method` matching `pred`; ui.state.set only for `slot`."""
        end = datetime.now() + timedelta(seconds=timeout)
        while datetime.now() < end:
            try:
                msg = self.requests.get(timeout=0.5)
            except queue.Empty:
                continue
            params = msg.get("params") or {}
            if method == "ui.state.set" and params.get("slot") != slot:
                continue
            if msg.get("method") == method and pred(params):
                return msg
        raise AssertionError(f"worker never sent {method}")

    def seen(self, pred, timeout=10):
        """Some message the worker sent, whenever it came: wait_for drops the ones before its match."""
        end = datetime.now() + timedelta(seconds=timeout)
        while datetime.now() < end:
            if any(pred(m) for m in list(self.lines)):
                return
            threading.Event().wait(0.1)
        raise AssertionError("the worker never sent it")

    def wait_reply(self, rid, timeout=10):
        end = datetime.now() + timedelta(seconds=timeout)
        while datetime.now() < end:
            for m in self.lines:
                if m.get("id") == rid and "method" not in m:
                    return m
            threading.Event().wait(0.1)
        raise AssertionError(f"no reply to {rid}")


def build_plugin(dst):
    """Copy the plugin source and run the manifest's build steps in it."""
    for name in ("aoe-plugin.toml", "desks", "desk_core", "scripts", "page"):
        src = ROOT / name
        (shutil.copytree if src.is_dir() else shutil.copy)(src, dst / name)
    manifest = tomllib.loads((dst / "aoe-plugin.toml").read_text())
    for step in manifest["runtime"]["build"]:
        cmd = [sys.executable if step["command"][0] == "python3" else step["command"][0], *step["command"][1:]]
        subprocess.run(cmd, cwd=dst, check=True, capture_output=True, timeout=180)
    return manifest["runtime"]["command"]


class WorkerContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.plugin = root / "plugin"
        cls.plugin.mkdir()
        cls.command = build_plugin(cls.plugin)
        cls.aoe = root / "fake-aoe"
        cls.aoe.write_text(FAKE_AOE.format(py=sys.executable))
        cls.aoe.chmod(0o755)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def start(self, **env_extra):
        root = Path(self.tmp.name)
        data = root / f"data-{self.id().rsplit('.', 1)[-1]}"
        self.gh_log = root / f"gh-{self.id().rsplit('.', 1)[-1]}.log"
        self.aoe_log = root / f"aoe-{self.id().rsplit('.', 1)[-1]}.log"
        self.aoe_dir = root / f"aoe-dir-{self.id().rsplit('.', 1)[-1]}"
        routes_file = root / "routes.json"
        routes_file.write_text(json.dumps(routes()))
        # a fork checkout: Repository and Maintainer settings are empty, so the worker reads the
        # upstream remote for the repo and gh's login for the maintainer
        project = root / "widgets"
        if not project.exists():
            project.mkdir()
            git = lambda *a: subprocess.run(["git", "-C", str(project), *a], check=True, capture_output=True)
            git("init", "-q")
            git("remote", "add", "origin", "git@github.com:grace/widgets.git")
            git("remote", "add", "upstream", f"https://github.com/{REPO}.git")
        env = {**os.environ, "DESK_DATA_DIR": str(data), "DESK_GH": str(ROOT / "tests" / "fake_gh.py"),
               "FAKE_GH_ROUTES": str(routes_file), "FAKE_GH_LOG": str(self.gh_log), "DESK_TICK": "0",
               "AOE_BIN": str(self.aoe), "FAKE_AOE_LOG": str(self.aoe_log), "DESK_AOE_DIR": str(self.aoe_dir),
               "DESK_LEGACY_DIR": str(root / f"legacy-{self.id().rsplit('.', 1)[-1]}"),
               "DESK_NUDGE_GAP": "0", "DESK_BATCH": "0", "DESK_DISK_FLOOR_GB": "0",
               "AOE_PLUGIN_ID": "dev.njbrake.desks", "AGENT_OF_EMPIRES_PROFILE": "", "AOE_PROFILE": "", **env_extra}
        proc = subprocess.Popen([str(self.plugin / self.command[0]), *self.command[1:]], cwd=self.plugin, env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (proc.kill(), proc.wait(), proc.stdout.close(), proc.stderr.close(),
                                 proc.stdin.close() if not proc.stdin.closed else None))
        return proc, FakeHost(proc, str(project)), data

    def idle(self, host, sid):
        host.send({"jsonrpc": "2.0", "method": "session.status.changed",
                   "params": {"session_id": sid, "title": "x", "from": "Running", "to": "Idle", "at": ago()}})

    def test_a_command_answers_while_the_first_github_read_waits(self):
        data = Path(self.tmp.name) / "data-slow"
        data.mkdir(exist_ok=True)
        (data / "build").mkdir(parents=True, exist_ok=True)
        (data / "build" / "desk.json").write_text(json.dumps({"watch": [REPO]}))  # so the first read lists PRs
        proc, host, _ = self.start(FAKE_GH_SLOW_PULLS="8", DESK_DATA_DIR=str(data))
        t0 = datetime.now()
        out = host.command("build.state", {}, "h-1")
        self.assertTrue(out["ok"])
        self.assertLess((datetime.now() - t0).total_seconds(), 5, "build.state waited for the first read")

    def said(self, host, pred):
        return host.wait_for("sessions.message.send", lambda p: p["session_id"] == "orch-1" and pred(p["message"]))

    def page(self, host, pred):
        return host.wait_for("ui.state.set", lambda p: p["id"] == "build" and pred(p["payload"]))["params"]["payload"]

    def click(self, host, it, action, **kw):
        host.send({"jsonrpc": "2.0", "method": "decide",
                   "params": {"key": "w1", "action": action, "reason": "", "origin": "dashboard",
                              "seen": {"updatedAt": it["updatedAt"], "head7": it.get("head7", "")}, **kw}})

    def test_full_cycle(self):
        proc, host, data = self.start()

        # a fresh desk: the orchestrator, a terminal session made with the aoe CLI in the desk's
        # folder, is told to set the desk up with the maintainer
        self.said(host, lambda m: "not set up yet" in m and "build.brief" in m)
        (argv,) = [json.loads(x) for x in self.aoe_log.read_text().splitlines()]
        home = data / "build" / "orchestrator"
        self.assertEqual(argv, ["add", str(home), "-t", "Build orchestrator", "-g", "Build desk", "--terminal-view",
                                "--tool", "claude", "--extra-args", "--permission-mode auto", "-l"])
        brief = Path(host.command("build.brief", {}, "h-brief")["file"]).read_text()
        self.assertIn("ask these plain questions one at a time", brief)
        self.assertIn("Keep at most N work sessions at a time.", brief)
        st = host.command("build.state", {}, "h-state")
        self.assertEqual([(p["repo"], p["permission"]) for p in st["projects"]], [(REPO, "maintain")])
        self.assertEqual((st["watch"], st["items"], st["setup"]), ([], [], "needed: no desk instructions yet"))
        self.assertFalse(host.command("build.card.put", {"kind": "start", "repo": REPO, "body": "x"}, "h-early")["ok"])
        self.assertFalse(host.command("build.github.read", {}, "h-early-read")["ok"])

        # the maintainer agreed: it saves them, and the full brief follows once its turn ends
        rules = "## Sessions\n- Keep at most 3 work sessions at a time."
        self.assertTrue(host.command("build.instructions.put", {"text": rules, "why": "Set up"}, "h-rules")["ok"])
        self.idle(host, "orch-1")
        self.said(host, lambda m: m.startswith("You are the build desk orchestrator. Run"))
        self.assertTrue(host.command("build.view.set", {"watch": [REPO]}, "h-watch")["ok"])
        self.page(host, lambda p: p["ctx"]["repos"] == [REPO] and p["desk"]["intake"]["label"] == "New work")

        # the read that follows asks it to look for work; new work from the page wakes it at once
        self.idle(host, "orch-1")
        self.said(host, lambda m: m.startswith("Desk refresh ") and "build.state" in m)
        self.idle(host, "orch-1")
        host.send({"jsonrpc": "2.0", "method": "intake", "params": {"text": "#17", "origin": "dashboard"}})
        self.said(host, lambda m: m.startswith("Desk: ") and "event" in m)
        (ev,) = [e for e in host.command("build.events", {}, "h-ev")["events"] if e["type"] == "intake"]
        self.assertEqual((ev["key"], ev["text"]), ("w1", "#17"))
        start = {"key": "w1", "kind": "start", "repo": REPO, "issue": 17, "body": "Grace's issue: add a thing.",
                 "slug": "add-a-thing"}
        put = host.command("build.card.put", start, "h-put0")
        self.assertIn("w1 has no about: write the item's context first", put["error"])
        put = host.command("build.card.put", {**start, "about": "Grace wants a thing added to the widget list.",
                                              "now": "Nothing started yet."}, "h-put")
        self.assertTrue(put["ok"], put)
        host.send({"jsonrpc": "2.0", "method": "focus", "params": {"key": "w1", "origin": "dashboard"}})
        p = self.page(host, lambda p: ((p.get("focus") or {}).get("card") or {}).get("kind") == "start")
        self.assertEqual(p["focus"]["context"], {"about": "Grace wants a thing added to the widget list.",
                                                 "origin": "Your New work: #17", "now": "Nothing started yet."})
        self.assertEqual([a["action"] for a in p["focus"]["card"]["actions"]], ["start", "not_now", "drop"])
        host.seen(lambda m: m.get("method") == "ui.state.set" and m["params"]["slot"] == "home-pane"
                  and m["params"]["payload"]["blocks"][0]["label"] == "1 needs you"
                  and m["params"]["payload"]["blocks"][1]["href"] == "/plugins/dev.njbrake.desks/build?link=w1")

        # Start: a socket click is refused; a dashboard click records it and posts nothing
        host.send({"jsonrpc": "2.0", "method": "decide", "params": {"key": "w1", "action": "start", "origin": "socket"}})
        self.page(host, lambda p: "dashboard" in p["ctx"]["msgs"].get("w1", ""))
        self.idle(host, "orch-1")
        self.click(host, p["focus"], "start", reason="Keep it small.")
        self.page(host, lambda p: p["items"][0]["state"] == "decided")
        host.seen(lambda m: m.get("method") == "sessions.message.send" and m["params"]["session_id"] == "orch-1"
                  and "1 decision" in m["params"]["message"])
        took = host.command("build.decision.take", {"key": "w1"}, "h-take")
        self.assertEqual(([s["command"] for s in took["steps"]], took["note"]), (["build.work.start"], "Keep it small."))
        plan = host.command("build.work.start", {"key": "w1"}, "h-start")
        self.assertIn(f"-w {BRANCH} -b --base-branch main", plan["plan"]["suggestion"]["aoe add"])
        host.created.append("sess-1")
        att = host.command("build.session.attach", {**plan["plan"]["attach"], "session": "sess-1"}, "h-att")
        self.assertTrue(att["ok"], att)
        folder = self.aoe_dir / "artifacts" / "sess-1"
        self.assertIn("Keep it small.", (folder / "brief.md").read_text())
        p = self.page(host, lambda p: p["items"][0].get("session") == "sess-1" and p["items"][0]["state"] == "active")
        self.assertEqual({s["role"] for s in p["sessions"]}, {"work", "orchestrator"})

        # the session writes its plan; the Idle that follows brings the file event
        (folder / "plan.json").write_text(json.dumps({"summary": "Two files.", "plan": "..."}))
        self.idle(host, "orch-1")
        self.idle(host, "sess-1")
        self.said(host, lambda m: m.startswith("Desk: ") and "event" in m)
        evs = host.command("build.events", {}, "h-ev2")["events"]
        self.assertIn(("session_file", "plan"), [(e["type"], e.get("file")) for e in evs])
        put = host.command("build.card.put", {"key": "w1", "kind": "question", "body": "Two files.", "from": "plan",
                                              "stage": "plan",
                                              "questions": [{"header": "Plan", "question": "Approve the plan?",
                                                             "options": [{"label": "Approve plan"}, {"label": "Send back"}],
                                                             "rec": "Approve plan"}]},
                           "h-plan")
        self.assertTrue(put["ok"], put)
        p = self.page(host, lambda p: (p["items"][0].get("card") or {}).get("kind") == "question")
        self.assertEqual(p["items"][0]["stage"], "plan")
        host.send({"jsonrpc": "2.0", "method": "focus", "params": {"key": "w1", "origin": "dashboard"}})
        p = self.page(host, lambda p: ((p.get("focus") or {}).get("card") or {}).get("kind") == "question")
        self.click(host, p["focus"], "submit", answers={"q1": {"picks": ["Approve plan"]}})
        self.page(host, lambda p: p["items"][0]["state"] == "decided")
        host.command("build.decision.take", {"key": "w1"}, "h-take2")
        out = host.command("build.session.answer", {"key": "w1"}, "h-answer")
        self.assertTrue(out["ok"], out)
        host.seen(lambda m: m.get("method") == "sessions.message.send" and m["params"]["session_id"] == "sess-1"
                  and "answers/1-submit.md" in m["params"]["message"])

        # the PR card: the fake gh refuses the write, so the command says so and nothing changes
        (folder / "pr.json").write_text(json.dumps({"title": "feat: a thing", "body": "Adds it.", "head": HEAD}))
        put = host.command("build.card.put", {"key": "w1", "kind": "pr", "body": "Ready.",
                                              "shown": {"title": "feat: a thing", "body": "Adds it."}}, "h-pr")
        self.assertTrue(put["ok"], put)
        p = self.page(host, lambda p: (p["items"][0].get("card") or {}).get("kind") == "pr")
        host.send({"jsonrpc": "2.0", "method": "focus", "params": {"key": "w1", "origin": "dashboard"}})
        p = self.page(host, lambda p: ((p.get("focus") or {}).get("card") or {}).get("kind") == "pr")
        self.assertEqual(p["focus"]["head7"], HEAD[:7])
        self.assertEqual([s["text"] for s in p["focus"]["card"]["shown"]], ["feat: a thing", "Adds it."])
        self.click(host, p["focus"], "open_pr")
        self.page(host, lambda p: p["items"][0]["state"] == "decided")
        host.command("build.decision.take", {"key": "w1"}, "h-take3")
        out = host.command("build.post.pr", {"key": "w1"}, "h-post")
        self.assertFalse(out["ok"])
        out = host.command("build.decision.fail", {"key": "w1", "why": "GitHub refused the PR."}, "h-fail")
        p = self.page(host, lambda p: p["items"][0]["state"] == "failed")
        self.assertIn("GitHub refused the PR", p["items"][0]["result"])

        # host requests the worker does not serve get method-not-found with the same id
        host.send({"jsonrpc": "2.0", "id": "h-1", "method": "provider.nothing", "params": {}})
        self.assertEqual(host.wait_reply("h-1")["error"]["code"], -32601)
        host.send({"jsonrpc": "2.0", "method": "something.new", "params": {}})

        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=20), 0)
        for m in host.lines:
            self.assertEqual(m.get("jsonrpc"), "2.0")
            self.assertTrue(m.get("method") or str(m.get("id")).startswith("h-"), m)
        gh_calls = [json.loads(x) for x in self.gh_log.read_text().splitlines()]
        writes = [c for c in gh_calls if ("-X" in c or "--input" in c or c[:2] == ["pr", "merge"]) and "graphql" not in c]
        self.assertEqual(writes, [["api", "-X", "POST", f"repos/{REPO}/pulls", "--input", "-"]])
        store = json.loads((data / "build" / "desk.json").read_text())
        self.assertEqual((store["items"]["w1"]["branch"], store["orch"]["session"]), (BRANCH, "orch-1"))
        self.assertEqual(oct((data / "build" / "desk.json").stat().st_mode & 0o777), "0o600")

    def test_an_old_plugin_s_paused_desk_comes_across_paused(self):
        # the host's own plugin data is never read in a test: DESK_LEGACY_DIR stands in for it
        legacy = Path(self.tmp.name) / "legacy-paused"
        (legacy / "dev.njbrake.build-desk").mkdir(parents=True)
        (legacy / "dev.njbrake.build-desk" / "desk.json").write_text(json.dumps({"paused": ago(hours=2)}))
        proc, host, data = self.start(DESK_LEGACY_DIR=str(legacy))
        self.assertTrue(host.command("build.state", {}, "h-paused")["paused"])
        self.assertTrue((data / "build" / "desk.json").is_file())
        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=20), 0)
        self.assertFalse(any(m.get("method") == "sessions.message.send" for m in host.lines))

    def test_exits_on_eof_at_once(self):
        proc, host, _ = self.start()
        host.wait_for("sessions.message.send")
        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=20), 0)


if __name__ == "__main__":
    unittest.main()
