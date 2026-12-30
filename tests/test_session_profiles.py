"""Sessions the orchestrator started its own way: in any aoe profile, with any harness, and
several on one item. The desk reads each through its recorded profile and aoe's status."""
from pathlib import Path

import desk_core.worker as W
from desk_core.errors import CommandError
from tests.base import Case, answers, ask


QS = [ask("Keep", "Keep it?", "Yes", "No")]
PLAN_Q = ask("Plan", "Approve the plan?", "Approve plan", "Send back", rec="Approve plan")


class Starts(Case):
    def test_a_suggested_start_never_skips_permissions_and_claude_runs_in_auto(self):
        key = self.work_item()
        for tool, auto in ((None, False), ("claude", True), ("codex", False)):
            plan = self.run_("session.plan", key=key, role="work", slug="add-a-thing", **({"tool": tool} if tool else {}))
            line = plan["plan"]["suggestion"]["aoe add"]
            self.assertNotIn("-y", line.split())
            self.assertEqual("--extra-args '--permission-mode auto'" in line, auto, line)

    def test_a_suggested_start_on_the_host_says_so_and_one_that_says_nothing_is_as_before(self):
        key = self.work_item()
        for acp in (False, True):
            self.w.settings = {"orchestrator_acp": acp}
            for sent, flags in (({"sandbox": False}, {"--no-sandbox"}), ({"sandbox": True}, {"-s"}), ({}, {"-s"})):
                with self.subTest(acp=acp, sent=sent):
                    plan = self.run_("session.plan", key=key, role="work", slug="add-a-thing", **sent)
                    line = plan["plan"]["suggestion"]["aoe add"].split()
                    self.assertEqual({"-s", "--no-sandbox"} & set(line), flags)

    def test_a_brief_is_its_owners_only_and_goes_when_its_item_ends(self):
        plan, _ = self.started()
        path = Path(plan["plan"]["brief"])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.run_("item.end", key="w1", **{"as": "done", "why": "Merged."})
        self.assertFalse(path.exists())


