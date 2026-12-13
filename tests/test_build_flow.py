"""Milestone 1 through the core: new work or an issue, a Start card, a work session, Plan and
Decision cards relayed into it, a Demo card, an Open PR card, a Reply card, a Merge card, and the
purge once the PR merges. Every write is a guarded step of a decision the maintainer clicked."""
import json
import os
import time
from datetime import timedelta

from desk_core import flow
from desk_core.facts import iso
from tests.base import BRANCH, REPO, Case, issue_of
from tests.helpers import sha

PULL = f"https://github.com/{REPO}/pull/41"


class NewWork(Case):
    def test_the_new_work_box_makes_an_idea_and_wakes_the_orchestrator(self):
        self.w.intake({"text": "  Add a dark theme\nto the settings page ", "origin": "dashboard"})
        it = self.item()
        self.assertEqual((it["stage"], it["state"], it["title"]), ("idea", "active", "Add a dark theme to the settings page"))
        (ev,) = self.w.store.data["orch"]["events"]
        self.assertEqual((ev["type"], ev["key"], ev.get("now")), ("intake", "w1", True))
        self.assertIn("Add a dark theme\nto the settings page", ev["text"])

    def test_the_box_takes_only_a_signed_in_click_and_a_desk_that_is_set_up(self):
        self.w.intake({"text": "x", "origin": "token"})
        self.assertIn("signed-in", self.w.msgs["intake"][0])
        self.w.store.data["instructions"] = None
        self.w.intake({"text": "x", "origin": "dashboard"})
        self.assertIn("Set the desk up", self.w.msgs["intake"][0])
        self.assertEqual(self.w.store.items, {})

    def test_a_start_card_on_the_intake_item_reads_its_issue(self):
        self.w.intake({"text": "#7", "origin": "dashboard"})
        out = self.run_("card.put", key="w1", kind="start", repo=REPO, issue="#7", body="Start #7?")
        self.assertTrue(out["ok"], out)
        it = self.item()
        self.assertEqual((it["stage"], it["state"], it["issue"], it["title"], it["author"]),
                         ("idea", "open", 7, "Add a thing", "grace"))  # the stage stays until the orchestrator sets one

    def test_a_start_card_with_no_key_creates_the_item_and_is_checked(self):
        self.start_card()
        self.assertEqual(self.item()["by"], "orchestrator")
        self.assertIn("has an item already", self.run_("card.put", kind="start", repo=REPO, issue=7, body="x")["error"])
        self.assertTrue(self.run_("card.put", kind="start", repo="else/where", body="x", title="t")["ok"])  # watched or not
        self.assertIn("repo: owner/repo", self.run_("card.put", kind="start", repo="nope", body="x", title="t")["error"])
        self.gh[f"repos/{REPO}/issues/8"] = issue_of(8, state="closed")
        self.assertIn("is closed", self.run_("card.put", kind="start", repo=REPO, issue=8, body="x")["error"])
        self.assertIn("kind: one of start, question", self.run_("card.put", kind="plan", body="x")["error"])
        self.assertIn("title", self.run_("card.put", kind="start", repo=REPO, body="x")["error"])


