"""Several PRs on an item, and stacks: the list the orchestrator keeps on an item (an item from
before loads with its one PR), cards that name the PR they act on and guards that check that one,
a stack opened bottom-up, a stack merged bottom-up that stops at the first refusal, the facts that
end an item once all its PRs ended, and ending an item with no PR."""
from desk_core import flow, state
from desk_core.gh import GhError
from tests.base import BRANCH, Case
from tests.helpers import REPO, sha

A, B, C = "build/w1-a", "build/w1-b", "build/w1-c"
GROK = "acme/plugin"


def pull(n, branch, head, base="main", state_="open", repo=REPO, merged=False, src=None):
    return {"number": n, "state": state_, "draft": False, "head": {"sha": sha(head), "ref": branch,
                                                                    "repo": {"full_name": src or repo}},
            "base": {"ref": base}, "user": {"login": "alice"}, "mergeable": True, "mergeable_state": "clean",
            "html_url": f"https://github.com/{repo}/pull/{n}", **({"merged": True, "merged_at": "2026-12-13T08:00:00Z"}
                                                                 if merged else {})}


class Started(Case):
    def setUp(self):
        super().setUp()
        self.gh[f"repos/{REPO}"] = {"default_branch": "main", "permissions": {"admin": True}, "allow_squash_merge": True}
        self.started()
        self.events()

    def ready(self, n, head, repo=REPO):
        self.gh[f"repos/{repo}/pulls/{n}/reviews"] = [{"user": {"login": "grace"}, "state": "APPROVED",
                                                       "commit_id": sha(head), "submitted_at": "2026-12-12T09:00:00Z"}]

    def opened(self, *rows):
        """The item's PRs: (number, branch, head, base), each open on GitHub and approved at its head."""
        for n, br, head, base in rows:
            self.gh[f"repos/{REPO}/pulls/{n}"] = pull(n, br, head, base)
            self.ready(n, head)
        out = self.run_("item.put", key="w1", prs=[{"pr": n, "branch": br, "base": base} for n, br, _, base in rows])
        self.assertTrue(out["ok"], out)
        return out

    def take(self, action, **kw):
        self.assertEqual(self.click(action, **kw), "")
        return self.run_("decision.take", key="w1")


