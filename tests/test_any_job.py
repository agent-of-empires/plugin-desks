"""Any job is an item: one with no repository, a stage that is a free label, a session the
orchestrator takes on (any profile, any tool, no brief) as its first, a question card that relays
a pick and its note to the session it names, the cap counting taken-on sessions, the sessions by
tool, and stores from before all this loading as they were."""
import io
import json

from desk_core import flow
from desk_core.config import Config
from desk_core.store import Store
from desk_core.worker import Worker
from desks.build import DESK
from tests.base import Case, REPO, ask

QS = [ask("Release", "Cut 1.29 now?", {"label": "Go ahead", "description": "Cut the release now."}, "Wait", rec="Go ahead")]


class Items(Case):
    def test_an_item_with_no_repository_and_a_free_stage_label(self):
        out = self.run_("item.put", title="Look into the flaky e2e run", stage="researching")
        self.assertTrue(out["ok"], out)
        it = self.item(out["key"])
        self.assertEqual((it["key"], it["stage"], it["state"], it.get("repo"), it["job"], it["by"]),
                         ("w1", "researching", "active", None, True, "orchestrator"))
        out = self.run_("item.put", key="w1", stage="waiting on CI", link="https://example.com/run/9", note="run 9")
        self.assertTrue(out["ok"], out)
        self.assertEqual((self.item()["stage"], self.item()["url"]), ("waiting on CI", "https://example.com/run/9"))
        self.w.focus({"key": "w1"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        (row,) = page["items"]
        self.assertEqual(row["stage"], "waiting on CI")  # shown as set; no stage list checks it
        self.assertIn("title", self.run_("item.put")["error"])
        self.assertIn("40", self.run_("item.put", key="w1", stage="x" * 41)["error"])
        self.assertIn("repo", self.run_("item.put", title="t", repo="nope")["error"])
        self.assertIn("https", self.run_("item.put", title="t", link="ftp://x")["error"])

    def test_a_repository_need_not_be_watched_and_a_card_with_no_key_makes_the_item(self):
        out = self.run_("item.put", title="Bump serde", repo="other/lib", stage="updating")
        self.assertTrue(out["ok"], out)
        out = self.run_("card.put", kind="question", title="Cut 1.29?", body="Changelog is ready.", questions=QS)
        self.assertTrue(out["ok"], out)
        it = self.item(out["key"])
        self.assertEqual((it["title"], it["state"], it["card"]["kind"]), ("Cut 1.29?", "open", "question"))
        self.assertEqual([o.get("rec", False) for o in it["card"]["questions"][0]["options"]], [True, False])

    def test_the_orchestrator_sets_each_stage_and_nothing_moves_it(self):
        self.started()
        self.assertEqual(self.item()["stage"], "idea")
        self.assertTrue(self.run_("item.put", key="w1", stage="build")["ok"])
        self.assertTrue(self.run_("item.put", key="w1", stage="idea")["ok"])  # backwards is fine
        self.assertEqual(self.item()["stage"], "idea")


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
        self.assertEqual(out["results"], {"question": f"{folder}/question.json", "result": f"{folder}/result.json"})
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
        (ev,) = [e for e in self.w.store.data["orch"]["events"] if e["type"] == "purge"]
        self.assertTrue(ev["run"].startswith("aoe -p other remove --purge"), ev["run"])

    def test_with_a_title_it_makes_the_item(self):
        out = self.adopt(title="Rerun CI on main", sandbox=True)
        self.assertTrue(out["ok"], out)
        it = self.item(out["key"])
        self.assertEqual((it["title"], it["session"], it["job"]), ("Rerun CI on main", "A1", True))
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

    def test_the_cap_counts_taken_on_sessions(self):
        for i in (1, 2, 3):
            self.assertTrue(self.adopt(sid=f"A{i}", title=f"job {i}")["ok"])
        self.assertEqual(self.w.counted_sessions(), 3)
        out = self.run_("card.put", kind="start", repo=REPO, issue=7, body="Start #7?")
        key = out["key"]
        self.click("start", key=key)
        self.run_("decision.take", key=key)
        out = self.run_("work.start", key=key)
        self.assertFalse(out["ok"])
        self.assertIn("session limit, 3 sessions count toward the cap of 3", out["error"])

    def test_state_lists_the_sessions_by_tool(self):
        self.started(tool="claude")
        self.adopt(key="w1")
        self.adopt(sid="A2", title="other job")
        self.w.session_status("A1", "Running")
        self.w.session_status("A2", "Idle")
        by = self.run_("state")["byTool"]
        self.assertEqual({t: (v["running"], v["total"]) for t, v in by.items()}, {"claude": (0, 1), "mytool": (1, 2)})
        a1 = next(x for x in by["mytool"]["sessions"] if x["id"] == "A1")
        self.assertEqual((a1["key"], a1["profile"], a1["status"]), ("w1", "other", "Running"))
        self.assertTrue(a1["since"])


class OldData(Case):
    def test_old_plan_decision_and_demo_cards_and_stages_load_as_question_cards(self):
        src = {"items": {
            "w1": {"key": "w1", "title": "a", "repo": REPO, "stage": "plan", "state": "open", "session": "S1",
                   "card": {"kind": "plan", "body": "Two files.", "rec": "approve_plan", "source": {"file": "plan"}},
                   "history": [], "updatedAt": "1"},
            "w2": {"key": "w2", "title": "b", "repo": REPO, "stage": "demo", "state": "decided", "session": "S2",
                   "card": {"kind": "demo", "body": "It works."}, "history": [], "updatedAt": "1",
                   "decision": {"action": "demo_ok", "note": "", "card": {"kind": "demo", "body": "It works."}}},
            "w3": {"key": "w3", "title": "c", "repo": REPO, "stage": "build", "state": "open", "session": "S3",
                   "card": {"kind": "decision", "body": "Where?", "rec": "pick",
                            "choices": [{"id": "menu", "label": "Menu", "pick": True}, {"id": "page", "label": "Page"}]},
                   "history": [], "updatedAt": "1"},
            "w4": {"key": "w4", "title": "d", "repo": REPO, "stage": "plan", "state": "decided", "session": "S4",
                   "card": {"kind": "plan", "body": "b"}, "history": [], "updatedAt": "1",
                   "decision": {"action": "drop", "note": ""}},
            "w5": {"key": "w5", "title": "e", "repo": REPO, "stage": "review", "state": "active", "pr": 41,
                   "history": [{"kind": "plan", "label": "Approve plan"}], "updatedAt": "1"}},
            "instructions": "## Sessions\n- Keep at most 3 work sessions at a time."}
        path = self.tmp.name + "/old.json"
        with open(path, "w") as f:
            json.dump(src, f)
        w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(path))
        w.cfg = Config({"maintainer": "alice", "group": DESK.group})
        its = w.store.items
        self.assertEqual(set(its), {"w1", "w2", "w3", "w4", "w5"})  # nothing dropped
        self.assertEqual([its[k]["stage"] for k in sorted(its)], ["plan", "demo", "build", "plan", "review"])
        c1 = its["w1"]["card"]
        self.assertEqual((c1["kind"], c1["was"], c1["rec"], c1["session"]), ("question", "plan", "submit", "S1"))
        (q,) = c1["questions"]
        self.assertEqual((q["header"], [(o["label"], o.get("rec", False)) for o in q["options"]]),
                         ("Plan", [("Approve plan", True), ("Send back", False)]))
        self.assertEqual([a["action"] for a in flow.buttons(DESK, its["w1"])], ["submit", "drop"])
        d2 = its["w2"]["decision"]
        self.assertEqual((d2["action"], d2["answers"][0]["picks"], d2["card"]["kind"]), ("submit", ["Looks right"], "question"))
        self.assertEqual(DESK.plans["submit"](d2), ["answer"])  # it still answers the session
        self.assertEqual([o["label"] for o in its["w3"]["card"]["questions"][0]["options"]], ["Menu", "Page", "None of these"])
        self.assertEqual(its["w3"]["card"]["questions"][0]["text"], "Where?")
        self.assertEqual(its["w4"]["decision"]["action"], "drop")  # a Drop stays a Drop
        self.assertEqual(its["w5"]["history"], [{"kind": "plan", "label": "Approve plan"}])
        w.save()
        w2 = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(path))  # upgrading again changes nothing
        self.assertEqual(w2.store.items, its)
