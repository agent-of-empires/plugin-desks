"""Worker contract: build the plugin with the manifest's own build steps, launch the
manifest's runtime command, play the host over stdio and the orchestrator through its commands,
and assert the requests the worker makes with the Review desk on: the orchestrator's create and
messages, a review session it started, the card it wrote, a click. gh and the aoe CLI are faked;
gh refuses every write."""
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

ROOT = Path(__file__).resolve().parents[2]
REPO = "acme/widgets"
HEAD = "c0ffee" + "0" * 34
K17 = f"{REPO}#17"

# field set of the aoe-plugin-api request struct, which denies unknown fields


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%SZ")


def routes():
    pr = {"number": 17, "title": "Add a thing", "user": {"login": "grace", "type": "User"}, "draft": False,
          "created_at": ago(days=2), "updated_at": ago(days=1), "html_url": f"https://github.com/{REPO}/pull/17",
          "head": {"sha": HEAD, "ref": "thing", "repo": {"full_name": REPO}}, "base": {"ref": "main"},
          "requested_reviewers": [], "requested_teams": [], "author_association": "CONTRIBUTOR"}
    return {"user": {"login": "alice"}, f"repos/{REPO}": {"permissions": {"maintain": True, "push": True}},
            f"repos/{REPO}/pulls?state=open": [pr], f"repos/{REPO}/issues?state=open": [],
            f"repos/{REPO}/pulls/17": {**pr, "state": "open", "mergeable_state": "blocked"}}


