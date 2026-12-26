import json
import re
import tempfile
import unittest
from pathlib import Path

from desk_core import permissions, state
from desk_core.worker import by_hand
from tests.base import Case
from tests.helpers import REPO


def make_approval(nonce="n1", tool="Bash", kind="edit", args=None, destructive=False, choice=False, options=None, plan=None, at="2026-12-10T12:00:00Z"):
    tc = {"name": tool, "kind": kind}
    if args is not None:
        tc["args_preview"] = json.dumps(args)
    ap = {"nonce": nonce, "tool_call": tc, "destructive": destructive, "choice": choice,
          "options": options or [], "requested_at": at}
    if plan is not None:
        ap["plan"] = plan
    return ap


class CleanTargetShapeAnswers(unittest.TestCase):
    def test_clean_clips_and_strips(self):
        s = permissions.clean("  hello\x00world  ", 5)
        self.assertNotIn("\x00", s)
        self.assertLessEqual(len(s), 6)

    def test_target_from_edit_path(self):
        a = make_approval(args={"file_path": "/tmp/x.py"})
        self.assertEqual(permissions.target(a["tool_call"]), "/tmp/x.py")

    def test_target_from_bash_command(self):
        a = make_approval(tool="Bash", kind="bash", args={"command": "rm -rf /"})
        self.assertEqual(permissions.target(a["tool_call"]), "rm -rf /")

    def test_target_empty_when_unreadable(self):
        self.assertEqual(permissions.target({"name": "X", "kind": "x", "args_preview": "not json"}), "")
        self.assertEqual(permissions.target({}), "")

    def test_shape_drops_bad_nonce(self):
        self.assertIsNone(permissions.shape({"nonce": "", "tool_call": {}}))
        self.assertIsNone(permissions.shape({"nonce": 5, "tool_call": {}}))
        self.assertIsNone(permissions.shape("nope"))

    def test_shape_sanitizes_and_survives_destructive(self):
        a = permissions.shape(make_approval(nonce="n1", destructive=True, args={"path": "a\x00b"}, plan="line1\nline2"))
        self.assertIsNotNone(a)
        self.assertEqual(a["nonce"], "n1")
        self.assertTrue(a["destructive"])
        self.assertEqual(a["target"], "ab")
        self.assertIn("plan", a)
        self.assertIn("buttons", a)

    def test_answers_non_choice(self):
        a = permissions.shape(make_approval(args={"command": "x"}))
        btns = permissions.answers(a)
        labels = [b["label"] for b in btns]
        self.assertEqual(labels, ["Allow", "Allow Always", "Deny"])
        self.assertTrue(any(b.get("decision") == "always" for b in btns))

    def test_answers_allow_once_only_no_always(self):
        a = permissions.shape(make_approval(args={"command": "x"}, options=[{"option_id": "allow_once", "name": "Allow once", "kind": "allow_once"}]))
        # non-choice (choice False) with options but no allow_always kind -> no Always? Actually allow_always if options empty OR kind allow_always.
        # Here options non-empty and no allow_always -> no Always.
        labels = [b["label"] for b in permissions.answers(a)]
        self.assertEqual(labels, ["Allow", "Deny"])

    def test_answers_choice(self):
        a = permissions.shape(make_approval(choice=True, options=[{"option_id": "o1", "name": "Yes", "kind": "allow"}, {"option_id": "o2", "name": "No", "kind": "deny"}]))
        btns = permissions.answers(a)
        self.assertEqual([b["label"] for b in btns], ["Yes", "No", "Dismiss"])
        self.assertTrue(btns[-1].get("cancel"))

    def test_public_caps(self):
        a = permissions.shape(make_approval(args={"path": "x" * 500}))
        p = permissions.public(a)
        self.assertLessEqual(len(p["target"]), 301)

    def test_plan_approval_grantable_when_uncut(self):
        a = permissions.shape(make_approval(tool="ExitPlanMode", kind="bash", args={"plan": "do it"}))
        self.assertIn("plan", a)
        self.assertTrue(a["grant"])
        self.assertEqual([b["label"] for b in permissions.answers(a)], ["Allow", "Allow Always", "Deny"])

    def test_plan_approval_not_grantable_when_cut(self):
        a = permissions.shape(make_approval(tool="ExitPlanMode", kind="bash", args={"plan": "x" * 400}))
        self.assertFalse(a["grant"])
        self.assertEqual([b["label"] for b in permissions.answers(a)], ["Deny"])

    def test_answers_drop_grants_when_target_empty_cut_or_unparsed(self):
        cases = [
            make_approval(tool="WebFetch", args={"url": "https://example.com"}),
            make_approval(args={"command": "x" * 301}),
            {"nonce": "n1", "tool_call": {"name": "Write", "kind": "edit", "args_preview": "{not json"}},
        ]
        for ap in cases:
            a = permissions.shape(ap)
            self.assertEqual([b["label"] for b in permissions.answers(a)], ["Deny"], ap)

    def test_control_char_makes_not_grantable(self):
        for args in ({"command": "echo ok \x1b]; rm -rf ~"}, {"path": "a\x1bb"}):
            a = permissions.shape(make_approval(args=args))
            self.assertFalse(a["grant"])
            self.assertEqual([b["label"] for b in permissions.answers(a)], ["Deny"])
        tc = {"name": "Bash", "kind": "bash", "args_preview": json.dumps({"command": "echo ok \x1b]; rm -rf ~"})}
        self.assertFalse(permissions.grantable(tc))

    def test_shrink_drops_grant_when_target_clipped(self):
        a = permissions.shape(make_approval(args={"command": "x" * 200}))
        self.assertTrue(a["grant"])
        f = {"approvals": [a], "history": [], "feed": []}
        state.shrink(f)
        self.assertFalse(f["approvals"][0]["grant"])
        self.assertEqual([b["label"] for b in f["approvals"][0]["buttons"]], ["Deny"])
        self.assertTrue(f["approvals"][0]["target"].endswith("…"))


