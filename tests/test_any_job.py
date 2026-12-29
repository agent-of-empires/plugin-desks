"""Any job is an item: one with no repository, a stage that is a free label, a session the
orchestrator takes on (any profile, any tool, no brief) as its first, a card's answer relayed to
the session it names, no limit on sessions, taken-on ones counted, and the sessions by tool."""
import os
import shlex
import tempfile
from pathlib import Path

from desk_core.state import build
from tests.base import CONTEXT, Case, REPO, ask, answers
from tests.helpers import page_of

QS = [ask("Release", "Cut 1.29 now?", {"label": "Go ahead", "description": "Cut the release now."}, "Wait", rec="Go ahead")]


class Items(Case):
    def test_an_item_with_no_repository_and_a_free_stage_label(self):
        out = self.run_("item.put", title="Look into the flaky e2e run", stage="researching")
        self.assertTrue(out["ok"], out)
        it = self.item(out["key"])
        self.assertEqual((it["key"], it["stage"], it["state"], it.get("repo")), ("w1", "researching", "active", None))
        out = self.run_("item.put", key="w1", stage="waiting on CI", link="https://example.com/run/9", note="run 9")
        self.assertTrue(out["ok"], out)
        self.assertEqual((self.item()["stage"], self.item()["url"]), ("waiting on ci", "https://example.com/run/9"))
        self.w.focus({"key": "w1"})
        page = page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "desks")][-1])
        (row,) = page["items"]
        self.assertEqual(row["stage"], "waiting on ci")  # shown as kept, in lower case; no stage list checks it
        self.assertIn("title", self.run_("item.put")["error"])
        self.assertIn("40", self.run_("item.put", key="w1", stage="x" * 41)["error"])
        self.assertIn("repo", self.run_("item.put", title="t", repo="nope")["error"])
        self.assertIn("https", self.run_("item.put", title="t", link="ftp://x")["error"])

    def test_a_repository_need_not_be_watched_and_a_card_with_no_key_makes_the_item(self):
        out = self.run_("item.put", title="Bump serde", repo="other/lib", stage="updating")
        self.assertTrue(out["ok"], out)
        out = self.run_("card.put", title="Cut 1.29?", repo="other/repo", body="Changelog is ready.", questions=QS, **CONTEXT)
        self.assertTrue(out["ok"], out)
        it = self.item(out["key"])
        self.assertEqual((it["title"], it["state"], it["repo"], it["card"]["n"]), ("Cut 1.29?", "open", "other/repo", 1))
        self.assertEqual([o.get("rec", False) for o in it["card"]["questions"][0]["options"]], [True, False])

    def test_item_put_refuses_done_and_dropped_as_stages(self):
        out = self.run_("item.put", title="Look into it", stage="researching")
        self.assertTrue(out["ok"], out)
        for stage in ("done", "Dropped"):
            out = self.run_("item.put", key="w1", stage=stage)
            self.assertFalse(out["ok"], out)
            self.assertIn("item.end", out["error"])
            self.assertEqual(self.item()["stage"], "researching")
        out = self.run_("card.put", key="w1", body="Is it done?", buttons=["Yes"], stage="done")
        self.assertFalse(out["ok"], out)
        self.assertIn("item.end", out["error"])
        self.assertEqual(self.item()["stage"], "researching")

    def test_item_put_with_a_stage_reopens_an_ended_item(self):
        for how in ("done", "dropped"):
            key = self.run_("item.put", title="Look into it", stage="researching")["key"]
            self.run_("item.end", key=key, why="finished", **{"as": how})
            it = self.item(key)
            self.assertEqual(it["state"], how)
            self.assertTrue(it.get("closedAt") and it.get("result"))
            out = self.run_("item.put", key=key, stage="building")
            self.assertTrue(out["ok"], out)
            self.assertEqual(out["stage"], "building")
            self.assertEqual((it["state"], it["stage"], it.get("result"), it.get("closedAt")),
                             ("active", "building", None, None))
            self.w.store.items.pop(key)

    def test_item_put_on_an_ended_item_needs_a_stage(self):
        key = self.run_("item.put", title="Look into it", stage="researching")["key"]
        self.run_("item.end", key=key, why="finished", **{"as": "done"})
        out = self.run_("item.put", key=key, title="Renamed")
        self.assertFalse(out["ok"], out)
        self.assertIn("has ended", out["error"])
        self.assertEqual((self.item(key)["state"], self.item(key)["title"]), ("done", "Look into it"))
        for stage in ("done", "dropped"):
            out = self.run_("item.put", key=key, stage=stage)
            self.assertFalse(out["ok"], out)
            self.assertIn("item.end", out["error"])
        self.assertEqual(self.item(key)["state"], "done")

    def test_the_orchestrator_sets_each_stage_and_nothing_moves_it(self):
        self.started()
        self.assertEqual(self.item()["stage"], "new")
        self.assertTrue(self.run_("item.put", key="w1", stage="build")["ok"])
        self.assertTrue(self.run_("item.put", key="w1", stage="idea")["ok"])  # backwards is fine
        self.assertEqual(self.item()["stage"], "idea")

    def links(self, key="w1"):
        """What the page gets: the number's link, in the list and on the card, and the PR's when it is another."""
        page = build(self.w.store.data, key)
        row = next(x for x in page["items"] if x["key"] == key)
        self.assertEqual(row.get("url"), page["focus"].get("url"))
        return page["focus"].get("url"), page["focus"].get("prUrl")

    def test_an_item_that_began_as_an_issue_links_to_its_pr_and_keeps_the_issue(self):
        issue, pr = f"https://github.com/{REPO}/issues/7", f"https://github.com/{REPO}/pull/12"
        self.work_item()
        self.assertEqual(self.links(), (issue, None))
        self.run_("item.put", key="w1", pr=12)
        self.assertEqual(self.links(), (issue, pr))
        self.run_("item.put", key="w1", link=pr + "/files")  # the PR sent as its link too
        self.assertEqual(self.links(), (issue, pr))
        key = self.run_("item.put", title="Came as a PR", repo=REPO, pr=12)["key"]
        self.assertEqual(self.links(key), (pr, None))
        self.run_("item.put", key=key, pr=120)  # another PR took over
        self.assertEqual(self.links(key), (pr, f"https://github.com/{REPO}/pull/120"))

    def test_parked_is_a_flag_the_orchestrator_sets(self):
        out = self.run_("item.put", title="Parser split", stage="review", parked=True)
        self.assertEqual(out.get("parked"), True)
        self.assertEqual((self.item()["stage"], self.item().get("parked"), self.item()["state"]), ("review", True, "active"))
        old = "2026-11-02T10:00:00Z"
        self.item()["stageAt"] = old
        out = self.run_("item.put", key="w1", note="still parked", stage="review")
        self.assertEqual(self.item()["stageAt"], old)  # the time in a state: a note does not move it
        self.assertTrue(out.get("parked"))
        self.assertTrue(self.item().get("parked"))
        self.assertEqual(self.item()["stage"], "review")
        out = self.run_("card.put", key="w1", body="Still deciding.", buttons=["Leave it", "Go"], rec="Leave it")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.item()["state"], "open")
        self.assertTrue(self.item().get("parked"))
        row = next(i for i in self.run_("state")["items"] if i["key"] == "w1")
        self.assertEqual((row["state"], row.get("parked")), ("open", True))
        self.assertNotIn("moves", row)
        page = build(self.w.store.data)
        self.assertTrue(page["items"][0]["parked"])
        out = self.run_("item.put", key="w1", parked=False)
        self.assertNotIn("parked", out)
        self.assertGreater(self.item()["stageAt"], old)
        self.assertNotIn("parked", self.item())
        self.assertEqual(self.item()["stage"], "review")
        self.assertNotIn("parked", self.run_("state")["items"][0])
        self.assertIn("parked", self.run_("item.put", key="w1", parked="yes")["error"])
        self.assertNotIn("parked", self.item())
        self.w.set_folds({"folded": {"park": False, "waiting": False, "sideways": True}})
        self.assertEqual(self.w.store.data["listFolds"], {"park": False, "waiting": False})


