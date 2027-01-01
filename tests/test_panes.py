"""The active card's session panes (desk_core/panes.py): the diff of the item branch, the session's terminal lines,
the agent status and the item's links, and the desks.panes page request."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from desk_core import panes
from desk_core.store import Store
from desk_core.worker import Worker
from tests.base import Case
from tests.helpers import REPO
from desks.build import DESK


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=20)


class PaneCase(Case):
    def setUp(self):
        super().setUp()
        self.repo = Path(self.tmp.name) / "widgets"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "T")
        (self.repo / "a.py").write_text("one\ntwo\n")
        git(self.repo, "add", "a.py")
        git(self.repo, "commit", "-m", "start")
        git(self.repo, "checkout", "-b", "build/w1-add-a-thing")
        (self.repo / "a.py").write_text("one\nTWO\nthree\n")
        git(self.repo, "commit", "-am", "the change")
        git(self.repo, "checkout", "main")
        self.w.projects = [{"name": "widgets", "path": str(self.repo), "repo": REPO}]

    def item(self, **kw):
        key = self.work_item(**{"branch": "build/w1-add-a-thing", "base": "main", **kw})
        return self.w.store.items[key]


class Diff(PaneCase):
    def test_the_diff_shows_the_item_branch_against_its_base(self):
        it = self.item()
        self.started(key=it["key"])
        out = panes.snapshot(self.w, it)["panes"]["diff"]
        self.assertEqual((out["branch"], out["base"]), ("build/w1-add-a-thing", "main"))
        self.assertIn("-two", out["text"])
        self.assertIn("+TWO", out["text"])
        self.assertIn("+three", out["text"])

    def test_no_branch_means_no_diff_pane(self):
        it = self.item()
        it.pop("branch")
        self.assertNotIn("diff", panes.snapshot(self.w, it)["panes"])
        self.assertNotIn("diff", panes.available(self.w, it))

    def test_the_diff_is_cut_with_a_note_when_it_is_long(self):
        it = self.item()
        self.started(key=it["key"])
        git(self.repo, "checkout", "build/w1-add-a-thing")
        (self.repo / "a.py").write_text("x\n" * 4000)
        git(self.repo, "commit", "-am", "a big change")
        git(self.repo, "checkout", "main")
        out = panes.snapshot(self.w, it)["panes"]["diff"]
        self.assertEqual(len(out["text"]), panes.DIFF_MAX)
        self.assertIn("Run git diff", out["note"])


class Terminal(PaneCase):
    def test_the_terminal_shows_the_last_lines_of_the_session_pane(self):
        it = self.item()
        self.started(key=it["key"])
        self.panes["S1"] = "$ claude\n> Fix it\nAll tests passed.\n"
        out = panes.snapshot(self.w, it)["panes"]["terminal"]
        self.assertEqual(out["session"], "S1")
        self.assertIn("All tests passed.", out["text"])
        self.assertIn("session", self.aoe_calls[-1][0:2] + self.aoe_calls[-1])
        self.assertIn("capture", self.aoe_calls[-1])

    def test_an_unreadable_pane_leaves_the_terminal_out(self):
        it = self.item()
        self.started(key=it["key"])
        it["session"] = "missing"
        out = panes.snapshot(self.w, it)["panes"]
        self.assertNotIn("terminal", out)

    def test_no_session_means_no_terminal_or_agent_pane(self):
        it = self.item()
        it.pop("url", None)
        self.assertEqual(panes.available(self.w, it), ["diff"])
        out = panes.snapshot(self.w, it)["panes"]
        self.assertNotIn("terminal", out)
        self.assertNotIn("agent", out)


class AgentAndLinks(PaneCase):
    def test_the_agent_pane_lists_the_items_sessions_with_status(self):
        it = self.item()
        self.started(key=it["key"])
        self.listed[0]["status"] = "Running"
        self.w.store.data["sessions"]["S1"]["lastStatus"] = "Running"
        out = panes.snapshot(self.w, it)["panes"]["agent"]
        (s,) = out["sessions"]
        self.assertEqual((s["id"], s["role"], s["status"], s["current"]), ("S1", "work", "Running", True))

    def test_the_links_pane_has_the_issue_pr_and_origin_links(self):
        it = self.item(issue=7)
        it.update({"url": f"https://github.com/{REPO}/issues/7", "pr": 9,
                   "origin": "Linear", "originUrl": "https://linear.app/acme/issue/ENG-1", "watch": {"todo": "Checks pass."}})
        out = panes.snapshot(self.w, it)["panes"]["links"]
        self.assertEqual(out["todo"], "Checks pass.")
        self.assertEqual([x["url"] for x in out["items"]],
                         [f"https://github.com/{REPO}/issues/7", f"https://github.com/{REPO}/pull/9", "https://linear.app/acme/issue/ENG-1"])
        self.assertEqual(out["items"][2]["label"], "Linear")

    def test_no_links_means_no_links_pane(self):
        it = self.item()
        it.pop("url", None)
        self.assertNotIn("links", panes.snapshot(self.w, it)["panes"])


class TerminalView(PaneCase):
    def sections(self, it):
        from desk_core import view
        return {s.get("title"): s["rows"] for s in view.card(self.w, it, "/desks?link=build.w1") if s.get("title")}

    def test_the_terminal_view_shows_the_diff_and_the_terminal_sections(self):
        it = self.item()
        self.started(key=it["key"])
        self.panes["S1"] = "\n".join(f"line {i}" for i in range(12))
        got = self.sections(it)
        diff = got["Diff"]
        self.assertEqual(diff[0]["text"], "build/w1-add-a-thing against main")
        self.assertTrue(any(r.get("style") == "add" and r["text"].startswith("+TWO") for r in diff))
        self.assertTrue(any(r.get("style") == "del" and r["text"].startswith("-two") for r in diff))
        term = got["Terminal"]
        self.assertIn("line 11", [r["text"] for r in term])
        self.assertTrue(any("all of it is on the page" in r["text"] for r in term))

    def test_the_terminal_view_keeps_no_diff_or_terminal_without_them(self):
        it = self.item()
        it.pop("url", None)
        it.pop("branch", None)
        got = self.sections(it)
        self.assertNotIn("Diff", got)
        self.assertNotIn("Terminal", got)


class Request(unittest.TestCase):
    """desks.panes through the host, as the page asks it."""

    def test_the_page_request_returns_the_panes_and_refuses_a_missing_item(self):
        from desk_core.host import Host
        with tempfile.TemporaryDirectory() as d:
            host = Host({"build": DESK}, root=Path(d) / "data")
            w = Worker(DESK, store=Store(str(Path(d) / "desk.json")), host=host)
            host.workers["build"] = w
            w.store.items["w1"] = {"key": "w1", "title": "One", "repo": REPO, "session": "S1",
                                   "url": f"https://github.com/{REPO}/issues/7", "feed": [], "history": []}
            w.item_sessions = lambda it: []
            got = host.provider_call("provider.desks.panes", {"desk": "build", "key": "w1"})
            self.assertTrue(got["ok"])
            self.assertEqual(got["key"], "w1")
            self.assertIn("links", got["panes"])
            self.assertFalse(host.provider_call("provider.desks.panes", {"desk": "build", "key": "gone"})["ok"])
            self.assertFalse(host.provider_call("provider.desks.panes", {"desk": "nope", "key": "w1"})["ok"])


class Payload(PaneCase):
    def test_the_focused_item_is_marked_with_the_panes_it_has(self):
        it = self.item(issue=7)
        self.started(key=it["key"])
        it["url"] = f"https://github.com/{REPO}/issues/7"
        self.w.store.data["focus"] = it["key"]
        p = self.w.payload(60_000)
        self.assertEqual(p["focus"]["panes"], ["diff", "terminal", "agent", "links"])


if __name__ == "__main__":
    unittest.main()