class OtherProfile(Case):
    def test_an_attach_in_another_profile_records_it_and_its_lines_use_it(self):
        plan, out = self.started(profile="aoe", tool="codex")
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual((s["profile"], s["tool"], s["sandbox"]), ("aoe", "codex", True))
        self.assertIn(["profile", "list"], self.aoe_calls)
        self.assertIn(["-p", "aoe", "list", "--json"], self.aoe_calls)
        self.assertTrue(out["send"].startswith("aoe -p aoe send S1 'Read /aoe/artifacts/brief.md"))
        self.assertEqual(out["capture"], "aoe -p aoe session capture S1 -n 40 --strip-ansi")
        self.assertEqual(out["status"], "aoe -p aoe session show S1 --json")
        self.assertEqual(out["purge"], "aoe -p aoe remove --purge --delete-worktree S1")
        (line,) = [x for x in self.run_("state")["sessions"] if x["id"] == "S1"]
        self.assertEqual((line["profile"], line["tool"], line["purge"]),
                         ("aoe", "codex", "aoe -p aoe remove --purge --delete-worktree S1"))

    def test_a_snoozed_session_of_another_profile_gets_no_line_of_the_desks_own(self):
        self.started(profile="aoe", tool="codex")
        self.assertTrue(self.w.awake("S1", self.w.session_row("S1")))
        self.aoe["aoe"][0]["snoozed_until"] = "2099-01-01T00:00:00Z"
        self.assertFalse(self.w.awake("S1", self.w.session_row("S1")))

    def test_a_session_that_names_aoes_default_profile_is_read_from_the_hosts_list(self):
        self.started()
        self.w.store.data["sessions"]["S1"]["profile"] = "main"  # the plugin has none configured: this is its own
        self.listed[0]["status"] = "Idle"
        self.aoe_calls.clear()
        self.w.sync_sessions()
        self.w.sync_sessions()
        self.assertEqual([a for a in self.aoe_calls if "list" in a or "show" in a], [["profile", "list"]])
        self.assertEqual(self.w.store.data["sessions"]["S1"]["lastStatus"], "Idle")

    def test_a_default_profile_aoe_cannot_name_is_asked_again_only_after_a_while(self):
        self.started()
        sessions = self.w.store.data["sessions"]
        sessions["S1"]["profile"] = "main"
        sessions["S2"] = {**sessions["S1"], "session": "S2"}
        self.listed.append({**self.listed[0], "id": "S2"})
        self.aoe_calls.clear()
        self.w.run_aoe = lambda args, timeout=60: (self.aoe_calls.append(list(args)), (1, "", "daemon down"))[1]
        self.w.sync_sessions()
        self.w.sync_sessions()
        self.assertEqual(self.aoe_calls.count(["profile", "list"]), 1)
        self.w.run_aoe = lambda args, timeout=60: Case.fake_aoe(self, args, timeout)
        self.w.default_asked -= W.DEFAULT_PROFILE_RETRY
        for row in self.listed:
            row["status"] = "Idle"
        self.aoe_calls.clear()
        self.w.sync_sessions()
        self.assertEqual([a for a in self.aoe_calls if "list" in a or "show" in a], [["profile", "list"]])
        self.assertEqual([sessions[sid]["lastStatus"] for sid in ("S1", "S2")], ["Idle", "Idle"])

    def test_an_attach_refuses_an_unknown_profile_or_a_session_missing_from_it(self):
        attach = self.run_("session.plan", key=self.work_item(), role="work")["plan"]["attach"]
        self.listed.append({"id": "S1", "title": "t", "tool": "claude", "status": "Running"})  # in the plugin's profile
        out = self.run_("session.attach", **{**attach, "session": "S1", "profile": "nope"})
        self.assertIn("aoe has no profile 'nope'", out["error"])
        self.aoe["aoe"] = []
        out = self.run_("session.attach", **{**attach, "session": "S1", "profile": "aoe"})
        self.assertIn("aoe lists no live session S1 in profile aoe", out["error"])
        self.assertNotIn("S1", self.w.store.data["sessions"])
        self.aoe_calls.clear()
        out = self.run_("session.attach", **{**attach, "session": "S1", "profile": "a b"})
        self.assertIn("profile: the aoe profile name", out["error"])
        self.assertEqual(self.aoe_calls, [])  # refused before aoe is asked
        self.assertTrue(self.run_("session.attach", **{**attach, "session": "S1"})["ok"])  # where it does run

    def test_relays_and_purge_use_the_stored_profile(self):
        self.started(profile="aoe")
        self.write_file("plan", {"summary": "s", "plan": "p"})
        self.run_("card.put", key="w1", body="b", session="S1", questions=[PLAN_Q])
        self.answer(**answers("Approve plan"))
        self.run_("events")
        (send,) = [a for a in self.aoe_calls if a[2:3] == ["send"]]
        self.assertEqual(send[:4], ["-p", "aoe", "send", "S1"])
        self.assertIn("/aoe/artifacts/answers/1-card-1.md", send[4])
        self.assertFalse([p for m, p in self.calls if m == "sessions.message.send" and p["session_id"] == "S1"])
        self.w.end(self.item(), "dropped", "Dropped.")
        (ev,) = [e for e in self.run_("events")["events"] if e["type"] == "purge"]
        self.assertEqual(ev["run"], "aoe -p aoe remove --purge --delete-worktree S1")
        # trashed there: still counted, and its purge line keeps the profile
        self.aoe["aoe"][0]["state"] = "trashed"
        self.w.sync_sessions()
        self.assertEqual([(p["id"], p["run"]) for p in self.w.to_purge()],
                         [("S1", "aoe -p aoe remove --purge --delete-worktree S1")])
        self.assertEqual(self.w.counted_sessions(), 1)
        self.aoe["aoe"] = []  # purged
        self.w.sync_sessions()
        self.assertEqual((self.w.to_purge(), self.w.counted_sessions()), ([], 0))

    def test_the_watch_reads_that_profiles_list_and_aoe_status(self):
        self.started(profile="aoe", tool="codex")
        self.w.orch.take()
        self.aoe_status["S1"] = "idle"
        self.w.sync_sessions()
        self.assertIn("S1", self.w.store.data["sessions"])  # absent from the host's list, listed in its own
        (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "session_status"]
        self.assertEqual((ev["session"], ev["status"]), ("S1", "Idle"))
        self.assertIn(["-p", "aoe", "session", "show", "S1", "--json"], self.aoe_calls)
        self.aoe_calls.clear()
        self.w.run_aoe = lambda args, timeout=60: (1, "", "daemon down")  # aoe can't say: nothing is forgotten
        self.w.sync_sessions()
        self.assertIn("S1", self.w.store.data["sessions"])
        self.w.run_aoe = lambda args, timeout=60: Case.fake_aoe(self, args, timeout)
        self.aoe["aoe"] = []
        self.w.sync_sessions()
        self.assertNotIn("S1", self.w.store.data["sessions"])
        self.assertEqual(self.item()["session"], None)

    def test_blank_keeps_the_plugins_own_profile_and_old_sessions_mean_it(self):
        self.w.cfg["profile"] = "work"
        plan, out = self.started()  # no profile at attach
        self.assertNotIn("profile", self.w.store.data["sessions"]["S1"])
        self.assertTrue(out["send"].startswith("aoe -p work send S1 "))
        self.assertEqual(out["purge"], "aoe -p work remove --purge --delete-worktree S1")
        self.assertEqual(self.aoe_calls, [])  # the host's own list, no CLI
        # a session stored before profiles were recorded
        self.w.store.data["sessions"]["OLD"] = {"session": "OLD", "key": "w9", "role": "work", "state": "running",
                                                "files": {}, "sandbox": False}
        self.assertEqual((self.w.profile_of("OLD"), self.w.purge_cmd("OLD")),
                         ("work", "aoe -p work remove --purge OLD"))  # no worktree known: none deleted
        self.w.tell("OLD", "go on", "note")
        (send,) = [p for m, p in self.calls if m == "sessions.message.send" and p["session_id"] == "OLD"]
        self.assertIn("go on", (self.w.aoe_dir / "artifacts" / "OLD" / "answers" / "1-note.md").read_text())
        self.assertEqual(self.aoe_calls, [])

    def test_the_disk_floor_counts_sessions_in_every_profile(self):
        self.started(profile="aoe")
        self.w.store.data["sessions"]["S2"] = {"session": "S2", "key": "w9", "role": "work", "state": "running",
                                               "files": {}}  # the plugin's own profile
        self.w.store.data["trashed"]["S3"] = {"key": "w8", "profile": "other"}
        self.assertEqual(self.w.counted_sessions(), 3)
        del self.w.store.data["trashed"]["S3"]
        floor, W.DISK_FLOOR_GB = W.DISK_FLOOR_GB, 40
        try:
            self.w.disk_free_gb = lambda: 12.0
            with self.assertRaises(CommandError) as e:
                self.w.session_guard()
        finally:
            W.DISK_FLOOR_GB = floor
        self.assertIn("disk low, 12 GB free (the floor is 40 GB); 2 sessions across the desks", str(e.exception))


