"""Both desks' stores from before the one card kind load: every item kept, an open card of any
old kind as the one kind (its body, its choices as options or buttons, its context), an old
decision not yet taken delivered to the orchestrator as an answer, done history readable as card
records, the old sections and events gone, and a second load changing nothing."""
import copy
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from desk_core import commands
from tests.base import Case
from desk_core.config import Config
from desk_core.store import VERSION, Store
from desk_core.worker import Worker
from desks.build import DESK as BUILD
from desks.review import DESK as REVIEW
from tests.helpers import FakeGh

FIX = Path(__file__).parent / "fixtures"
GONE = ("watch", "skips", "factCards")


class Converted(unittest.TestCase):
    def load(self, desk, name, change=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "desk.json"
        data = json.loads((FIX / name).read_text())
        if change:
            change(data)
        self.path.write_text(json.dumps(data))
        w = Worker(desk, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.path, desk.convert))
        w.cfg = Config({"maintainer": "alice", "desk_instructions": "Rules."})
        self.pushed = []
        w.call = lambda m, p=None, **kw: self.pushed.append((m, p)) or {}
        self.w = w
        return w

    def common(self, w, n):
        d = w.store.data
        self.assertEqual((d["version"], len(w.store.items), d["feed"]), (VERSION, n, []))
        for k in GONE:
            self.assertNotIn(k, d)
        for it in w.store.items.values():
            for old in ("decision", "kind", "shown", "steps", "effects"):
                self.assertNotIn(old, it, (it["key"], old))
            c = it.get("card")
            if c:
                self.assertTrue(isinstance(c["n"], int) and "kind" not in c, it["key"])
                self.assertFalse(c.get("questions") and c.get("buttons"), it["key"])
            for rec in it.get("history") or []:
                self.assertIn(rec["closed"], ("answered", "replaced", "withdrawn", "ended", "set aside"), rec)
        self.assertFalse([e for e in d["orch"]["events"] if e["type"] in ("decided", "undone", "intake", "set_aside")])
        self.assertIn("one kind you write", " ".join(d["orch"]["notes"]))
        self.assertFalse(d["orch"]["briefed"])
        # the page builds for every item, and a second load changes nothing
        for key in list(w.store.items):
            w.focus({"key": key, "origin": "dashboard"})
        w.save()
        again = Store(self.path, w.desk.convert)
        self.assertEqual(again.items, w.store.items)


class BuildStore(Converted):
    def test_nine_items_and_the_open_task_on_w4(self):
        w = self.load(BUILD, "build-store-v1.json")
        self.common(w, 9)
        its = w.store.items
        self.assertEqual({k: its[k]["state"] for k in its},
                         {"w1": "open", "w2": "answered", "w3": "open", "w4": "open", "w5": "done", "w6": "dropped",
                          "w7": "active", "w8": "active", "w9": "active"})
        w4 = its["w4"]["card"]
        self.assertEqual((w4["buttons"], w4["body"].split("\n")[0]),
                         ([{"label": "Done", "rec": True}, {"label": "Can't do it"}], "Run the login on your machine."))
        self.assertEqual([b["label"] for b in its["w3"]["card"]["buttons"]], ["Start", "Not now", "Drop"])
        w1 = its["w1"]["card"]
        self.assertEqual((w1["session"], w1["questions"][0]["header"], w1["questions"][0]["options"][0]["label"]),
                         ("S1", "Plan", "Approve plan"))
        self.assertEqual(its["w5"]["history"][0]["answer"]["summary"], "Go: Yes")
        self.assertEqual([e["type"] for e in w.store.data["orch"]["events"]], ["session_file", "answer"])

    def test_a_decision_not_taken_reaches_the_orchestrator_as_an_answer(self):
        w = self.load(BUILD, "build-store-v1.json")
        out = commands.run(w, "build.events", {})
        (a,) = out["answers"]
        self.assertEqual((a["key"], a["text"], a["answers"][0]["picks"]), ("w2", "go small", ["64 MB"]))
        self.assertEqual((w.store.items["w2"]["state"], w.store.items["w2"]["history"][-1]["closed"]), ("active", "answered"))

    def test_a_card_answered_after_the_change(self):
        w = self.load(BUILD, "build-store-v1.json")
        w.answer({"key": "w4", "card": 1, "button": "Done", "origin": "dashboard"})
        Case.hold_ends(w)
        self.assertEqual(w.store.items["w4"]["state"], "answered")
        keys = [a["key"] for a in commands.run(w, "build.events", {})["answers"]]
        self.assertEqual(sorted(keys), ["w2", "w4"])


class ReviewStore(Converted):
    def test_items_cards_and_history(self):
        w = self.load(REVIEW, "review-store-v1.json")
        self.common(w, 8)
        its = w.store.items
        pr = its["acme/widgets#102"]
        self.assertEqual((pr["state"], [b["label"] for b in pr["card"]["buttons"]]), ("open", ["Request changes", "Send back"]))
        self.assertEqual((pr["origin"], pr["originUrl"]), ("Opened by @contributor1", "https://github.com/acme/widgets/pull/102"))
        body = pr["card"]["body"]
        self.assertIn("<details><summary>The drafted text, as it would post</summary>", body)
        self.assertIn("<details><summary>Inline comments (", body)
        self.assertTrue(pr["about"])
        issue = its["acme/widgets#i105"]["card"]
        self.assertEqual([b["label"] for b in issue["buttons"]], ["Post reply", "Close as not planned"])
        aside = its["acme/widgets#103"]
        self.assertEqual((aside["state"], aside["card"], aside["history"][-1]["closed"]), ("active", None, "set aside"))
        done = its["acme/widgets#101"]["history"][-1]
        self.assertEqual((done["answer"]["button"], done["closed"]), ("Approve", "answered"))
        self.assertIn("Posted an approval", done["reports"][0]["text"])
        for k in ("101", "ci", "i104", "m106", "s107"):
            it = its[f"acme/widgets#{k}"]
            self.assertEqual((it["state"], it["history"][-1]["closed"]), ("done", "answered"), k)

    def test_a_decided_review_is_delivered_as_an_answer(self):
        def decided(data):
            it = copy.deepcopy(data["items"]["acme/widgets#102"])
            it.update(key="acme/widgets#120", num="120", state="decided",
                      decision={"action": "approve", "at": "2026-01-05T18:00:00Z", "note": "Ship it."})
            data["items"][it["key"]] = it
        w = self.load(REVIEW, "review-store-v1.json", decided)
        self.common(w, 9)
        (a,) = commands.run(w, "review.events", {})["answers"]
        self.assertEqual((a["key"], a["button"], a["text"]), ("acme/widgets#120", "Approve", "Ship it."))


class Untouched(unittest.TestCase):
    def test_a_store_of_today_is_not_converted(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        s = Store(tmp + "/d.json", BUILD.convert)
        s.items["w1"] = {"key": "w1", "title": "t", "state": "open", "card": {"n": 1, "body": "b"}}
        s.save()
        self.assertEqual(Store(tmp + "/d.json", lambda d: self.fail("converted again")).items["w1"]["card"]["n"], 1)
