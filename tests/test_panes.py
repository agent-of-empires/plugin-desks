"""The active card's session panes (desk_core/panes.py): the diff of the item branch, the session's terminal lines,
the agent status and the item's links, and the desks.panes page request."""
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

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

    def test_a_non_utf8_diff_is_shown_with_replacement_characters(self):
        it = self.item()
        self.started(key=it["key"])
        git(self.repo, "checkout", "build/w1-add-a-thing")
        (self.repo / "a.py").write_bytes(b"caf\xe9\n")
        git(self.repo, "commit", "-am", "latin-1 text")
        git(self.repo, "checkout", "main")
        out = panes.snapshot(self.w, it)["panes"]["diff"]
        self.assertIn("caf\ufffd", out["text"])


class Deadline(PaneCase):
    def test_collection_uses_one_deadline_below_the_provider_limit(self):
        it = self.item()
        self.started(key=it["key"])
        self.panes["S1"] = "hello\n"
        seen = []
        orig = self.w.run_aoe
        self.w.run_aoe = lambda args, timeout=60: seen.append(timeout) or orig(args, timeout)
        with mock.patch.object(panes, "DEADLINE", 0.6):
            out = panes.snapshot(self.w, it)["panes"]
        self.assertIn("diff", out)
        self.assertIn("terminal", out)
        self.assertIn("links", out)
        self.assertTrue(seen and 0 < seen[0] <= 0.6, seen)

    def test_what_was_collected_is_returned_when_the_deadline_runs_out(self):
        it = self.item()
        self.started(key=it["key"])
        self.panes["S1"] = "hello\n"
        called = []
        orig = self.w.run_aoe
        self.w.run_aoe = lambda args, timeout=60: called.append(args) or orig(args, timeout)

        def slow_diff(w, item, until=None):
            time.sleep(0.25)
            return {"branch": item["branch"], "base": item["base"], "text": "+late"}

        with mock.patch.object(panes, "DEADLINE", 0.1), mock.patch.object(panes, "diff_of", slow_diff):
            out = panes.snapshot(self.w, it)["panes"]
        self.assertIn("diff", out)
        self.assertNotIn("terminal", out)
        self.assertIn("agent", out)
        self.assertIn("links", out)
        self.assertEqual(called, [])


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

    def test_the_terminal_view_keeps_the_backend_note_when_it_cuts_the_diff(self):
        it = self.item()
        self.started(key=it["key"])
        git(self.repo, "checkout", "build/w1-add-a-thing")
        (self.repo / "a.py").write_text("x\n" * 5000)
        git(self.repo, "commit", "-am", "a big change")
        git(self.repo, "checkout", "main")
        rows = [r["text"] for r in self.sections(it)["Diff"]]
        self.assertTrue(any("larger excerpt" in x for x in rows), rows)
        self.assertTrue(any("Run git diff" in x for x in rows), rows)

    def test_a_card_replaced_during_pane_capture_is_shown_whole(self):
        from desk_core import view
        it = self.item()
        self.started(key=it["key"])
        it.update({"state": "open", "card": {"n": 1, "body": "OLD-BODY", "buttons": [{"label": "Yes"}]}})
        self.w.store.items[it["key"]] = it
        self.panes["S1"] = "hello\n"
        replaced = []
        orig = self.w.run_aoe

        def capture(args, timeout=60):
            if "capture" in args and not replaced:
                replaced.append(1)
                # a page action replaces the open card while the lock is given up
                def replace():
                    with self.w.host.lock:
                        it["history"] = [*(it.get("history") or []), {"n": 1, "body": "OLD-BODY", "closed": "replaced"}]
                        it.update({"card": {"n": 2, "body": "NEW-BODY", "buttons": [{"label": "No"}]},
                                   "updatedAt": "2030-01-01T00:00:00.000Z"})
                        self.w.store.items[it["key"]] = it
                with self.w.lock.released():
                    t = threading.Thread(target=replace)
                    t.start()
                    t.join(2)
                self.assertFalse(t.is_alive(), "the state lock was not released during pane capture")
            return orig(args, timeout)

        self.w.run_aoe = capture
        with self.w.lock:
            out = view.view(self.w.host, {"desk": "build", "key": it["key"]})
        body = [r["text"] for s in out["sections"] if s.get("title") != "Earlier cards" for r in s.get("rows") or []
                if not (s.get("title") in ("Sessions", "Diff", "Terminal", "About", "Now"))]
        self.assertIn("NEW-BODY", body)
        self.assertNotIn("OLD-BODY", body)
        self.assertEqual(out["form"]["card"], 2)

    def test_a_slow_replacement_returns_the_latest_card_without_waiting_past_the_deadline(self):
        from desk_core import view
        it = self.item()
        self.started(key=it["key"])
        it.update({"state": "open", "card": {"n": 1, "body": "OLD-BODY", "buttons": [{"label": "Yes"}]}})
        self.w.store.items[it["key"]] = it
        self.panes["S1"] = "hello\n"
        calls = []
        orig = self.w.run_aoe

        def slow_capture(args, timeout=60):
            if "capture" in args:
                calls.append(1)
                if len(calls) == 1:
                    # the card is replaced while the lock is given up, then the capture runs past the deadline
                    with self.w.lock.released():
                        it["history"] = [*(it.get("history") or []), {"n": 1, "body": "OLD-BODY", "closed": "replaced"}]
                        it.update({"card": {"n": 2, "body": "NEW-BODY", "buttons": [{"label": "No"}]},
                                   "updatedAt": "2030-01-01T00:00:00.000Z"})
                        self.w.store.items[it["key"]] = it
                    time.sleep(0.4)
            return orig(args, timeout)

        self.w.run_aoe = slow_capture
        with mock.patch.object(panes, "DEADLINE", 0.2):
            start = time.monotonic()
            with self.w.lock:
                out = view.view(self.w.host, {"desk": "build", "key": it["key"]})
            took = time.monotonic() - start
        body = [r["text"] for s in out["sections"] if s.get("title") != "Earlier cards" for r in s.get("rows") or []
                if not (s.get("title") in ("Sessions", "Diff", "Terminal", "About", "Now"))]
        self.assertIn("NEW-BODY", body)
        self.assertNotIn("OLD-BODY", body)
        self.assertEqual(out["form"]["card"], 2)
        self.assertEqual(len(calls), 1, "the retry ran a second capture after the shared deadline")
        titles = [s.get("title") for s in out["sections"]]
        self.assertNotIn("Diff", titles)
        self.assertNotIn("Terminal", titles)
        self.assertLess(took, 0.2 + 0.4 + 0.3, "the view waited past the shared deadline")

    def test_the_view_shows_panes_for_an_item_without_an_open_card(self):
        from desk_core import view
        it = self.item()
        self.started(key=it["key"])
        self.panes["S1"] = "hello\n"
        self.assertFalse(it.get("card"))
        self.assertIsNone(panes.revision(it)[1])
        with self.w.lock:
            out = view.view(self.w.host, {"desk": "build", "key": it["key"]})
        titles = [s.get("title") for s in out["sections"]]
        self.assertIn("Diff", titles)
        self.assertIn("Terminal", titles)