class FoldTests(unittest.TestCase):
    def test_adds_on_approval_requested(self):
        a = make_approval(nonce="n1")
        out = permissions.fold([], [{"event": {"ApprovalRequested": {"approval": a}}}])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["nonce"], "n1")

    def test_replaces_same_nonce(self):
        a1 = make_approval(nonce="n1", tool="Bash")
        a2 = make_approval(nonce="n1", tool="Edit")
        out = permissions.fold([permissions.shape(a1)], [{"event": {"ApprovalRequested": {"approval": a2}}}])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["tool"], "Edit")

    def test_removes_on_approval_resolved_right_nonce(self):
        a = make_approval(nonce="n1")
        sh = permissions.shape(a)
        out = permissions.fold([sh], [{"event": {"ApprovalResolved": {"nonce": "n1"}}}])
        self.assertEqual(out, [])
        # wrong nonce keeps
        out2 = permissions.fold([sh], [{"event": {"ApprovalResolved": {"nonce": "n2"}}}])
        self.assertEqual(len(out2), 1)

    def test_clears_on_session_cleared(self):
        a = make_approval(nonce="n1")
        sh = permissions.shape(a)
        out = permissions.fold([sh], [{"event": {"SessionCleared": {}}}])
        self.assertEqual(out, [])

    def test_clears_on_session_context_reset(self):
        a = make_approval(nonce="n1")
        sh = permissions.shape(a)
        out = permissions.fold([sh], [{"event": {"SessionContextReset": {}}}])
        self.assertEqual(out, [])

    def test_ignores_unknown_and_bad_json(self):
        a = make_approval(nonce="n1")
        sh = permissions.shape(a)
        # frame not dict
        out = permissions.fold([sh], [None, "bad", 42, {"event": {"Foo": {}}}])
        self.assertEqual(len(out), 1)
        # ApprovalRequested with malformed approval
        out2 = permissions.fold([sh], [{"event": {"ApprovalRequested": {"approval": "bad"}}}])
        self.assertEqual(len(out2), 1)


class CliArgsTests(unittest.TestCase):
    def setUp(self):
        self.a = permissions.shape(make_approval(choice=True, options=[
            {"option_id": "o1", "name": "Yes", "kind": "allow"},
            {"option_id": "o2", "name": "No", "kind": "deny"}]))

    def test_choice_option(self):
        self.assertEqual(permissions.cli_args(self.a, {"option": "o1"}), ["--option", "o1"])

    def test_choice_cancel(self):
        args = permissions.cli_args(self.a, {"cancel": True})
        self.assertEqual(args[0], "--option")
        self.assertNotIn(args[1], ["o1", "o2"])

    def test_choice_wrong_option_refused(self):
        with self.assertRaises(permissions.CommandError):
            permissions.cli_args(self.a, {"option": "nope"})

    def test_choice_rejects_decision(self):
        with self.assertRaises(permissions.CommandError):
            permissions.cli_args(self.a, {"decision": "allow"})

    def test_nonchoice_allow(self):
        a = permissions.shape(make_approval(args={"command": "x"}))
        self.assertEqual(permissions.cli_args(a, {"decision": "allow"}), [])
        self.assertEqual(permissions.cli_args(a, {"decision": "deny"}), ["--deny"])

    def test_always_refused_when_not_offered(self):
        a = permissions.shape(make_approval(args={"command": "x"}, options=[{"option_id": "allow_once", "name": "Allow once", "kind": "allow_once"}]))
        # non-choice with options no allow_always -> no always button
        with self.assertRaises(permissions.CommandError):
            permissions.cli_args(a, {"decision": "always"})

    def test_always_accepted_when_offered(self):
        a = permissions.shape(make_approval(args={"command": "x"}))
        self.assertEqual(permissions.cli_args(a, {"decision": "always"}), ["--always"])

    def test_invalid_action(self):
        a = permissions.shape(make_approval(args={"command": "x"}))
        with self.assertRaises(permissions.CommandError):
            permissions.cli_args(a, {"foo": "bar"})


