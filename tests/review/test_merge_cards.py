"""Merge cards are the orchestrator's: review.merge.ready gives it the facts, review.card.put kind
merge writes the card for any open PR of a watched repository, and only a merge decision (or an
Approve and queue one) reaches the guarded review.merge, which re-checks the head, change requests
since the card and GitHub's merge state, and queues with --match-head-commit."""
from desk_core.merge import merge_ready
from tests.review.helpers import REPO, FakeGh, footer, review, sha, t
from tests.review.test_decisions import Desk, P, live_pr, pr_card

KM = f"{REPO}#m7"
LATER = "2099-01-01T00:00:00Z"  # after the card, whatever the clock says
K7 = f"{REPO}#7"


def ready_gh(gh=None, author="outsider", reviews=None, state="clean", required=("test",), queue=True,
             need=1, check="success", **pr):
    """A PR GitHub would merge: approved at the head, its required check green."""
    gh = gh or FakeGh()
    gh[f"{P}/pulls/7"] = {**live_pr(mergeable=True, mergeable_state=state), "number": 7, "title": "Fix the parser",
                          "user": {"login": author, "type": "User"}, "html_url": f"https://github.com/{REPO}/pull/7",
                          "base": {"ref": "main", "repo": {"default_branch": "main"}}, **pr}
    gh[f"{P}/pulls/7/reviews"] = [review(1, "bob", "APPROVED", "b", t(hours=3))] if reviews is None else reviews
    rules = [{"type": "pull_request", "parameters": {"required_approving_review_count": need}}]
    if required:
        rules.append({"type": "required_status_checks",
                      "parameters": {"required_status_checks": [{"context": c} for c in required]}})
    if queue:
        rules.append({"type": "merge_queue"})
    gh[f"{P}/rules/branches/main"] = rules
    gh[f"{P}/commits/{sha('b')}/check-runs"] = {"check_runs": [
        {"name": "test", "status": "completed", "conclusion": check}]}
    gh[P] = {"allow_squash_merge": True}
    return gh


class MergeReady(Desk):
    def test_the_facts_of_a_pr_github_would_merge(self):
        f = merge_ready(ready_gh(), REPO, 7, "alice")
        self.assertEqual((f["ready"], f["missing"], f["queue"], f["base"], f["head"]), (True, [], True, "main", sha("b")))
        self.assertEqual(f["approved"], [{"by": "bob", "at": sha("b")[:7], "atHead": True}])
        self.assertEqual((f["requiredChecks"], f["checks"]["required"]), ({"test": "passed"}, "passed"))
        self.assertFalse(f["approvalLast"])  # it needs no more approvals

    def test_what_stops_a_merge(self):
        cases = [(dict(draft=True), "draft"), (dict(mergeable=False), "merge conflict"),
                 (dict(check="failure"), "required checks not passed: test (failed)"),
                 (dict(reviews=[review(1, "bob", "APPROVED", "a", t(hours=3))]), "no approval at the head"),
                 (dict(reviews=[review(1, "bob", "APPROVED", "b", t(hours=3)),
                                review(2, "erin", "CHANGES_REQUESTED", "b", t(hours=2))]), "changes requested by erin"),
                 (dict(need=2), "1 more approval at the head"),
                 (dict(state="blocked"), "merge state is blocked")]
        for kw, why in cases:
            f = merge_ready(ready_gh(**kw), REPO, 7, "alice")
            self.assertFalse(f["ready"], kw)
            self.assertIn(why, "; ".join(f["missing"]), kw)

    def test_the_maintainers_approval_last(self):
        none = dict(reviews=[], state="blocked")
        self.assertTrue(merge_ready(ready_gh(**none), REPO, 7, "alice")["approvalLast"])
        # two needed, bob's at the head: alice's is the last one
        self.assertTrue(merge_ready(ready_gh(need=2, state="blocked"), REPO, 7, "alice")["approvalLast"])
        for kw in (dict(none, author="alice"),  # his own PR: he cannot approve it
                   dict(none, check="failure"),  # a required check fails too
                   dict(none, reviews=[review(2, "erin", "CHANGES_REQUESTED", "b", t(hours=2))]),
                   dict(none, need=3),  # two more needed, not one
                   dict(none, draft=True)):
            self.assertFalse(merge_ready(ready_gh(**kw), REPO, 7, "alice")["approvalLast"], kw)
        # no required checks named: every check has to have passed
        self.assertFalse(merge_ready(ready_gh(required=(), check="failure", **none), REPO, 7, "alice")["approvalLast"])

    def test_the_command(self):
        ready_gh(self.gh)
        out = self.run_cmd("review.merge.ready", key=KM)
        self.assertEqual((out["ok"], out["ready"], out["num"]), (True, True, "7"))
        self.assertTrue(self.run_cmd("review.merge.ready", repo=REPO, num=7)["ready"])
        self.assertTrue(self.run_cmd("review.merge.ready", key=K7)["ready"])
        self.assertFalse(self.run_cmd("review.merge.ready", repo="nope", num=7)["ok"])
        self.assertEqual(self.gh.writes, [])


