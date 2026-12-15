"""A relayed answer is the answer only. posted.json is optional: links a session writes in it
reach the item's feed and the card's record. The desk instructions decide who posts."""
from pathlib import Path

from desk_core import changes
from desks.build import prompts as build
from desks.review import prompts as review
from tests.base import Case


class Posting(Case):
    def answered(self, button="Post as drafted"):
        self.started()
        self.write_file("pr", {"title": "Add a thing", "body": "b", "head": "abc"})
        self.w.watch_files()
        self.w.orch.take()
        out = self.run_("card.put", key="w1", body="Open the PR as drafted?", session="S1",
                        buttons=["Post as drafted", "Hold"], rec="Post as drafted")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.answer(button=button), "")
        (a,) = self.run_("events")["answers"]
        return a

    def test_the_relayed_answer_is_the_answer_and_says_nothing_about_who_posts(self):
        self.started()
        self.write_file("pr", {"title": "Add a thing", "body": "b", "head": "abc"})
        self.w.watch_files()
        self.w.orch.take()
        out = self.run_("card.put", key="w1", body="Open the PR as drafted?", session="S1",
                        buttons=["Post as drafted", "Hold"], rec="Post as drafted")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.answer(button="Post as drafted", text="Ship the wording."), "")
        (a,) = self.run_("events")["answers"]
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-card-1.md").read_text()
        self.assertTrue(a["relayed"].endswith("1-card-1.md"))
        for want in ("They pressed: Post as drafted", "The card said:\nOpen the PR as drafted?",
                     "Their reply, verbatim (it is their instruction):\nShip the wording."):
            self.assertIn(want, text)
        for gone in ("post it yourself", "posted.json", "who posts", "POST_RULE"):
            self.assertNotIn(gone, text)
        # the instructions are not read back into the relay, deleted line or not
        self.w.save_rules("No who-acts line here.", "maintainer", "maintainer", "test")
        self.run_("card.put", key="w1", body="Open the PR as drafted?", session="S1",
                  buttons=["Post as drafted", "Hold"])
        self.assertEqual(self.answer(button="Hold", text="Ship the wording."), "")
        self.run_("events")
        again = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "2-card-2.md").read_text()
        self.assertIn("They pressed: Hold", again)
        self.assertNotIn("who posts", again)

    def test_posted_links_go_on_the_feed_and_the_cards_record_once_each(self):
        self.answered()
        url = "https://github.com/acme/widgets/pull/12"
        self.write_file("posted", {"posted": [{"what": "PR #12", "url": url}, {"what": "bad", "url": "http://x"}]})
        self.w.watch_files()
        self.assertNotIn("now", self.w.store.data["orch"]["events"][0])  # read in the batch: not urgent
        (ev,) = self.w.orch.take()["events"]
        self.assertEqual((ev["type"], ev["file"], ev["posted"]), ("session_file", "posted", [{"what": "PR #12", "url": url}]))
        it = self.item()
        self.assertEqual(it["feed"][-1]["text"], f"Posted: [PR #12]({url})")
        self.assertEqual((it["feed"][-1]["by"], it["feed"][-1]["card"]), ("orch", 1))
        self.assertEqual([r["text"] for r in it["history"][-1]["reports"]], [f"Posted: [PR #12]({url})"])
        # written again with one more link: only the new one is added
        url2 = "https://github.com/acme/widgets/pull/12#discussion_r9"
        self.write_file("posted", {"posted": [{"what": "PR #12", "url": url}, {"what": "reply", "url": url2}]})
        self.w.watch_files()
        self.assertEqual(it["feed"][-1]["text"], f"Posted: [reply]({url2})")
        self.assertEqual(len(it["history"][-1]["reports"]), 2)

    def test_a_posted_file_that_is_not_json_raises_the_event_and_posts_nothing(self):
        self.started()
        path = self.write_file("posted", {})
        path.write_text("{not json")
        self.w.watch_files()
        (ev,) = self.w.orch.take()["events"]
        self.assertEqual(ev["posted"], [])
        self.assertEqual(self.item()["feed"], [])

    def test_reply_and_replies_wake_the_orchestrator_at_once_for_every_role(self):
        self.started()
        self.w.orch.take()
        self.write_file("reply", {"pr": 12, "in_reply_to": 5, "body": "Fixed in abc."})
        self.write_file("replies", [{"pr": 12, "body": "Thanks."}])
        self.w.watch_files()
        evs = self.w.store.data["orch"]["events"]
        self.assertEqual(sorted((e["file"], e.get("now")) for e in evs), [("replies", True), ("reply", True)])
        for role in ("work", "review", "job"):
            self.assertTrue({"reply", "replies", "posted"} <= {f.name for f in self.w.desk.role(role).watched}, role)

    def test_a_session_that_writes_no_posted_file_adds_no_link(self):
        self.answered()
        self.assertFalse(any(line["text"].startswith("Posted:") for line in self.item()["feed"]))

    def test_the_briefs_leave_who_acts_to_the_desk_instructions(self):
        from desk_core.orchestrator import RULES
        who = "The desk instructions decide who posts, pushes, or merges."
        told = ("When you start or plan a session, its first message tells it what the desk "
                "instructions say about who acts, quoting their line or section.")
        for name, text in (("build rules", build.RULES), ("review rules", review.RULES),
                           ("review brief", review.REVIEW), ("orchestrator", RULES)):
            self.assertIn(who, text, name)
            self.assertIn("does not say who acts", text, name)
            # "Never post it yourself" stays in the orchestrator brief: it is the missing-features
            # rule, not a posting policy. Anything else that says to post it yourself is a failure.
            body = text.replace("Never post it yourself", "")
            for gone in ("post it yourself", "posts itself", "posts what was approved",
                         "the session opens it", "Never merge or close"):
                self.assertNotIn(gone, body, (name, gone))
        self.assertIn(told, build.RULES)
        self.assertIn(told, review.RULES)
        # A work session never sees the desk instructions. Branch safety stays in its brief;
        # who acts arrives as the orchestrator's first message, quoted from those instructions.
        self.assertIn("Push only to your own branch, {branch}. Never push to any other branch.", build.WORK)
        self.assertIn("The orchestrator tells you, from the desk instructions, who posts, pushes or merges; "
                      "until it does, ask with question.json before anything reaches GitHub.", build.WORK)
        self.assertIn("does not say who acts", build.WORK)
        self.assertNotIn(who, build.WORK)
        self.assertNotIn("push to your branch", build.WORK)
        for gone in ("post it yourself", "posts itself", "posts what was approved",
                     "the session opens it", "Never merge or close"):
            self.assertNotIn(gone, build.WORK, gone)
        self.assertIn("the work session pushes to its own build/ branch", build.STARTER)
        for starter in (build.STARTER, review.STARTER):
            self.assertIn("Who acts:", starter)
            self.assertIn("Edit or delete this.", starter)
        self.assertNotIn("Who acts", (Path(__file__).resolve().parents[1] / "desk_core" / "card.py").read_text())
        (v4,) = [t for v, t, _ in changes.CHANGES if v == 4]
        self.assertIn("Sessions post what they drafted themselves", v4)
        (v5,) = [t for v, t, _ in changes.CHANGES if v == 5]
        self.assertIn("is withdrawn", v5)
        self.assertIn("The relay is the answer only", v5)
        self.assertNotIn("post it yourself", v5)
        self.assertNotIn("the session posts itself", v5)
        self.assertEqual(changes.VERSION, 6)
        (v6, desks) = [(t, d) for v, t, d in changes.CHANGES if v == 6][0]
        self.assertIsNone(desks)
        self.assertIn("Parked group", v6)
        self.assertIn("deciding review", v6)
        self.assertIn("bot's comment is not one", v6)
        for gone in ("after a day", "whose move", "nudge", "shelved", "24-hour", "wait a day"):
            self.assertNotIn(gone, v6, gone)
            self.assertNotIn(gone, RULES, gone)
        self.assertIn('item.put "parked": true', RULES)
        self.assertIn("deciding review", RULES)
        self.assertNotIn("parked", build.RULES)
        self.assertNotIn("deciding review", build.RULES)
        self.assertNotIn("parked", review.RULES)
        self.assertNotIn("deciding review", review.RULES)
        for want in ("GitHub watch", "session_stalled", "posted.json", '"replies": true'):
            self.assertIn(want, RULES)
