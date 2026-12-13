"""The orchestrator's commands (provider calls): each one's answer and refusals, and that none
of them writes to GitHub or changes what a click posts once it is on its way."""
import io
import json
import tempfile
import unittest

from tests.review.compat import commands
from desk_core.config import Config, aoe_profile
from desk_core.rpc import Transport
from desk_core.store import Store
from tests.review.compat import Worker
from desks.review.worker import short_repo
from tests.review.helpers import REPO, FakeGh, pr, sha

K17 = f"{REPO}#17"
PATCH = "@@ -1,2 +1,3 @@\n line one\n+added two\n line three"


def draft(**kw):
    return {"kind": "pr_review", "pr": 17, "head": sha("a"), "verdict": "APPROVE", "what": "Adds a flag.",
            "rec": "approve", "body": "Approve.", "inline": [], **kw}


class Commands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh({f"repos/{REPO}/pulls/17": pr(17, head="a", title="Add a flag"),
                          f"repos/{REPO}/pulls/17/files": [{"filename": "a.py", "patch": PATCH}],
                          f"repos/{REPO}/pulls/17/commits": [{"sha": sha("9")}, {"sha": sha("a")}]})
        self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": REPO, "maintainer": "alice"})
        self.calls = []
        self.rows = []

        def call(m, p=None, **kw):
            self.calls.append((m, p))
            if m == "sessions.list":
                return {"sessions": self.rows}
            return {}
        self.w.call = call
        self.w.orch = self.w.make_orch()
        self.w.projects = [{"name": "widgets", "path": "/p", "repo": REPO, "permission": "admin"}]

    def run_(self, name, **p):
        return commands.run(self.w, name, p)

    def card(self):
        return self.w.store.items.get(K17)

    def attach(self, sid="S1"):
        self.rows = [{"id": sid, "title": "#17 Add a flag", "status": "Running"}]
        return self.run_("review.session.attach", session=sid, repo=REPO, kind="pr", num=17)

    def test_every_command_is_in_the_manifest_with_its_timeout(self):
        import tomllib
        from pathlib import Path
        m = tomllib.loads((Path(__file__).resolve().parents[2] / "aoe-plugin.toml").read_text())
        from desks.review import DESK
        self.assertEqual({c["name"]: c["timeout_ms"] for c in m["provider_calls"] if c["name"].startswith("review.")},
                         DESK.commands())
        self.assertTrue(all(t <= 60000 for t in DESK.commands().values()))

    def test_put_writes_a_card_at_the_head_linked_to_the_attached_session(self):
        self.attach()
        out = self.run_("review.card.put", key=K17, draft=draft(head=sha("a")[:8]), body="**What** a flag")
        self.assertEqual((out["ok"], out["head"], out["session"]), (True, sha("a"), "S1"))
        c = self.card()
        self.assertEqual((c["state"], c["title"], c["author"], c["session"]), ("open", "Add a flag", "outsider", "S1"))
        self.assertEqual(self.w.store.data["sessions"]["S1"]["state"], "carded")
        self.assertEqual(self.w.section(K17), "needs_you")
        self.assertEqual(self.gh.writes, [])

    def test_put_refuses_what_posting_cannot_use(self):
        bad = [(draft(head="deadbeef"), "matches none"),
               (draft(head=sha("b")), "not a commit"),
               (draft(verdict="LGTM"), "unknown verdict"),
               (draft(body=""), "body is empty")]
        for d, why in bad:
            out = self.run_("review.card.put", key=K17, draft=d)
            self.assertFalse(out["ok"], why)
            self.assertIn(why, out["error"])
        out = self.run_("review.card.put", key=K17, draft=draft(inline=[{"path": "a.py", "line": 2, "text": "ok"},
                                                                       {"path": "a.py", "line": 9, "text": "no"},
                                                                       {"path": "b.py", "line": 1, "text": "no"}]))
        self.assertFalse(out["ok"])
        self.assertEqual([(x["path"], x["line"]) for x in out["notInDiff"]], [("a.py", 9), ("b.py", 1)])
        self.assertIsNone(self.card())

    def test_inline_comments_it_cannot_read_are_named_not_dropped_quietly(self):
        out = self.run_("review.card.put", key=K17, draft=draft(inline=[{"path": "a.py", "line": 2, "text": "ok"},
                                                                       {"path": "a.py", "line": 2, "body": "wrong key"}]))
        self.assertTrue(out["ok"])
        self.assertEqual(out["warnings"], ["inline: 1 of 2 dropped; each needs path, line (a number above 0) and text"])
        self.assertEqual(len(self.card()["inline"]), 1)

    def test_a_draft_at_an_older_commit_is_a_card_that_cannot_post(self):
        out = self.run_("review.card.put", key=K17, draft=draft(head=sha("9")))
        self.assertIn("can't post", out["warnings"][0])
        self.assertEqual((self.card()["state"], self.card()["headMoved"]), ("failed", True))

    def test_put_without_a_draft_places_a_card(self):
        self.assertIn("send a \"draft\"", self.run_("review.card.put", key=K17, section="waiting")["error"])
        self.run_("review.card.put", key=K17, draft=draft())
        self.assertTrue(self.run_("review.card.put", key=K17, section="waiting", note="waits on CI")["ok"])
        self.assertEqual(self.w.store.data["orch"]["view"]["cards"][K17]["section"], "waiting")
        # the six-group desk's names still place a card
        self.assertTrue(self.run_("review.card.put", key=K17, section="hidden", note="fits")["ok"])
        self.assertEqual(self.w.store.data["orch"]["view"]["cards"][K17]["section"], "set_aside")
        self.assertFalse(self.run_("review.card.put", key=K17, section="nowhere")["ok"])

    def test_the_answer_to_an_ask_goes_on_the_cards_thread(self):
        self.run_("review.card.put", key=K17, draft=draft())
        self.card().update({"state": "with_reviewer", "decision": {"action": "send_back", "reason": "Tests?"}})
        out = self.run_("review.card.put", key=K17, section="needs_you")
        self.assertIn('"answer"', out["error"])
        out = self.run_("review.card.put", key=K17, answer="Yes, three.", draft={"recNote": "Covered."})
        self.assertEqual(out["back"], "answered")
        c = self.card()
        self.assertEqual((c["state"], c["qa"][-1]["q"], c["qa"][-1]["a"], c["recNote"]),
                         ("open", "Tests?", "Yes, three.", "Covered."))

    def test_a_rewrite_as_comment_comes_back_ready_to_post(self):
        self.run_("review.card.put", key=K17, draft=draft())
        self.card().update({"state": "with_reviewer", "decision": {"action": "send_back", "rewrite": "comment", "reason": "softer"}})
        self.run_("review.card.put", key=K17, draft={"body": "A softer note."})
        self.assertEqual((self.card()["state"], self.card()["body"], self.card()["draftFor"], self.card()["back"]["kind"]),
                         ("open", "A softer note.", "comment", "revised"))

    def test_nothing_changes_a_card_whose_click_is_on_its_way_or_decided(self):
        self.run_("review.card.put", key=K17, draft=draft())
        before = dict(self.card())
        for setup in (lambda: self.w.deciding.add(K17), lambda: self.card().update({"state": "working"}),
                      lambda: self.card().update({"state": "decided"})):
            self.w.deciding.clear()
            self.card().update({"state": "open"})
            setup()
            for name, p in [("review.card.put", {"key": K17, "draft": draft(body="Other text.")}),
                            ("review.card.put", {"key": K17, "section": "set_aside"}),
                            ("review.card.fail", {"key": K17, "why": "x"})]:
                out = self.run_(name, **p)
                self.assertFalse(out["ok"], (name, out))
                self.assertIn("the maintainer decided it", out["error"])
            self.assertEqual(self.card()["body"], before["body"])
            self.assertFalse(self.run_("review.card.drop", key=K17)["ok"])

    def done17(self):
        """#17 approved and posted at head a, then a push to head b."""
        self.attach("S1")
        self.run_("review.card.put", key=K17, draft=draft(), section="needs_you")
        self.card().update({"state": "done", "result": "Approved #17 at aaaaaaa.", "doneAt": "2026-12-10T10:00:00Z",
                            "offer": ["approve_queue"], "closed": True, "back": {"kind": "revised"},
                            "decision": {"action": "approve", "head": sha("a"), "at": "2026-12-10T09:59:00Z",
                                         "note": "ship it", "effects": [{"effect": "review", "ok": True}]}})
        self.w.store.data["sessions"]["S1"]["state"] = "carded"
        self.gh[f"repos/{REPO}/pulls/17"] = pr(17, head="b", title="Add a flag")
        self.gh[f"repos/{REPO}/pulls/17/commits"] = [{"sha": sha("a")}, {"sha": sha("b")}]
        self.w.facts.get("open_prs", {}).pop(f"{REPO}#17", None)  # the next read sees the push

    def test_a_new_draft_replaces_a_done_card_and_keeps_its_outcome(self):
        self.done17()
        self.attach("S2")  # the re-review at the new head
        out = self.run_("review.card.put", key=K17, draft=draft(head=sha("b"), body="Still good."), section="needs_you")
        self.assertTrue(out["ok"], out)
        c = self.card()
        self.assertEqual((c["state"], c["head"], c["body"], c["session"], c["decision"]),
                         ("open", sha("b"), "Still good.", "S2", None))
        for gone in ("result", "doneAt", "offer", "closed", "back"):
            self.assertNotIn(gone, c)
        self.assertEqual(c["qa"], [{"q": "ship it", "a": "Approved #17 at aaaaaaa.", "at": "2026-12-10T10:00:00Z",
                                    "done": {"action": "approve", "head": sha("a"), "at": "2026-12-10T09:59:00Z"}}])
        workers = self.w.store.data["sessions"]
        self.assertEqual((workers["S1"]["state"], workers["S2"]["state"], workers["S2"]["card"]),
                         ("replaced", "carded", K17))
        self.assertEqual(self.gh.writes, [])

    def test_a_new_draft_with_no_session_does_not_bind_the_done_cards(self):
        self.done17()
        out = self.run_("review.card.put", key=K17, draft=draft(head=sha("b")))
        self.assertTrue(out["ok"], out)
        self.assertNotIn("session", self.card())

    def test_a_done_card_takes_nothing_but_a_new_draft(self):
        self.done17()
        before = dict(self.card())
        for name, p in [("review.card.put", {"key": K17, "section": "set_aside"}),
                        ("review.card.put", {"key": K17, "note": "x"}),
                        ("review.card.put", {"key": K17, "media": []}),
                        ("review.card.put", {"key": K17, "answer": "x", "draft": draft(head=sha("b"))}),
                        ("review.card.put", {"key": K17, "decline": True, "draft": draft(head=sha("b"))}),
                        ("review.card.fail", {"key": K17, "why": "x"})]:
            out = self.run_(name, **p)
            self.assertFalse(out["ok"], (name, p))
            self.assertIn('send a new "draft" to write a new card in its place', out["error"])
        self.assertEqual(self.card(), before)

    def test_a_put_after_the_page_read_the_card_makes_the_click_stale(self):
        self.run_("review.card.put", key=K17, draft=draft())
        seen = {"updatedAt": self.card()["updatedAt"], "head7": self.card()["head7"]}
        self.run_("review.card.put", key=K17, draft=draft(body="Changed after he read it."))
        posted = []
        self.w.review_action = lambda *a: posted.append(a)
        self.w.decide({"key": K17, "action": "approve", "reason": "", "origin": "dashboard", "seen": seen})
        self.assertEqual(posted, [])
        self.assertIn("changed since you read it", self.w.msgs[K17][0])

    def test_no_command_writes_to_github(self):
        self.attach()
        self.run_("review.state")
        self.run_("review.state", key=K17)
        self.run_("review.review.start", repo=REPO, kind="pr", num=17)
        self.run_("review.card.put", key=K17, draft=draft())
        self.run_("review.card.put", key=K17, section="needs_you", rec="approve")
        self.run_("review.github.read", repo=REPO, kind="pr", num=17)
        self.run_("review.github.read")
        self.run_("review.instructions.put", text="Watch only acme/widgets.", why="asked")
        self.run_("review.card.fail", key=K17, why="gave up")
        self.run_("review.session.forget", session="S1")
        self.run_("review.card.revive", key=K17)
        self.run_("review.card.drop", key=K17)
        self.assertEqual((self.gh.writes, self.gh.merges), ([], []))
        self.assertFalse([m for m, _ in self.calls if m.startswith(("sessions.create", "sessions.turn", "session."))])

    def test_forget_after_the_card_leaves_it_ready_to_decide(self):
        # the live desk's order: the session carded, then the orchestrator removed it
        self.attach()
        self.run_("review.card.put", key=K17, draft=draft())
        out = self.run_("review.session.forget", session="S1")
        self.assertEqual(out["cards"], [K17])
        c = self.card()
        self.assertEqual((c["state"], c.get("session")), ("open", None))
        self.assertNotIn("closed", c)
        self.assertNotIn("sessionClosed", c)
        self.assertTrue(self.run_("review.card.put", key=K17, section="needs_you")["ok"])

    def test_forget_before_a_usable_draft_marks_the_card_and_a_new_session_clears_it(self):
        self.attach()
        self.run_("review.card.put", key=K17, draft=draft())
        self.card().update({"state": "failed", "headMoved": True})  # new commits: the draft can't post
        self.run_("review.session.forget", session="S1")
        self.assertEqual(self.card()["sessionClosed"]["session"], "S1")
        self.attach("S2")  # a new review at the new head holds the card
        self.assertNotIn("sessionClosed", self.card())
        self.assertEqual(self.card()["session"], "S2")
        self.run_("review.session.forget", session="S2")  # gone before it wrote a draft
        c = self.card()
        self.assertEqual((c["state"], c["sessionClosed"]["session"]), ("failed", "S2"))
        self.attach("S3")
        self.assertEqual(self.card()["session"], "S3")
        self.assertNotIn("sessionClosed", self.card())

    def test_attach_refusals(self):
        self.rows = []
        self.assertIn("no live session", self.run_("review.session.attach", session="X", repo=REPO, kind="pr", num=17)["error"])
        self.w.store.data["orch"]["session"] = "O1"
        self.assertIn("your own session", self.run_("review.session.attach", session="O1", repo=REPO, kind="pr", num=17)["error"])
        self.attach()
        self.assertEqual(self.attach()["note"], "already tracked")

    def test_github_read_of_one_item_follows_a_moved_head(self):
        self.run_("review.card.put", key=K17, draft=draft())
        self.gh[f"repos/{REPO}/pulls/17"] = pr(17, head="b")
        out = self.run_("review.github.read", repo=REPO, kind="pr", num=17)
        self.assertEqual((out["item"]["head"], out["cards"][K17]["headMoved"]), (sha("b"), True))
        closed = {**pr(17, head="b"), "state": "closed"}
        self.gh[f"repos/{REPO}/pulls/17"] = closed
        self.assertIn("is closed", self.run_("review.github.read", repo=REPO, kind="pr", num=17)["error"])
        self.assertIsNone(self.card())

    def test_state_and_instructions(self):
        self.run_("review.card.put", key=K17, draft=draft())
        st = self.run_("review.state")
        self.assertEqual(([c["key"] for c in st["cards"]], st["profile"]), ([K17], "default"))
        self.assertEqual(self.run_("review.state", key=K17)["card"]["body"], "Approve.")
        self.assertTrue(self.run_("review.instructions.put", text="Watch only acme/widgets.", why="asked")["ok"])
        self.assertEqual(self.w.instructions(), "Watch only acme/widgets.")
        self.assertFalse(self.run_("review.instructions.put", text="", why="")["ok"])


