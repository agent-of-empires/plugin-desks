"""The old Review desk plugin's data comes into the Desks plugin on first start: every card (with
its decision, history and result), instruction version, session binding, skip and placement; a
decided or working card as it was; one event telling the orchestrator its commands were renamed.
The fixture is made up, in the shape of a live store."""
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from desk_core.host import Host
from desks.build import DESK as BUILD
from desks.review import DESK as REVIEW
from desks.review import legacy
from tests.review.helpers import FakeGh

FIXTURE = Path(__file__).parent / "fixtures" / "old_review_store.json"
REPO = "acme/widgets"


def old():
    return json.loads(FIXTURE.read_text())


class Convert(unittest.TestCase):
    def setUp(self):
        self.old = old()
        self.new = legacy.convert(self.old)

    def test_every_card_instruction_version_and_session_binding_comes_across(self):
        self.assertEqual(set(self.new["items"]), set(self.old["cards"]))
        for k, c in self.old["cards"].items():
            it = self.new["items"][k]
            for f in ("kind", "state", "head", "body", "result", "findings", "inline", "admin", "stack"):
                self.assertEqual(it.get(f), c.get(f), (k, f))
        self.assertEqual(self.new["rulesHistory"], self.old["rulesHistory"])
        self.assertEqual(self.new["instructions"], self.old["instructions"])  # never rewritten in code
        self.assertEqual(set(self.new["sessions"]), set(self.old["workers"]))
        s11, s16 = self.new["sessions"]["SESS11"], self.new["sessions"]["SESS16"]
        self.assertEqual((s11["role"], s11["key"], s11["session"]), ("review", f"{REPO}#11", "SESS11"))
        self.assertEqual((s16["role"], s16["key"], s16["state"]), ("review", None, "running"))
        self.assertEqual((s11["sessionTitle"], s11["head"]), ("#11 Add a thing", "a" * 40))

    def test_decided_and_working_cards_come_as_they_are(self):
        d12 = self.new["items"][f"{REPO}#12"]["decision"]
        self.assertEqual((d12["action"], d12["shown"], d12["card"]["head"]),
                         ("request_changes", {"body": "Please add a test.", "inline": []}, "b" * 40))
        m19 = self.new["items"][f"{REPO}#m19"]
        self.assertEqual(m19["state"], "working")
        self.assertEqual([(e["effect"], e["ok"]) for e in m19["decision"]["effects"]], [("merge_admin", False)])
        # a done card keeps its old decision as it was, ticks and all
        self.assertEqual(self.new["items"][f"{REPO}#20"]["decision"]["dismiss"], ["bob"])

    def test_the_orchestrator_view_skips_and_page_state(self):
        o = self.new["orch"]
        self.assertEqual(o["order"], [f"{REPO}#12", f"{REPO}#m19", f"{REPO}#11"])
        self.assertEqual(set(o["view"]["cards"]), {f"{REPO}#11", f"{REPO}#13"})  # a gone card's placement drops
        self.assertEqual(o["memory"], self.old["orch"]["memory"])
        self.assertEqual(self.new["skips"], self.old["orch"]["view"]["skips"])
        self.assertEqual((self.new["watch"], self.new["paused"], self.new["listFolds"]),
                         ([REPO], "2026-12-10T08:00:00Z", {"done": True, "wait": False}))
        self.assertEqual(self.new["recent"], [f"{REPO}#12", f"{REPO}#11"])
        self.assertEqual(self.new["focus"], f"{REPO}#12")
        self.assertEqual(self.new["status"], {"lastPass": "2026-12-10T07:59:00Z", "readErrors": [],
                                              "github": {"remaining": 4800}})
        lg = self.new["legacy"]
        for k in ("published", "refused", "started", "carded", "instructionsOwn"):
            self.assertEqual(lg[k], self.old[k], k)
        self.assertEqual((lg["orchSession"], lg["orchTurns"]), ("OLDORCH", 41))

    def test_one_event_says_the_commands_were_renamed_and_the_old_session_is_left_alone(self):
        o = self.new["orch"]
        self.assertEqual([e["type"] for e in o["events"]], ["undone", "commands_renamed"])
        note = o["events"][-1]["note"]
        self.assertIn("review.instructions.put", note)
        self.assertIn("aoe plugin call dev.njbrake.desks review.<name>", note)
        self.assertEqual((o["session"], o["briefed"], o["old"]), (None, False, []))  # never purged by the desk
        self.assertIn("OLDORCH", o["notes"][-1])