class PutMerge(Desk):
    def setUp(self):
        super().setUp()
        self.w.store.data["watch"] = [REPO]
        ready_gh(self.gh, author="carol")

    def put(self, **p):
        return self.run_cmd("review.card.put", **{"key": KM, "body": "Carol's parser fix, approved at the head.", **p})

    def test_a_merge_card_for_another_authors_pr(self):
        out = self.put()
        self.assertTrue(out["ok"], out)
        c = self.w.store.items[KM]
        self.assertEqual((c["kind"], c["author"], c["head"], c["queue"], c["state"], c["rec"]),
                         ("merge", "carol", sha("b"), True, "open", "merge"))
        self.assertEqual(c["approved"][0]["by"], "bob")
        v = self.orch["view"]["cards"][KM]
        self.assertEqual((v["section"], v["body"]), ("needs_you", "Carol's parser fix, approved at the head."))
        self.assertEqual(self.gh.writes, [])
        # by repo, kind and num too
        self.assertTrue(self.run_cmd("review.card.put", repo=REPO, kind="merge", num=7, body="Again.")["ok"])

    def test_refusals(self):
        self.assertIn("not watched", self.put(key="other/repo#m7")["error"])
        self.assertIn("no card", self.put(body="")["error"])
        ready_gh(self.gh, check="failure")
        out = self.put()
        self.assertIn("cannot merge now: required checks not passed", out["error"])
        self.assertNotIn(KM, self.w.store.items)
        self.gh[f"{P}/pulls/7"] = {**self.gh.routes[f"{P}/pulls/7"], "state": "closed"}
        self.assertIn("not an open pull request", self.put()["error"])

    def test_placing_and_a_decided_card(self):
        self.put()
        self.assertTrue(self.run_cmd("review.card.put", key=KM, section="waiting", note="after the release")["ok"])
        self.assertEqual(self.orch["view"]["cards"][KM]["section"], "waiting")
        self.click(self.w.store.items[KM], action="merge")
        self.assertIn("decided", self.put()["error"])

    def test_a_moved_head_drops_the_merge_card(self):
        self.put()
        self.w.read_repos = {REPO}
        self.w.apply_cards({"prs": [], "ci": {}, "open_prs": {f"{REPO}#7": {"head": {"sha": sha("c")}}},
                            "open_issues": {}})
        self.assertNotIn(KM, self.w.store.items)
        self.assertEqual(self.orch["events"][-1]["type"], "head_moved")
        # a decided one stays for the guarded merge to refuse
        self.put()
        self.click(self.w.store.items[KM], action="merge")
        self.w.apply_cards({"prs": [], "ci": {}, "open_prs": {f"{REPO}#7": {"head": {"sha": sha("c")}}},
                            "open_issues": {}})
        self.assertEqual(self.w.store.items[KM]["state"], "decided")