class TheList(Started):
    def test_the_orchestrator_lists_an_items_prs_and_its_own_stays_first(self):
        it = self.item()
        out = self.run_("item.put", key="w1", prs=[{"pr": 42}, {"pr": 43, "branch": B}])
        self.assertEqual(out["prs"], [BRANCH, "#42", "#43 (build/w1-b)"])
        self.assertEqual([(e.get("pr"), e.get("branch")) for e in it["prs"]], [(None, BRANCH), (42, None), (43, B)])
        self.assertEqual((it["branch"], it.get("pr")), (BRANCH, None))  # the item's own fields: its first
        # a stack in another repository (w5's case), and the facts the orchestrator reads back
        self.run_("item.put", key="w1", prs=[{"repo": GROK, "branch": f"s{i}", **({"base": f"s{i - 1}"} if i > 1 else {})}
                                             for i in range(1, 6)])
        st = self.run_("state", key="w1")["item"]["facts"]["prs"]
        self.assertEqual([(e["repo"], e.get("branch"), e.get("base")) for e in st[3:5]],
                         [(GROK, "s1", None), (GROK, "s2", "s1")])
        # one more listing fills in what an entry lacked, and never renumbers one
        self.run_("item.put", key="w1", prs=[{"pr": 42, "branch": A}])
        self.assertEqual(it["prs"][1]["branch"], A)
        for bad, why in ([{"pr": 44, "branch": B}], "is #43 already"), ([{"pr": 43, "branch": C}], "is on build/w1-b"), \
                ([{"base": "main"}], "a PR number or a branch"), ([{"branch": "a..b"}], "not a branch name"), \
                ([{"pr": 1000 + i} for i in range(20)], "at most 20"), ("x", "a list"):
            self.assertIn(why, self.run_("item.put", key="w1", prs=bad)["error"])

    def test_an_item_from_before_keeps_its_one_pr_in_its_own_fields(self):
        it = self.item()
        it.update({"pr": 41, "num": 41, "head": sha("b"), "prUrl": "https://github.com/acme/widgets/pull/41"})
        self.assertNotIn("prs", it)
        self.gh[f"repos/{REPO}/pulls/41"] = pull(41, BRANCH, "b")
        self.ready(41, "b")
        out = self.run_("card.put", key="w1", kind="merge", body="Green.")  # no "pr": the item's only one
        self.assertTrue(out["ok"], out)
        self.assertEqual(it["card"]["pr"], {"repo": REPO, "pr": 41, "branch": BRANCH})
        self.take("merge")
        self.assertTrue(self.run_("merge", key="w1")["ok"])
        self.assertEqual(self.gh.merges, [(REPO, "41", sha("b"), "squash")])
        self.assertNotIn("prs", it)

    def test_a_card_names_the_pr_it_acts_on_when_there_are_several(self):
        self.opened((42, A, "a", "main"), (43, B, "b", "main"))
        self.assertIn("which of w1's pull requests", self.run_("card.put", key="w1", kind="merge", body="x")["error"])
        self.assertIn("is not one of w1's", self.run_("card.put", key="w1", kind="merge", body="x", pr=99)["error"])
        self.assertTrue(self.run_("card.put", key="w1", kind="merge", body="#43 is green.", pr="#43")["ok"])
        self.w.focus({"key": "w1"})
        f = state.build(self.w.desk, self.w.store.data, "w1", buttons=lambda it: [])["focus"]
        self.assertEqual(f["card"]["targets"], [{"label": "#43", "url": "https://github.com/acme/widgets/pull/43",
                                                  "text": "build/w1-b into main"}])
        self.assertEqual([p["label"] for p in f["prs"]], [BRANCH, "#42 (build/w1-a)", "#43 (build/w1-b)"])
        self.take("merge")
        self.run_("merge", key="w1")
        self.assertEqual(self.gh.merges, [(REPO, "43", sha("b"), "squash")])

    def test_the_guards_check_the_cards_pr_is_the_items_own(self):
        self.opened((42, A, "a", "main"))
        self.run_("card.put", key="w1", kind="merge", body="x", pr=42)
        self.take("merge")
        self.gh[f"repos/{REPO}/pulls/42"] = pull(42, "someone-else", "a")
        self.assertIn("PR #42 is from someone-else, not build/w1-a", self.run_("merge", key="w1")["error"])
        for live, why in ((pull(42, A, "a", src="outsider/widgets"), "comes from outsider/widgets"),
                          (pull(42, A, "a", state_="closed"), "PR #42 is closed")):
            self.item()["state"] = "working"
            self.item()["result"] = None
            self.gh[f"repos/{REPO}/pulls/42"] = live
            self.assertIn(why, self.run_("merge", key="w1")["error"])
        self.assertEqual(self.gh.merges, [])

    def test_a_reply_and_mark_ready_act_on_the_named_pr(self):
        self.opened((42, A, "a", "main"), (43, B, "b", "main"))
        thread = {"id": "T", "isResolved": False, "comments": {"nodes": [{"databaseId": 7, "createdAt": "2026-12-12T10:00:00Z"}]}}
        self.gh.gql = lambda q, v: {"repository": {"pullRequest": {"reviewThreads": {"nodes": [thread] if v["pr"] == 43 else []}}}}
        self.write_file("reply", {"comment": 7})
        self.assertIn("no review thread on #42", self.run_("card.put", key="w1", kind="reply", body="b", pr=42, comment=7,
                                                          shown={"reply": "Done."})["error"])
        self.assertTrue(self.run_("card.put", key="w1", kind="reply", body="b", pr=43, comment=7, shown={"reply": "Done."})["ok"])
        self.take("post_reply")
        self.run_("post.reply", key="w1")
        self.assertEqual(self.gh.writes[-1][1], f"repos/{REPO}/pulls/43/comments/7/replies")
        # Mark ready: the draft is #42, and the card names it
        self.run_("session.answer", key="w1")
        self.gh[f"repos/{REPO}/pulls/42"]["draft"] = True
        self.item()["prs"][1]["draft"] = True
        self.gh[f"repos/{REPO}/branches/{A}"] = {"commit": {"sha": sha("a")}}
        self.write_file("pr", {"title": "t"})
        self.run_("card.put", key="w1", kind="pr", body="Ready?", pr=42, shown={"title": "t", "body": "b"})
        self.assertEqual([a["action"] for a in flow.buttons(self.w.desk, self.item())][:1], ["pr_ready"])
        self.take("pr_ready")
        self.assertTrue(self.run_("pr.ready", key="w1")["ok"])
        self.assertEqual((self.gh.readied, self.item()["prs"][1]["draft"]), ([(REPO, 42)], False))