class Adopt(Case):
    def adopt(self, sid="A1", profile="other", tool="mytool", **kw):
        self.aoe.setdefault(profile, []).append({"id": sid, "title": "release run", "tool": tool, "profile": profile,
                                                 "state": "live"})
        return self.run_("session.attach", session=sid, profile=profile, **kw)

    def test_a_session_in_another_profile_with_no_brief_as_an_items_first_session(self):
        self.run_("item.put", title="Cut the release", stage="releasing")
        out = self.adopt(key="w1")
        self.assertTrue(out["ok"], out)
        folder = str(self.w.aoe_dir / "artifacts" / "A1")
        self.assertEqual((out["key"], out["tool"], out["role"], out["folder"]), ("w1", "mytool", "job", folder))
        self.assertEqual(out["results"], {n: f"{folder}/{n}.json" for n in ("question", "result", "reply", "replies")})
        self.assertTrue(out["send"].startswith("aoe -p other send A1 "), out["send"])
        self.assertIn("question.json, result.json", out["send"])
        s = self.w.store.data["sessions"]["A1"]
        self.assertEqual((s["key"], s["profile"], s["tool"], s["role"], s.get("adopted")), ("w1", "other", "mytool", "job", True))
        self.assertEqual(self.item()["session"], "A1")
        self.assertFalse((self.w.aoe_dir / "artifacts" / "A1" / "brief.md").exists())
        # tracked as its own: its result file is an event, and its end purges it in its profile
        self.write_file("result", {"summary": "tagged v1.29.0"}, sid="A1")
        self.w.watch_files()
        (ev,) = self.events()["events"]
        self.assertEqual((ev["type"], ev["key"], ev["session"], ev["file"]), ("session_file", "w1", "A1", "result"))
        self.w.end(self.item(), "done", "Released.")
        (ev,) = [e for e in self.run_("events")["events"] if e["type"] == "purge"]
        self.assertTrue(ev["run"].startswith("aoe -p other remove --purge"), ev["run"])

    def test_with_a_title_it_makes_the_item(self):
        out = self.adopt(title="Rerun CI on main", sandbox=True)
        self.assertTrue(out["ok"], out)
        it = self.item(out["key"])
        self.assertEqual((it["title"], it["session"]), ("Rerun CI on main", "A1"))
        self.assertEqual(out["folder"], "/aoe/artifacts")

    def test_refused_only_for_the_own_session_one_another_item_holds_or_one_aoe_does_not_list(self):
        self.w.store.data["orch"]["session"] = "O1"
        self.aoe["other"] = [{"id": "O1", "title": "o", "tool": "t", "profile": "other", "state": "live"}]
        self.assertIn("your own session", self.run_("session.attach", session="O1", profile="other", title="x")["error"])
        self.assertTrue(self.adopt(title="first")["ok"])
        self.run_("item.put", title="second")
        self.assertIn("works on w1", self.run_("session.attach", session="A1", profile="other", key="w2")["error"])
        out = self.run_("session.attach", session="ZZ", profile="other", key="w2")
        self.assertIn("aoe lists no live session ZZ in profile other", out["error"])
        self.assertNotIn("ZZ", self.w.store.data["sessions"])

    def test_no_number_of_sessions_stops_a_start_and_taken_on_ones_are_counted(self):
        for i in range(12):
            self.assertTrue(self.adopt(sid=f"A{i}", title=f"job {i}")["ok"])
        self.assertTrue(self.run_("session.plan", key=self.work_item(), role="work")["ok"])
        st = self.run_("state")
        self.assertEqual(st["sessionsCounted"], 12)
        self.assertNotIn("sessionCap", st)