class MergeGuard(PutMerge):
    def decided_merge(self):
        self.assertTrue(self.put()["ok"])
        c = self.click(self.w.store.items[KM], action="merge")
        self.assertEqual((c["state"], self.gh.merges), ("decided", []))
        self.assertTrue(self.run_cmd("review.decision.take", key=KM)["ok"])
        return c

    def test_queued_at_the_card_head(self):
        self.decided_merge()
        out = self.run_cmd("review.merge", key=KM, dry=True)
        self.assertIn("Would add #7 to the merge queue", out["would"])
        self.assertEqual(self.gh.merges, [])
        out = self.run_cmd("review.merge", key=KM)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.merges, [(REPO, "7", sha("b"))])  # gh pr merge --match-head-commit
        self.assertEqual(self.w.store.items[KM]["state"], "done")

    def test_a_new_body_replaces_a_done_merge_card(self):
        self.decided_merge()
        self.assertTrue(self.run_cmd("review.merge", key=KM)["ok"])
        done = dict(self.w.store.items[KM])
        self.assertEqual(done["state"], "done")
        for p in ({"section": "waiting"}, {"note": "x"}, {"body": ""}):
            out = self.run_cmd("review.card.put", key=KM, **p)
            self.assertIn('send a new "body" to write a new card in its place', out["error"])
        self.assertIn("is done", self.run_cmd("review.card.fail", key=KM, why="x")["error"])
        self.assertEqual(self.w.store.items[KM], done)
        # it left the queue: a fresh merge card
        out = self.put(body="Back out of the queue; ready again.")
        self.assertTrue(out["ok"], out)
        c = self.w.store.items[KM]
        self.assertEqual((c["state"], c["decision"], c["head"]), ("open", None, sha("b")))
        self.assertNotIn("result", c)
        self.assertNotIn("doneAt", c)
        (rec,) = c["qa"]
        self.assertEqual((rec["a"], rec["at"], rec["done"]["action"], rec["done"]["head"]),
                         (done["result"], done["doneAt"], "merge", sha("b")))
        self.assertEqual(self.orch["view"]["cards"][KM]["body"], "Back out of the queue; ready again.")

    def test_no_queue_takes_the_allowed_method(self):
        self.gh[f"{P}/rules/branches/main"] = []
        self.decided_merge()
        self.assertTrue(self.run_cmd("review.merge", key=KM)["ok"])
        self.assertEqual(self.gh.merges, [(REPO, "7", sha("b"), "squash")])

    def test_refusals(self):
        live = self.gh.routes[f"{P}/pulls/7"]
        cases = [
            (lambda: self.gh.__setitem__(f"{P}/pulls/7", {**live, "head": {"sha": sha("c")}}), "new commits"),
            # erin asked for changes after the card, then approved: read it first
            (lambda: self.gh.__setitem__(f"{P}/pulls/7/reviews", [
                review(1, "bob", "APPROVED", "b", t(hours=3)), review(2, "erin", "CHANGES_REQUESTED", "b", LATER),
                review(3, "erin", "APPROVED", "b", LATER.replace("00:00:00", "01:00:00"))]), "since the card"),
            (lambda: self.gh.__setitem__(f"{P}/pulls/7", {**live, "mergeable_state": "blocked"}), "blocked"),
            (lambda: self.gh.__setitem__(f"{P}/pulls/7", {**live, "mergeable": False}), "conflict"),
        ]
        for change, why in cases:
            ready_gh(self.gh, author="carol")
            self.w.store.items.pop(KM, None)
            self.decided_merge()
            change()
            out = self.run_cmd("review.merge", key=KM)
            self.assertFalse(out.get("ok") and self.w.store.items[KM]["state"] == "done", why)
            self.assertIn(why, self.w.store.items[KM].get("result") or "", why)
            self.assertEqual(self.gh.merges, [], why)

    def test_only_a_merge_decision_merges(self):
        # an approve on the PR card never reaches review.merge
        ready_gh(self.gh, author="carol")
        self.decided(pr_card(author="carol"))
        self.run_cmd("review.decision.take", key=K7)
        self.assertIn("it asks for no review.merge", self.run_cmd("review.merge", key=K7)["error"])
        # a merge card's decision posts no review
        self.decided_merge()
        self.assertIn("it asks for no review.post.review", self.run_cmd("review.post.review", key=KM)["error"])
        self.assertEqual((self.gh.merges, self.gh.writes), ([], []))


