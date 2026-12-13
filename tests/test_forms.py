"""The question card as a form (1 to 4 questions, Submit only when each has an answer, multi,
Other), the task card (Done, Can't do it), the feed of updates, and older one-question cards."""
import io
import json

from desk_core import state
from desk_core.config import Config
from desk_core.store import Store
from desk_core.worker import Worker
from desks.build import DESK
from tests.base import PLAN_Q, REPO, Case, answers, ask

PUSH = ask("Push", "Push the branch now?", {"label": "Push", "description": "Push build/w1 to origin."}, "Not yet",
           rec="Push")
WHO = ask("Who", "Who pushes it?", {"label": "The session", "description": "From its sandbox."},
          {"label": "You", "description": "From your Mac."})
CHECKS = ask("Checks", "Which checks to rerun?", "lint", "unit", "e2e", multi=True)


class Shape(Case):
    def put(self, **kw):
        return self.run_("card.put", key="w1", kind="question", **kw)

    def setUp(self):
        super().setUp()
        self.started()

    def test_the_shape_is_checked_and_nothing_else(self):
        bad = [
            ([], "1 to 4"), ([PUSH, WHO, CHECKS, PLAN_Q, ask("Five", "q", "a", "b")], "1 to 4"),
            ([ask("A header too long", "q", "a", "b")], "at most 12"),
            ([PUSH, {**WHO, "header": "push"}], "each header is its own"),
            ([ask("H", "q", "a")], "2 to 4"), ([ask("H", "q", "a", "b", "c", "d", "e")], "2 to 4"),
            ([ask("H", "q", "a", "A")], "twice"), ([ask("H", "q", "a", "Other")], "Other"),
            ([ask("H", "q", "a", "b", rec="c")], "rec: one of its option labels"),
            ([ask("H", "q", "x" * 61, "b")], "at most 60"),
            ([ask("H", "q", {"label": "a", "description": "d" * 201}, "b")], "at most 200"),
            ([ask("H", "", "a", "b")], '"question"'),
        ]
        for qs, words in bad:
            with self.subTest(words=words, n=len(qs)):
                self.assertIn(words, self.put(questions=qs)["error"])
        out = self.put(questions=[PUSH, WHO])  # no body needed: the questions say it
        self.assertTrue(out["ok"], out)
        (q1, q2) = self.item()["card"]["questions"]
        self.assertEqual((q1["id"], q1["options"][0], q2["id"]),
                         ("q1", {"label": "Push", "text": "Push build/w1 to origin.", "rec": True}, "q2"))

    def test_rec_is_shown_first(self):
        self.put(questions=[ask("H", "q", "a", "b", "c", rec="c")])
        self.assertEqual([o["label"] for o in self.item()["card"]["questions"][0]["options"]], ["c", "a", "b"])


