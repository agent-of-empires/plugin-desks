"""Worker glue around the orchestrator: the review plans it asks for, the sessions it lists,
cards whose PR head moved, and setup (projects, watch list, instructions, stores)."""
import io
import os
import tempfile
import unittest
from pathlib import Path

import json

from tests.review.compat import commands
from desk_core.rpc import HostError

from desk_core.config import Config, repo_from_remote
from desks.review import legacy
from desks.review.facts import is_bot
from desk_core.store import Store
from tests.review.compat import Worker
from tests.review.helpers import REPO, FakeGh, pr, sha

K17 = f"{REPO}#17"


class Glue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "acme/widgets", "maintainer": "alice"})
        self.calls = []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            return {}
        self.w.call = call
        self.w.orch = self.w.make_orch()
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO, "permission": "admin"}]
        self.w.facts = {"prs": [], "issues": [], "open_prs": {K17: pr(17, head="a")}, "open_issues": {}}

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, **kw):
        return self.w.start_one({"repo": REPO, "kind": "pr", "num": 17, "focus": "fit", **kw})

    def attach(self, sid="S1", **kw):
        from tests.review.compat import commands
        self.w.session_row = lambda s: {"id": s, "title": "#17 PR 17", "status": "Running"}
        return commands.run(self.w, "review.session.attach", {"session": sid, "repo": REPO, "kind": "pr", "num": 17, **kw})

    def test_a_start_is_a_plan_the_orchestrator_runs_in_the_terminal_view(self):
        self.w.cfg["profile"] = "work"
        plan = self.start()
        self.assertEqual((plan["ok"], plan["state"], plan["title"], plan["project"]), (True, "plan", "#17 PR 17", "/p"))
        (add,) = plan["run"]
        for part in ("aoe -p work add /p", "-t '#17 PR 17'", "-g 'Review desk'", "--terminal-view", "--tool claude", "-s",
                     "--extra-args '--permission-mode auto'", " -l"):
            self.assertIn(part, add)
        slug = f"widgets-pr-17-{sha('a')[:7]}"
        self.assertEqual(plan["attach"], {"session": "<id>", "repo": REPO, "kind": "pr", "num": 17, "brief": slug,
                                          "sandbox": True})
        with open(plan["brief"]) as f:
            brief = f.read()
        self.assertIn(f"{slug}.json in the folder that holds this brief", brief)
        self.assertIn("focus on: fit", brief)
        self.assertFalse([m for m, _ in self.calls if m in ("sessions.create", "sessions.turn.send")])

    def test_the_attach_puts_the_brief_in_the_sessions_artifact_folder_never_the_checkout(self):
        self.w.cfg["profile"] = "work"
        self.w.aoe_dir = Path(self.tmp.name) / "aoe"
        plan = self.start()
        out = self.attach("S1", **{k: v for k, v in plan["attach"].items() if k != "session"})
        d = self.w.aoe_dir / "artifacts" / "S1"
        slug = plan["attach"]["brief"]
        with open(plan["brief"]) as f:
            self.assertEqual((d / "brief.md").read_text(), f.read())
        self.assertEqual(out["results"], {"json": str(d / f"{slug}.json"), "md": str(d / f"{slug}.md")})
        # a sandboxed session sees its artifact folder as /aoe/artifacts
        self.assertEqual(out["send"], "aoe -p work send S1 'Read /aoe/artifacts/brief.md and do what it says; write "
                                      "your result files in /aoe/artifacts.'")
        self.assertEqual(self.w.store.data["sessions"]["S1"]["results"], str(d / f"{slug}.json"))
        host = self.attach("S2", **{k: v for k, v in plan["attach"].items() if k != "session"} | {"sandbox": False})
        self.assertIn(f"Read {self.w.aoe_dir}/artifacts/S2/brief.md", host.get("send", ""))

    def test_an_attach_refuses_a_brief_it_did_not_write_or_a_strange_id(self):
        self.w.aoe_dir = Path(self.tmp.name) / "aoe"
        self.assertIn("no brief", self.attach("S1", brief="../../etc/passwd")["error"])
        slug = self.start()["attach"]["brief"]
        self.assertIn("not an aoe session id", self.attach("../S1", brief=slug)["error"])
        self.assertFalse((self.w.aoe_dir / "artifacts").exists())
        self.assertNotIn("S1", self.w.store.data["sessions"])

    def test_chosen_fields_change_the_plan(self):
        plan = self.start(model="opus", mode="plan", sandbox=False, agent="codex", project_path="/elsewhere")
        (add,) = plan["run"]
        self.assertIn("add /elsewhere", add)
        self.assertIn("--tool codex", add)
        self.assertIn("--extra-args '--permission-mode plan --model opus'", add)
        self.assertNotIn(" -s ", add)
        self.assertFalse(plan["attach"]["sandbox"])

    def test_an_attached_review_at_the_head_is_the_answer_unless_replaced(self):
        self.attach()
        again = self.start()
        self.assertEqual((again["state"], again["session"]), ("running", "S1"))
        self.assertEqual(self.start(replace=True)["state"], "plan")
        self.w.facts["open_prs"][K17] = pr(17, head="b")  # a new head: a new review
        self.assertEqual(self.start()["state"], "plan")

    def test_refusals_say_why(self):
        self.w.facts["open_prs"]["acme/gadgets#3"] = pr(3, head="c")
        out = self.w.start_one({"repo": "acme/gadgets", "kind": "pr", "num": 3})
        self.assertIn("no registered aoe project has acme/gadgets", out["error"])
        self.assertIn("GitHub has no pr 99", self.w.start_one({"repo": REPO, "kind": "pr", "num": 99})["error"])
        self.w.store.data["paused"] = "2026-12-01T00:00:00Z"
        self.assertIn("paused", self.start()["error"])

    def test_an_attached_session_reports_idle_waiting_and_error_once_each(self):
        self.attach(results="/p/.review-desk/x.json")  # a session started before results moved
        for to in ("Running", "Idle", "Idle", "Running", "Waiting", "Error"):
            self.w.handle("session.status.changed", {"session_id": "S1", "to": to})
        evs = [(e["status"], e.get("results")) for e in self.w.store.data["orch"]["events"] if e["type"] == "review_status"]
        self.assertEqual(evs, [("Idle", "/p/.review-desk/x.json"), ("Waiting", "/p/.review-desk/x.json"),
                               ("Error", "/p/.review-desk/x.json")])
        self.assertFalse([m for m, _ in self.calls if m == "sessions.last_turn.get"])


    def test_a_written_results_file_is_the_signal_a_review_is_done(self):
        res = os.path.join(self.tmp.name, "r.json")
        self.attach(results=res)
        self.w.last_refresh = self.w.last_sync = __import__("time").time()  # no GitHub read or listing on these ticks
        evs = lambda: [(e["type"], e.get("status")) for e in self.w.store.data["orch"]["events"]]
        self.w.handle("session.status.changed", {"session_id": "S1", "to": "Idle"})  # aoe's Idle, no file yet
        self.assertEqual(evs(), [("review_status", "Idle")])
        with open(res, "w") as f:
            f.write("{}")
        self.w.tick()  # the file is seen on the tick, whatever aoe says
        self.assertEqual(evs()[-1], ("review_done", None))
        self.w.tick()
        self.w.handle("session.status.changed", {"session_id": "S1", "to": "Running"})
        self.w.handle("session.status.changed", {"session_id": "S1", "to": "Idle"})
        self.assertEqual([t for t, _ in evs()].count("review_done"), 1)  # told once per write
        os.utime(res, (1, 1))  # a redraft rewrites it
        self.w.handle("session.status.changed", {"session_id": "S1", "to": "Running"})
        self.w.handle("session.status.changed", {"session_id": "S1", "to": "Idle"})
        self.assertEqual([t for t, _ in evs()].count("review_done"), 2)
        # none of it woke the orchestrator on its own: it waits for the batch
        self.assertTrue(all(not e.get("now") for e in self.w.store.data["orch"]["events"]))

    def test_focus_keeps_a_short_list_of_recently_opened_cards(self):
        for k in ["a", "b", "c", "d", "e", "f", "g", "b"]:
            self.w.store.data["items"][k] = {"key": k, "kind": "pr", "num": "1", "state": "open"}
        for k in ["a", "b", "c", "d", "e", "f", "g", "b", "nope"]:
            self.w.focus({"key": k})
        self.assertEqual(self.w.store.data["recent"], ["c", "d", "e", "f", "g", "b"])

    def test_desk_sessions_list_review_and_orchestrator_sessions(self):
        o = self.w.store.data["orch"]
        o.update({"session": "O2", "gen": 2, "old": ["O1"]})
        self.attach("S1")
        self.attach("S2")
        roles = {s["id"]: s["role"] for s in self.w.desk_sessions()}
        self.assertEqual(roles, {"S1": "review", "S2": "review", "O2": "orchestrator", "O1": "orchestrator"})


    def test_head_moved_card_goes_back(self):
        self.w.store.data["watch"] = [REPO]
        self.w.read_repos = {REPO}
        self.w.store.items[K17] = {"key": K17, "repo": REPO, "kind": "pr", "num": "17", "head": sha("a"), "state": "open"}
        facts = {"merges": {}, "ci": {}, "open_prs": {K17: pr(17, head="b")}, "open_issues": {}}
        self.w.apply_cards(facts)
        c = self.w.store.items[K17]
        self.assertEqual((c["state"], c["headMoved"]), ("failed", True))