class ApproveAndQueue(Desk):
    def setUp(self):
        super().setUp()
        self.w.store.data["watch"] = [REPO]
        ready_gh(self.gh, reviews=[], state="blocked")
        self.w.store.items[K7] = pr_card()

    def test_offered_only_when_the_approval_is_last(self):
        out = self.run_cmd("review.card.put", key=K7, offer=["approve_queue"])
        self.assertEqual((out["ok"], out.get("offer")), (True, ["approve_queue"]), out)
        self.assertEqual(self.w.store.items[K7]["offer"], ["approve_queue"])
        self.assertTrue(self.run_cmd("review.card.put", key=K7, offer=[])["ok"])
        self.assertNotIn("offer", self.w.store.items[K7])
        ready_gh(self.gh, reviews=[], state="blocked", check="failure")
        out = self.run_cmd("review.card.put", key=K7, offer=["approve_queue"])
        self.assertIn("not the one thing missing", " ".join(out["warnings"]))
        self.assertNotIn("offer", self.w.store.items[K7])
        self.w.store.items[K7]["draftVerdict"] = self.w.store.items[K7]["verdict"] = "COMMENT"
        ready_gh(self.gh, reviews=[], state="blocked")
        self.assertIn("not an approval", " ".join(self.run_cmd("review.card.put", key=K7, offer=["approve_queue"])["warnings"]))

    def test_the_click_needs_the_offer(self):
        c = self.click(self.w.store.items[K7], action="approve_queue")
        self.assertEqual(c["state"], "open")
        self.run_cmd("review.card.put", key=K7, offer=["approve_queue"])
        c = self.decided(self.w.store.items[K7], action="approve_queue")
        self.assertEqual((self.gh.writes, self.gh.merges), ([], []))
        self.assertEqual(c["decision"]["shown"]["body"], "Approve.\n\n" + footer())

    def test_approve_then_the_merge_checks_then_the_queue(self):
        self.run_cmd("review.card.put", key=K7, offer=["approve_queue"])
        self.decided(self.w.store.items[K7], action="approve_queue")
        took = self.run_cmd("review.decision.take", key=K7)
        self.assertEqual([s["command"] for s in took["steps"]], ["review.post.review", "review.merge"])
        self.assertIn("first", self.run_cmd("review.merge", key=K7)["error"])
        out = self.run_cmd("review.post.review", key=K7)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["next"], ["review.merge"])
        self.assertEqual(self.gh.writes[0][2]["event"], "APPROVE")
        # GitHub now has the approval and calls it mergeable
        ready_gh(self.gh, reviews=[review(9, "alice", "APPROVED", "b", t(hours=0))])
        out = self.run_cmd("review.merge", key=K7)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.merges, [(REPO, "7", sha("b"))])
        c = self.w.store.items[K7]
        self.assertEqual(c["state"], "done")
        self.assertIn("Posted an approval", c["result"])
        self.assertIn("merge queue", c["result"])

    def test_a_merge_that_fails_after_the_approval_says_so(self):
        self.run_cmd("review.card.put", key=K7, offer=["approve_queue"])
        self.decided(self.w.store.items[K7], action="approve_queue")
        self.run_cmd("review.decision.take", key=K7)
        self.run_cmd("review.post.review", key=K7)
        self.w.sleep = lambda s: None
        ready_gh(self.gh, reviews=[review(9, "alice", "APPROVED", "b", t(hours=0))], state="blocked")
        self.run_cmd("review.merge", key=K7)
        c = self.w.store.items[K7]
        self.assertEqual((c["state"], self.gh.merges), ("failed", []))
        self.assertIn("Posted an approval", c["result"])
        self.assertIn("blocked", c["result"])


class Brief(Desk):
    def test_whose_prs_get_merge_cards_is_guidance(self):
        from desks.review.brief import RULES, SETUP
        from desks.review.legacy import LEGACY_INSTRUCTIONS
        line = "Merge cards only for your own PRs, unless a repo's section says the maintainer merges others' PRs there."
        self.assertIn(line, LEGACY_INSTRUCTIONS)
        admin = "Prefer the merge queue; recommend an admin merge only when the queue cannot take the PR and the reason is unrelated to the change."
        self.assertIn(admin, LEGACY_INSTRUCTIONS)
        self.assertIn(admin, SETUP)
        self.assertIn(line, SETUP)
        rules = RULES.replace("{P}", "review")
        for x in ("review.merge.ready", "review.merge.admin", '"owner/repo#m<N>"', '"offer": ["approve_queue"]', "never an approve"):
            self.assertIn(x, rules.replace("{{", "{").replace("}}", "}"))
        self.assertNotIn('"merge": false', RULES)


ADMIN = {"why": "The required e2e check is stuck on a runner outage, unrelated to the docs change.",
         "bypasses": "the required check e2e"}