class Submit(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.write_file("question", {"questions": []})
        out = self.run_("card.put", key="w1", kind="question", body="Two things before the PR.", **{"from": "question"},
                        questions=[PUSH, WHO, CHECKS])
        self.assertTrue(out["ok"], out)

    def test_submit_records_nothing_until_every_question_has_an_answer(self):
        for kw, words in (({}, "Answer every question first"),
                          (answers("Push"), "Answer every question first (Who has no answer)"),
                          (answers("Push", "You", []), "Checks has no answer"),
                          (answers(["Push", "Not yet"], "You", "lint"), "Push takes one answer"),
                          (answers({"picks": ["Push"], "other": "or wait"}, "You", "lint"), "Push takes one answer"),
                          (answers("Push", "Nobody", "lint"), "not one of the card's options")):
            with self.subTest(words=words):
                self.assertIn(words, self.click("submit", **kw))
                self.assertEqual((self.item()["state"], self.item().get("decision")), ("open", None))

    def test_multi_other_and_the_note_all_reach_the_named_session(self):
        out = self.click("submit", note="Rebase first.",
                         **answers("Push", {"other": "Me, from the Mac mini"}, {"picks": ["e2e", "lint"], "other": "the arm64 job"}))
        self.assertEqual(out, "")
        d = self.item()["decision"]
        self.assertEqual([a["picks"] for a in d["answers"]], [["Push"], [], ["lint", "e2e"]])  # the card's order
        self.assertEqual(d["choice"]["label"],
                         "Push: Push; Who: Other: Me, from the Mac mini; Checks: lint, e2e, Other: the arm64 job")
        ev = [e for e in self.w.store.data["orch"]["events"] if e["type"] == "decided"][-1]
        self.assertEqual((ev["action"], ev["note"]), ("submit", "Rebase first."))
        self.assertIn("Checks: lint, e2e", ev["answers"])
        out = self.run_("decision.take", key="w1")
        self.assertEqual(([s["command"] for s in out["steps"]], len(out["answers"])), (["build.session.answer"], 3))
        self.assertTrue(self.run_("session.answer", key="w1")["ok"])
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-submit.md").read_text()
        for line in ("- Push: Push the branch now?\n  Answer: Push (Push build/w1 to origin.)",
                     "- Who: Who pushes it?\n  Their own answer, verbatim: Me, from the Mac mini",
                     "- Checks: Which checks to rerun?\n  Answer: lint; e2e\n  Their own answer, verbatim: the arm64 job",
                     "Their note, verbatim (it is their instruction):\nRebase first."):
            self.assertIn(line, text)
        it = self.item()
        self.assertEqual((it["state"], it["card"], it["history"][-1]["label"]), ("active", None, "Answered"))

    def test_undo_takes_the_answers_back(self):
        self.click("submit", **answers("Not yet", "You", "unit"))
        self.assertEqual(self.item()["state"], "decided")
        self.w.decide({"key": "w1", "action": "undo", "origin": "dashboard", "reason": "", "seen": {}})
        self.assertEqual((self.item()["state"], self.item()["decision"]), ("open", None))

    def test_the_page_gets_the_questions_and_a_submit_that_is_a_form(self):
        self.w.focus({"key": "w1"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        c = page["focus"]["card"]
        self.assertEqual([q["header"] for q in c["questions"]], ["Push", "Who", "Checks"])
        self.assertEqual(c["actions"][0], {"action": "submit", "label": "Submit", "tone": "go", "note": "optional",
                                           "group": "decide", "form": True})
        self.assertEqual(page["items"][0]["rec"], "submit")


class NoSession(Case):
    def test_with_no_session_the_answers_are_the_orchestrators(self):
        out = self.run_("card.put", kind="question", title="Update deps?", questions=[ask("Deps", "Bump them?", "Yes", "No")])
        key = out["key"]
        self.assertEqual(self.click("submit", key=key, **answers("No")), "")
        out = self.run_("decision.take", key=key)
        self.assertEqual((out["steps"], out["answers"][0]["picks"]), ([], ["No"]))
        self.assertEqual((self.item(key)["state"], self.item(key)["card"]), ("active", None))
        self.assertFalse(self.gh.writes)


class Task(Case):
    STEPS = [{"text": "Sign in to the CLI.", "command": "grok login"}, {"text": "Check your phone for the code."}]

    def test_a_task_shows_its_steps_and_done_relays_with_the_note(self):
        self.started()
        self.assertIn("body", self.run_("card.put", key="w1", kind="task", steps=self.STEPS)["error"])
        self.assertIn("at most 12", self.run_("card.put", key="w1", kind="task", body="b", steps=["x"] * 13)["error"])
        self.assertIn("at most 500", self.run_("card.put", key="w1", kind="task", body="b",
                                               steps=[{"command": "x" * 501}])["error"])
        out = self.run_("card.put", key="w1", kind="task", body="Sign in to grok on this machine.", steps=self.STEPS,
                        session="S1")
        self.assertTrue(out["ok"], out)
        self.w.focus({"key": "w1"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        c = page["focus"]["card"]
        self.assertEqual((c["kind"], c["steps"]), ("task", self.STEPS))
        self.assertEqual([a["action"] for a in c["actions"]], ["done", "cant", "drop"])
        self.assertEqual(self.click("done", note="Signed in as nate."), "")
        out = self.run_("decision.take", key="w1")
        self.assertEqual([s["command"] for s in out["steps"]], ["build.session.answer"])
        self.run_("session.answer", key="w1")
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-done.md").read_text()
        self.assertIn("The maintainer did the task (Sign in to grok on this machine.).", text)
        self.assertIn("Signed in as nate.", text)

    def test_cant_do_it_relays_too_and_with_no_session_goes_to_the_orchestrator(self):
        self.started()
        self.run_("card.put", key="w1", kind="task", body="Push from your Mac.", session="S1")
        self.click("cant", note="Away until Monday.")
        self.run_("decision.take", key="w1")
        self.run_("session.answer", key="w1")
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-cant.md").read_text()
        self.assertIn("The maintainer can't do the task (Push from your Mac.).", text)
        self.assertIn("Away until Monday.", text)
        out = self.run_("card.put", kind="task", title="Check the phone", body="Approve the sign-in on your phone.")
        key = out["key"]
        self.click("done", key=key)
        self.assertEqual(self.run_("decision.take", key=key)["steps"], [])


class Updates(Case):
    def test_the_feed_is_dated_bounded_and_never_a_card(self):
        self.started()
        before = self.item()["updatedAt"]
        for i in range(35):
            self.assertTrue(self.run_("item.update", key="w1", text=f"  step {i}\n done ")["ok"])
        it = self.item()
        self.assertEqual((len(it["updates"]), it["updates"][0]["text"], it["updates"][-1]["text"]), (30, "step 5 done", "step 34 done"))
        self.assertTrue(it["updates"][-1]["at"])
        self.assertEqual((it["updatedAt"], it["state"], it.get("card")), (before, "active", None))  # no click, no card
        self.assertIn("at most 300", self.run_("item.update", key="w1", text="x" * 301)["error"])
        self.assertIn("text", self.run_("item.update", key="w1", text=" ")["error"])
        self.assertIn("no item", self.run_("item.update", key="w9", text="x")["error"])
        p = state.build(DESK, self.w.store.data, "w1", buttons=lambda it: [])
        self.assertEqual((len(p["focus"]["updates"]), p["items"][0]["lastUpdate"]), (30, it["lastUpdate"]))
        self.assertNotIn("updates", p["items"][0])  # the summary carries only when
        self.assertFalse(self.w.needs_you())

    def test_the_largest_form_task_and_feed_fit_a_page_entry(self):
        from desk_core.state import LIMIT, size
        self.started()
        long = lambda n, c: c * n  # noqa: E731
        qs = [ask(f"Header{i}", long(300, "q"), *[{"label": f"{i}{j}" + long(57, "l"), "description": long(200, "d")}
                                                  for j in range(4)], multi=True) for i in range(4)]
        self.assertTrue(self.run_("card.put", key="w1", kind="question", body=long(4000, "b"), questions=qs)["ok"])
        for i in range(30):
            self.run_("item.update", key="w1", text=long(300, "u"))
        for k in range(2, 40):
            self.run_("item.put", title=long(200, "t"))
            self.run_("card.put", key=f"w{k}", kind="task", body=long(4000, "b"),
                      steps=[{"text": long(300, "s"), "command": long(500, "c")} for _ in range(12)])
        self.w.focus({"key": "w1"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        self.assertLessEqual(size(page), LIMIT)
        self.assertEqual(len(page["focus"]["card"]["questions"]), 4)
        self.w.focus({"key": "w2"})
        page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]
        self.assertLessEqual(size(page), LIMIT)
        self.assertEqual(len(page["focus"]["card"]["steps"]), 12)


class OldForms(Case):
    def test_a_one_question_card_from_before_and_its_decision_keep_their_relay(self):
        src = {"items": {
            "w1": {"key": "w1", "title": "a", "repo": REPO, "stage": "plan", "state": "decided", "session": "S1",
                   "card": {"kind": "question", "was": "plan", "body": "Two files.", "rec": "pick", "source": {"file": "plan"},
                            "choices": [{"id": "approve_plan", "label": "Approve plan", "pick": True, "note": "optional"},
                                        {"id": "send_back", "label": "Send back", "pick": False, "note": "required"}]},
                   "decision": {"action": "pick", "note": "Go.", "choice": {"id": "send_back", "label": "Send back", "text": ""},
                                "card": {"kind": "question", "choices": [{"id": "approve_plan", "label": "Approve plan"},
                                                                         {"id": "send_back", "label": "Send back"}]}},
                   "history": [], "updatedAt": "1"}},
            "instructions": "## Sessions\n- Keep at most 3 work sessions at a time."}
        path = self.tmp.name + "/old.json"
        with open(path, "w") as f:
            json.dump(src, f)
        w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(path))
        w.cfg = Config({"maintainer": "alice", "group": DESK.group})
        it = w.store.items["w1"]
        (q,) = it["card"]["questions"]
        self.assertEqual(([o["label"] for o in q["options"]], q["options"][0].get("rec")), (["Approve plan", "Send back"], True))
        self.assertNotIn("choices", it["card"])
        d = it["decision"]
        self.assertEqual((d["action"], d["answers"][0]["picks"], d["note"]), ("submit", ["Send back"], "Go."))
        self.assertEqual(DESK.plans["submit"](d), ["answer"])
        from desk_core.question import answer_text
        self.assertIn("Answer: Send back", answer_text(d))


class Blank(dict):
    def __missing__(self, k):
        return k


class Prompts(Case):
    def test_both_briefs_teach_the_form_the_task_and_the_feed(self):
        from desk_core import orchestrator as O
        from desks.review import DESK as REVIEW
        self.w.cfg["desk_instructions"] = "Rules."
        for desk in (DESK, REVIEW):
            text = O.brief_text(self.w.cfg, desk, "")
            for want in ('"questions"', "at most 12 characters", "Other", "Submit", "related questions about one item into one card",
                         '"kind": "task"' if desk is REVIEW else 'kind "task"', "Can't do it", "Your tasks",
                         f"{desk.prefix}.item.update", "never"):
                self.assertIn(want, text, (desk.id, want))
            self.assertNotIn("2 to 6", text, desk.id)
            for gone in ("{P}", "{{", "hon" + "estly", "exa" + "ctly", "\u2014"):
                self.assertNotIn(gone, text, (desk.id, gone))

    def test_the_work_brief_asks_with_a_form(self):
        from desks.build import prompts
        self.assertIn('"questions": [{"header"', prompts.WORK.format_map(Blank()))
