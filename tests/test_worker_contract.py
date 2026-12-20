"""Worker contract: build the plugin with the manifest's own build steps, launch the
manifest's runtime command, play the host over stdio and the orchestrator through its commands,
and assert the requests the worker makes: the orchestrator's create and messages, a card
and its answer, a work session it started, an answer relayed into it, the card's
record. gh and the aoe CLI are faked; gh refuses every write, and the desk makes none."""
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
from unittest import mock

from tests.helpers import page_of

ROOT = Path(__file__).resolve().parent.parent
REPO = "acme/widgets"
BRANCH = "build/w1-add-a-thing"

# field set of the aoe-plugin-api request struct, which denies unknown fields


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%SZ")


def routes():
    return {"user": {"login": "alice"},
            "rate_limit": {"resources": {"core": {"remaining": 4999, "limit": 5000, "reset": 1900000000}}}}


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
        self.stuck = set()  # sessions whose message send never gets its reply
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
            if msg.get("method") and msg.get("id") is not None and not (
                    msg["method"] == "sessions.message.send" and msg["params"]["session_id"] in self.stuck):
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

    def seen(self, pred, timeout=10, since=0):
        """Some message the worker sent, whenever it came (after line `since`): wait_for drops the
        ones before its match."""
        end = datetime.now() + timedelta(seconds=timeout)
        while datetime.now() < end:
            if any(pred(m) for m in list(self.lines)[since:]):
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
    for name in ("aoe-plugin.toml", "desks", "desk_core", "desk_terminal", "scripts", "page"):
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, dst / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy(src, dst / name)
    manifest = tomllib.loads((dst / "aoe-plugin.toml").read_text())
    for step in manifest["runtime"]["build"]:
        cmd = [sys.executable if step["command"][0] == "python3" else step["command"][0], *step["command"][1:]]
        subprocess.run(cmd, cwd=dst, check=True, capture_output=True, timeout=180)
    return manifest["runtime"]["command"]


class Started(unittest.TestCase):
    """The built plugin, its worker started as aoe starts it."""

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
               "DESK_NUDGE_GAP": "0", "DESK_BATCH": "0", "DESK_WAIT": "0", "DESK_DISK_FLOOR_GB": "0",
               "AOE_PLUGIN_ID": "agent-of-empires.desks", "AGENT_OF_EMPIRES_PROFILE": "", "AOE_PROFILE": "", **env_extra}
        proc = subprocess.Popen([str(self.plugin / self.command[0]), *self.command[1:]], cwd=self.plugin, env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (proc.kill(), proc.wait(), proc.stdout.close(), proc.stderr.close(),
                                 proc.stdin.close() if not proc.stdin.closed else None))
        return proc, FakeHost(proc, str(project)), data

    def idle(self, host, sid):
        host.send({"jsonrpc": "2.0", "method": "session.status.changed",
                   "params": {"session_id": sid, "title": "x", "from": "Running", "to": "Idle", "at": ago()}})

    def said(self, host, pred):
        return host.wait_for("sessions.message.send", lambda p: p["session_id"] == "orch-1" and pred(p["message"]))

    def page(self, host, pred):
        return page_of(host.wait_for("ui.state.set", lambda p: p["id"] == "desks" and pred(page_of(p["payload"])))["params"]["payload"])

    def told(self, host, pred, since):
        """The orchestrator was sent a message matching pred after line `since`, in any order with the pushes."""
        host.seen(lambda m: m.get("method") == "sessions.message.send" and m["params"]["session_id"] == "orch-1"
                  and pred(m["params"]["message"]), timeout=20, since=since)

    def act(self, host, method, **params):
        host.send({"jsonrpc": "2.0", "method": method, "params": {"origin": "dashboard", **params}})