class Stacks(Started):
    def branches(self, *names):
        for i, b in enumerate(names):
            self.gh[f"repos/{REPO}/branches/{b}"] = {"commit": {"sha": sha("abc"[i])}}
            self.gh[f"repos/{REPO}/pulls?head=acme:{b}&state=open"] = []
        self.run_("item.put", key="w1", prs=[{"branch": b} for b in names])

    def test_an_open_pr_card_for_a_branch_based_on_the_one_below(self):
        self.branches(A, B)
        self.run_("item.put", key="w1", prs=[{"branch": B, "base": A}])
        self.write_file("pr", {"title": "t"})
        out = self.run_("card.put", key="w1", kind="pr", pr=B, body="The second part.", labels=["stack"],
                        shown={"title": "feat: part 2", "body": "On top of part 1."})
        self.assertIn("has no label stack", out["error"])
        self.gh[f"repos/{REPO}/labels"] = [{"name": "stack"}]
        self.assertTrue(self.run_("card.put", key="w1", kind="pr", pr=B, body="The second part.", labels=["stack"],
                                  shown={"title": "feat: part 2", "body": "On top of part 1."})["ok"])
        self.gh.answers[f"repos/{REPO}/pulls"] = {"number": 51, "html_url": "u51"}
        self.take("open_pr")
        self.run_("post.pr", key="w1")
        self.assertEqual(self.gh.writes[0][2]["base"], A)
        self.assertEqual(self.gh.writes[1], ("POST", f"repos/{REPO}/issues/51/labels", {"labels": ["stack"]}))
        e = self.item()["prs"][2]
        self.assertEqual((e["pr"], e["base"], e["state"]), (51, A, "open"))
        self.assertEqual(self.item().get("pr"), None)  # the item's own branch has no PR yet

    def stack_card(self, **kw):
        return self.run_("card.put", key="w1", kind="stack", body="Three parts, bottom first.", stack=[
            {"pr": b, "title": f"feat: part {i}", "body": f"Part {i}."} for i, b in enumerate((A, B, C), 1)], **kw)

    def test_a_stack_opens_bottom_up_each_into_the_branch_below_as_shown(self):
        self.branches(A, B, C)
        self.assertIn("stack: 2 to 20", self.run_("card.put", key="w1", kind="stack", body="b", stack=[A])["error"])
        self.assertIn("not one of w1's", self.run_("card.put", key="w1", kind="stack", body="b", stack=[A, "nope"])["error"])
        self.assertIn('needs its "title"', self.run_("card.put", key="w1", kind="stack", body="b", stack=[A, B])["error"])
        self.assertTrue(self.stack_card()["ok"])
        c = self.item()["card"]
        self.assertEqual([(r["branch"], r["base"]) for r in c["stack"]], [(A, "main"), (B, A), (C, B)])
        f = state.build(self.w.desk, self.w.store.data, "w1", buttons=lambda it: [])["focus"]["card"]
        self.assertEqual([s["label"] for s in f["shown"]][:2], ["1. build/w1-a: title", "1. build/w1-a: description"])
        self.assertEqual([t["label"] for t in f["targets"]], [A, B, C])
        out = self.take("open_stack")
        self.assertEqual([(s["command"], s["params"].get("branch")) for s in out["steps"]],
                         [("build.post.stack", A), ("build.post.stack", B), ("build.post.stack", C)])
        self.assertIn("run build.post.stack for build/w1-a first", self.run_("post.stack", key="w1", branch=B)["error"])
        self.assertIn("one of build/w1-a", self.run_("post.stack", key="w1", branch="x")["error"])
        n = iter(range(61, 64))
        for b in (A, B, C):
            self.gh.answers[f"repos/{REPO}/pulls"] = {"number": next(n), "html_url": "u"}
            self.assertIn(f"Would open a PR from {b}", self.run_("post.stack", key="w1", branch=b, dry=True)["would"])
            self.assertTrue(self.run_("post.stack", key="w1", branch=b)["ok"])
        self.assertEqual([(x[2]["head"], x[2]["base"], x[2]["title"]) for x in self.gh.writes],
                         [(A, "main", "feat: part 1"), (B, A, "feat: part 2"), (C, B, "feat: part 3")])
        self.assertEqual([e.get("pr") for e in self.item()["prs"]], [None, 61, 62, 63])
        self.assertEqual(self.item()["state"], "active")

    def test_a_branch_that_moved_stops_the_stack_with_what_was_opened(self):
        self.branches(A, B, C)
        self.stack_card()
        self.take("open_stack")
        self.gh.answers[f"repos/{REPO}/pulls"] = {"number": 61, "html_url": "u"}
        self.run_("post.stack", key="w1", branch=A)
        self.gh[f"repos/{REPO}/branches/{B}"] = {"commit": {"sha": sha("z")}}
        out = self.run_("post.stack", key="w1", branch=B)
        self.assertIn("build/w1-b is at zzzzzzz now", out["error"])
        it = self.item()
        self.assertEqual(it["state"], "failed")
        self.assertIn("Done before that: Opened PR #61 from build/w1-a into main", it["result"])
        self.assertEqual(len(self.gh.writes), 1)

    def test_with_no_note_each_pr_posts_as_the_card_showed_it(self):
        self.branches(A, B)
        self.run_("card.put", key="w1", kind="stack", body="b", stack=[{"pr": A, "title": "t1", "body": "b1"},
                                                                        {"pr": B, "title": "t2", "body": "b2"}])
        self.take("open_stack")
        self.assertIn("the title.1 posted is the one the card showed",
                      self.run_("post.stack", key="w1", branch=A, title="other")["error"])


