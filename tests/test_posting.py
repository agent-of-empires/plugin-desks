"""Sessions post what they drafted once the maintainer's answer approves it: the relayed answer
says so, reply.json and replies.json wake the orchestrator at once, and the links a session
writes in posted.json reach the item's feed and the card's record."""
from desk_core import card as cards
from desk_core import changes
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

    def test_the_relayed_answer_tells_the_session_to_post_after_a_head_check_and_report_the_link(self):
        a = self.answered()
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-card-1.md").read_text()
        self.assertTrue(a["relayed"].endswith("1-card-1.md"))
        self.assertIn("They pressed: Post as drafted", text)
        self.assertIn(cards.POST_RULE, text)
        for want in ("post it yourself", "head and state", "post nothing and write question.json", "posted.json",
                     "nothing they did not approve"):
            self.assertIn(want, text)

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

    def test_the_briefs_say_who_posts(self):
        from desks.build import prompts as build
        from desks.review import prompts as review
        self.assertIn("replies.json", build.WORK)
        self.assertIn("posted.json", build.WORK)
        self.assertIn("Never merge or close a PR", build.WORK)
        self.assertIn("posts what was approved itself", review.RULES)
        self.assertNotIn("Never post anything to GitHub", review.REVIEW)
        (v4,) = [t for v, t, _ in changes.CHANGES if v == 4]
        self.assertIn("Nothing posts without the maintainer's answer on a card", v4)
        for want in ('"replies": true', "github events", "session_stalled", "--delete-worktree"):
            self.assertIn(want, v4)
        self.assertEqual(changes.VERSION, 4)
        from desk_core.orchestrator import RULES
        for want in ("GitHub watch", "session_stalled", "posted.json", '"replies": true'):
            self.assertIn(want, RULES)
