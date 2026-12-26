"""A relayed answer is the answer only: the desk instructions decide who posts."""
from pathlib import Path

from desks.build import prompts as build
from desks.review import prompts as review
from tests.base import Case


class Posting(Case):
    def test_the_relayed_answer_is_the_answer_and_says_nothing_about_who_posts(self):
        self.started()
        self.write_file("pr", {"title": "Add a thing", "body": "b", "head": "abc"})
        self.w.watch_files()
        self.w.orch.take()
        out = self.run_("card.put", key="w1", body="Open the PR as drafted?", session="S1",
                        buttons=["Post as drafted", "Hold"], rec="Post as drafted")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.answer(button="Post as drafted", text="Ship the wording."), "")
        self.run_("events")
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-card-1.md").read_text()
        for want in ("They pressed: Post as drafted", "The card, as the orchestrator wrote it (it may quote others):\n```\nOpen the PR as drafted?\n```",
                     "Their reply, verbatim (it is their instruction):\nShip the wording."):
            self.assertIn(want, text)
        for gone in ("post it yourself", "who posts", "POST_RULE"):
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
        for gone in ("after a day", "whose move", "nudge", "shelved", "24-hour", "wait a day"):
            self.assertNotIn(gone, RULES, gone)
        self.assertIn('item.put "parked": true', RULES)
        self.assertIn("deciding review", RULES)
        self.assertNotIn("parked", build.RULES)
        self.assertNotIn("deciding review", build.RULES)
        self.assertNotIn("parked", review.RULES)
        self.assertNotIn("deciding review", review.RULES)
        for want in ("GitHub watch", "session_stalled", '"replies": true'):
            self.assertIn(want, RULES)

    def test_watch_files_posted_json(self):
        """Test watch_files for posted.json: feed entry, card report, rewrite adds nothing, 51-URL rewrite does not re-report, long report not cut mid-link, relay record carries head."""
        self.started()
        self.w.orch.take()
        
        # Create an answered card so the report goes to its answer record too
        out = self.run_("card.put", key="w1", body="Open the PR as drafted?", session="S1",
                        buttons=["Post as drafted", "Hold"], rec="Post as drafted")
        self.answer(button="Post as drafted", text="Ship the wording.")
        self.run_("events")
        
        # posted.json with two links — both should appear in feed and in the answer record
        self.write_file("posted", {"posted": [{"what": "the PR", "url": "https://example.com/first"},
                                       {"what": "the review", "url": "https://example.com/second"}]})
        self.w.watch_files()
        it = self.item()

        # 1. Feed has a "Posted:" entry with both links
        feed_entries = [e for e in it.get("feed", []) if "Posted:" in (e.get("text") or "")]
        self.assertGreaterEqual(len(feed_entries), 1)
        line = feed_entries[0]["text"]
        self.assertIn("[the PR](https://example.com/first)", line)
        self.assertIn("[the review](https://example.com/second)", line)

        # 2. The answer record gets the report too
        rec = next((h for h in reversed(it.get("history") or []) if h.get("session") == "S1" and h.get("answer")), None)
        self.assertIsNotNone(rec, "should find answered card's record in history")
        self.assertIn("Posted:", rec["reports"][0]["text"])
        self.assertEqual(len(rec["reports"]), 1)

        # 3. The session_file event carries the posted links
        (ev,) = [e for e in self.events()["events"] if e["type"] == "session_file" and e["file"] == "posted"]
        self.assertEqual(ev["posted"],
                         [{"what": "the PR", "url": "https://example.com/first"},
                          {"what": "the review", "url": "https://example.com/second"}])

        # --- test: rewrite adds nothing ---
        n_feed = len(it.get("feed", []))
        self.write_file("posted", {"posted": [{"what": "the PR", "url": "https://example.com/first"},
                                       {"what": "the review", "url": "https://example.com/second"}]})
        self.w.watch_files()
        self.assertEqual(len(self.item().get("feed", [])), n_feed,
                         "rewriting with same content adds nothing new")

        # --- test: 51-URL rewrite does not re-report ---
        rows = [{"what": f"link {i}", "url": f"https://example.com/l{i}"} for i in range(51)]
        self.write_file("posted", {"posted": rows})
        self.w.watch_files()
        it = self.item()
        feed_texts = " | ".join(e.get("text", "") for e in it.get("feed", []) if "Posted:" in e.get("text", ""))
        self.assertNotIn("https://example.com/l0", feed_texts)  # dropped from the last-50 window
        self.assertIn("https://example.com/l1", feed_texts)

        # --- test: long report not cut mid-link ---
        # Two long-ish links that together would exceed LINE_MAX
        rows = [{"what": "w" * 120, "url": "https://example.com/" + "x" * 400},
                {"what": "y" * 120, "url": "https://example.com/" + "y" * 400}]
        self.write_file("posted", {"posted": rows})
        self.w.watch_files()
        it = self.item()
        posted_lines = [e.get("text", "") for e in it.get("feed", []) if "Posted:" in e.get("text", "")]
        self.assertGreaterEqual(len(posted_lines), 1)
        last = posted_lines[-1]  # the latest "Posted:" line
        self.assertIn("[w" + "w" * 119 + "]", last)  # first link included
        self.assertNotIn("y" * 120, last)  # second link not included (doesn't fit)

        # --- test: relay record carries head ---
        self.run_("card.put", key="w1", body="Approve the merge?", session="S1",
                  head="abc123def4567890", buttons=["Approve", "Hold"], rec="Approve")
        self.answer(button="Approve", text="Ship it.")
        self.w.relay_soon = lambda: None  # keep relays in list
        self.w.provider_call("provider.build.events", {})  # trigger take_answer
        relays = self.w.store.data["relays"]
        head_relays = [r for r in relays if r.get("head")]
        self.assertTrue(head_relays, "relay record should carry head")
        self.assertEqual(head_relays[0]["head"], "abc123def4567890")
