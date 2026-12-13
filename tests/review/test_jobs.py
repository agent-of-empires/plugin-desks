"""Job items on the Review desk: any work beside a review card ("j1"), with a free stage label,
question cards whose pick reaches the session they name, and sessions the orchestrator takes on
in any profile. The review cards stay as they are."""
import io
import json
import unittest
from pathlib import Path

from desk_core import flow
from desk_core.store import Store
from tests.base import Case
from tests.review import test_worker as tw
from tests.review.compat import Worker, commands
from tests.review.helpers import REPO, FakeGh

RULES = "## Sessions\n- Keep at most 3 desk sessions at a time, yourself included."
QS = [{"header": "CI", "question": "Rerun it?", "options": [{"label": "Rerun it"}, {"label": "Leave it"}], "rec": "Rerun it"}]
PICK = {"answers": {"q1": {"picks": ["Rerun it"]}}}


class Jobs(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.w.aoe_dir = Path(self.tmp.name) / "aoe"
        self.w.store.data["instructions"] = RULES
        self.w.store.data["orch"]["session"] = "O1"
        self.listed = [{"id": "O1", "title": "Review orchestrator", "tool": "claude", "status": "Idle"}]
        self.w.call = lambda m, p=None, **kw: (self.calls.append((m, p)) or
                                               ({"sessions": self.listed} if m == "sessions.list" else {}))
        self.aoe, self.aoe_calls, self.aoe_status = {}, [], {}
        self.w.run_aoe = lambda args, timeout=60: Case.fake_aoe(self, args, timeout)

    def run_(self, name, **p):
        return commands.run(self.w, f"review.{name}", p)

    def click(self, key, action, **kw):
        it = self.w.store.items[key]
        self.w.msgs.pop(key, None)
        self.w.decide({"key": key, "action": action, "origin": "dashboard", "reason": kw.pop("note", ""),
                       "seen": {"updatedAt": it.get("updatedAt"), "head7": ""}, **kw})
        return self.w.msgs.get(key, ("",))[0]

    def adopt(self, sid="A1", **kw):
        self.aoe.setdefault("other", []).append({"id": sid, "title": "ci rerun", "tool": "mytool", "profile": "other",
                                                 "state": "live"})
        return self.run_("session.attach", session=sid, profile="other", **kw)

    def test_a_job_item_with_no_repository_and_a_free_stage(self):
        out = self.run_("item.put", title="Research the flaky tests", stage="reading logs")
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["key"], "j1")
        page = self.w.page_items()["j1"]
        self.assertEqual((page["group"], page["chip"]["label"]), ("wait", "reading logs"))
        (line,) = self.run_("state")["items"]
        self.assertEqual((line["key"], line["stage"]), ("j1", "reading logs"))
        self.assertEqual(self.run_("state", key="j1")["item"]["key"], "j1")

    def test_a_question_card_waits_for_a_pick_and_with_no_session_it_is_the_orchestrators(self):
        out = self.run_("card.put", kind="question", title="Rerun CI on main?", body="Two jobs flaked.", questions=QS)
        self.assertTrue(out["ok"], out)
        key = out["key"]
        self.assertEqual(self.w.page_items()[key]["group"], "need")
        acts = flow.buttons(self.w.desk, self.w.store.items[key])
        self.assertEqual([a["action"] for a in acts], ["submit", "set_aside"])
        self.assertIn("Answer every question first", self.click(key, "submit"))
        self.assertEqual(self.click(key, "submit", **PICK), "")
        self.assertEqual(self.w.store.items[key]["state"], "decided")
        out = self.run_("decision.take", key=key)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["steps"], [])
        self.assertEqual((self.w.store.items[key]["state"], self.w.store.items[key]["card"]), ("active", None))
        self.assertFalse(self.w.gh.writes if hasattr(self.w.gh, "writes") else [])

    def test_a_task_is_its_own_group_and_an_update_is_on_the_item(self):
        out = self.run_("card.put", kind="task", title="Sign in", body="Run grok login on your Mac.",
                        steps=[{"text": "Sign in", "command": "grok login"}])
        self.assertTrue(out["ok"], out)
        key = out["key"]
        page = self.w.page_items()[key]
        self.assertEqual(page["group"], "task")
        self.assertEqual([x["key"] for x in self.w.needs_you()], [key])  # the overview counts it
        self.assertTrue(self.run_("item.update", key=key, text="Waiting on the sign-in.")["ok"])
        self.assertEqual(self.w.page_items()[key]["updates"][-1]["text"], "Waiting on the sign-in.")
        self.assertEqual(self.click(key, "done"), "")
        self.assertEqual(self.run_("decision.take", key=key)["steps"], [])

    def test_a_question_goes_on_a_job_item_not_a_review_card(self):
        out = self.run_("card.put", key=f"{REPO}#17", kind="question", body="b", questions=QS)
        self.assertIn("is a review card", out["error"])

    def test_a_session_taken_on_in_another_profile_is_tracked_counted_and_answered(self):
        out = self.adopt(title="Rerun CI")
        self.assertTrue(out["ok"], out)
        key = out["key"]
        self.assertEqual((key, out["role"], sorted(out["results"])), ("j1", "job", ["question", "result"]))
        self.assertTrue(out["send"].startswith("aoe -p other send A1 "), out["send"])
        self.assertEqual(self.w.counted_sessions(), 2)  # the orchestrator and the taken-on session
        by = self.run_("state")["byTool"]
        self.assertEqual((by["mytool"]["total"], by["mytool"]["sessions"][0]["profile"]), (1, "other"))
        (row,) = [x for x in self.w.desk_sessions() if x["id"] == "A1"]
        self.assertEqual((row["key"], row["role"], row["profile"]), ("j1", "job", "other"))
        # its result files, as on any desk
        d = self.w.aoe_dir / "artifacts" / "A1"
        (d / "question.json").write_text(json.dumps({"question": "Rerun the whole matrix?"}))
        self.w.watch_files()
        (ev,) = [e for e in self.w.store.data["orch"]["events"] if e["type"] == "session_file"]
        self.assertEqual((ev["key"], ev["file"]), ("j1", "question"))
        # a pick and its note into it
        out = self.run_("card.put", key=key, kind="question", body="Whole matrix?", questions=QS, session="A1")
        self.assertTrue(out["ok"], out)
        self.click(key, "submit", note="Only the linux jobs.", **PICK)
        out = self.run_("decision.take", key=key)
        self.assertEqual([s["command"] for s in out["steps"]], ["review.session.answer"])
        self.assertTrue(self.run_("session.answer", key=key)["ok"])
        (send,) = [a for a in self.aoe_calls if a[2:3] == ["send"]]
        self.assertEqual(send[:4], ["-p", "other", "send", "A1"])
        text = (d / "answers" / "1-submit.md").read_text()
        self.assertIn("Answer: Rerun it", text)
        self.assertIn("Only the linux jobs.", text)
        # gone from aoe: the item notes it
        self.aoe["other"] = []
        self.w.sync_sessions()
        self.assertNotIn("A1", self.w.store.data["sessions"])
        self.assertIsNone(self.w.store.items[key]["session"])
        self.assertTrue(self.w.store.items[key]["sessionGone"])

    def test_the_cap_counts_taken_on_sessions(self):
        self.adopt("A1", title="one")
        self.adopt("A2", title="two")
        self.assertEqual(self.w.counted_sessions(), 3)
        out = self.run_("review.start", repo=REPO, kind="pr", num=17)
        self.assertFalse(out["ok"])
        self.assertIn("session limit", out["error"])


class OldStore(unittest.TestCase):
    def test_review_cards_load_unchanged_beside_job_items(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = tmp.name + "/d.json"
        card = {"key": f"{REPO}#17", "kind": "pr", "repo": REPO, "num": 17, "title": "PR 17", "state": "open",
                "head": "a" * 40, "head7": "a" * 7, "author": "bob", "url": f"https://github.com/{REPO}/pull/17",
                "updatedAt": "1", "history": []}
        with open(path, "w") as f:
            json.dump({"items": {card["key"]: card}, "instructions": RULES}, f)
        w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(path))
        self.assertEqual(w.store.items, {card["key"]: card})
        self.assertIn(card["key"], w.page_items())
