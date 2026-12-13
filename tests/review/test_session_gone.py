"""A card whose review session was removed stays where it is: a carded draft is all a click needs
(the orchestrator removes finished sessions). A card with no usable draft is marked and keeps
Review again; one waiting on its session's answer comes back to Needs you. A card an earlier
version set aside as closed comes back at once on Bring back when its draft is usable."""
import unittest

from desk_core.state import summary
from tests.review import test_worker as tw
from tests.review.helpers import pr
from tests.review.test_worker import K17, REPO

SID = "98c4077e8b4a4d4d"
SEEN = "2026-12-10T10:00:00.000Z"


class SessionGone(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.card = {"key": K17, "repo": REPO, "kind": "pr", "num": 17, "title": "t", "state": "open",
                     "head": tw.sha("a"), "head7": tw.sha("a")[:7], "session": SID, "verdict": "APPROVE",
                     "draftVerdict": "APPROVE", "body": "LGTM", "updatedAt": SEEN}
        self.w.store.items[K17] = self.card
        self.w.store.data["sessions"][SID] = {"session": SID, "state": "carded", "kind": "pr", "num": 17, "repo": REPO,
                                             "card": K17, "title": "Review", "author": "x", "head": tw.sha("a")}
        self.w.gh[f"repos/{REPO}/pulls/17"] = pr(17, head="a")
        self.rows = []
        call = self.w.call

        def host(m, p=None, **kw):
            if m == "sessions.list":
                self.calls.append((m, p))
                trashed = (p or {}).get("exclude") == ["trashed"]
                return {"sessions": [r for r in self.rows if not (trashed and r.get("trashed"))]}
            return call(m, p, **kw)
        self.w.call = host

    def events(self, kind):
        return [e for e in self.w.store.data["orch"]["events"] if e["type"] == kind]

    def click(self, action, reason="", updated=None):
        self.w.decide({"key": K17, "action": action, "reason": reason, "origin": "dashboard",
                       "seen": {"updatedAt": updated or self.card["updatedAt"], "head7": self.card.get("head7")}})
        return self.w.store.items.get(K17)

    def closed_earlier(self, **closed):
        """A card an earlier version set aside as closed when its session went."""
        self.card.pop("session")
        self.w.store.data["sessions"].pop(SID)
        self.card.update({"state": "closed", "closed": {"at": "2026-12-12T14:45:00Z", "session": SID, "was": "open",
                                                        "how": "session.lifecycle.changed trashed", **closed}})
        return self.card

    # the order that bit the live desk: the session carded, then the orchestrator removed it
    def test_a_session_removed_after_its_draft_was_carded_leaves_the_card(self):
        for kind in ("trashed", "deleted"):
            self.card["session"] = SID
            self.w.store.data["sessions"][SID] = {"session": SID, "state": "carded", "kind": "pr", "num": 17,
                                                 "repo": REPO, "card": K17}
            self.w.on_lifecycle({"session_id": SID, "kind": kind, "at": "2026-12-12T14:46:00Z"})
            c = self.w.store.items[K17]
            self.assertEqual((c["state"], c["body"]), ("open", "LGTM"), kind)
            self.assertNotIn("closed", c)
            self.assertNotIn("sessionClosed", c)
            self.assertNotIn("session", c)
            self.assertEqual(self.w.section(K17), "needs_you")
            self.assertEqual(self.events("session_closed")[-1]["draft"], "on the card")
        # and its buttons still work
        self.assertEqual(self.click("set_aside")["state"], "set_aside")

    # the other order: a new review whose session went before it wrote a draft
    def test_a_session_gone_before_a_usable_draft_marks_the_card_and_keeps_it(self):
        self.card.update({"state": "failed", "headMoved": True, "movedTo": tw.sha("b")[:7]})
        self.w.on_lifecycle({"session_id": SID, "kind": "trashed"})
        c = self.w.store.items[K17]
        self.assertEqual(c["state"], "failed")
        self.assertEqual(c["sessionClosed"]["session"], SID)
        self.assertNotIn("closed", c)
        self.assertEqual(summary(self.w.page_item(c, 0))["sessionGone"]["session"], SID)
        self.assertNotEqual(c["updatedAt"], SEEN)
        self.assertIn("start a new review", self.events("session_closed")[-1]["draft"])
        # Review again is offered and works
        self.assertTrue(self.w.page_card(c)["again"])  # the page offers Review again
        self.click("review_again")
        self.assertTrue(self.events("review_again"))

    def test_a_card_waiting_on_its_session_for_a_send_back_answer_comes_back(self):
        self.card.update({"state": "with_reviewer", "decision": {"action": "send_back", "reason": "Why?"}})
        self.w.on_lifecycle({"session_id": SID, "kind": "trashed"})
        c = self.w.store.items[K17]
        self.assertEqual((c["state"], c["decision"], c["pinned"]), ("open", None, True))
        self.assertIn("closed before it answered", c["result"])

    def test_every_way_a_session_goes_leaves_the_card(self):
        del self.w.store.data["sessions"][SID]
        self.w.sync_sessions()  # neither listed nor tracked
        self.assertEqual(self.w.store.items[K17]["state"], "open")
        self.card["session"] = SID
        self.w.store.data["sessions"][SID] = {"session": SID, "state": "carded", "kind": "pr", "num": 17, "repo": REPO}
        self.rows = [{"id": SID, "title": "Review", "status": "Idle", "trashed": True}]
        self.w.forget_gone(self.rows, {"session": None, "old": set(), "sessions": {SID}})
        self.assertNotIn(SID, self.w.store.data["sessions"])
        self.assertEqual(self.w.store.items[K17]["state"], "open")

    def test_a_listed_session_stays(self):
        self.rows = [{"id": SID, "title": "Review", "status": "Idle"}]
        self.w.sync_sessions()
        self.assertEqual((self.card["state"], self.card["session"]), ("open", SID))

    def test_sessions_trashed_while_the_plugin_was_off_go_at_startup_before_the_read(self):
        order = []
        self.w.refresh = lambda force: order.append(("read", sorted(self.w.store.data["sessions"])))
        self.w.start()
        self.assertEqual(order, [("read", [])])
        self.assertEqual(self.w.store.items[K17]["state"], "open")

    def test_a_decided_card_stays_where_it_is(self):
        for state in ("done", "working"):
            self.card.update({"state": state, "session": SID})
            self.w.session_gone_from_card(self.card, "trashed")
            self.assertEqual(self.card["state"], state)
            self.assertNotIn("sessionClosed", self.card)

    # cards an earlier version closed this way
    def test_bring_back_of_a_card_closed_with_its_draft_carded_returns_it_at_once(self):
        self.closed_earlier()
        c = self.click("bring_back")
        self.assertEqual((c["state"], c["pinned"], c["body"]), ("open", True, "LGTM"))
        self.assertNotIn("closed", c)
        self.assertFalse(self.events("revive"))  # nothing to restore from aoe's trash
        self.assertFalse([m for m, _ in self.calls if m == "sessions.list"])
        self.assertEqual(self.events("revived")[-1]["note"], "back without its session")
        self.assertEqual(self.click("set_aside")["state"], "set_aside")

    def test_the_orchestrators_revive_of_such_a_card_works_too(self):
        from tests.review.compat import commands
        self.closed_earlier()
        out = commands.run(self.w, "review.card.revive", {"key": K17})
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.card["state"], "open")

    def test_a_closed_card_with_no_usable_draft_still_restores_its_session(self):
        self.w.cfg["profile"] = "work"
        self.closed_earlier()
        self.card["noDraft"] = True
        self.rows = [{"id": SID, "title": "Review", "status": "Idle", "trashed": True}]
        c = self.click("bring_back")
        self.assertEqual((c["state"], c["closed"]["revive"]), ("closed", "asked"))
        (ev,) = self.events("revive")
        self.assertEqual(ev["run"], f"aoe -p work session restore {SID}")
        self.rows = [{"id": SID, "title": "Review", "status": "Idle"}]
        self.w.sync_sessions()
        self.assertEqual((c["state"], c["session"], c["pinned"]), ("open", SID, True))

    def test_a_closed_card_with_no_usable_draft_whose_session_was_purged_asks_for_a_new_review(self):
        self.closed_earlier()
        self.card["noDraft"] = True
        c = self.click("bring_back")
        self.assertEqual((c["state"], c["noDraft"]), ("failed", True))
        self.assertIn("permanently deleted", c["result"])
        (ev,) = self.events("review_again")
        self.assertEqual((ev["num"], ev["head"]), (17, tw.sha("a")[:7]))

    def test_start_a_new_review_is_a_dashboard_click(self):
        self.w.decide({"key": K17, "action": "review_again", "reason": "", "origin": "worker"})
        self.assertFalse(self.events("review_again"))

    def test_a_card_whose_session_stopped_can_still_be_decided(self):
        self.w.handle("session.status.changed", {"session_id": SID, "to": "Error", "error": "agent exited"})
        (ev,) = self.events("review_status")
        self.assertEqual((ev["status"], ev["why"], ev["key"]), ("Error", "agent exited", K17))
        self.card["state"] = "open"
        self.assertEqual(self.click("approve")["state"], "decided")  # carrying it out needs no session

    def test_a_question_on_a_card_with_no_session_goes_to_the_orchestrator(self):
        del self.card["session"]
        self.card["state"] = "open"
        self.w.store.data["sessions"].clear()
        self.click("send_back", "Is the retry path covered?")
        (ev,) = self.events("followup")
        self.assertEqual((ev["key"], ev["note"], ev["fix"]), (K17, "Is the retry path covered?", "review.card.put"))
        self.assertEqual(self.card["state"], "with_reviewer")
        self.assertFalse([m for m, _ in self.calls if m == "sessions.turn.send"])


if __name__ == "__main__":
    unittest.main()