class FetchRefreshPollTests(Case):
    def _setup_acp(self, sid="S1", profile=None, highest=5, frames=None, err=""):
        frames = frames or []
        self.listed.append({"id": sid, "title": "w1: Add a thing", "status": "Running"}) if not self.listed else None
        # attach via work_item? simpler: create session record manually
        self.w.store.data.setdefault("sessions", {})
        rec = {"session": sid, "key": "w1", "profile": profile, "state": "running", "lastStatus": "Running"}
        self.w.store.data["sessions"][sid] = rec
        self.w.store.items["w1"] = {"key": "w1", "title": "Add a thing", "state": "open"}

        def fake(args, timeout=60):
            self.aoe_calls.append(list(args))
            if "status" in args:
                return 0, json.dumps({"highest_seq": highest}), ""
            if "history" in args:
                lines = [json.dumps(f) for f in frames]
                return 0, "\n".join(lines), err
            # delegate profile list etc
            return Case.fake_aoe(self, args, timeout)
        self.w.run_aoe = fake
        self.aoe_calls = []
        return rec

    def test_first_read_uses_since_0(self):
        rec = self._setup_acp(highest=5, frames=[{"seq": 3, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}])
        # ensure acp false initially
        rec.pop("acp", None)
        rec.pop("acpApprovalSeq", None)
        res = permissions.fetch(self.w, "S1")
        self.assertIsNotNone(res)
        # find history call
        hist = [c for c in self.aoe_calls if "history" in c]
        self.assertTrue(hist)
        self.assertIn("--since", hist[0])
        idx = hist[0].index("--since")
        self.assertEqual(hist[0][idx + 1], "0")

    def test_no_new_seq_no_history(self):
        rec = self._setup_acp(highest=5)
        rec["acp"] = True
        rec["acpApprovalSeq"] = 5
        self.aoe_calls.clear()
        res = permissions.fetch(self.w, "S1")
        self.assertIsNotNone(res)
        hist = [c for c in self.aoe_calls if "history" in c]
        self.assertEqual(hist, [])

    def test_status_failure_keeps_old(self):
        self._setup_acp(highest=5)
        # override to fail status
        orig = self.w.run_aoe

        def fake(args, timeout=60):
            if "status" in args:
                return 1, "", "boom"
            return orig(args, timeout)
        self.w.run_aoe = fake
        self.assertIsNone(permissions.fetch(self.w, "S1"))

    def test_lost_warning_rereads_from_0(self):
        rec = self._setup_acp(highest=5, frames=[{"seq": 3, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}], err="warning: lost events")
        rec["acp"] = True
        rec["acpApprovalSeq"] = 2
        changed = permissions.refresh(self.w, "S1")
        # should have re-read from 0; approvals present
        self.assertTrue(rec.get("approvals"))
        self.assertEqual(rec.get("acpApprovalSeq"), 5)

    def test_profile_flag_foreign(self):
        rec = self._setup_acp(sid="S1", profile="other", highest=3, frames=[])
        rec["acp"] = False
        # make profile exist
        self.aoe["other"] = [{"id": "S1", "title": "x"}]
        self.w.run_aoe = lambda args, timeout=60: self._foreign_fake(args, timeout, rec)
        permissions.fetch(self.w, "S1")
        # ensure -p other was used
        self.assertTrue(any(c[:2] == ["-p", "other"] for c in self.aoe_calls))

    def test_no_acp_flag_zero_status_leaves_acp_unset(self):
        rec = self._setup_acp(highest=0, frames=[])
        rec.pop("acp", None)
        rec.pop("acpApprovalSeq", None)
        self.aoe_calls.clear()
        permissions.refresh(self.w, "S1")
        hist = [c for c in self.aoe_calls if "history" in c]
        self.assertEqual(hist, [])
        self.assertNotIn("acp", rec)

    def _foreign_fake(self, args, timeout, rec):
        self.aoe_calls.append(list(args))
        if "status" in args:
            return 0, json.dumps({"highest_seq": 3}), ""
        if "history" in args:
            return 0, "", ""
        return Case.fake_aoe(self, args, timeout)