class MergeStack(Started):
    def setUp(self):
        super().setUp()
        self.opened((61, A, "a", "main"), (62, B, "b", A), (63, C, "c", B))

    def test_the_bottom_must_merge_now_or_there_is_no_card(self):
        self.gh[f"repos/{REPO}/pulls/61"]["mergeable_state"] = "blocked"
        out = self.run_("card.put", key="w1", kind="merge_stack", body="b", stack=[61, 62, 63])
        self.assertIn("#61, the bottom, cannot merge now", out["error"])
        self.gh[f"repos/{REPO}/pulls/61"]["mergeable_state"] = "clean"
        self.gh[f"repos/{REPO}/pulls/63"]["base"]["ref"] = "elsewhere"
        self.assertIn("#63 is based on elsewhere", self.run_("card.put", key="w1", kind="merge_stack", body="b",
                                                             stack=[61, 62, 63])["error"])

    def test_bottom_up_one_at_a_time_stopping_at_the_first_refusal(self):
        out = self.run_("card.put", key="w1", kind="merge_stack", body="Approved and green.", stack=[61, 62, 63])
        self.assertTrue(out["ok"], out)
        self.assertIn("1. #61 (build/w1-a) into main: ready", self.item()["card"]["shown"]["order"])
        out = self.take("merge_stack")
        self.assertEqual([s["params"].get("pr") for s in out["steps"]], ["61", "62", "63"])
        self.assertTrue(self.run_("merge.stack", key="w1", pr="61")["ok"])
        self.assertEqual(self.gh.merges, [(REPO, "61", sha("a"), "squash")])
        # #61 not merged on GitHub yet (a merge queue): #62 waits
        out = self.run_("merge.stack", key="w1", pr="62")
        self.assertIn("#61 below it has not merged yet (it may be in the merge queue)", out["error"])
        it = self.item()
        self.assertEqual(it["state"], "failed")
        self.assertIn("Done before that: #61: Merged", it["result"])
        self.assertEqual(len(self.gh.merges), 1)

    def test_a_pr_not_yet_moved_onto_the_base_stops_it_and_one_that_moved_merges(self):
        self.run_("card.put", key="w1", kind="merge_stack", body="b", stack=[61, 62, 63])
        self.take("merge_stack")
        self.run_("merge.stack", key="w1", pr="61")
        self.gh[f"repos/{REPO}/pulls/61"] = pull(61, A, "a", state_="closed", merged=True)
        out = self.run_("merge.stack", key="w1", pr="62")
        self.assertIn("#62 is still based on build/w1-a, not main", out["error"])
        # again, with GitHub having moved #62 and #63 onto main
        self.setUp()
        self.run_("card.put", key="w1", kind="merge_stack", body="b", stack=[61, 62, 63])
        self.take("merge_stack")
        self.run_("merge.stack", key="w1", pr="61")
        self.gh[f"repos/{REPO}/pulls/61"] = pull(61, A, "a", state_="closed", merged=True)
        self.gh[f"repos/{REPO}/pulls/62"]["base"]["ref"] = "main"
        self.assertTrue(self.run_("merge.stack", key="w1", pr="62")["ok"])
        self.gh[f"repos/{REPO}/pulls/62"] = pull(62, B, "b", state_="closed", merged=True)
        self.gh[f"repos/{REPO}/pulls/63"]["base"]["ref"] = "main"
        self.gh[f"repos/{REPO}/pulls/63"]["head"]["sha"] = sha("d")  # rebased since the card
        out = self.run_("merge.stack", key="w1", pr="63")
        self.assertIn("has new commits", out["error"])
        self.assertEqual([m[1] for m in self.gh.merges], ["61", "62"])