class Setup(unittest.TestCase):
    """Setup: gh's login, the registered projects with their repos and permissions,
    the orchestrator's watch list, instructions edited on the page, and the old store and
    setting imported once."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh({"user": {"login": "alice"},
                          "repos/acme/widgets": {"permissions": {"admin": False, "maintain": True, "push": True}},
                          "repos/grace/gizmo": {"permissions": {"pull": True}}})
        self.path = self.tmp.name + "/d.json"
        self.remotes = {"/src/widgets": {"origin": "git@github.com:grace/widgets.git",
                                         "upstream": "https://github.com/acme/widgets.git"},
                        "/src/gizmo": {"origin": "git@github.com:grace/gizmo.git"},
                        "/src/notes": {}}
        self.projects = [{"name": "widgets", "path": "/src/widgets"}, {"name": "gizmo", "path": "/src/gizmo"},
                         {"name": "notes", "path": "/src/notes"}]
        self.settings, self.calls = {}, []
        self.make()

    def make(self):
        self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.path))
        self.w.git_remote = lambda path, name: self.remotes.get(path, {}).get(name, "")
        self.spawned = []

        def spawn(argv, done):
            self.spawned.append(argv)
            done(0, f"Created session\n  ID: O{len(self.spawned)}\n", "")
        self.w.spawn = spawn

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "config.get":
                if p["key"] not in self.settings:
                    raise HostError({"message": "unknown setting", "data": {"kind": "invalid_params"}})
                return {"value": self.settings[p["key"]]}
            if m == "projects.list":
                return {"projects": self.projects}
            if m == "sessions.list":
                return {"sessions": [{"id": f"O{i + 1}", "status": "Idle"} for i in range(len(self.spawned))]}
            return {}
        self.w.call = call
        self.w.orch = self.w.make_orch()

    def test_archived_and_snoozed_sessions_do_not_count_toward_the_cap(self):
        item = {"repo": "acme/widgets", "kind": "pr", "num": 1, "title": "t", "author": "bob", "url": "u"}
        for i in range(8):
            sid = f"S{i}"
            self.w.store.data["sessions"][sid] = {**self.w.worker_record({**item, "num": i + 1}, sid, f"Review {i}"),
                                                 "state": "carded"}
        rows = [{"id": f"S{i}", "title": f"Review {i}", "status": "Idle", "archived": i < 6} for i in range(8)]
        rows[6]["snoozed"] = True
        call = self.w.call
        self.w.call = lambda m, p=None, **kw: {"sessions": rows} if m == "sessions.list" else call(m, p, **kw)
        self.w.sync_sessions()
        snap = commands.run(self.w, "review.state", {})
        marks = {x["id"]: (x.get("archived", False), x.get("snoozed", False)) for x in snap["sessions"]}
        self.assertEqual(marks["S0"], (True, False))
        self.assertEqual(marks["S6"], (False, True))
        self.assertEqual(marks["S7"], (False, False))
        self.assertEqual(snap["sessionsCounted"], 1)  # S7 only; no orchestrator session in this test
        # lifecycle events keep the marks current between lists
        self.w.on_lifecycle({"session_id": "S0", "kind": "unarchived"})
        self.w.on_lifecycle({"session_id": "S7", "kind": "archived"})
        self.assertEqual(self.w.counted_sessions(), 1)  # S0 back, S7 parked

    def test_the_page_knows_the_maintainers_login_once_not_per_card(self):
        self.w.identify()  # gh's login
        self.w.push()
        page = [p for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page" and p["id"] == "review"][-1]["payload"]
        self.assertEqual(page["ctx"]["maintainer"], "alice")
        self.assertFalse([c for c in page["items"] if "maintainer" in c])

    def test_pause_stops_messages_reads_and_starts_until_resume(self):
        self.w.store.data["watch"] = ["acme/widgets"]
        self.w.set_paused({"paused": True, "origin": "socket"})
        self.assertIsNone(self.w.paused())  # only a dashboard click pauses
        self.w.set_paused({"paused": True, "origin": "dashboard"})
        at = self.w.paused()
        self.assertTrue(at)
        # it survives a restart
        self.make()
        self.assertEqual(self.w.paused(), at)
        self.calls.clear()
        self.gh.reads.clear()
        self.w.refresh(force=True)
        self.w.tick()
        self.w.orch.refresh()
        self.w.orch.event({"type": "hold", "key": "acme/widgets#4"})
        self.assertIn("paused", self.w.start_one({"repo": "acme/widgets", "kind": "pr", "num": 4})["error"])
        sent = [m for m, _ in self.calls]
        for m in ("sessions.message.send", "projects.list"):
            self.assertNotIn(m, sent)
        self.assertFalse(self.spawned)
        self.assertFalse([r for r in self.gh.reads if "/pulls" in r])
        # the page shows it, with when
        self.w.push()
        page = [p for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page" and p["id"] == "review"][-1]
        self.assertEqual(page["payload"]["ctx"]["paused"], at)
        # Resume: one catch-up refresh, which reads GitHub and starts the orchestrator
        self.calls.clear()
        self.w.set_paused({"paused": False, "origin": "dashboard"})
        self.assertIsNone(self.w.paused())
        sent = [m for m, _ in self.calls]
        self.assertEqual(sent.count("projects.list"), 1)
        self.assertEqual(len(self.spawned), 1)
        self.assertIn("sessions.message.send", sent)

    def test_the_watch_list_it_sets_is_stored_in_desk_json(self):
        self.w.provider_call("provider.review.view.set", {"watch": ["acme/widgets", "grace/gizmo", "ACME/widgets"]})
        with open(self.path) as f:
            self.assertEqual(json.load(f)["watch"], ["acme/widgets", "grace/gizmo"])
        out = commands.run(self.w, "review.view.set", {"watch": ["not a repo"]})
        self.assertFalse(out["ok"])
        self.assertEqual(self.w.watched(), ["acme/widgets", "grace/gizmo"])

    def test_maintainer_from_gh_and_projects_with_repos_and_permission(self):
        self.w.identify()
        self.assertEqual(self.w.cfg["maintainer"], "alice")
        out = self.w.list_projects()
        self.assertEqual([(p["name"], p["repo"], p["permission"]) for p in out],
                         [("widgets", "acme/widgets", "maintain"), ("gizmo", "grace/gizmo", "read"),
                          ("notes", None, None)])
        self.assertEqual(self.w.project_for("ACME/widgets"), "/src/widgets")

    def test_first_refresh_reads_no_repo_creates_the_orchestrator_and_it_reads_the_projects(self):
        self.w.identify()
        self.gh.reads.clear()
        self.w.refresh(force=True)
        self.assertFalse([r for r in self.gh.reads if "/pulls" in r or "/issues" in r])
        (argv,) = self.spawned
        self.assertEqual(argv[1:3], ["add", self.w.orch.home])
        self.assertEqual(self.w.store.data["orch"]["session"], "O1")
        (msg,) = [p for m, p in self.calls if m == "sessions.message.send"]
        self.assertEqual(msg["session_id"], "O1")
        self.assertIn("review.brief", msg["message"])
        state = commands.run(self.w, "review.state", {})
        self.assertEqual(state["projects"][0], {"name": "widgets", "path": "/src/widgets", "repo": "acme/widgets",
                                                "permission": "maintain"})
        self.assertEqual(state["watch"], [])

    def test_a_new_watch_list_is_read_next(self):
        commands.run(self.w, "review.view.set", {"watch": ["acme/widgets"]})
        self.assertEqual(self.w.store.data["watch"], ["acme/widgets"])
        self.assertEqual(self.w.last_refresh, 0.0)  # read at the next tick
        self.gh["repos/acme/widgets/pulls?state=open"] = []
        self.gh["repos/acme/widgets/issues?state=open"] = []
        self.w.refresh(force=True)
        self.assertIn("repos/acme/widgets/pulls?state=open&sort=updated&direction=desc", self.gh.reads)
        self.assertEqual(self.w.read_repos, {"acme/widgets"})

    def test_a_failed_repo_keeps_its_cards_and_the_others_are_read(self):
        self.w.store.data["watch"] = ["acme/widgets", "grace/gizmo"]
        self.w.store.items["grace/gizmo#4"] = {"key": "grace/gizmo#4", "repo": "grace/gizmo", "kind": "pr",
                                               "num": "4", "state": "open", "head": sha("a")}
        self.gh["repos/acme/widgets/pulls?state=open"] = []
        self.gh["repos/acme/widgets/issues?state=open"] = []
        real = self.gh.get_all

        def get_all(path, key=None, etag=True):
            if "grace/gizmo" in path:
                from desk_core.gh import GhError
                raise GhError("gh: Server Error (HTTP 502)\nmore text")
            return real(path, key)
        self.gh.get_all = get_all
        self.w.refresh(force=True)
        self.assertEqual(self.w.store.data["status"]["readErrors"],
                         [{"repo": "grace/gizmo", "reason": "Server Error (HTTP 502)",
                           "detail": "gh: Server Error (HTTP 502)\nmore text"}])
        self.assertIn("grace/gizmo#4", self.w.store.items)
        self.assertEqual(self.w.read_repos, {"acme/widgets"})

    def test_a_repo_dropped_from_the_watch_list_takes_its_cards(self):
        self.w.store.data["watch"] = ["acme/widgets", "grace/gizmo"]
        self.w.read_repos = {"acme/widgets"}
        self.w.store.items["grace/gizmo#4"] = {"key": "grace/gizmo#4", "repo": "grace/gizmo", "kind": "pr",
                                               "num": "4", "state": "open"}
        # a read that does not cover the repo leaves the card: the orchestrator may review outside the watch list
        self.w.apply_cards({"merges": {}, "ci": {}, "open_prs": {}, "open_issues": {}})
        self.assertIn("grace/gizmo#4", self.w.store.items)
        commands.run(self.w, "review.view.set", {"watch": ["acme/widgets"]})
        self.assertEqual(self.w.store.items, {})

    def test_the_page_cannot_save_instructions_and_gets_them_only_while_focused(self):
        self.w.store.data["instructions"] = "Watch acme/widgets only."
        self.w.handle("instructions.set", {"text": "Edited on the page.", "origin": "dashboard"})
        self.w.handle("instructions.ask", {"text": "Stop carding docs PRs", "origin": "dashboard"})
        self.assertEqual(self.w.store.data["instructions"], "Watch acme/widgets only.")
        self.assertFalse([e for e in self.w.store.data["orch"]["events"] if e["type"] in ("rules_changed", "rules_ask")])
        pushed = lambda: [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page" and p["id"] == "review"][-1]
        self.w.push()
        self.assertNotIn("instructions", pushed())
        self.w.focus({"key": "instructions"})
        ins = pushed()["instructions"]
        self.assertEqual(ins["text"], "Watch acme/widgets only.")
        self.assertTrue(ins["custom"])
        self.assertNotIn("default", ins)
        self.w.focus({"key": None})
        self.assertNotIn("instructions", pushed())

    def imported(self, old):
        """The old plugin's store as the Desks plugin imports it at its first start."""
        with open(self.path, "w") as f:
            json.dump(legacy.convert(old), f)
        self.make()
        return self.w.store.data

    def test_a_store_from_before_onboarding_keeps_the_old_built_in_instructions(self):
        d = self.imported({"version": 3, "cards": {}, "instructions": None})
        self.assertEqual(d["instructions"], legacy.LEGACY_INSTRUCTIONS)
        self.assertEqual(self.w.instructions(), legacy.LEGACY_INSTRUCTIONS)

    def test_instructions_it_was_set_up_with_come_across_as_they_are(self):
        d = self.imported({"version": 3, "cards": {}, "instructions": "Test desk rules.\n- Keep at most 3 work sessions at a time.", "instructionsOwn": True,
                           "instructionsImported": True})
        self.assertEqual(d["instructions"], "Test desk rules.\n- Keep at most 3 work sessions at a time.")
        self.assertEqual(d["legacy"]["instructionsImported"], True)  # kept, unread
        self.assertEqual(self.w.instructions(), "Test desk rules.\n- Keep at most 3 work sessions at a time.")

    def test_version_2_store_migrated_to_repo_keys(self):
        old = {"version": 2, "cards": {"17": {"key": "17", "kind": "pr", "num": "17"},
                                       "m40": {"key": "m40", "kind": "merge", "num": "40"},
                                       "i52": {"key": "i52", "kind": "issue", "num": "52"},
                                       "ci": {"key": "ci", "kind": "ci", "num": "0"}},
               "workers": {"S1": {"session": "S1", "kind": "pr", "num": "17", "card": "17", "key": "pr-17-abcdef0",
                                  "item": {"kind": "pr", "num": 17}, "state": "carded"}},
               "carded": {"issue:52": "2026-12-01T00:00:00Z"}, "restarts": {"pr-17-abcdef0": 1},
               "notified": ["17"], "notices": {"dismissed": {"rules:1": "2026-12-01T00:00:00Z"}}, "focus": "m40",
               "orch": {"session": "O1", "view": {"summary": "", "order": ["17", "m40"],
                                                  "cards": {"17": {"section": "needs_you", "note": "n"}},
                                                  "skips": [{"kind": "pr", "num": 9, "reason": "r"}],
                                                  "remove": [], "at": None},
                        "events": [{"type": "hold", "key": "17"}]}}
        d = self.imported(old)
        R = "agent-of-empires/agent-of-empires"  # what a version 2 desk watched: the Desks plugin has no repo setting
        self.assertEqual(sorted(d["items"]), [f"{R}#17", f"{R}#ci", f"{R}#i52", f"{R}#m40"])
        self.assertEqual({c["repo"] for c in d["items"].values()}, {R})
        w = d["sessions"]["S1"]
        self.assertEqual((w["repo"], w["card"], w["key"], w["role"]), (R, f"{R}#17", f"{R}#17", "review"))
        self.assertEqual((d["focus"], d["watch"]), (f"{R}#m40", [R]))
        self.assertNotIn("notified", d)  # the desk sends no toasts
        self.assertNotIn("notices", d)  # nor has notices to dismiss
        o = d["orch"]
        self.assertEqual((o["order"], list(o["view"]["cards"]), d["skips"][0]["repo"]),
                         ([f"{R}#17", f"{R}#m40"], [f"{R}#17"], R))
        self.assertEqual(o["events"][0]["key"], f"{R}#17")
        self.assertEqual(o["events"][-1]["type"], "commands_renamed")
        self.assertIsNone(o["session"])  # a new Review orchestrator replaces the old session
        self.assertEqual(d["legacy"]["orchSession"], "O1")

    def test_version_2_store_gets_the_old_default_repo(self):
        d = self.imported({"version": 2, "cards": {"5": {"key": "5", "kind": "pr", "num": "5"}}})
        self.assertEqual(list(d["items"]), ["agent-of-empires/agent-of-empires#5"])

    def test_remote_urls(self):
        self.assertEqual(repo_from_remote("git@github.com:acme/widgets.git"), "acme/widgets")
        self.assertEqual(repo_from_remote("https://github.com/acme/widgets"), "acme/widgets")
        self.assertEqual(repo_from_remote("ssh://git@github.com/acme/widgets.git"), "acme/widgets")
        self.assertIsNone(repo_from_remote("https://gitlab.com/acme/widgets.git"))
        self.assertIsNone(repo_from_remote(""))

    def test_bot_logins(self):
        self.assertTrue(is_bot({"user": {"login": "widgets-bot", "type": "User"}}))
        self.assertTrue(is_bot({"user": {"login": "renovate[bot]"}}))
        self.assertFalse(is_bot({"user": {"login": "robot-fan"}}))


class FullHead(unittest.TestCase):
    def test_full_head(self):
        from desks.review.drafts import DraftError, full_head
        self.assertEqual(full_head(sha("a").upper()), sha("a"))
        self.assertEqual(full_head("abcdef1", ["abcdef1" + "0" * 33]), "abcdef1" + "0" * 33)
        with self.assertRaisesRegex(DraftError, "matches several"):
            full_head("abcdef1", ["abcdef1" + "0" * 33, "abcdef1" + "1" * 33])
        with self.assertRaisesRegex(DraftError, "not a 40-character sha"):
            full_head("abc", ["abc" + "0" * 37])  # too short to trust


if __name__ == "__main__":
    unittest.main()