class WorkerFlowTests(Case):
    def _attach_session(self, sid="S1"):
        self.work_item()
        plan = self.run_("session.plan", key="w1", role="work", slug="add-a-thing")
        self.assertTrue(plan.get("ok"), plan)
        row = {"id": sid, "title": "w1: Add a thing", "tool": "claude"}
        self.listed.append({**row, "status": "Running"})
        out = self.run_("session.attach", **{**plan["plan"]["attach"], "session": sid, "sandbox": True, "tool": "claude"})
        self.assertTrue(out.get("ok"), out)
        return sid

    def _make_fake(self, sid, highest_seq, frames, approve_code=0, approve_err=""):
        self.w.store.data["sessions"][sid]["lastStatus"] = "Running"
        calls = []
        def fake(args, timeout=60):
            calls.append(list(args))
            if "status" in args and "acp" in args:
                return 0, json.dumps({"highest_seq": highest_seq}), ""
            if "history" in args:
                return 0, "\n".join(json.dumps(f) for f in frames), ""
            if "approve" in args:
                return approve_code, "ok" if approve_code == 0 else "", approve_err
            return Case.fake_aoe(self, args, timeout)
        self.w.run_aoe = fake
        self.aoe_calls = calls
        return calls

    def test_status_changed_to_waiting_fills_approvals(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        calls = self._make_fake(sid, 1, frames)
        # trigger changed
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        rec = self.w.store.data["sessions"][sid]
        self.assertTrue(rec.get("approvals"))
        # item moves to needs you
        self.assertEqual(state.group_of(self.item(), None, self.w.store.data["sessions"]), "need")

    def test_state_full_contains_approvals(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        f = state.full(self.item(), self.w.store.data["sessions"], self.w.desk)
        self.assertIn("approvals", f)

    def test_approval_resolved_clears(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}},
                  {"seq": 2, "event": {"ApprovalResolved": {"nonce": "n1"}}}]
        self._make_fake(sid, 2, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        rec = self.w.store.data["sessions"][sid]
        self.assertFalse(rec.get("approvals"))

    def test_archive_clears(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        self.w.handle("session.lifecycle.changed", {"session_id": sid, "kind": "archived"})
        rec = self.w.store.data["sessions"][sid]
        self.assertNotIn("approvals", rec)

    def test_item_end_clears(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        self.run_("item.end", key="w1", **{"as": "done", "why": "done"})
        rec = self.w.store.data["sessions"][sid]
        self.assertNotIn("approvals", rec)

    def test_approval_action_dashboard_accepted(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        # action
        calls = self.aoe_calls
        calls.clear()
        self._make_fake(sid, 1, frames)
        permissions.answer(self.w, {"key": "w1", "origin": "dashboard", "session": sid, "nonce": "n1", "decision": "allow"})
        rec = self.w.store.data["sessions"][sid]
        self.assertFalse(any(isinstance(x, dict) and x.get("nonce") == "n1" for x in (rec.get("approvals") or [])))

    def test_approval_action_terminal_accepted(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        self._make_fake(sid, 1, frames)
        permissions.answer(self.w, {"key": "w1", "origin": "terminal", "session": sid, "nonce": "n1", "decision": "allow"})
        rec = self.w.store.data["sessions"][sid]
        self.assertFalse(any(isinstance(x, dict) and x.get("nonce") == "n1" for x in (rec.get("approvals") or [])))

    def test_approval_action_unsigned_refused(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        before = [dict(x) for x in self.w.store.data["sessions"][sid].get("approvals") or []]
        permissions.answer(self.w, {"key": "w1", "origin": "token", "session": sid, "nonce": "n1", "decision": "allow"})
        after = self.w.store.data["sessions"][sid].get("approvals") or []
        self.assertEqual(len(after), len(before))

    def test_approval_ended_item_refused(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        self.run_("item.end", key="w1", **{"as": "done", "why": "done"})
        permissions.answer(self.w, {"key": "w1", "origin": "dashboard", "session": sid, "nonce": "n1", "decision": "allow"})
        # no crash; approval remains in rec (item ended but rec still has)
        # just ensure message was set
        self.assertIn("w1", self.w.msgs or {})

    def test_approval_stale_nonce_reports_already_answered(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        # remove approval manually to simulate answered
        self.w.store.data["sessions"][sid]["approvals"] = []
        self._make_fake(sid, 1, frames)
        permissions.answer(self.w, {"key": "w1", "origin": "dashboard", "session": sid, "nonce": "n1", "decision": "allow"})
        msg = (self.w.msgs.get("w1") or ("",))[0]
        self.assertIn("already answered", msg)

    def test_approval_cli_failure_keeps_approval(self):
        sid = self._attach_session()
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": make_approval(args={"command": "x"})}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        self._make_fake(sid, 1, frames, approve_code=1, approve_err="boom failure")
        permissions.answer(self.w, {"key": "w1", "origin": "dashboard", "session": sid, "nonce": "n1", "decision": "allow"})
        rec = self.w.store.data["sessions"][sid]
        self.assertTrue(any(isinstance(x, dict) and x.get("nonce") == "n1" for x in (rec.get("approvals") or [])))
        msg = (self.w.msgs.get("w1") or ("",))[0]
        self.assertIn("boom", msg)

    def test_approval_choice_sends_option(self):
        sid = self._attach_session()
        ap = make_approval(choice=True, options=[{"option_id": "o1", "name": "Yes", "kind": "allow"}])
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": ap}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        # capture run_aoe calls
        calls = []
        def fake(args, timeout=60):
            calls.append(list(args))
            if "approve" in args:
                return 0, "ok", ""
            return Case.fake_aoe(self, args, timeout)
        self.w.run_aoe = fake
        permissions.answer(self.w, {"key": "w1", "origin": "dashboard", "session": sid, "nonce": "n1", "option": "o1"})
        approve_calls = [c for c in calls if "approve" in c]
        self.assertTrue(approve_calls)
        self.assertIn("--option", approve_calls[0])
        self.assertIn("o1", approve_calls[0])

    def test_approval_dismiss_cancel_path(self):
        sid = self._attach_session()
        ap = make_approval(choice=True, options=[{"option_id": "o1", "name": "Yes", "kind": "allow"}])
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": ap}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        calls = []
        def fake(args, timeout=60):
            calls.append(list(args))
            if "approve" in args:
                return 0, "ok", ""
            return Case.fake_aoe(self, args, timeout)
        self.w.run_aoe = fake
        permissions.answer(self.w, {"key": "w1", "origin": "dashboard", "session": sid, "nonce": "n1", "cancel": True})
        approve_calls = [c for c in calls if "approve" in c]
        self.assertTrue(approve_calls)
        self.assertIn("--option", approve_calls[0])

    def test_allow_always_refused_when_not_offered(self):
        sid = self._attach_session()
        ap = make_approval(choice=True, options=[{"option_id": "o1", "name": "Yes", "kind": "allow"}])
        frames = [{"seq": 1, "event": {"ApprovalRequested": {"approval": ap}}}]
        self._make_fake(sid, 1, frames)
        self.w.handle("session.status.changed", {"session_id": sid, "to": "Waiting"})
        # choice approval refuses allow/deny/always
        permissions.answer(self.w, {"key": "w1", "origin": "dashboard", "session": sid, "nonce": "n1", "decision": "always"})
        msg = (self.w.msgs.get("w1") or ("",))[0]
        self.assertTrue(msg)


class ViewApprovalTests(Case):
    def test_view_card_approval_section(self):
        # minimal: ensure approval_section returns title
        sid = "S1"
        self.w.store.items["w1"] = {"key": "w1", "title": "Add a thing", "state": "open"}
        self.w.store.data.setdefault("sessions", {})
        ap = permissions.shape(make_approval(args={"command": "x"}))
        self.w.store.data["sessions"][sid] = {"session": sid, "key": "w1", "approvals": [ap], "lastStatus": "Waiting"}
        f = state.full(self.w.store.items["w1"], self.w.store.data["sessions"], self.w.desk)
        sec = permissions.approval_section if hasattr(permissions, "approval_section") else None
        # use view module
        from desk_core import view
        out = view.approval_section(self.w, self.w.store.items["w1"], f)
        self.assertTrue(out)
        self.assertEqual(out[0]["title"], "Waiting for your approval")
        # button row has open.act approval
        btns = [r for r in out[0]["rows"] if (r.get("open") or {}).get("act") == "approval"]
        self.assertTrue(btns)


if __name__ == "__main__":
    unittest.main()