class Facts(Started):
    def test_the_item_ends_once_every_pr_ended_and_a_moved_head_withdraws_only_its_card(self):
        self.opened((61, A, "a", "main"), (62, B, "b", "main"))
        self.item()["prs"].pop(0)  # the item's own branch never got a PR: this item is only the two
        self.gh[f"repos/{REPO}/pulls?state=open"] = [pull(61, A, "a"), pull(62, B, "b")]
        self.w.refresh(force=True)
        self.run_("card.put", key="w1", kind="merge", body="x", pr=61)
        self.gh[f"repos/{REPO}/pulls?state=open"] = [pull(61, A, "a"), pull(62, B, "z")]
        self.w.refresh(force=True)
        self.assertEqual(self.item()["card"]["kind"], "merge")  # #62 moved, the card is #61's
        self.gh[f"repos/{REPO}/pulls?state=open"] = [pull(61, A, "y"), pull(62, B, "z")]
        self.w.refresh(force=True)
        self.assertIsNone(self.item()["card"])
        ev = [e for e in self.events()["events"] if e["type"] == "head_moved"]
        self.assertEqual((ev[-1]["pr"], ev[-1]["head"]), (61, "yyyyyyy"))
        self.gh[f"repos/{REPO}/pulls?state=open"] = [pull(62, B, "z")]
        self.gh[f"repos/{REPO}/pulls/61"] = pull(61, A, "y", state_="closed", merged=True)
        self.w.refresh(force=True)
        self.assertEqual((self.item()["state"], self.item()["prs"][0]["state"]), ("active", "merged"))
        self.gh[f"repos/{REPO}/pulls?state=open"] = []
        self.gh[f"repos/{REPO}/pulls/62"] = {**pull(62, B, "z", state_="closed"), "closed_at": "2026-12-13T09:00:00Z"}
        self.w.refresh(force=True)
        it = self.item()
        self.assertEqual((it["state"], it["result"]), ("done", "PRs #61 merged; #62 closed."))

    def test_a_pr_opened_for_a_listed_branch_is_found(self):
        self.run_("item.put", key="w1", prs=[{"branch": B}])
        self.gh[f"repos/{REPO}/pulls?state=open"] = [pull(70, B, "b")]
        self.w.refresh(force=True)
        self.assertEqual(self.item()["prs"][1]["pr"], 70)
        self.assertIn("pr_found", [e["type"] for e in self.events()["events"]])