class Details(unittest.TestCase):
    """Pane availability on the full items the page gets along with the focused one."""

    def test_a_detail_item_carries_the_panes_it_has(self):
        from desk_core import state
        items = {k: {"key": k, "title": k, "state": "open", "feed": [], "history": []} for k in ("w1", "w2", "w3")}
        data = {"items": items, "orch": {"order": ["w1", "w2", "w3"]}, "sessions": {}}
        names = {"w1": ["diff"], "w2": ["diff", "terminal"], "w3": []}
        out = state.build(data, focus_key="w1", recent=["w3", "w2"], panes=names["w1"],
                          avail=lambda it: names[it["key"]])
        self.assertEqual(out["focus"]["panes"], ["diff"])
        self.assertEqual(out["details"]["w2"]["panes"], ["diff", "terminal"])
        self.assertNotIn("panes", out["details"]["w3"])  # no panes, no list: the same rule as focus

    def test_pane_names_are_dropped_before_a_draft_is_clipped(self):
        from desk_core import state
        item = {"key": "w1", "title": "w1", "state": "open", "feed": [], "history": [],
                "url": "https://github.com/org/repo/pull/12", "repo": "org/repo",
                "card": {"n": 1, "body": "Review this?", "review": True,
                         "replies": [{"i": 0, "path": "a.py", "line": 10, "body": "d" * 1000}]}}
        data = {"items": {"w1": item}, "orch": {"order": ["w1"]}, "sessions": {}}
        plain = state.build(data, focus_key="w1", limit=10_000_000)
        self.assertNotIn("panes", plain["focus"])
        limit = state.size(plain) + 1
        loose = state.build(data, focus_key="w1", limit=10_000_000, panes=["links"])
        self.assertEqual(len(loose["focus"]["card"]["replies"][0]["body"]), 1000)
        tight = state.build(data, focus_key="w1", limit=limit, panes=["links"])
        self.assertNotIn("panes", tight["focus"])
        self.assertEqual(len(tight["focus"]["card"]["replies"][0]["body"]), 1000)
        self.assertNotIn("cut", tight["focus"]["card"])
        self.assertLessEqual(state.size(tight), limit)

    def test_pane_names_stay_when_row_trims_bring_a_large_desk_under_the_limit(self):
        from desk_core import state
        items = {"w1": {"key": "w1", "title": "Focus", "state": "open", "feed": [], "history": []}}
        for i in range(250):
            items[f"w{i + 2}"] = {"key": f"w{i + 2}", "title": f"Item {i} " + "t" * 100, "state": "open",
                                  "note": "n" * 300, "feed": [], "history": []}
        data = {"items": items, "orch": {"order": list(items.keys())}, "sessions": {}}
        names = ["diff", "terminal", "agent", "links"]
        self.assertGreater(state.size(state.build(data, focus_key="w1", limit=10_000_000, panes=names)), 64_512)
        out = state.build(data, focus_key="w1", limit=64_512, panes=names)
        self.assertTrue(any(len(s.get("note", "")) == 80 for s in out["items"]), "the rows were not trimmed")
        self.assertEqual(out["focus"]["panes"], names)
        self.assertLessEqual(state.size(out), 64_512)

    def test_pane_names_stay_when_card_media_leaves_the_payload_fitting_only_compactly(self):
        from desk_core import state
        items = {"w1": {"key": "w1", "title": "Focus", "state": "open", "feed": [], "history": [],
                         "card": {"n": 1, "body": "b", "media": [{}]}}}
        for i in range(400):
            items[f"w{i + 2}"] = {"key": f"w{i + 2}", "title": f"Item {i} " + "t" * 100, "state": "open",
                                   "note": "n" * 300, "feed": [], "history": []}
        data = {"items": items, "orch": {"order": list(items)}, "sessions": {}}
        media = {"key": "w1", "n": 1, "items": [
            {"kind": "image", "name": "a.png", "src": "data:" + "A" * 20_000,
             "full": {"id": "a" * 16, "type": "image/webp", "size": 9}}]}
        names = ["diff", "terminal", "agent", "links"]
        out = state.build(data, focus_key="w1", limit=64_512, panes=names, media=media)
        self.assertEqual(out["focus"]["panes"], names)
        self.assertLessEqual(state.compact(out), 64_512)
        self.assertGreater(state.size(out), 64_512, "the media fallback left size() over the limit")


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