class WorkerContract(Started):
    def test_a_command_answers_while_the_first_github_read_waits(self):
        proc, host, _ = self.start(FAKE_GH_SLOW="8")
        t0 = datetime.now()
        out = host.command("build.state", {}, "h-1")
        self.assertTrue(out["ok"])
        self.assertLess((datetime.now() - t0).total_seconds(), 5, "build.state waited for the first read")

    def test_full_cycle(self):
        proc, host, data = self.start()

        # a fresh desk: the orchestrator, a terminal session made with the aoe CLI in the desk's
        # folder, is told to set the desk up with the maintainer
        self.said(host, lambda m: "not set up yet" in m and "build.brief" in m)
        (argv,) = [json.loads(x) for x in self.aoe_log.read_text().splitlines()]
        home = data / "build" / "Build desk"
        self.assertEqual(argv, ["add", str(home), "-t", "Build orchestrator", "-g", "Build desk", "--terminal-view",
                                "--tool", "claude", "--extra-args", "--permission-mode auto", "-l"])
        brief = Path(host.command("build.brief", {}, "h-brief")["file"]).read_text()
        self.assertIn("ask these plain questions one at a time", brief)
        self.assertIn('"Build desk: sessions at a time" in the plugin\'s settings', brief)
        st = host.command("build.state", {}, "h-state")
        self.assertEqual([p["repo"] for p in st["projects"]], [REPO])
        self.assertEqual((st["items"], st["setup"]), ([], "needed: no desk instructions yet"))
        self.assertFalse(host.command("build.card.put", {"title": "x", "body": "x"}, "h-early")["ok"])

        # the maintainer agreed: it saves them, and the full brief follows once its turn ends
        rules = "## Sessions\n- Keep at most 3 work sessions at a time."
        self.assertTrue(host.command("build.instructions.put", {"text": rules, "why": "Set up"}, "h-rules")["ok"])
        self.idle(host, "orch-1")
        self.said(host, lambda m: m.startswith("You are the build desk orchestrator. Run"))

        # new work came in the orchestrator's session: it makes the item, says so on the item's feed
        # (the page shows no desk feed) and asks on a card
        put = host.command("build.item.put", {"title": "Add a thing", "repo": REPO, "issue": 17,
                                              "about": "Grace wants a thing added to the widget list.",
                                              "origin": "Your message", "now": "Nothing started yet."}, "h-item")
        self.assertEqual(put["key"], "w1")
        self.assertFalse(host.command("build.item.update", {"text": "On it: w1."}, "h-desk")["ok"])
        self.assertTrue(host.command("build.item.update", {"key": "w1", "text": "On it: w1."}, "h-reply")["ok"])
        put = host.command("build.card.put", {"key": "w1", "body": "Start it in a work session?",
                                              "buttons": ["Start", "Not now"], "rec": "Start"}, "h-put")
        self.assertTrue(put["ok"], put)
        self.act(host, "focus", key="w1")
        p = self.page(host, lambda p: ((p.get("focus") or {}).get("card") or {}).get("n") == 1)
        self.assertEqual(p["focus"]["context"]["about"], "Grace wants a thing added to the widget list.")
        self.assertEqual(p["focus"]["card"]["buttons"], [{"label": "Start", "rec": True}, {"label": "Not now"}])
        self.assertNotIn("feed", p)
        # the card list's layout, kept by the worker
        self.act(host, "layout.set", listWidth=400, listCollapsed=False)
        self.page(host, lambda p: p["ctx"]["layout"] == {"listWidth": 400, "listCollapsed": False})
        self.act(host, "notify.set", on=True)  # told from the next card on
        self.page(host, lambda p: p["ctx"]["notify"])
        self.act(host, "view.set", view="terminal")  # the view this desk's orchestrator has already: nothing is replaced
        self.page(host, lambda p: p["ctx"]["view"] == "terminal" and p["ctx"]["viewNow"] == "terminal")
        self.act(host, "view.set", view="acp")  # the orchestrator runs in the terminal until its next idle moment
        self.page(host, lambda p: p["ctx"]["view"] == "acp" and p["ctx"]["viewNow"] == "terminal" and p["ctx"]["viewTarget"] == "acp")
        self.act(host, "view.set", view="terminal")
        self.page(host, lambda p: p["ctx"]["view"] == "terminal" and p["ctx"]["viewNow"] == p["ctx"]["viewTarget"] == "terminal")
        host.seen(lambda m: m.get("method") == "ui.state.set" and m["params"]["slot"] == "home-pane"
                  and m["params"]["payload"]["blocks"][0]["badges"][0]["text"] == "1 needs you"
                  and [b["label"] for b in m["params"]["payload"]["blocks"][0]["children"][1]["children"]] == ["Start", "Not now"])

        # the answer: the button and the reply go to the orchestrator at once
        self.idle(host, "orch-1")
        mark = len(host.lines)
        self.act(host, "answer", key="w1", card=1, button="Start", text="Keep it small.")
        self.told(host, lambda m: "Desk: 1 answer" in m, mark)
        host.seen(lambda m: m.get("method") == "ui.state.set" and m["params"]["slot"] == "page"
                  and page_of(m["params"]["payload"])["items"][0]["state"] == "answered", since=mark)
        (a,) = host.command("build.events", {}, "h-ev2")["answers"]
        self.assertEqual((a["key"], a["card"], a["button"], a["text"]), ("w1", 1, "Start", "Keep it small."))
        plan = host.command("build.session.plan", {"key": "w1", "slug": "add-a-thing", "base": "main",
                                                   "brief": "Keep it small."}, "h-plan")
        self.assertIn(f"-w {BRANCH} -b --base-branch main", plan["plan"]["suggestion"]["aoe add"])
        host.created.append("sess-1")
        att = host.command("build.session.attach", {**plan["plan"]["attach"], "session": "sess-1"}, "h-att")
        self.assertTrue(att["ok"], att)
        folder = self.aoe_dir / "artifacts" / "sess-1"
        self.assertIn("Keep it small.", (folder / "brief.md").read_text())
        self.assertTrue(host.command("build.item.update", {"key": "w1", "card": 1, "text": "Started sess-1."},
                                     "h-report")["ok"])
        p = self.page(host, lambda p: p["items"][0].get("session") == "sess-1" and p["items"][0]["state"] == "active")
        self.assertEqual({s["role"] for s in p["sessions"]}, {"work", "orchestrator"})

        # the session asks; the card names it, so the answer is written into its folder
        (folder / "question.json").write_text(json.dumps({"question": "One file or two?"}))
        self.idle(host, "orch-1")
        mark = len(host.lines)
        self.idle(host, "sess-1")
        self.told(host, lambda m: "Desk: " in m and "event" in m, mark)
        evs = host.command("build.events", {}, "h-ev3")["events"]
        self.assertIn(("session_file", "question"), [(e["type"], e.get("file")) for e in evs])
        q = [{"header": "Files", "question": "One file or two?", "options": [{"label": "One"}, {"label": "Two"}],
              "rec": "One"}]
        put = host.command("build.card.put", {"key": "w1", "body": "The session asks.", "questions": q,
                                              "session": "sess-1", "stage": "building"}, "h-q")
        self.assertTrue(put["ok"], put)
        host.seen(lambda m: m.get("method") == "ui.notify" and m["params"] == {
            "title": "Add a thing", "body": "One file or two?", "link": {"page": "desks", "value": "build.w1"}, "push": {"tag": "build.w1"},
            "toast": False})
        self.page(host, lambda p: p["items"][0]["stage"] == "building" and p["items"][0]["state"] == "open")
        self.idle(host, "orch-1")
        mark = len(host.lines)
        self.act(host, "answer", key="w1", card=2, answers={"q1": {"picks": ["One"]}})
        self.told(host, lambda m: "Desk: 1 answer" in m, mark)
        host.stuck.add("sess-1")  # it never takes its message: the reply does not wait for it
        (a,) = host.command("build.events", {}, "h-ev4")["answers"]
        self.assertEqual((a["card"], a["session"]), (2, "sess-1"))
        host.seen(lambda m: m.get("method") == "sessions.message.send" and m["params"]["session_id"] == "sess-1"
                  and "answers/1-card-2.md" in m["params"]["message"])

        # the record of each card: what it showed, the answer and when, what was reported
        full = host.command("build.state", {"key": "w1"}, "h-full")["item"]
        first, second = full["history"]
        self.assertEqual((first["n"], first["buttons"][0]["label"], first["answer"]["button"], first["closed"]),
                         (1, "Start", "Start", "answered"))
        self.assertEqual([r["text"] for r in first["reports"]], ["Started sess-1."])
        self.assertTrue(first["answer"]["at"] and first["takenAt"])
        self.assertEqual((second["n"], second["session"]), (2, "sess-1"))
        self.assertTrue(host.command("build.item.end", {"key": "w1", "as": "done", "why": "Merged."}, "h-end")["ok"])
        self.page(host, lambda p: not [i for i in p["items"] if i["state"] not in ("done", "dropped")])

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
        self.assertEqual({c[-1] for c in gh_calls if c[:1] == ["api"]}, {"user", "rate_limit"})  # reads only, its own
        store = json.loads((data / "build" / "desk.json").read_text())
        self.assertEqual((store["items"]["w1"]["branch"], store["orch"]["session"]), (BRANCH, "orch-1"))
        self.assertEqual(oct((data / "build" / "desk.json").stat().st_mode & 0o777), "0o600")

    def test_exits_on_eof_at_once(self):
        proc, host, _ = self.start()
        host.wait_for("sessions.message.send")
        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=20), 0)

    def test_a_run_leaves_the_installed_folder_as_it_was(self):
        """aoe skips a featured plugin whose files no longer match their hash, and Python's __pycache__ is enough."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ):
            os.environ.pop("PYTHONDONTWRITEBYTECODE", None)  # either would hide a launcher that writes
            os.environ.pop("PYTHONPYCACHEPREFIX", None)
            self.plugin = Path(tmp)
            build_plugin(self.plugin)
            before = sorted(self.plugin.rglob("*"))
            proc, host, _ = self.start()
            host.wait_for("sessions.message.send")
            proc.stdin.close()
            self.assertEqual(proc.wait(timeout=20), 0)
            subprocess.run([self.plugin / ".aoe-build/bin/desk-terminal"], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            self.assertEqual(sorted(self.plugin.rglob("*")), before)


if __name__ == "__main__":
    unittest.main()