class EndItem(Case):
    def test_an_item_with_no_pr_ends_with_its_reason_and_its_sessions_listed(self):
        self.started()
        self.assertIn('as: "done" or "dropped"', self.run_("item.end", key="w1", why="x")["error"])
        self.assertIn("why: a short reason", self.run_("item.end", key="w1", **{"as": "done"})["error"])
        self.run_("card.put", key="w1", kind="question", questions=[{"header": "Go", "question": "Go?",
                                                                    "options": [{"label": "Yes"}, {"label": "No"}]}])
        self.assertIn("has an open card", self.run_("item.end", key="w1", **{"as": "done", "why": "x"})["error"])
        self.run_("card.drop", key="w1")
        self.gh[f"repos/{REPO}/pulls?head=acme:{BRANCH}&state=open"] = [{"number": 41}]
        self.assertIn("PR #41 is open for build/w1-add-a-thing",
                      self.run_("item.end", key="w1", **{"as": "done", "why": "x"})["error"])
        self.gh[f"repos/{REPO}/pulls?head=acme:{BRANCH}&state=open"] = []
        self.gh.read_errors[f"repos/{REPO}/pulls?head=acme:{BRANCH}&state=open"] = GhError("boom", status=502)
        self.assertIn("GitHub did not answer", self.run_("item.end", key="w1", **{"as": "done", "why": "x"})["error"])
        self.gh.read_errors.clear()
        self.events()
        out = self.run_("item.end", key="w1", **{"as": "done", "why": "researched and written up"})
        self.assertEqual((out["state"], out["purge"]), ("done", [{"session": "S1", "run": "aoe remove --purge --delete-worktree S1"}]))
        it = self.item()
        self.assertEqual((it["state"], it["stage"], it["result"]), ("done", "done", "Researched and written up."))
        self.assertTrue([e for e in self.events()["events"] if e["type"] == "purge"])
        self.assertIn("has ended already", self.run_("item.end", key="w1", **{"as": "dropped", "why": "x"})["error"])

    def test_a_job_with_no_pr_or_branch_ends_and_an_open_pr_refuses(self):
        self.run_("item.put", title="Rerun the flaky CI")
        out = self.run_("item.end", key="w1", **{"as": "dropped", "why": "Not needed"})
        self.assertEqual((out["state"], self.item()["result"]), ("dropped", "Not needed."))
        self.run_("item.put", title="Bump deps", repo=REPO, pr=9)
        self.gh[f"repos/{REPO}/pulls/9"] = pull(9, "deps", "a")
        self.assertIn("PR #9 is open", self.run_("item.end", key="w2", **{"as": "done", "why": "x"})["error"])
        self.gh[f"repos/{REPO}/pulls/9"] = pull(9, "deps", "a", state_="closed", merged=True)
        self.assertEqual(self.run_("item.end", key="w2", **{"as": "done", "why": "Merged by hand"})["state"], "done")


class OldData(Case):
    def test_a_decided_merge_from_before_runs_on_the_items_one_pr(self):
        from desk_core.store import Store
        from desk_core.worker import Worker
        import io
        import json
        from pathlib import Path
        from desks.build import DESK
        path = Path(self.tmp.name) / "old.json"
        old = {"items": {"w4": {
            "key": "w4", "title": "Old", "repo": REPO, "pr": 41, "num": 41, "branch": BRANCH, "head": sha("b"),
            "stage": "merge", "state": "decided", "history": [],
            "card": {"kind": "merge", "n": 2, "body": "Green.", "head": sha("b"), "asOf": "2026-12-12T00:00:00Z"},
            "decision": {"action": "merge", "label": "Merge", "at": "2026-12-12T00:00:00Z", "head": sha("b"),
                         "asOf": "2026-12-12T00:00:00Z", "card": {"kind": "merge", "head": sha("b")}, "effects": []}}}}
        path.write_text(json.dumps(old))
        self.gh[f"repos/{REPO}"] = {"default_branch": "main", "allow_squash_merge": True}
        w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(str(path)))
        w.cfg, w.call, w.orch = self.w.cfg, self.w.call, self.w.orch
        it = w.store.items["w4"]
        self.assertNotIn("prs", it)
        self.assertEqual(it["card"], old["items"]["w4"]["card"])
        self.gh[f"repos/{REPO}/pulls/41"] = pull(41, BRANCH, "b")
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [{"user": {"login": "grace"}, "state": "APPROVED", "commit_id": sha("b"),
                                                      "submitted_at": "2026-12-12T09:00:00Z"}]
        from desk_core import commands
        commands.run(w, "build.decision.take", {"key": "w4"})
        out = commands.run(w, "build.merge", {"key": "w4"})
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.merges, [(REPO, "41", sha("b"), "squash")])