class ProviderCalls(unittest.TestCase):
    def test_a_host_request_is_answered_by_id_and_refusals_are_results(self):
        out = io.StringIO()
        t = Transport(io.StringIO(), out, lambda m, p: None,
                      lambda m, p: {"ok": True, "echo": p} if m == "provider.review.state" else (_ for _ in ()).throw(LookupError(m)))
        t.serve("h-1", "provider.review.state", {"a": 1})
        t.serve("h-2", "provider.nope", {})
        lines = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual(lines[0], {"jsonrpc": "2.0", "id": "h-1", "result": {"ok": True, "echo": {"a": 1}}})
        self.assertEqual((lines[1]["id"], lines[1]["error"]["code"]), ("h-2", -32601))


class Names(unittest.TestCase):
    def test_short_repo_names(self):
        watched = ["AcmeCorp/Acme-Corp-API", "AcmeCorp/acmecorp-mobile"]
        self.assertEqual(short_repo("AcmeCorp/Acme-Corp-API", watched), "api")
        self.assertEqual(short_repo("AcmeCorp/acmecorp-mobile", watched), "mobile")
        self.assertEqual(short_repo("acme/widgets", ["acme/widgets"]), "")
        self.assertEqual(short_repo("acme/web-app", ["acme/web-app", "acme/web-api"]), "app")

    def test_the_aoe_profile_comes_from_the_daemon_command_line_else_the_environment(self):
        import desk_core.config as C
        real = C.subprocess.run
        try:
            C.subprocess.run = lambda *a, **k: type("R", (), {"stdout": "/x/aoe serve --daemon-child --profile work\n",
                                                             "returncode": 0})()
            self.assertEqual(aoe_profile(ppid=1, env={}), "work")
            C.subprocess.run = lambda *a, **k: type("R", (), {"stdout": "python3 -m unittest\n", "returncode": 0})()
            self.assertEqual(aoe_profile(ppid=1, env={"AGENT_OF_EMPIRES_PROFILE": "work"}), "work")
            self.assertEqual(aoe_profile(ppid=1, env={}), "")
        finally:
            C.subprocess.run = real


if __name__ == "__main__":
    unittest.main()
