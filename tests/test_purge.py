"""What the orchestrator is told to purge is read from the state each time: a session the
maintainer took back from aoe's trash is tracked again, and no order to purge it is left."""
import io
import json

from desk_core.store import Store
from desk_core.worker import Worker
from desks.build import DESK
from tests.base import CONTEXT, Case
from tests.live import BUILD, live


class Purge(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.read()

    def purges(self):
        """The sessions to purge, as events and state both say."""
        got = [e["session"] for e in self.read()["events"] if e["type"] == "purge"]
        self.assertEqual([p["id"] for p in self.run_("state")["purge"]], got)
        return got

    def move(self, kind):
        self.listed[0]["trashed"] = kind == "trashed"
        self.w.on_lifecycle({"session_id": "S1", "kind": kind, "at": "t"})

    def test_a_restored_session_is_tracked_as_before_with_no_purge_left(self):
        before = dict(self.w.store.data["sessions"]["S1"])
        self.move("trashed")
        self.assertEqual((self.purges(), self.item()["session"]), (["S1"], None))
        self.assertEqual(self.purges(), ["S1"])  # until it is done
        self.move("restored")
        (ev,) = [e for e in self.read()["events"]]
        self.assertEqual((ev["type"], ev["session"], ev["key"]), ("session_restored", "S1", "w1"))
        self.assertEqual(self.purges(), [])
        self.assertEqual(self.w.store.data["sessions"]["S1"], {**before, "restored": True})
        self.assertEqual((self.w.store.data["trashed"], self.item()["session"]), ({}, "S1"))
        self.assertNotIn("sessionGone", self.item())
        self.write_file("question", {"questions": []})  # its files are watched again
        self.w.watch_files()
        self.assertEqual([e["file"] for e in self.read()["events"]], ["question"])

    def test_an_archived_session_back_from_the_trash_is_told_as_still_archived(self):
        for kind in ("archived", "trashed", "restored"):
            self.move(kind)
        self.assertEqual([(e["type"], e["why"]) for e in self.read()["events"]], [("session_restored", "back from the trash and tracked again, still archived")])

    def test_trashed_and_restored_before_the_orchestrator_read_anything(self):
        self.move("trashed")
        self.move("restored")
        self.assertEqual([e["type"] for e in self.read()["events"]], ["session_restored"])

    def test_an_end_or_a_return_that_no_longer_holds_is_not_told(self):
        move = lambda kind: lambda: self.move(kind)
        second = lambda: self.started(sid="S2", key="w1")
        end = lambda: self.run_("item.end", key="w1", **{"as": "done", "why": "done"})
        again = lambda: self.run_("session.attach", key="w1", session="S1", role="job")
        unseen = lambda: self.listed[0].update(trashed=False)
        purged = lambda: self.w.on_lifecycle({"session_id": self.listed.pop(0)["id"], "kind": "deleted"})
        for name, before, over in (("trashed again, and another session has the item", (move("trashed"), second, move("restored")), (move("trashed"),)),
                                   ("its item ended", (move("trashed"), move("restored")), (end,)),
                                   ("forgotten", (move("trashed"), second, move("restored")), (lambda: self.run_("session.forget", session="S1"),)),
                                   ("purged", (move("trashed"), second, move("restored")), (purged,)),
                                   ("unarchived", (move("archived"),), (move("unarchived"),)),
                                   ("unarchived, in the listing", (move("archived"),), (lambda: self.w.sync_sessions(),)),
                                   ("attached again", (move("trashed"),), (unseen, again))):
            for given in (False, True):  # waiting, or in a reply that got lost
                with self.subTest(name=name, given=given):
                    self.setUp()
                    for step in before:
                        step()
                    if given:
                        self.assertTrue([e for e in self.run_("events", ack=0)["events"] if e["type"] in ("session_closed", "session_restored")])
                    for step in over:
                        step()
                    told = {e["type"] for e in self.run_("events", ack=0)["events"] if e.get("session") == "S1"} - {"purge"}
                    self.assertEqual(told, set())

    def test_a_closure_stays_until_aoe_shows_the_session_live(self):
        purged, trashed = lambda rows: rows.pop(0), lambda rows: rows[0].update(state="trashed")
        for name, change in (("purged", purged), ("trashed", trashed)):
            for given in (False, True):  # waiting, or in a reply that got lost
                with self.subTest(name=name, given=given):
                    self.setUp()
                    self.aoe["other"] = []
                    key = self.work_item(title="Another", issue=8)
                    self.started(sid="S3", key=key, profile="other")
                    self.aoe["other"][0]["state"] = "archived"
                    self.w.sync_sessions()
                    if given:
                        self.run_("events", ack=0)
                    self.started(sid="S4", key=key, profile="other")
                    change(self.aoe["other"])  # between two looks of the desk
                    self.w.sync_sessions()
                    self.assertEqual([e["type"] for e in self.run_("events", ack=0)["events"] if e.get("session") == "S3"][:1], ["session_closed"])
                    self.assertNotIn("S3", self.w.store.data["sessions"])

    def test_a_batch_given_again_does_not_repeat_a_purge_that_no_longer_holds(self):
        self.move("trashed")
        self.assertIn("purge", [e["type"] for e in self.run_("events")["events"]])
        self.move("restored")
        self.assertNotIn("purge", [e["type"] for e in self.run_("events")["events"]])

    def test_a_restore_seen_only_in_the_listing(self):
        for sid, rows, key, gone, back in (("S1", self.listed, "trashed", True, False),
                                           ("F1", None, "state", "trashed", "live")):
            if rows is None:  # another profile's session raises no lifecycle event here
                self.started(sid="F1", profile="aoe", key=self.run_("item.put", title="t", repo="acme/widgets", **CONTEXT)["key"])
                rows = self.aoe["aoe"]
            rows[0][key] = gone
            self.w.sync_sessions()
            self.assertEqual(self.purges(), [sid])
            rows[0][key] = back
            self.w.sync_sessions()
            self.assertEqual(self.purges(), [])
            self.assertIn(sid, self.w.store.data["sessions"])

    def test_a_session_whose_item_ended_is_listed_until_purged(self):
        self.run_("item.end", key="w1", **{"as": "done"}, why="Merged.")
        self.assertEqual(self.purges(), ["S1"])
        self.w.forget("w1")  # the item went, 14 days on; its session is still there
        self.assertEqual(self.purges(), ["S1"])
        self.purged()
        self.w.sync_sessions()
        self.assertEqual(self.purges(), [])

    def test_one_restored_after_its_item_ended_is_left_alone(self):
        self.run_("item.end", key="w1", **{"as": "done"}, why="Merged.")
        self.move("trashed")
        self.move("restored")
        self.assertEqual(self.purges(), [])

    def test_one_restored_while_its_item_went_on_is_purged_when_it_ends(self):
        self.move("trashed")
        self.move("restored")
        self.run_("item.end", key="w1", **{"as": "done"}, why="Merged.")
        self.assertEqual(self.purges(), ["S1"])

    def test_one_attached_again_from_the_trash_is_not_purged(self):
        self.move("trashed")
        self.listed[0]["trashed"] = False  # restored, and the desk has not heard
        self.assertTrue(self.run_("session.attach", key="w1", session="S1", role="work")["ok"])
        self.assertEqual(self.purges(), [])


class Orchestrators(Case):
    def setUp(self):
        super().setUp()
        self.w.orch.spawn = lambda argv, done: None
        self.w.orch.nothing_to_watch = lambda: None
        self.w.store.data["orch"].update({"session": "O1", "briefed": True})
        self.listed.append({"id": "O1", "title": "Build orchestrator", "tool": "claude", "status": "Error"})
        self.w.sync_sessions()  # it failed; a new one takes over
        self.w.store.data["orch"]["session"] = "O2"
        self.listed.append({"id": "O2", "title": "Build orchestrator 2", "tool": "claude", "status": "Idle"})

    def purges(self):
        return [p["id"] for p in self.run_("state")["purge"]]

    def test_a_failed_orchestrator_session_is_listed_until_purged(self):
        (ev,) = self.read()["events"]
        self.assertEqual(ev, {"type": "purge", "session": "O1", "run": "aoe remove --purge O1",
                              "why": "an earlier orchestrator session, replaced since"})
        self.assertEqual(self.purges(), ["O1"])
        self.listed.pop(0)
        self.assertTrue(self.run_("session.forget", session="O1")["ok"])
        self.assertEqual(self.purges(), [])

    def test_one_the_maintainer_restored_is_never_listed(self):
        def lifecycle(on):
            self.w.on_lifecycle({"session_id": "O1", "kind": "trashed" if on else "restored", "at": "t"})
        for how in (lifecycle, lambda on: None):  # aoe says so, or only its listing does
            self.w.store.data["orch"]["old"] = ["O1"]
            for on in (True, False):
                self.listed[0]["trashed"] = on
                how(on)
                self.w.sync_sessions()
                self.assertEqual(self.purges(), [])


class Update(Case):
    """A store as 1fd8dee kept it: purges queued as events, a trashed session's record cut short."""

    def worker(self, rows):
        path = self.tmp.name + "/before.json"
        with open(path, "w") as f:
            json.dump({"version": 2, "nextId": 3, "instructions": "At most 3 sessions.",
                       "items": {"w1": {"key": "w1", "title": "a", "state": "active", "session": None}},
                       "trashed": {"S1": {"at": "2026-12-15T09:00:00Z", "key": "w1", "title": "w1: a", "worktree": True}},
                       "orch": {"events": [
                           {"type": "purge", "key": "w1", "session": "S1", "run": "aoe remove --purge --delete-worktree S1"},
                           {"type": "purge", "key": "w1", "session": "S0", "run": "aoe remove --purge --delete-worktree S0"},
                           {"type": "message", "key": "w1", "title": "a", "text": "Hi"}]}}, f)
        w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(path))
        w.call = lambda m, p=None, **kw: {"sessions": rows} if m == "sessions.list" else {}
        w.refresh = lambda force: None
        w.start()
        return w, w.handlers["build.events"](w, {})

    def test_a_queued_purge_for_a_session_that_came_back_is_gone(self):
        w, out = self.worker([{"id": "S0", "title": "restored before the update"}, {"id": "S1", "title": "w1: a"}])
        self.assertEqual([(e["type"], e.get("session")) for e in out["events"]], [("message", None), ("session_restored", "S1")])
        self.assertIn("attach it again", out["events"][1]["why"])  # its role and sandbox were not kept
        self.assertEqual((w.to_purge(), out["events"][0]["text"]), ([], "Hi"))

    def test_one_still_in_the_trash_is_still_listed(self):
        w, out = self.worker([{"id": "S1", "title": "w1: a", "trashed": True}])
        self.assertEqual([(e["type"], e.get("session")) for e in out["events"]], [("message", None), ("purge", "S1")])
        self.assertIn("--purge --delete-worktree S1", out["events"][1]["run"])

    def test_the_live_desk_lists_its_ended_and_its_failed_session(self):
        _, run = live(self, BUILD)
        self.assertEqual([(p["id"], p["key"]) for p in run("state")["purge"]], [("S3", "w3"), ("orch-0", None)])
