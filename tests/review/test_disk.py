"""Review sessions fill the disk: each sandboxed review builds in its container's layer. The desk
starts no review under the disk floor, counts a review session toward the cap until it is
purged (finished, replaced and trashed alike), and lists trashed ones for the orchestrator to
purge."""
import os
import unittest
from unittest import mock

import desk_core.worker as W
from tests.review.compat import commands
from tests.review.compat import brief_text
from desks.review.prompts import issue_prompt, pr_prompt
from tests.review import test_worker as tw
from tests.review.helpers import REPO, cfg

K17 = f"{REPO}#17"
RULES = "## Sessions\n- Keep at most 3 desk sessions at a time, yourself included."


class Floor(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        floor = mock.patch.object(W, "DISK_FLOOR_GB", 40.0)
        floor.start()
        self.addCleanup(floor.stop)

    def start(self):
        return commands.run(self.w, "review.review.start", {"repo": REPO, "kind": "pr", "num": 17})

    def test_a_start_under_the_floor_is_refused_and_writes_nothing(self):
        self.w.disk_free_gb = lambda: 12.7
        out = self.start()
        self.assertEqual((out["ok"], out["error"]), (False, "disk low: 12 GB free"))
        self.assertEqual(out["disk"], {"freeGB": 12, "floorGB": 40, "low": True})
        self.assertFalse((self.w.store.path.parent / "briefs").exists())

    def test_at_the_floor_a_start_goes_on(self):
        self.w.disk_free_gb = lambda: 40.0
        self.assertEqual(self.start()["state"], "plan")

    def test_free_space_that_cannot_be_read_does_not_stop_reviews(self):
        self.w.disk_free_gb = lambda: None
        self.assertEqual(self.start()["state"], "plan")
        self.assertIsNone(commands.run(self.w, "review.state", {})["disk"])

    def test_the_snapshot_and_the_page_show_free_gb(self):
        self.w.disk_free_gb = lambda: 31.2
        self.assertEqual(commands.run(self.w, "review.state", {})["disk"], {"freeGB": 31, "floorGB": 40, "low": True})
        sent = []
        self.w.send_state = lambda slot, i, payload: sent.append(payload)
        self.w.push_slots = lambda: None
        self.w.push()
        self.assertEqual(sent[-1]["status"]["disk"]["freeGB"], 31)

    def test_free_space_is_read_on_the_volume_of_aoes_data_folder(self):
        import desk_core.host as H
        self.enterContext(mock.patch.object(H, "aoe_app_dir", lambda: self.w.store.path.parent / "not" / "made" / "yet"))
        free = self.w.disk_free_gb()  # climbs to the nearest folder that exists
        st = os.statvfs(self.w.store.path.parent)
        self.assertAlmostEqual(free, st.f_bavail * st.f_frsize / 1e9, delta=1)

    def test_the_brief_names_the_floor(self):
        import desk_core.orchestrator as O
        self.enterContext(mock.patch.object(O, "DISK_FLOOR_GB", 40.0))
        self.assertIn("refuses below 40 GB free", brief_text({**cfg(), "desk_instructions": RULES}, ""))


class Purge(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.w.cfg["profile"] = "work"
        d = self.w.store.data
        d["instructions"] = RULES
        d["orch"]["session"] = "O1"
        self.rows = []
        self.w.call = lambda m, p=None, **kw: {"sessions": self.rows} if m == "sessions.list" else {}

    def worker(self, sid, num, state="carded"):
        self.w.store.data["sessions"][sid] = {"session": sid, "state": state, "kind": "pr", "num": num, "repo": REPO,
                                             "title": f"PR {num}", "card": f"{REPO}#{num}"}

    def start(self):
        return commands.run(self.w, "review.review.start", {"repo": REPO, "kind": "pr", "num": 17})

    def test_finished_and_replaced_review_sessions_count_until_purged(self):
        self.worker("S1", 20)               # carded: finished, not purged
        self.worker("S2", 21, "replaced")   # a newer session holds its card
        self.assertEqual(self.w.counted_sessions(), 3)  # with the orchestrator
        out = self.start()
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"], "session limit: 3 desk sessions count toward the cap of 3")
        self.assertIn("purge", out["note"])

    def test_archived_and_snoozed_sessions_do_not_count(self):
        self.worker("S1", 20)
        self.worker("S2", 21)
        self.w.parked = {"S2": ["archived"]}
        self.assertEqual(self.w.counted_sessions(), 2)
        self.assertEqual(self.start()["state"], "plan")

    def test_no_cap_in_the_instructions_no_limit_in_code(self):
        self.w.store.data["instructions"] = "## Reviews\n- One look per head."
        for n in range(6):
            self.worker(f"S{n}", 20 + n)
        self.assertEqual(self.start()["state"], "plan")

    def test_a_trashed_review_session_is_listed_to_purge_and_counts_until_it_is(self):
        self.worker("S1", 20)
        self.worker("S2", 21)
        self.w.on_lifecycle({"session_id": "S1", "kind": "trashed", "at": "2026-12-12T15:00:00Z"})
        self.assertNotIn("S1", self.w.store.data["sessions"])
        st = commands.run(self.w, "review.state", {})
        self.assertEqual([(p["id"], p["run"]) for p in st["purge"]], [("S1", "aoe -p work remove --purge S1")])
        self.assertEqual((st["sessionsCounted"], st["sessionCap"]), (3, 3))
        (ev,) = [e for e in self.w.store.data["orch"]["events"] if e["type"] == "purge"]
        self.assertEqual(ev["run"], "aoe -p work remove --purge S1")
        refused = self.start()
        self.assertEqual(refused["purge"][0]["id"], "S1")
        # the orchestrator purges it: aoe lists it no more, in or out of the trash
        self.rows = [{"id": "O1", "status": "Idle"}, {"id": "S2", "status": "Idle"}]
        self.w.sync_sessions()
        self.assertEqual(commands.run(self.w, "review.state", {})["purge"], [])
        self.assertEqual(self.w.counted_sessions(), 2)
        self.assertEqual(self.start()["state"], "plan")

    def test_a_trashed_row_in_the_listing_is_kept_to_purge(self):
        self.worker("S1", 20)
        self.rows = [{"id": "O1", "status": "Idle"}, {"id": "S1", "status": "Idle", "trashed": True}]
        self.w.sync_sessions()
        self.assertEqual(list(self.w.store.data["trashed"]), ["S1"])
        self.w.sync_sessions()  # still in the trash: still listed to purge
        self.assertEqual(list(self.w.store.data["trashed"]), ["S1"])
        self.assertEqual(self.w.counted_sessions(), 2)

    def test_a_deleted_or_restored_session_leaves_the_purge_list(self):
        for kind in ("deleted", "restored"):
            self.worker("S1", 20)
            self.w.on_lifecycle({"session_id": "S1", "kind": "trashed"})
            self.assertIn("S1", self.w.store.data["trashed"])
            self.w.on_lifecycle({"session_id": "S1", "kind": kind, "summary": {"id": "S1"}})
            self.assertNotIn("S1", self.w.store.data["trashed"], kind)
            self.w.store.data["sessions"].pop("S1", None)

    def test_forget_after_a_purge_stops_the_count(self):
        self.worker("S1", 20)
        self.rows = [{"id": "O1", "status": "Idle"}]  # purged: gone from the listing
        out = commands.run(self.w, "review.session.forget", {"session": "S1"})
        self.assertNotIn("warning", out)
        self.assertEqual((self.w.counted_sessions(), self.w.store.data["trashed"]), (1, {}))

    def test_forget_after_only_a_trash_warns_and_keeps_counting(self):
        self.worker("S1", 20)
        self.rows = [{"id": "O1", "status": "Idle"}, {"id": "S1", "status": "Idle", "trashed": True}]
        out = commands.run(self.w, "review.session.forget", {"session": "S1"})
        self.assertEqual(out["purge"], "aoe -p work remove --purge S1")
        self.assertIn("still holds the disk", out["warning"])
        self.assertEqual(self.w.counted_sessions(), 2)
        self.assertEqual(commands.run(self.w, "review.state", {})["purge"][0]["id"], "S1")

    def test_a_review_sessions_media_go_when_it_is_purged_not_when_trashed(self):
        self.worker("S1", 20)
        media = self.w.aoe_dir / "artifacts" / "S1" / "media"
        media.mkdir(parents=True, exist_ok=True)
        (media / "1-description-alice.png").write_bytes(b"png")
        (media.parent / "brief.md").write_text("brief")
        self.w.on_lifecycle({"session_id": "S1", "kind": "trashed"})
        self.assertTrue(media.is_dir())  # it can still be restored
        self.rows = [{"id": "O1", "status": "Idle"}]  # purged
        self.w.sync_sessions()
        self.assertFalse(media.exists())
        self.assertTrue((media.parent / "brief.md").is_file())
        # deleted at once, or forgotten after a purge: the same
        for how in ("deleted", "forget"):
            self.worker("S2", 21)
            media = self.w.aoe_dir / "artifacts" / "S2" / "media"
            media.mkdir(parents=True, exist_ok=True)
            if how == "deleted":
                self.w.on_lifecycle({"session_id": "S2", "kind": "deleted"})
            else:
                commands.run(self.w, "review.session.forget", {"session": "S2"})
            self.assertFalse(media.exists(), how)

    def test_the_brief_says_purge_never_only_trash(self):
        b = brief_text({**cfg(), "profile": "work", "desk_instructions": RULES}, "")
        self.assertIn('its "purge" line (`aoe -p <its profile> remove --purge <id>`', b)
        self.assertIn("--delete-worktree", b)
        self.assertIn("counts toward the session cap until it is purged", b)
        self.assertNotIn("never pass --purge", b)


class LightReviews(unittest.TestCase):
    def test_a_review_builds_only_what_the_diff_touches_and_cleans_up_before_its_results(self):
        for p, path in ((pr_prompt(cfg(), 6789, "", "x"), "/tmp/rv-6789"), (issue_prompt(cfg(), 42, "", "x"), "/tmp/is-42")):
            self.assertIn("build and test only what the diff touches", p)
            self.assertIn("web-only change gets the web checks and no cargo", p)
            self.assertIn("docs-only change no build at all", p)
            self.assertIn("CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0", p)
            end = p.index(f"rm -rf {path}")
            self.assertLess(p.index("before writing the result files"), end)

    def test_the_default_instructions_ask_for_light_builds_and_purges(self):
        from desks.review.legacy import LEGACY_INSTRUCTIONS
        self.assertIn("Build and test only what the diff touches", LEGACY_INSTRUCTIONS)
        self.assertIn("aoe remove --purge", LEGACY_INSTRUCTIONS)


if __name__ == "__main__":
    unittest.main()