class Start(Case):
    def test_a_click_records_a_decision_and_posts_nothing(self):
        self.start_card()
        self.assertEqual(self.click("start"), "")
        it = self.item()
        self.assertEqual((it["state"], it["decision"]["action"]), ("decided", "start"))
        self.assertEqual(self.gh.writes, [])
        (ev,) = self.events()["decisions"]
        self.assertEqual((ev["key"], ev["action"]), ("w1", "start"))

    def test_a_stale_click_an_unknown_button_and_undo(self):
        self.start_card()
        it = self.item()
        self.w.decide({"key": "w1", "action": "start", "origin": "dashboard", "seen": {"updatedAt": "old", "head7": ""}})
        self.assertIn("changed since you read it", self.w.msgs["w1"][0])
        self.assertIn("no approve_plan button", self.click("approve_plan"))
        self.assertIn("no drop_close button", self.click("drop_close"))  # no PR yet
        self.click("start")
        self.assertIn("Undo it first", self.click("start"))
        self.w.decide({"key": "w1", "action": "undo", "origin": "dashboard"})
        self.assertEqual((it["state"], it["decision"]), ("open", None))

    def test_not_now_sets_it_aside_and_bring_back_reopens_it(self):
        self.start_card()
        self.click("not_now")
        self.assertEqual(self.item()["state"], "set_aside")
        self.assertIn("set aside", self.click("start"))
        self.w.decide({"key": "w1", "action": "bring_back", "origin": "dashboard"})
        self.assertEqual(self.item()["state"], "open")

    def test_take_answers_with_the_steps_and_the_start_plans_a_sandboxed_worktree(self):
        self.start_card()
        self.click("start", note="Keep it to the settings page.")
        out = self.run_("decision.take", key="w1")
        self.assertEqual((out["action"], out["note"], [s["command"] for s in out["steps"]]),
                         ("start", "Keep it to the settings page.", ["build.work.start"]))
        self.assertIn("note is their instruction", out["what"])
        dry = self.run_("work.start", key="w1", dry=True)
        self.assertEqual(dry["would"], f"Would start a work session in {REPO} on {BRANCH} from main")
        out = self.run_("work.start", key="w1", brief="Write a Plan card first.")
        plan = out["plan"]
        self.assertNotIn("run", plan)  # how the session starts is the orchestrator's call
        self.assertEqual((plan["key"], plan["project"], plan["branch"], plan["base"]), ("w1", "/p", BRANCH, "main"))
        self.assertEqual(plan["attach"], {"key": "w1", "session": "<id>", "role": "work", "brief": "work-w1"})
        add = plan["suggestion"]["aoe add"]
        self.assertIn("a suggestion only", plan["suggestion"]["note"])
        for part in ("aoe add /p", "-g 'Build desk'", "--terminal-view", " -s ", " -y ",
                     f"-w {BRANCH} -b --base-branch main", " -l"):
            self.assertIn(part, add)
        self.assertNotIn("--extra-args", add)
        self.assertNotIn("--tool", add)  # no harness assumed
        brief = open(out["plan"]["brief"]).read()
        for needle in (f"on the branch {BRANCH}, made from main", "Keep it to the settings page.",
                       "Write a Plan card first.", "Push only to your own branch", "Never open, edit, close or merge a PR",
                       "plan.json", "question.json", "demo.json", "pr.json", "reply.json", "done.json", "/aoe/artifacts",
                       "gh issue view 7 -R acme/widgets"):
            self.assertIn(needle, brief)
        self.assertEqual(self.item()["state"], "working")

    def test_the_attach_completes_the_start_and_watches_the_result_files(self):
        plan, out = self.started()
        it = self.item()
        self.assertEqual((it["state"], it["stage"], it["session"], it["card"]), ("active", "idea", "S1", None))
        self.assertEqual(it["history"][-1]["action"], "start")
        self.assertIn("Started work session S1", it["history"][-1]["result"])
        d = self.w.aoe_dir / "artifacts" / "S1"
        self.assertEqual((d / "brief.md").read_text(), open(plan["plan"]["brief"]).read())
        self.assertEqual(sorted(out["results"]), ["demo", "done", "plan", "pr", "question", "reply"])
        self.assertIn("Read /aoe/artifacts/brief.md", out["send"])
        self.events()
        self.write_file("plan", {"summary": "s", "plan": "p"})
        self.w.watch_files()
        (ev,) = self.events()["events"]
        self.assertEqual((ev["type"], ev["key"], ev["file"]), ("session_file", "w1", "plan"))
        self.w.watch_files()
        self.assertEqual(self.events()["events"], [])  # told once per write
        self.write_file("question", {"question": "q"})
        self.w.watch_files()
        self.assertTrue(self.w.store.data["orch"]["events"][-1]["now"])  # a question wakes it at once

    def test_the_guards_refuse_and_the_card_fails_with_their_words(self):
        for setup, words in (
                (lambda: self.w.store.data["sessions"].update({f"X{i}": {"session": f"X{i}"} for i in range(3)}),
                 "Not started: session limit, 3 sessions count toward the cap of 3; a session counts until it is purged."),
                (lambda: setattr(self.w, "disk_free_gb", lambda: 12.0), "Not started: disk low"),
                (lambda: self.gh.__setitem__(f"repos/{REPO}/issues/7", issue_of(7, state="closed")),
                 "Not started: issue #7 is closed."),
                (lambda: setattr(self.w, "projects", []), "Not started: no registered aoe project")):
            with self.subTest(words=words):
                self.setUp()
                self.start_card()
                self.click("start")
                self.run_("decision.take", key="w1")
                import desk_core.worker as W
                floor, W.DISK_FLOOR_GB = W.DISK_FLOOR_GB, 40
                try:
                    setup()
                    out = self.run_("work.start", key="w1")
                finally:
                    W.DISK_FLOOR_GB = floor
                self.assertFalse(out["ok"])
                self.assertIn(words, out["error"])
                self.assertEqual((self.item()["state"], self.item()["result"][:len(words)]), ("failed", words))

    def test_no_cap_in_the_instructions_starts_nothing(self):
        self.w.store.data["instructions"] = "No cap here."
        self.start_card()
        self.click("start")
        self.run_("decision.take", key="w1")
        self.assertIn("name no session cap", self.run_("work.start", key="w1")["error"])

    def test_an_effect_the_decision_did_not_ask_for_is_refused(self):
        self.start_card()
        self.click("start")
        self.assertIn("take the decision first", self.run_("work.start", key="w1")["error"])
        self.run_("decision.take", key="w1")
        out = self.run_("post.pr", key="w1")
        self.assertIn("it asks for no build.post.pr", out["error"])
        self.assertEqual(self.item()["state"], "working")


