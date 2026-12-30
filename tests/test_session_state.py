"""A session's lifecycle state, derived from its archived flag and last aoe status, and the
item's session pointer, kept on its newest live session."""
from desk_core import state
from desks.build import DESK
from tests.base import Case


class SessionState(Case):
    def attach(self, sid, status, key=None):
        key = key or self.work_item()
        plan = self.run_("session.plan", key=key, role="work", slug="add-a-thing")
        self.listed.append({"id": sid, "title": f"{key}: Add a thing", "tool": "claude", "status": status,
                            "project_path": "/p"})
        out = self.run_("session.attach", **{**plan["plan"]["attach"], "session": sid, "sandbox": False})
        self.assertTrue(out.get("ok"), out)
        return out

    def add_review(self, sid="S2"):
        self.aoe["aoe"] = [{"id": sid, "title": "w1 review", "tool": "codex", "profile": "aoe", "state": "live"}]
        out = self.run_("session.attach", key="w1", role="review", session=sid, profile="aoe")
        self.assertTrue(out.get("ok"), out)

    def test_attach_sets_initial_state_from_listed_status(self):
        key = self.work_item()
        self.attach("S1", "Running", key=key)
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual(s["state"], "running")
        self.assertNotIn("lastStatus", s)  # the first poll still reads its state files
        key2 = self.work_item(title="Another thing")
        self.attach("S2", "Idle", key=key2)
        self.assertEqual(self.w.store.data["sessions"]["S2"]["state"], "idle")
        self.attach("S3", "Waiting", key=self.work_item(title="It asks something"))
        named = lambda: [sid for sid in self.w.covered_sessions() if sid in ("S1", "S2", "S3")]
        self.assertEqual(named(), ["S1", "S2"])  # its own question, with no card: aoe counts it at once
        self.w.session_status("S3", "Idle")
        self.assertEqual(named(), ["S1", "S2", "S3"])

    def test_a_session_that_is_attached_while_aoe_lists_it_is_taken_once(self):
        first, second = self.work_item(), self.work_item(title="Another thing")
        call = self.w.call

        def beside(then):
            def listing(m, p=None, **kw):
                if m == "sessions.list":
                    self.w.call = call
                    then()
                return call(m, p, **kw)
            self.w.call = listing
        for sid, key, ok, said in (("S1", second, False, f"works on {first}"), ("S2", first, True, "already tracked")):
            with self.subTest(sid):
                self.listed.append({"id": sid, "title": "x", "status": "Running"})
                beside(lambda: self.run_("session.attach", key=first, session=sid))
                out = self.run_("session.attach", key=key, session=sid)
                self.assertEqual((bool(out.get("ok")), said in str(out)), (ok, True), out)
                self.assertEqual(self.w.store.data["sessions"][sid]["key"], first)
        self.assertIsNone(self.item(second).get("session"))
        self.listed.append({"id": "S3", "title": "x", "status": "Running"})
        beside(lambda: self.w.store.data["orch"].update(session="S3"))  # the orchestrator's own by now
        self.assertIn("your own session", str(self.run_("session.attach", key=first, session="S3")))

    def test_an_adopted_idle_session_still_reports_its_first_status(self):
        key = self.work_item()
        self.listed.append({"id": "A1", "title": "t", "tool": "claude", "status": "Idle"})
        out = self.run_("session.attach", key=key, role="work", session="A1", title="")
        self.assertTrue(out.get("ok"), out)
        s = self.w.store.data["sessions"]["A1"]
        self.assertEqual(s["state"], "idle")
        self.assertNotIn("lastStatus", s)
        self.w.session_status("A1", "Idle")
        self.assertEqual(s["lastStatus"], "Idle")

    def test_session_status_updates_state_for_stopped_and_idle(self):
        self.started()
        s = self.w.store.data["sessions"]["S1"]
        for status, word in (("Stopped", "stopped"), ("Idle", "idle"), ("Running", "running")):
            self.w.session_status("S1", status)
            self.assertEqual((s["lastStatus"], s["state"]), (status, word))

    def test_archived_lifecycle_sets_state_archived(self):
        self.started()
        self.w.session_status("S1", "Stopped")
        self.w.on_lifecycle({"session_id": "S1", "kind": "archived", "at": "t"})
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual((s["state"], s.get("archived")), ("archived", True))
        self.assertIn("archived", self.w.parked.get("S1", []))
        self.w.on_lifecycle({"session_id": "S1", "kind": "unarchived", "at": "t"})
        self.assertEqual((s["state"], s.get("archived")), ("stopped", None))
        self.assertNotIn("archived", self.w.parked.get("S1", []))

    def test_sync_sessions_marks_listed_archived_session(self):
        self.started()
        self.listed[0]["archived"] = True
        self.w.sync_sessions()
        self.assertEqual(self.w.store.data["sessions"]["S1"]["state"], "archived")
        self.assertEqual(self.w.counted_sessions(), 0)
        (line,) = [x for x in self.run_("state")["sessions"] if x["id"] == "S1"]
        self.assertEqual((line["state"], line.get("archived")), ("archived", True))
        self.assertNotIn("live", line)

    def test_item_session_moves_to_newest_live_when_current_archived(self):
        self.started()
        self.add_review("S2")
        it = self.item()
        self.assertEqual(it["session"], "S2")
        self.w.on_lifecycle({"session_id": "S1", "kind": "archived", "at": "t"})
        self.assertEqual(it["session"], "S2")
        self.assertNotIn("sessionGone", it)
        self.w.on_lifecycle({"session_id": "S2", "kind": "archived", "at": "t"})
        self.assertIsNone(it["session"])
        self.assertIn("sessionGone", it)

    def test_archiving_the_pointer_keeps_a_live_fallback_without_a_gone_marker(self):
        self.started()
        self.add_review("S2")
        it = self.item()
        self.w.store.items["w1"]["session"] = "S1"
        self.w.on_lifecycle({"session_id": "S1", "kind": "archived", "at": "t"})
        self.assertEqual(it["session"], "S2")
        self.assertNotIn("sessionGone", it)

    def test_unarchiving_moves_the_pointer_to_the_newer_live_session(self):
        self.started()
        self.add_review("S2")
        self.w.on_lifecycle({"session_id": "S2", "kind": "archived", "at": "t"})
        self.assertEqual(self.item()["session"], "S1")
        self.w.on_lifecycle({"session_id": "S2", "kind": "unarchived", "at": "t"})
        self.assertEqual(self.item()["session"], "S2")

    def test_reconcile_moves_a_live_pointer_to_the_newest_live_session(self):
        key = self.work_item()
        it = self.item(key)
        it["session"] = "S1"
        self.w.store.data["sessions"].update({
            "S1": {"session": "S1", "key": key, "role": "work", "title": "old", "created": "2026-12-14T08:00:00Z",
                   "state": "running", "lastStatus": "Running", "files": {}},
            "S2": {"session": "S2", "key": key, "role": "work", "title": "new", "created": "2026-12-14T10:00:00Z",
                   "state": "running", "lastStatus": "Running", "files": {}},
        })
        self.w.reconcile_sessions()
        self.assertEqual(it["session"], "S2")

    def test_state_command_reports_derived_session_state(self):
        self.started()
        self.add_review("S2")
        self.w.on_lifecycle({"session_id": "S1", "kind": "archived", "at": "t"})
        self.w.session_status("S2", "Stopped")
        out = self.run_("state")
        by_id = {s["id"]: s for s in out["sessions"]}
        self.assertEqual((by_id["S1"]["state"], by_id["S1"].get("archived")), ("archived", True))
        self.assertEqual(by_id["S2"]["state"], "stopped")
        (line,) = [x for x in out["items"] if x["key"] == "w1"]
        self.assertEqual((line["session"], line["sessions"], line["archivedSessions"]), ("S2", ["S2"], ["S1"]))

    def test_context_shows_archived_sessions_after_the_live_one(self):
        self.started()
        self.add_review("S2")
        self.w.on_lifecycle({"session_id": "S1", "kind": "archived", "at": "t"})
        full = state.full(self.item(), self.w.store.data["sessions"], DESK)
        rows = full["context"]["sessions"]
        self.assertEqual([(r["id"], bool(r.get("archived"))) for r in rows], [("S2", False), ("S1", True)])
        self.assertNotIn("archived", rows[0])

    def test_context_shows_sessions_for_an_item_with_no_details(self):
        self.started()
        it = self.item()
        for k in ("about", "origin", "originUrl", "now"):
            it.pop(k, None)
        ctx = state.full(it, self.w.store.data["sessions"], DESK)["context"]
        self.assertEqual([r["id"] for r in ctx["sessions"]], ["S1"])
        self.w.on_lifecycle({"session_id": "S1", "kind": "archived", "at": "t"})
        ctx = state.full(it, self.w.store.data["sessions"], DESK)["context"]
        self.assertEqual([(r["id"], r.get("archived")) for r in ctx["sessions"]], [("S1", True)])

    def test_equal_created_sessions_keep_their_attach_order(self):
        key = self.work_item()
        it = self.item(key)
        it["session"] = "S2"
        self.w.store.data["sessions"].update({
            "S1": {"session": "S1", "key": key, "role": "work", "created": "2026-12-14T08:00:00Z",
                   "order": "2026-12-14T08:00:00.200Z", "state": "running", "lastStatus": "Running"},
            "S2": {"session": "S2", "key": key, "role": "work", "created": "2026-12-14T08:00:00Z",
                   "order": "2026-12-14T08:00:00.100Z", "state": "running", "lastStatus": "Running"},
        })
        self.w.reconcile_sessions()
        self.assertEqual(it["session"], "S1")

    def test_context_keeps_live_sessions_when_archived_ones_outnumber_them(self):
        key = self.work_item()
        it = self.item(key)
        sessions = self.w.store.data["sessions"]
        for i, created in enumerate(("2026-12-14T08:00:00Z", "2026-12-14T09:00:00Z", "2026-12-14T10:00:00Z"), 1):
            sessions[f"A{i}"] = {"session": f"A{i}", "key": key, "created": created, "lastStatus": "Stopped",
                                 "state": "archived", "archived": True}
        sessions["L1"] = {"session": "L1", "key": key, "created": "2026-12-14T11:00:00Z", "lastStatus": "Running",
                          "state": "running"}
        it["session"] = "L1"
        rows = state.full(it, sessions, DESK)["context"]["sessions"]
        self.assertEqual([r["id"] for r in rows], ["L1", "A2", "A3"])
        self.assertFalse(rows[0].get("archived"))

    def test_old_store_running_state_is_reconciled(self):
        key = self.work_item()
        it = self.item(key)
        it["session"] = "S1"
        self.w.store.data["sessions"].update({
            "S1": {"session": "S1", "key": key, "role": "work", "title": "old", "created": "2026-12-14T08:00:00Z",
                   "state": "running", "lastStatus": "Stopped", "files": {}},
            "S2": {"session": "S2", "key": key, "role": "work", "title": "new", "created": "2026-12-14T10:00:00Z",
                   "state": "running", "lastStatus": "Running", "files": {}},
        })
        self.listed[:] = [
            {"id": "S1", "title": "old", "tool": "claude", "archived": True, "status": "Stopped"},
            {"id": "S2", "title": "new", "tool": "claude", "status": "Running"},
        ]
        self.w.sync_sessions()
        s1, s2 = self.w.store.data["sessions"]["S1"], self.w.store.data["sessions"]["S2"]
        self.assertEqual((s1["state"], s1.get("archived")), ("archived", True))
        self.assertEqual((s2["state"], it["session"]), ("running", "S2"))

    def test_failed_listing_keeps_the_stored_archived_flag(self):
        self.started(profile="aoe")
        self.aoe["aoe"][0]["state"] = "archived"
        self.w.sync_sessions()
        self.assertTrue(self.w.store.data["sessions"]["S1"].get("archived"))
        del self.aoe["aoe"]  # the other profile can no longer be listed: a stale row
        self.w.sync_sessions()
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual((s.get("archived"), s["state"]), (True, "archived"))
        self.assertIsNone(self.item()["session"])

    def test_unarchived_session_reports_a_question_listed_in_the_same_sync(self):
        self.started(profile="aoe")
        self.w.sync_sessions()
        self.aoe["aoe"][0]["state"] = "archived"
        self.w.sync_sessions()
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual((s.get("archived"), s["lastStatus"]), (True, "Running"))
        d = self.w.aoe_dir / "artifacts" / "S1"
        d.mkdir(parents=True, exist_ok=True)
        (d / "state").write_text("QUESTION: which base?\n")
        self.aoe["aoe"][0]["state"] = "live"
        self.aoe_status["S1"] = "waiting"
        self.w.sync_sessions()
        self.assertEqual((s.get("archived"), s["state"], s["lastStatus"]), (None, "idle", "Waiting"))
        self.assertEqual(self.item()["asks"]["text"], "QUESTION: which base?")
        ev = [e for e in self.w.store.data["orch"]["events"] if e["type"] == "session_line"][-1]
        self.assertEqual(ev["untrusted"]["request"], "QUESTION: which base?")

    def test_archived_session_does_not_report_a_question(self):
        self.started()
        d = self.w.aoe_dir / "artifacts" / "S1"
        d.mkdir(parents=True, exist_ok=True)
        (d / "state").write_text("QUESTION: which base?\n")
        self.listed[0].update({"archived": True, "status": "Waiting"})
        self.w.sync_sessions()
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual((s.get("archived"), s["lastStatus"]), (True, "Waiting"))
        self.assertNotIn("asks", self.item())

    def test_attach_refuses_archived_row(self):
        key = self.work_item()
        plan = self.run_("session.plan", key=key, role="work", slug="add-a-thing")
        self.listed.append({"id": "S1", "title": "t", "tool": "claude", "status": "Running", "archived": True})
        out = self.run_("session.attach", **{**plan["plan"]["attach"], "session": "S1"})
        self.assertFalse(out["ok"])
        self.assertIn("archived", out["error"])
        self.assertNotIn("S1", self.w.store.data["sessions"])

    def test_restored_session_becomes_live_again(self):
        self.started()
        it = self.item()
        self.w.on_lifecycle({"session_id": "S1", "kind": "trashed", "at": "t"})
        self.assertEqual(it["session"], None)
        self.w.on_lifecycle({"session_id": "S1", "kind": "restored", "at": "t"})
        s = self.w.store.data["sessions"]["S1"]
        self.assertEqual(s["state"], "running")
        self.assertTrue(self.w.session_is_live(s))
        self.assertEqual(it["session"], "S1")
        self.assertNotIn("sessionGone", it)