class AdminMerge(Desk):
    put = PutMerge.put

    def setUp(self):
        super().setUp()
        self.w.store.data["watch"] = [REPO]
        ready_gh(self.gh, author="carol", required=("e2e",), check="failure", state="blocked", queue=False)
        self.gh[f"{P}/commits/{sha('b')}/check-runs"] = {"check_runs": [
            {"name": "e2e", "status": "in_progress"}]}

    def admin_card(self, **p):
        out = self.put(admin=ADMIN, **p)
        self.assertTrue(out["ok"], out)
        return self.w.store.items[KM]

    def decided_admin(self):
        c = self.click(self.admin_card(), action="merge_admin", switches={"merge_admin": True})
        self.assertEqual((c["state"], self.gh.merges), ("decided", []))
        self.assertEqual(c["decision"]["shown"]["admin"], ADMIN)
        self.assertTrue(self.run_cmd("review.decision.take", key=KM)["ok"])
        return c

    def test_the_card_offers_it_with_its_reason(self):
        self.assertIn("an admin merge needs", self.put()["error"])  # not ready, no reason: no card
        for bad in ({"why": "flaky"}, {"bypasses": "e2e"}, "flaky", {"why": " ", "bypasses": "e2e"}):
            self.assertFalse(self.put(admin=bad)["ok"], bad)
        c = self.admin_card()
        self.assertEqual((c["offer"], c["admin"], c["rec"], c["ready"]), (["merge_admin"], ADMIN, "merge_admin", False))
        # a change request or a conflict is not something an admin merge goes past
        self.gh[f"{P}/pulls/7/reviews"] = [review(1, "bob", "APPROVED", "b", t(hours=3)),
                                           review(2, "erin", "CHANGES_REQUESTED", "b", t(hours=2))]
        self.assertIn("does not go past changes requested", self.put(admin=ADMIN)["error"])

    def test_admin_merge_at_the_head(self):
        self.decided_admin()
        out = self.run_cmd("review.merge.admin", key=KM, dry=True)
        self.assertIn("Would admin merge #7 (squash)", out["would"])
        self.assertEqual(self.gh.merges, [])
        out = self.run_cmd("review.merge.admin", key=KM)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.merges, [(REPO, "7", sha("b"), "squash", "admin")])
        c = self.w.store.items[KM]
        self.assertEqual(c["state"], "done")
        self.assertIn("bypassing the required check e2e", c["result"])

    def test_refusals(self):
        live = dict(self.gh.routes[f"{P}/pulls/7"])
        for change, why in [
            (lambda: self.gh.__setitem__(f"{P}/pulls/7", {**live, "head": {"sha": sha("c")}}), "new commits"),
            (lambda: self.gh.__setitem__(f"{P}/pulls/7/reviews", [
                review(1, "bob", "APPROVED", "b", t(hours=3)), review(2, "erin", "CHANGES_REQUESTED", "b", LATER),
                review(3, "erin", "APPROVED", "b", LATER.replace("00:00:00", "01:00:00"))]), "since the card"),
            (lambda: self.gh.__setitem__(f"{P}/pulls/7/reviews", [
                review(2, "erin", "CHANGES_REQUESTED", "b", t(hours=1))]), "requested changes"),
            (lambda: self.gh.__setitem__(f"{P}/pulls/7", {**live, "mergeable": False}), "conflict"),
        ]:
            self.gh[f"{P}/pulls/7"] = live
            self.gh[f"{P}/pulls/7/reviews"] = [review(1, "bob", "APPROVED", "b", t(hours=3))]
            self.w.store.items.pop(KM, None)
            self.decided_admin()
            change()
            self.run_cmd("review.merge.admin", key=KM)
            self.assertIn(why, self.w.store.items[KM].get("result") or "", why)
            self.assertEqual(self.gh.merges, [], why)

    def test_no_reason_no_merge(self):
        self.decided_admin()
        self.w.store.items[KM]["decision"]["shown"]["admin"] = {"why": "", "bypasses": ""}
        self.assertIn("no reason for an admin merge", self.run_cmd("review.merge.admin", key=KM)["error"])
        self.assertEqual(self.gh.merges, [])

    def test_a_merge_decision_never_becomes_an_admin_merge(self):
        ready_gh(self.gh, author="carol")  # ready, and offered both
        c = self.admin_card()
        self.assertTrue(c["ready"])
        self.click(c, action="merge")
        self.run_cmd("review.decision.take", key=KM)
        self.assertIn("it asks for no review.merge.admin", self.run_cmd("review.merge.admin", key=KM)["error"])
        self.assertTrue(self.run_cmd("review.merge", key=KM)["ok"])
        self.assertEqual(self.gh.merges, [(REPO, "7", sha("b"))])  # the queue, no --admin

    def test_an_admin_decision_never_takes_the_ordinary_path(self):
        self.decided_admin()
        self.assertIn("it asks for no review.merge (", self.run_cmd("review.merge", key=KM)["error"])

    def test_the_click_needs_the_offer(self):
        ready_gh(self.gh, author="carol")
        self.put()
        c = self.click(self.w.store.items[KM], action="merge_admin", switches={"merge_admin": True})
        self.assertEqual(c["state"], "open")  # no admin merge offered
        # not ready: the ordinary Merge is refused at the click, only the admin merge is offered
        ready_gh(self.gh, author="carol", check="failure", state="blocked")
        c = self.click(self.admin_card(), action="merge")
        self.assertEqual(c["state"], "open")
        self.assertEqual(self.gh.merges, [])