class Harnesses(Case):
    def test_an_attach_records_the_tool_aoe_lists_and_refuses_another(self):
        attach = self.run_("session.plan", key=self.work_item(), role="work")["plan"]["attach"]
        self.aoe["aoe"] = [{"id": "S1", "title": "t", "tool": "opencode", "profile": "aoe", "state": "live"}]
        out = self.run_("session.attach", **{**attach, "session": "S1", "profile": "aoe", "tool": "claude"})
        self.assertIn("aoe lists session S1 with tool opencode, not claude", out["error"])
        out = self.run_("session.attach", **{**attach, "session": "S1", "profile": "aoe"})
        self.assertEqual((out["ok"], out["tool"]), (True, "opencode"))
        self.assertEqual(self.w.store.data["sessions"]["S1"]["tool"], "opencode")

    def test_a_session_is_read_by_aoes_status_and_its_files_whatever_its_tool(self):
        self.started(tool="gemini")
        self.w.orch.take()
        self.w.session_status("S1", "Waiting")
        self.write_file("plan", {"summary": "s", "plan": "p"})
        self.w.session_status("S1", "Idle")
        evs = self.w.orch.take()["events"]
        self.assertEqual([(e["type"], e.get("status") or e.get("file")) for e in evs],
                         [("session_file", "plan"), ("session_status", "Idle")])  # its latest status only
        brief = (self.w.aoe_dir / "artifacts" / "S1" / "brief.md").read_text()
        for claude_only in ("/rpr", "skill", "--extra-args", "--permission-mode", "Claude"):
            self.assertNotIn(claude_only, brief)

    def test_two_sessions_on_one_item_each_with_its_role_and_tool(self):
        self.started(tool="claude")
        self.aoe["aoe"] = [{"id": "S2", "title": "w1 review", "tool": "codex", "profile": "aoe", "state": "live"}]
        out = self.run_("session.attach", key="w1", role="review", session="S2", profile="aoe", sandbox=True)
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["tool"], sorted(out["results"]), out["folder"]),
                         ("codex", ["question", "replies", "reply", "review"], "/aoe/artifacts"))
        self.assertIn("tell it its job on w1", out["note"])
        self.assertIn("review.json, question.json", out["send"])  # where its result files go
        it = self.item()
        self.assertEqual(it["session"], "S2")  # the newest live session
        self.assertEqual([s["session"] for s in self.w.item_sessions(it)], ["S1", "S2"])
        self.assertEqual(self.run_("state", key="w1")["item"]["sessions"], ["S1", "S2"])
        self.assertEqual(self.w.counted_sessions(), 2)
        # the reviewer's question: a card from its file, answered into it, in its profile
        self.w.orch.take()
        self.write_file("question", {"question": "Keep the old flag?"}, sid="S2")
        self.w.watch_files()
        (ev,) = self.w.orch.take()["events"]
        self.assertEqual((ev["type"], ev["session"], ev["file"]), ("session_file", "S2", "question"))
        out = self.run_("card.put", key="w1", body="Keep it?", session="S2", questions=QS)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.item()["card"]["session"], "S2")
        self.answer(**answers("Yes"))
        self.assertEqual(self.run_("events")["answers"][0]["session"], "S2")
        (send,) = [a for a in self.aoe_calls if a[2:3] == ["send"]]
        self.assertEqual(send[:4], ["-p", "aoe", "send", "S2"])
        self.assertFalse([p for m, p in self.calls if m == "sessions.message.send" and p["session_id"] in ("S1", "S2")])
        # a card answers a file of a session on the item
        self.assertIn("is not a session of w1", self.run_("card.put", key="w1", body="b", session="S9",
                                                                questions=QS)["error"])
        # the work's end purges both, each in its own profile
        self.w.end(self.item(), "dropped", "Dropped.")
        runs = sorted(e["run"] for e in self.run_("events")["events"] if e["type"] == "purge")
        self.assertEqual(runs, ["aoe -p aoe remove --purge S2",  # taken on: aoe made it no worktree
                                "aoe remove --purge --delete-worktree S1"])

    def test_when_the_first_session_goes_another_on_the_item_takes_its_place(self):
        self.started()
        self.aoe["aoe"] = [{"id": "S2", "title": "w1 review", "tool": "codex", "profile": "aoe", "state": "live"}]
        self.assertTrue(self.run_("session.attach", key="w1", role="review", session="S2", profile="aoe")["ok"])
        self.listed.clear()
        self.w.sync_sessions()
        self.assertEqual((self.item()["session"], list(self.w.store.data["sessions"])), ("S2", ["S2"]))