class OnFirstStart(unittest.TestCase):
    """The host imports both old plugins' folders once, turns on each desk set up there, and the
    review desk runs on the imported store."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root, self.legacy = Path(self.tmp.name) / "data", Path(self.tmp.name) / "legacy"
        rd = self.legacy / "dev.njbrake.review-desk"
        (rd / "orchestrator").mkdir(parents=True)
        shutil.copy(FIXTURE, rd / "desk.json")
        bd = self.legacy / "dev.njbrake.build-desk"
        bd.mkdir(parents=True)
        (bd / "desk.json").write_text(json.dumps({"v": 1, "items": {}, "instructions": "Build.\n- Keep at most 2 work sessions at a time."}))
        self.root = root
        self.calls = []
        self.listed = [{"id": "SESS11", "title": "#11 Add a thing", "status": "Idle"},
                       {"id": "SESS16", "title": "#16 Tidy docs", "status": "Running"},
                       {"id": "OLDORCH", "title": "Orchestrator", "status": "Idle"}]
        self.host = Host({"build": BUILD, "review": REVIEW}, io.StringIO(), io.StringIO(),
                         gh=FakeGh({"user": {"login": "alice"}, f"repos/{REPO}": {"permissions": {"admin": True}}}),
                         root=root, legacy=self.legacy)

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "config.get":
                return {"value": None}
            if m == "sessions.list":
                return {"sessions": self.listed}
            if m == "projects.list":
                return {"projects": []}
            return {}
        self.host.call = call
        self.host.disk_free_gb = lambda: 500.0
        self.host.start()
        self.w = self.host.workers.get("review")

    def test_both_desks_set_up_there_are_on_and_the_review_store_is_whole(self):
        self.assertEqual(sorted(self.host.workers), ["build", "review"])
        d = self.w.store.data
        self.assertEqual(len(d["items"]), len(old()["cards"]))
        self.assertEqual(len(d["rulesHistory"]), 3)
        self.assertEqual(set(d["sessions"]), {"SESS11", "SESS16"})
        self.assertTrue((self.legacy / "dev.njbrake.review-desk" / "desk.json").is_file())  # the old folder stays

    def test_the_orchestrator_hears_the_rename_once_and_its_instructions_stay(self):
        evs = [e["type"] for e in self.w.orch.take()["events"]]
        self.assertEqual(evs.count("commands_renamed"), 1)
        self.assertEqual(self.w.store.data["instructions"], old()["instructions"])
        self.assertIn("review.state", self.w.orch.cmd("state"))
        # the new orchestrator session is the Review orchestrator; the old one is not touched
        argv = self.w.orch.argv()
        self.assertEqual(argv[argv.index("-t") + 1], "Review orchestrator")
        self.assertNotIn("OLDORCH", json.dumps([p for m, p in self.calls if m != "sessions.list"]))

    def test_a_live_review_session_keeps_working(self):
        self.host.handle("session.status.changed", {"session_id": "SESS16", "title": "#16 Tidy docs",
                                                    "from": "Running", "to": "Idle", "at": "2026-12-13T10:00:00Z"})
        evs = self.w.orch.take()["events"]
        self.assertIn(("review_status", "SESS16"), [(e["type"], e.get("session")) for e in evs])

    def test_a_decided_card_is_taken_and_a_working_one_resumed(self):
        took = self.host.provider_call("provider.review.decision.take", {"key": f"{REPO}#12"})
        self.assertEqual([s["command"] for s in took["steps"]], ["review.post.review"])
        again = self.host.provider_call("provider.review.decision.take", {"key": f"{REPO}#m19", "resume": True})
        self.assertTrue(again["ok"], again)
        self.assertEqual(again["steps"], [{"command": "review.merge.admin", "params": {"key": f"{REPO}#m19"}}])  # not run yet

    def test_the_home_pane_lists_both_desks(self):
        self.w.push()
        pane = [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "home-pane"][-1]
        rows = [b["label"] for b in pane["blocks"] if b["kind"] == "row" and not b.get("prefix")]
        self.assertEqual(rows, ["Build desk", "Review desk"])
        pages = {p["id"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"}
        self.assertEqual(pages, {"build", "review"})
        self.assertEqual(self.host.disk_sessions(), 2)  # the review desk's two sessions; Build has none


if __name__ == "__main__":
    unittest.main()