DRAFT = {"kind": "pr_review", "pr": 17, "head": HEAD, "verdict": "APPROVE", "what": "Adds a thing.",
         "impact": "None visible.", "fit": "fits", "fitNote": "Small.", "findings": [], "rec": "approve",
         "recNote": "Clean.", "inline": [],
         "body": "Approve.\n\n_Note: this review was drafted by Claude Opus 5.5 via back-and-forth with @alice. "
                 "The reasoning and decisions are @alice's; the prose is Claude Opus 5.5's._", "stale": []}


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
        if method == "config.get":  # only the Review desk is on; every orchestrator setting is blank
            return {"value": False if p.get("key") == "desk_build" else None, "scope": None, "revision": 1}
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
        return host.wait_for("ui.state.set", lambda p: p["id"] == "review" and pred(p["payload"]))["params"]

    def said(self, host, pred):
        return host.wait_for("sessions.message.send", lambda p: p["session_id"] == "orch-1" and pred(p["message"]))

    def test_a_command_answers_while_the_first_github_read_waits(self):
        data = Path(self.tmp.name) / "data-slow"
        data.mkdir(exist_ok=True)
        (data / "review").mkdir(parents=True, exist_ok=True)
        (data / "review" / "desk.json").write_text(json.dumps({"watch": [REPO]}))  # so the first read lists PRs
        proc, host, _ = self.start(FAKE_GH_SLOW_PULLS="8", DESK_DATA_DIR=str(data))
        t0 = datetime.now()
        out = host.command("review.state", {}, "h-1")
        self.assertTrue(out["ok"])
        self.assertLess((datetime.now() - t0).total_seconds(), 5, "review.state waited for the first read")

    def test_full_cycle(self):
        proc, host, data = self.start()

        # a fresh desk: the orchestrator, a terminal session made with the aoe CLI in the desk's
        # folder, is told to set the desk up with the maintainer
        self.said(host, lambda m: "not set up yet" in m and "review.brief" in m)
        (argv,) = [json.loads(x) for x in self.aoe_log.read_text().splitlines()]
        home = data / "review" / "orchestrator"
        self.assertEqual(argv, ["add", str(home), "-t", "Review orchestrator", "-g", "Review desk", "--terminal-view",
                                "--tool", "claude", "--extra-args", "--permission-mode auto", "-l"])
        self.assertTrue(home.is_dir())
        brief = Path(host.command("review.brief", {}, "h-brief")["file"]).read_text()
        self.assertIn("ask these plain questions one at a time", brief)
        # nothing watched yet: the projects with their repo (the fork's upstream) and permission
        st = host.command("review.state", {}, "h-state")
        self.assertEqual([(p["repo"], p["permission"]) for p in st["projects"]], [(REPO, "maintain")])
        self.assertEqual((st["watch"], st["cards"], st["setup"]), ([], [], "needed: no desk instructions yet"))
        state = self.page(host, lambda p: p["orch"]["status"] == "thinking")
        self.assertEqual(state["payload"]["orch"]["gen"], 1)
        self.assertTrue(state["payload"]["ctx"]["setup"])
        # no review and no GitHub read until it saves the instructions
        self.assertFalse(host.command("review.review.start", {"repo": REPO, "kind": "pr", "num": 17}, "h-early")["ok"])
        self.assertFalse(host.command("review.github.read", {}, "h-early-read")["ok"])
        self.assertTrue(host.command("review.view.set", {"watch": [REPO]}, "h-watch-early")["ok"])
        self.assertNotIn(f"repos/{REPO}/pulls", self.gh_log.read_text())
        self.assertNotIn("search/", self.gh_log.read_text())

        # the maintainer agreed: it saves them, and the full brief follows once its turn ends
        rules = "## Sessions\n- Keep at most 5 desk sessions at a time, yourself included."
        self.assertTrue(host.command("review.instructions.put", {"text": rules, "why": "Set up with the maintainer"}, "h-rules")["ok"])
        self.idle(host, "orch-1")
        self.said(host, lambda m: m.startswith("You are the review desk orchestrator. Run") and "not set up" not in m)
        brief = Path(host.command("review.brief", {}, "h-brief-2")["file"]).read_text()
        self.assertIn("How the desk works", brief)
        self.assertIn("Keep at most 5 desk sessions at a time, yourself included", brief)

        # it watches the repo; the read that follows asks it to look for work
        self.assertTrue(host.command("review.view.set", {"watch": [REPO]}, "h-watch")["ok"])
        self.page(host, lambda p: p["ctx"]["repos"] == [REPO])
        self.assertTrue(host.command("review.github.read", {}, "h-read")["queued"])
        self.idle(host, "orch-1")
        self.said(host, lambda m: m.startswith("Desk refresh ") and "review.state" in m)

        # it starts a review of #17 (aoe add, aoe send in its shell) and attaches the session
        plan = host.command("review.review.start", {"repo": REPO, "kind": "pr", "num": 17, "focus": "product fit"}, "h-start")
        self.assertEqual((plan["state"], plan["title"], plan["project"]), ("plan", "#17 Add a thing", host.project))
        self.assertIn("--terminal-view", plan["suggestion"]["aoe add"])
        self.assertIn("focus on: product fit", Path(plan["brief"]).read_text())
        host.created.append("sess-1")
        att = host.command("review.session.attach", {**plan["attach"], "session": "sess-1"}, "h-att")
        self.assertEqual((att["ok"], att["state"]), (True, "running"))
        self.assertEqual(Path(att["results"]["json"]).parent / "brief.md", self.aoe_dir / "artifacts" / "sess-1" / "brief.md")
        self.assertTrue((self.aoe_dir / "artifacts" / "sess-1" / "brief.md").is_file())
        self.assertFalse((Path(host.project) / ".review-desk").exists())
        refused = host.command("review.review.start", {"repo": REPO, "kind": "pr", "num": 99}, "h-99")
        self.assertFalse(refused["ok"])

        # the review session goes Idle: the orchestrator hears it, reads the result file and writes the card
        self.idle(host, "orch-1")
        self.idle(host, "sess-1")
        self.said(host, lambda m: m.startswith("Desk: ") and "event" in m)
        evs = host.command("review.events", {}, "h-ev")["events"]
        self.assertIn({"session": "sess-1", "status": "Idle"},
                      [{k: e.get(k) for k in ("session", "status")} for e in evs if e["type"] == "review_status"])
        put = host.command("review.card.put", {"key": K17, "draft": DRAFT, "section": "needs_you",
                                             "note": "clean outside PR", "about": "Adds a widget cache."}, "h-put")
        self.assertEqual((put["ok"], put["session"], put["head"]), (True, "sess-1", HEAD))
        self.assertTrue(host.command("review.view.set", {"order": [K17]}, "h-order")["ok"])
        state = self.page(host, lambda p: any(c.get("note") for c in p["items"]))
        self.assertEqual((state["slot"], state["id"]), ("page", "review"))
        self.assertLessEqual(len(json.dumps(state["payload"]).encode()), 64 * 1024)
        card = state["payload"]["items"][0]
        self.assertEqual((card["key"], card["state"], card["group"], card["rec"]), (K17, "open", "need", "approve"))
        self.assertEqual({s["role"] for s in state["payload"]["sessions"]}, {"review", "orchestrator"})
        pane = host.wait_for("ui.state.set", lambda p: p["payload"]["blocks"][0]["label"] == "1 needs you",
                             slot="home-pane")["params"]
        head, row, pause = pane["payload"]["blocks"]
        self.assertEqual((pause["method"], pause["params"]), ("desk.pause", {"paused": True, "desk": "review"}))
        self.assertEqual((head["value"], head["tone"], head["href"]),
                         ("Open desk", "warn", "/plugins/dev.njbrake.desks/review"))
        self.assertEqual(row["href"], "/plugins/dev.njbrake.desks/review?link=acme~widgets~17")
        # no call for the slot the manifest dropped (the host refuses it, -32001)
        self.assertEqual([m for m in host.lines if m.get("params", {}).get("slot") == "header-start"], [])

        # focus: the page asks for one card in full
        host.send({"jsonrpc": "2.0", "method": "focus", "params": {"key": K17, "origin": "dashboard", "desk": "review"}})
        p = self.page(host, lambda p: (p.get("focus") or {}).get("key") == K17)
        shown = p["payload"]["focus"]["card"]["shown"]
        self.assertTrue(shown[0]["text"].startswith("Approve."))
        self.assertIn("approve", [a["action"] for a in p["payload"]["focus"]["card"]["actions"]])

        # click: a non-dashboard origin is refused; a dashboard click records the decision and
        # posts nothing; the orchestrator takes it and posts through the guarded command (the
        # fake gh refuses the write, so the command says so and the orchestrator fails it)
        host.send({"jsonrpc": "2.0", "method": "decide",
                   "params": {"key": K17, "action": "approve", "reason": "", "origin": "socket", "desk": "review"}})
        p = self.page(host, lambda p: K17 in p["ctx"]["msgs"])
        self.assertIn("dashboard", p["payload"]["ctx"]["msgs"][K17])
        # a click from a card version the page no longer shows is refused before any write
        f = p["payload"]["focus"]
        host.send({"jsonrpc": "2.0", "method": "decide",
                   "params": {"key": K17, "action": "approve", "reason": "", "origin": "dashboard", "desk": "review",
                              "seen": {"updatedAt": "2000-01-01T00:00:00Z", "head7": f["head7"]}}})
        p = self.page(host, lambda p: "changed since you read it" in p["ctx"]["msgs"].get(K17, ""))
        self.assertEqual(p["payload"]["items"][0]["state"], "open")
        host.send({"jsonrpc": "2.0", "method": "decide",
                   "params": {"key": K17, "action": "approve", "reason": "", "origin": "dashboard", "desk": "review",
                              "seen": {"updatedAt": f["updatedAt"], "head7": f["head7"]}}})
        # the page shows the card queued; the orchestrator is told as soon as it is idle
        self.page(host, lambda p: p["items"][0]["state"] == "decided")
        self.idle(host, "orch-1")
        self.said(host, lambda m: "1 decision" in m)
        out = host.command("review.events", {}, "h-ev1")
        self.assertEqual([d["key"] for d in out["decisions"]], [K17])
        took = host.command("review.decision.take", {"key": K17}, "h-take")
        self.assertEqual([s["command"] for s in took["steps"]], ["review.post.review"])
        out = host.command("review.post.review", {"key": K17}, "h-post")
        self.assertFalse(out["ok"])
        self.assertIn("GitHub refused it", out["error"])
        out = host.command("review.decision.fail", {"key": K17, "why": "GitHub refused the review."}, "h-fail")
        p = self.page(host, lambda p: p["items"][0]["state"] == "failed")
        self.assertIn("GitHub refused the review", p["payload"]["items"][0]["status"]["text"])
        self.idle(host, "orch-1")
        host.send({"jsonrpc": "2.0", "method": "decide",
                   "params": {"key": K17, "action": "send_back", "reason": "Tests?", "origin": "dashboard",
                              "desk": "review"}})
        self.said(host, lambda m: "1 event" in m)
        out = host.command("review.events", {}, "h-ev2")
        self.assertIn("followup", [e["type"] for e in out["events"]])

        # host requests the worker does not serve get method-not-found with the same id
        host.send({"jsonrpc": "2.0", "id": "h-1", "method": "provider.nothing", "params": {}})
        self.assertEqual(host.wait_reply("h-1")["error"]["code"], -32601)
        host.send({"jsonrpc": "2.0", "method": "something.new", "params": {}})

        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=20), 0)

        for m in host.lines:
            self.assertEqual(m.get("jsonrpc"), "2.0")
            self.assertTrue(m.get("method") or str(m.get("id")).startswith("h-"), m)
        self.assertNotIn("sessions.create", [m.get("method") for m in host.lines])
        gh_calls = [json.loads(x) for x in self.gh_log.read_text().splitlines()]
        writes = [c for c in gh_calls if ("-X" in c or "--input" in c or c[:2] == ["pr", "merge"]) and "graphql" not in c]
        self.assertEqual(writes, [["api", "-X", "POST", f"repos/{REPO}/pulls/17/reviews", "--input", "-"]])
        store = json.loads((data / "review" / "desk.json").read_text())
        self.assertEqual(store["items"][K17]["head"], HEAD)
        self.assertEqual(store["orch"]["session"], "orch-1")
        self.assertEqual(oct((data / "review" / "desk.json").stat().st_mode & 0o777), "0o600")

    def test_exits_on_eof_at_once(self):
        proc, host, _ = self.start()
        host.wait_for("sessions.message.send")
        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=20), 0)


if __name__ == "__main__":
    unittest.main()