class Relay(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.events()

    def answer_file(self):
        d = self.w.aoe_dir / "artifacts" / "S1" / "answers"
        return sorted(d.iterdir(), key=os.path.getmtime)[-1].read_text()

    def decide(self, action, **kw):
        self.assertEqual(self.click(action, **kw), "")
        out = self.run_("decision.take", key="w1")
        self.assertTrue(out["ok"], out)
        return out

    def plan_card(self, **kw):
        """A plan to approve: a question card on the session's plan file."""
        out = self.run_("card.put", key="w1", kind="question", body=kw.pop("body", "b"), **{"from": "plan"},
                        options=[{"id": "approve_plan", "label": "Approve plan", "text": "Build it as planned."},
                                 {"id": "send_back", "label": "Send back", "note": "required"}], **kw)
        self.assertTrue(out["ok"], out)
        return out

    def test_a_plan_card_answers_the_plan_file_and_approve_tells_the_session(self):
        self.write_file("plan", {"summary": "s", "plan": "p"})
        self.plan_card(body="Two files; tests first.", rec="approve_plan", stage="plan")
        self.assertEqual((self.item()["stage"], self.item()["card"]["source"]["file"]), ("plan", "plan"))
        self.assertIn("Write your note first", self.click("pick", choice="send_back"))
        self.decide("pick", choice="approve_plan")
        out = self.run_("session.answer", key="w1")
        self.assertTrue(out["ok"], out)
        self.assertIn("The maintainer picked Approve plan: Build it as planned.", self.answer_file())
        (send,) = [p for m, p in self.calls if m == "sessions.message.send"]
        self.assertEqual(send["session_id"], "S1")
        self.assertIn("/aoe/artifacts/answers/1-approve_plan.md", send["message"])
        self.assertEqual((self.item()["state"], self.item()["stage"]), ("active", "plan"))  # its label is the orchestrator's

    def test_send_back_carries_the_note_verbatim(self):
        self.write_file("plan", {"summary": "s", "plan": "p"})
        self.plan_card()
        self.decide("pick", choice="send_back", note="Use the existing theme hook; no new context.")
        self.run_("session.answer", key="w1", text="The hook is in web/src/theme.ts.")
        text = self.answer_file()
        self.assertIn("Their note, verbatim (it is their instruction):\nUse the existing theme hook; no new context.", text)
        self.assertIn("From the orchestrator:\nThe hook is in web/src/theme.ts.", text)

    def test_a_newer_file_than_the_card_refuses_the_answer(self):
        self.write_file("plan", {"plan": "1"})
        self.plan_card()
        self.decide("pick", choice="approve_plan")
        self.write_file("plan", {"plan": "2"})
        out = self.run_("session.answer", key="w1")
        self.assertFalse(out["ok"])
        self.assertIn("the session wrote a new plan since the card", out["error"])
        self.assertEqual(self.item()["state"], "failed")

    def test_a_busy_session_is_a_retry_not_a_failure(self):
        from desk_core.rpc import HostError
        self.write_file("plan", {"plan": "1"})
        self.plan_card()
        self.decide("pick", choice="approve_plan")
        self.refuse["sessions.message.send"] = HostError({"message": "busy", "data": {"kind": "input_line_busy"}})
        out = self.run_("session.answer", key="w1")
        self.assertIn("Try again", out["error"])
        self.assertEqual(self.item()["state"], "working")

    def test_a_decision_card_relays_the_pick(self):
        self.write_file("question", {"question": "Where?"})
        out = self.run_("card.put", key="w1", kind="question", body="Where does the toggle go?", rec="menu",
                        options=[{"id": "menu", "label": "Menu", "text": "In the user menu"},
                                 {"id": "page", "label": "Settings", "text": "On the settings page"}], **{"from": "question"})
        self.assertTrue(out["ok"], out)
        acts = [a for a in flow.buttons(self.w.desk, self.item()) if a["action"] == "pick"]
        self.assertEqual([(a["choice"], a["label"], a["note"]) for a in acts],
                         [("menu", "Menu", "optional"), ("page", "Settings", "optional")])
        self.assertIn("pick one of the card's options", self.click("pick", choice="nope"))
        self.decide("pick", choice="page")
        self.run_("session.answer", key="w1")
        self.assertIn("The maintainer picked Settings: On the settings page.", self.answer_file())
        self.assertIn("2 to 6", self.run_("card.put", key="w1", kind="question", body="b", options=[])["error"])

    def test_a_demo_card_shows_the_sessions_pick(self):
        d = self.w.aoe_dir / "artifacts" / "S1"
        d.mkdir(parents=True, exist_ok=True)
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
        (d / "shot.png").write_bytes(png)
        (d / "demo.mp4").write_bytes(b"not really a video")
        self.write_file("demo", {"media": [{"file": "shot.png"}]})
        out = self.run_("card.put", key="w1", kind="question", body="It works.", **{"from": "demo"},
                        options=[{"id": "demo_ok", "label": "Looks right", "text": "Finish and write pr.json."},
                                 {"id": "send_back", "label": "Send back", "note": "required"}],
                        media=[{"file": "shot.png", "caption": "The toggle"},
                               {"file": "demo.mp4", "caption": "Turning it on", "link": f"{PULL}#issuecomment-1"},
                               {"file": "../d.json"}])
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["warnings"]), 1)
        self.w.focus({"key": "w1"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        img, vid = page["media"]["items"]
        self.assertTrue(img["src"].startswith("data:image/png;base64,"))
        self.assertEqual(img["caption"], "The toggle")
        self.assertEqual((vid["kind"], vid["link"]), ("video", f"{PULL}#issuecomment-1"))
        self.assertIn("cannot play video", vid["why"])
        self.decide("pick", choice="demo_ok")
        self.run_("session.answer", key="w1")
        self.assertIn("write pr.json", self.answer_file())


class OpenPr(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.branch_at("b")
        self.gh[f"repos/{REPO}/pulls?head=acme:{BRANCH}&state=open"] = []
        self.gh.answers[f"repos/{REPO}/pulls"] = {"number": 41, "html_url": PULL}
        self.write_file("pr", {"title": "feat: dark theme", "body": "Adds it.", "head": sha("b")})
        out = self.run_("card.put", key="w1", kind="pr", body="Ready to open.",
                        shown={"title": "feat: dark theme", "body": "Adds it.\n\nCloses #7"}, head=sha("b")[:7])
        self.assertTrue(out["ok"], out)

    def open(self, action="open_pr", **kw):
        self.assertEqual(self.click(action, **kw), "")
        out = self.run_("decision.take", key="w1")
        self.assertEqual([s["command"] for s in out["steps"]], ["build.post.pr", "build.session.answer"])
        return out

    def test_open_pr_posts_the_shown_text_from_the_branch_then_tells_the_session(self):
        c = self.item()["card"]
        self.assertEqual(c["head"], sha("b"))
        self.open()
        out = self.run_("post.pr", key="w1", dry=True)
        self.assertIn("Would open a PR from build/w1-add-a-thing into main", out["would"])
        out = self.run_("post.pr", key="w1")
        self.assertEqual((out["pr"], out["next"]), (41, ["build.session.answer"]))
        (w,) = self.gh.writes
        self.assertEqual(w, ("POST", f"repos/{REPO}/pulls", {"title": "feat: dark theme", "body": "Adds it.\n\nCloses #7",
                                                              "head": BRANCH, "base": "main", "draft": False}))
        self.run_("session.answer", key="w1")
        it = self.item()
        self.assertEqual((it["pr"], it["stage"], it["state"], it["url"]), (41, "idea", "active", PULL))
        msg = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-open_pr.md").read_text()
        self.assertIn(f"The desk opened PR #41 from your branch: {PULL}", msg)

    def test_with_no_note_the_text_is_the_cards(self):
        self.open()
        out = self.run_("post.pr", key="w1", body="Something else")
        self.assertIn("the body posted is the one the card showed", out["error"])
        self.assertEqual(self.gh.writes, [])

    def test_a_note_changes_the_text_and_the_result_shows_it(self):
        self.open("open_draft", note="Say it is behind a flag.")
        self.run_("post.pr", key="w1", body="Adds it behind a flag.\n\nCloses #7")
        self.assertTrue(self.gh.writes[0][2]["draft"])
        self.run_("session.answer", key="w1")
        self.assertIn("Adds it behind a flag.", self.item()["result"])
        self.assertIn("adjusted to your note", self.item()["result"])

    def test_a_moved_branch_or_an_open_pr_refuses(self):
        self.open()
        self.branch_at("c")
        out = self.run_("post.pr", key="w1")
        self.assertIn("Not opened: the branch is at ccccccc now; the card showed bbbbbbb.", out["error"])
        self.assertEqual(self.item()["state"], "failed")
        self.assertEqual(self.gh.writes, [])

    def test_a_pr_already_open_refuses(self):
        self.open()
        self.gh[f"repos/{REPO}/pulls?head=acme:{BRANCH}&state=open"] = [{"number": 40}]
        self.assertIn("PR #40 is open for build/w1-add-a-thing already", self.run_("post.pr", key="w1")["error"])

    def test_a_head_the_session_did_not_push_yet_is_no_card(self):
        out = self.run_("card.put", key="w1", kind="pr", body="b", shown={"title": "t", "body": "b"}, head="1234567")
        self.assertIn("has pushed since it wrote pr.json", out["error"])


class Review(Case):
    """The PR is open: replies, ready, the merge card, and the end."""

    def setUp(self):
        super().setUp()
        self.started()
        it = self.item()
        it.update({"pr": 41, "num": 41, "prUrl": PULL, "url": PULL, "head": sha("b"), "stage": "review"})
        self.pull = {"number": 41, "state": "open", "draft": False, "head": {"sha": sha("b"), "ref": BRANCH},
                     "base": {"ref": "main"}, "user": {"login": "alice"}, "mergeable": True, "mergeable_state": "clean",
                     "html_url": PULL}
        self.gh[f"repos/{REPO}/pulls/41"] = self.pull
        self.thread = {"id": "T1", "isResolved": False,
                       "comments": {"nodes": [{"databaseId": 900, "createdAt": "2026-12-12T10:00:00Z"}]}}
        self.gh.gql = lambda q, v: {"repository": {"pullRequest": {"reviewThreads": {"nodes": [self.thread]}}}}
        self.events()

    def reply_card(self, comment=900):
        self.write_file("reply", {"comment": comment, "reply": "Fixed in the last push."})
        return self.run_("card.put", key="w1", kind="reply", body="Grace asked about the name.", comment=comment,
                         shown={"reply": "Fixed in the last push."})

    def test_post_reply_answers_the_thread(self):
        self.assertTrue(self.reply_card()["ok"])
        self.click("post_reply")
        self.run_("decision.take", key="w1")
        self.assertTrue(self.run_("post.reply", key="w1")["ok"])
        self.assertEqual(self.gh.writes, [("POST", f"repos/{REPO}/pulls/41/comments/900/replies",
                                           {"body": "Fixed in the last push."})])
        self.run_("session.answer", key="w1")
        self.assertEqual(self.item()["state"], "active")

    def test_a_resolved_thread_or_a_newer_comment_refuses(self):
        self.reply_card()
        self.click("post_reply")
        self.run_("decision.take", key="w1")
        self.thread["comments"]["nodes"].append({"databaseId": 901, "createdAt": "2026-12-12T11:00:00Z"})
        self.assertIn("someone commented since the card", self.run_("post.reply", key="w1")["error"])
        self.setUp()
        self.reply_card()
        self.click("post_reply")
        self.run_("decision.take", key="w1")
        self.thread["isResolved"] = True
        self.assertIn("resolved since the card", self.run_("post.reply", key="w1")["error"])
        self.assertEqual(self.gh.writes, [])

    def test_leave_it_posts_nothing(self):
        self.reply_card()
        self.click("leave_reply")
        out = self.run_("decision.take", key="w1")
        self.assertEqual([s["command"] for s in out["steps"]], ["build.session.answer"])

    def test_mark_ready_refuses_on_failing_required_checks(self):
        self.pull["draft"] = True
        self.item()["prDraft"] = True
        self.branch_at("b")
        self.write_file("pr", {"title": "t"})
        self.run_("card.put", key="w1", kind="pr", body="Ready?", shown={"title": "t", "body": "b"})
        labels = [a["action"] for a in flow.buttons(self.w.desk, self.item())]
        self.assertEqual(labels[:2], ["pr_ready", "edit_pr"])
        self.click("pr_ready")
        self.run_("decision.take", key="w1")
        self.gh[f"repos/{REPO}/rules/branches/main"] = [
            {"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "test"}]}}]
        self.gh[f"repos/{REPO}/commits/{sha('b')}/check-runs?per_page=100"] = {"check_runs": [
            {"name": "test", "status": "completed", "conclusion": "failure"},
            {"name": "lint", "status": "completed", "conclusion": "failure"}]}
        out = self.run_("pr.ready", key="w1")
        self.assertIn("required checks failing: test: failure.", out["error"])
        self.assertEqual(self.gh.readied, [])

    def test_the_merge_card_and_the_merge(self):
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [{"user": {"login": "grace"}, "state": "APPROVED",
                                                      "commit_id": sha("b"), "submitted_at": "2026-12-12T09:00:00Z"}]
        self.gh[f"repos/{REPO}/rules/branches/main"] = [{"type": "merge_queue"}]
        out = self.run_("card.put", key="w1", kind="merge", body="Approved by Grace; green.")
        self.assertTrue(out["ok"], out)
        acts = flow.buttons(self.w.desk, self.item())
        self.assertEqual([(a["action"], a["label"]) for a in acts], [("merge", "Add to the merge queue")])
        self.click("merge")
        self.run_("decision.take", key="w1")
        self.run_("merge", key="w1")
        self.assertEqual(self.gh.merges, [(REPO, "41", sha("b"))])
        self.assertEqual(self.item()["stage"], "review")  # no stage moves by itself
        self.assertEqual(self.item()["history"][-1]["label"], "Add to the merge queue")  # the words clicked

    def test_an_admin_merge_is_offered_only_with_its_reason_behind_a_switch(self):
        self.gh[f"repos/{REPO}/rules/branches/main"] = [{"type": "pull_request", "parameters": {
            "required_approving_review_count": 1}}]
        self.gh[f"repos/{REPO}"] = {"default_branch": "main", "allow_squash_merge": True}
        self.assertIn("cannot merge now", self.run_("card.put", key="w1", kind="merge", body="b")["error"])
        out = self.run_("card.put", key="w1", kind="merge", body="No reviewer this week.",
                        admin={"why": "No other maintainer this week", "bypasses": "the required approval"})
        self.assertTrue(out["ok"], out)
        (adm,) = [a for a in flow.buttons(self.w.desk, self.item()) if a["action"] == "merge_admin"]
        self.assertEqual(adm["switch"], "Merge past branch protection: the required approval")
        self.assertIn("turn the switch on", self.click("merge_admin"))
        self.click("merge_admin", switches={"merge_admin": True})
        self.run_("decision.take", key="w1")
        self.run_("merge.admin", key="w1")
        self.assertEqual(self.gh.merges, [(REPO, "41", sha("b"), "squash", "admin")])

    def test_a_merged_pr_ends_the_item_and_its_session_goes_to_purge(self):
        self.gh[f"repos/{REPO}/pulls?state=open"] = []
        self.gh[f"repos/{REPO}/pulls/41"] = {**self.pull, "state": "closed", "merged_at": "2026-12-13T08:00:00Z"}
        self.w.refresh(force=True)
        it = self.item()
        self.assertEqual((it["state"], it["stage"], it["result"]), ("done", "done", "PR #41 merged."))
        (ev,) = [e for e in self.events()["events"] if e["type"] == "purge"]
        self.assertEqual((ev["session"], ev["run"]), ("S1", "aoe remove --purge --delete-worktree S1"))
        self.assertEqual(self.w.counted_sessions(), 1)  # counted until purged
        st = self.run_("state")
        self.assertEqual((st["items"], st["hidden"]), ([], {"done": 1}))
        self.assertEqual([i["key"] for i in self.run_("state", states=["done"])["items"]], ["w1"])
        it["closedAt"] = iso(self.w.now() - timedelta(days=15))
        self.w.prune()
        self.assertEqual(self.w.store.items, {})

    def test_a_closed_pr_drops_it_and_a_moved_head_withdraws_a_bound_card(self):
        self.branch_at("b")
        self.write_file("pr", {"title": "t"})
        self.run_("card.put", key="w1", kind="pr", body="b", shown={"title": "t", "body": "b"})
        self.gh[f"repos/{REPO}/pulls?state=open"] = [{**self.pull, "head": {"sha": sha("c"), "ref": BRANCH}}]
        self.w.refresh(force=True)
        it = self.item()
        self.assertEqual((it["card"], it["state"], it["head"]), (None, "active", sha("c")))
        self.assertEqual(self.events()["events"][-1]["type"], "head_moved")
        self.gh[f"repos/{REPO}/pulls?state=open"] = []
        self.gh[f"repos/{REPO}/pulls/41"] = {**self.pull, "state": "closed", "closed_at": "2026-12-13T08:00:00Z"}
        self.w.refresh(force=True)
        self.assertEqual((it["state"], it["result"]), ("dropped", "PR #41 closed without merging."))

    def test_drop_and_close_the_pr(self):
        self.branch_at("b")
        self.write_file("pr", {"title": "t"})
        self.run_("card.put", key="w1", kind="pr", body="b", shown={"title": "t", "body": "b"})
        self.click("drop_close")
        out = self.run_("decision.take", key="w1")
        self.assertEqual([s["command"] for s in out["steps"]], ["build.work.drop"])
        self.run_("work.drop", key="w1")
        self.assertEqual(self.gh.writes, [("PATCH", f"repos/{REPO}/pulls/41", {"state": "closed"})])
        it = self.item()
        self.assertEqual((it["state"], it["stage"]), ("dropped", "dropped"))
        self.assertIn("closed PR #41", it["result"])
        self.assertTrue([e for e in self.events()["events"] if e["type"] == "purge" and e["session"] == "S1"])
        self.assertIn("has ended", self.run_("card.put", key="w1", kind="plan", body="b")["error"])


class Page(Case):
    def test_the_page_gets_the_desk_schema_and_the_cards_buttons(self):
        self.start_card()
        self.w.focus({"key": "w1"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        self.assertEqual(page["desk"]["intake"]["label"], "New work")
        self.assertEqual([s["id"] for s in page["desk"]["stages"]][:3], ["idea", "start", "plan"])
        (row,) = page["items"]
        self.assertEqual((row["key"], row["stage"], row["state"], row["card"]["kind"]), ("w1", "idea", "open", "start"))
        f = page["focus"]
        self.assertEqual(f["card"]["body"], "Start #7?")
        self.assertEqual([a["action"] for a in f["card"]["actions"]], ["start", "not_now", "drop"])
        self.assertEqual([bool(a.get("aside")) for a in f["card"]["actions"]], [False, True, False])
        home = [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "home-pane"][-1]
        self.assertEqual(home["blocks"][0]["label"], "1 needs you")
        self.assertEqual(home["blocks"][1]["href"], "/plugins/dev.njbrake.desks/build?link=w1")

    def test_the_payload_stays_under_the_cap(self):
        from desk_core.state import LIMIT, size
        for i in range(400):
            self.w.store.items[f"w{i}"] = {"key": f"w{i}", "title": "x" * 200, "stage": "build", "state": "active",
                                           "result": "y" * 400, "updatedAt": f"2026-12-{i % 28 + 1:02d}"}
        self.w.focus({"key": "w3"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        self.assertLessEqual(size(page), LIMIT)
        self.assertGreater(page["omitted"], 0)
        self.assertEqual(page["focus"]["key"], "w3")


class Files(Case):
    def test_each_role_file_is_noticed_once_per_write(self):
        self.started()
        self.events()
        for name in ("plan", "demo", "pr", "reply", "done"):
            self.write_file(name, {"x": 1})
        self.w.watch_files()
        self.assertEqual(sorted(e["file"] for e in self.events()["events"]), ["demo", "done", "plan", "pr", "reply"])
        time.sleep(0.01)
        p = self.write_file("pr", {"x": 2})
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.w.watch_files()
        self.assertEqual([e["file"] for e in self.events()["events"]], ["pr"])
        self.assertEqual(json.loads(p.read_text()), {"x": 2})