class SaferPurge(Case):
    """--delete-worktree only for a worktree aoe made for the session: a session taken on in a
    project's own checkout (the live plugin checkout, once) never gets it."""

    def test_a_session_in_a_projects_own_checkout_is_purged_without_its_worktree(self):
        key = self.work_item()
        self.listed.append({"id": "J1", "title": "a job", "tool": "claude", "status": "Idle",
                            "project_path": "/home/me/plugin-desks"})  # no worktree: the checkout itself
        out = self.run_("session.attach", key=key, session="J1")
        self.assertEqual(out["purge"], "aoe remove --purge J1")
        self.assertIs(self.w.store.data["sessions"]["J1"]["worktree"], False)
        self.w.orch.take()
        self.assertEqual(self.run_("item.end", key=key, **{"as": "done", "why": "done"})["purge"],
                         [{"session": "J1", "run": "aoe remove --purge J1"}])

    def test_a_worktree_aoe_does_not_manage_is_not_deleted_either(self):
        key = self.work_item()
        self.listed.append({"id": "J1", "title": "a job", "tool": "claude", "status": "Idle",
                            "worktree": {"branch": "mine", "main_repo_path": "/p", "managed_by_aoe": False}})
        self.assertEqual(self.run_("session.attach", key=key, session="J1")["purge"], "aoe remove --purge J1")

    def test_a_worktree_session_keeps_the_flag_through_the_trash_and_a_sync_fills_in_old_records(self):
        self.started()
        self.assertEqual(self.w.purge_cmd("S1"), "aoe remove --purge --delete-worktree S1")
        del self.w.store.data["sessions"]["S1"]["worktree"]  # a record from before the field
        self.assertEqual(self.w.purge_cmd("S1"), "aoe remove --purge S1")
        self.w.sync_sessions()  # aoe lists its worktree
        self.assertEqual(self.w.purge_cmd("S1"), "aoe remove --purge --delete-worktree S1")
        self.listed[0]["trashed"] = True
        self.w.sync_sessions()
        self.assertEqual([p["run"] for p in self.w.to_purge()], ["aoe remove --purge --delete-worktree S1"])

    def test_another_profile_reads_the_worktree_from_aoe_list(self):
        self.started(profile="aoe", worktree=False)
        self.assertEqual(self.w.purge_cmd("S1"), "aoe -p aoe remove --purge S1")
        self.aoe["aoe"][0]["worktree"] = {"branch": "b", "main_repo_path": "/p", "managed_by_aoe": True}
        self.w.sync_sessions()
        self.assertEqual(self.w.purge_cmd("S1"), "aoe -p aoe remove --purge --delete-worktree S1")
        self.w.run_aoe = lambda args, timeout=60: (1, "", "daemon down")  # aoe can't say: kept as known
        self.w.sync_sessions()
        self.assertEqual(self.w.purge_cmd("S1"), "aoe -p aoe remove --purge --delete-worktree S1")