class Briefs(Case):
    """Each plan has a brief of its own, and an attach gives the session that plan's job."""

    def test_a_plan_in_a_folder_without_git_has_no_branch_and_its_brief_says_so(self):
        with tempfile.TemporaryDirectory() as folder:
            key = self.run_("item.put", title="Tidy the notes")["key"]
            out = self.run_("session.plan", key=key, role="work", project=folder, branch="x")
            add = shlex.split(out["plan"]["suggestion"]["aoe add"])  # aoe refuses -w there
            self.assertEqual((folder in add, "-w" in add, "-b" in add, "branch" in out["plan"]), (True, False, False, False))
            self.assertIn("left out", out["warnings"][0])
            self.assertTrue(Path(out["plan"]["brief"]).read_text().startswith(f"{folder} is not a git repository. Work directly in this folder"))
            self.assertNotIn("branch", self.item(key))
            os.mkdir(os.path.join(folder, ".git"))
            self.assertIn("-w", shlex.split(self.run_("session.plan", key=key, role="work", project=folder)["plan"]["suggestion"]["aoe add"]))

    def attach(self, plan, sid):
        self.listed.append({"id": sid, "title": sid, "tool": "claude", "status": "Running"})
        out = self.run_("session.attach", **{**plan["attach"], "session": sid})
        self.assertTrue(out.get("ok"), out)
        return (self.w.aoe_dir / "artifacts" / sid / "brief.md").read_text()

    def test_two_plans_for_one_role_on_one_item_keep_their_jobs(self):
        key = self.work_item()
        a, b = (self.run_("session.plan", key=key, role="review", brief=f"JOB {x}")["plan"] for x in "AB")
        self.assertEqual((self.attach(a, "S1"), self.attach(b, "S2")), ("JOB A", "JOB B"))

    def test_an_item_with_an_old_key_keeps_it_and_its_plan_attaches(self):
        it = self.w.store.items.pop(self.work_item())
        for key in ("acme/widgets#12", "Acme/Widgets.js#12"):
            self.w.store.items[key] = {**it, "key": key}
            plan = self.run_("session.plan", key=key, role="review", brief="JOB")["plan"]
            self.assertEqual(plan["attach"]["key"], key)
            self.assertEqual(self.attach(plan, f"S{len(self.listed)}"), "JOB")

    def test_a_plan_made_before_the_update_still_attaches(self):
        key = self.work_item()
        briefs = self.w.store.path.parent / "briefs"
        briefs.mkdir(exist_ok=True)
        (briefs / "work-w1.md").write_text("JOB")  # as 1fd8dee named it
        self.assertEqual(self.attach({"attach": {"key": key, "role": "work", "brief": "work-w1"}}, "S1"), "JOB")


if __name__ == "__main__":
    import unittest
    unittest.main()
