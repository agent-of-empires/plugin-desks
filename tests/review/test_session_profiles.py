"""Review sessions the orchestrator started its own way: in any aoe profile, with any harness,
and two reviewers on one PR. The desk reads each through its recorded profile and aoe's status."""
import unittest
from pathlib import Path
from unittest import mock

import desk_core.worker as W
from tests.base import Case
from tests.review.compat import commands
from tests.review import test_worker as tw
from tests.review.helpers import REPO

K17 = f"{REPO}#17"
RULES = "## Sessions\n- Keep at most 3 desk sessions at a time, yourself included."


class Profiles(unittest.TestCase):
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

    def attach(self, sid, profile=None, listed="claude", **kw):
        row = {"id": sid, "title": "#17 PR 17", "tool": listed}
        if profile:
            self.aoe.setdefault(profile, []).append({**row, "profile": profile, "state": "live"})
        else:
            self.listed.append({**row, "status": "Running"})
        plan = self.w.start_one({"repo": REPO, "kind": "pr", "num": 17, "replace": True})
        return self.run_("session.attach", **{**plan["attach"], "session": sid, "sandbox": True,
                                              **({"profile": profile} if profile else {}), **kw})

    def test_an_attach_in_another_profile_and_its_lines(self):
        out = self.attach("S1", profile="aoe", listed="codex")
        self.assertTrue(out["ok"], out)
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual((s["profile"], s["tool"], s["role"]), ("aoe", "codex", "review"))
        self.assertTrue(out["send"].startswith("aoe -p aoe send S1 'Read /aoe/artifacts/brief.md"))
        self.assertEqual((out["capture"], out["purge"]), ("aoe -p aoe session capture S1 --json --strip-ansi",
                                                          "aoe -p aoe remove --purge S1"))
        (line,) = [x for x in self.run_("state")["sessions"] if x["id"] == "S1"]
        self.assertEqual((line["profile"], line["tool"]), ("aoe", "codex"))

    def test_an_attach_to_a_session_missing_from_the_named_profile_is_refused(self):
        self.aoe["aoe"] = []
        self.listed.append({"id": "S1", "title": "t", "tool": "claude", "status": "Running"})
        plan = self.w.start_one({"repo": REPO, "kind": "pr", "num": 17})
        out = self.run_("session.attach", **{**plan["attach"], "session": "S1", "profile": "aoe"})
        self.assertIn("aoe lists no live session S1 in profile aoe", out["error"])
        self.assertIn("aoe has no profile 'gone'",
                      self.run_("session.attach", **{**plan["attach"], "session": "S1", "profile": "gone"})["error"])
        self.assertEqual(self.w.store.data["sessions"], {})

    def test_watching_trash_purge_and_restore_use_the_stored_profile(self):
        self.attach("S1", profile="aoe")
        self.w.orch.take()
        self.aoe_status["S1"] = "waiting"
        self.w.sync_sessions()
        self.assertIn("S1", self.w.store.data["sessions"])
        (ev,) = [e for e in self.w.orch.take()["events"] if e["type"] == "review_status"]
        self.assertEqual((ev["session"], ev["status"]), ("S1", "Waiting"))
        self.aoe["aoe"][0]["state"] = "trashed"
        self.w.sync_sessions()
        self.assertEqual([(p["id"], p["run"]) for p in self.w.to_purge()], [("S1", "aoe -p aoe remove --purge S1")])
        self.assertEqual(self.w.counted_sessions(), 2)  # with the orchestrator
        self.assertEqual(self.w.spflag("S1"), "-p aoe ")  # its restore line too, while it is in the trash
        self.aoe["aoe"] = []
        self.w.sync_sessions()
        self.assertEqual(self.w.to_purge(), [])

    def test_old_sessions_mean_the_plugins_own_profile(self):
        self.w.cfg["profile"] = "work"
        self.w.store.data["sessions"]["OLD"] = {"session": "OLD", "state": "carded", "kind": "pr", "num": "20",
                                                "repo": REPO, "title": "PR 20", "card": f"{REPO}#20"}
        self.assertEqual(self.w.purge_cmd("OLD"), "aoe -p work remove --purge OLD")
        self.listed.append({"id": "OLD", "title": "PR 20", "status": "Idle"})
        self.w.sync_sessions()
        self.assertIn("OLD", self.w.store.data["sessions"])
        self.assertEqual(self.aoe_calls, [])  # the host's own list only

    def test_two_reviewers_on_one_pr_on_different_harnesses_both_count(self):
        first = self.attach("S1")
        second = self.attach("S2", profile="aoe", listed="codex", role="second-review")
        self.assertTrue(second["ok"], second)
        self.assertEqual((second["role"], second["tool"], second["alongside"]), ("second-review", "codex", ["S1"]))
        self.assertNotIn("alongside", first)
        roles = {s["id"]: (s["role"], s["tool"], s["profile"]) for s in self.w.desk_sessions() if s["id"] != "O1"}
        self.assertEqual(roles, {"S1": ("review", "claude", "default"), "S2": ("second-review", "codex", "aoe")})
        self.assertEqual(self.w.counted_sessions(), 3)
        out = self.w.start_one({"repo": REPO, "kind": "pr", "num": 17, "replace": True})
        self.assertEqual(out["error"], "session limit: 3 desk sessions count toward the cap of 3")
        self.w.store.data["instructions"] = RULES.replace("3", "9")
        with mock.patch.object(W, "DISK_FLOOR_GB", 40.0):
            self.w.disk_free_gb = lambda: 10.0
            self.assertEqual(self.w.start_one({"repo": REPO, "kind": "pr", "num": 17, "replace": True})["error"],
                             "disk low: 10 GB free")
        self.w.disk_free_gb = lambda: 500.0
        self.assertIn("with tool claude, not codex", self.attach("S3", tool="codex")["error"])
