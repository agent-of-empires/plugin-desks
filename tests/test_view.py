"""desks.view, what the terminal program shows: the list, a card whole, and a card's Markdown as plain rows."""
import contextlib
import copy
import io
import json
import os
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest import mock

from desk_core import plain, roster, seal, state, store, view
from desk_core import worker as W
from desk_core.host import Host
from desk_core.state import GROUPS, group_of
from desk_core.times import iso
from desk_terminal import aoe
from desk_terminal.screen import lines
from desks.build import DESK
from tests.base import CONTEXT, Case, ask
from tests.helpers import REPO, by_terminal
from tests.test_desks import Desks


def texts(sections, title=""):
    return [r["text"] for s in sections if s.get("title", "") == title for r in s["rows"]]


class Groups(Case):
    def test_each_item_is_in_one_group(self):
        for it, want in (({}, "need"), ({"state": "answered"}, "wait"), ({"state": "answered", "parked": True}, "wait"),
                         ({"state": "open", "parked": True}, "need"), ({"state": "done", "parked": True}, "done"),
                         ({"state": "dropped"}, "done"), ({"state": "active", "parked": True}, "park"),
                         ({"state": "active", "stage": "Parked"}, "park"), ({"state": "active", "stage": "Waiting"}, "waiting"),
                         ({"state": "active", "stage": "waiting", "parked": True}, "park"), ({"state": "active", "stage": "queued"}, "queued")):
            self.assertEqual(group_of(it, DESK), want, it)
            self.assertIn(want, GROUPS)
        self.assertEqual(group_of({"state": "active", "stage": "waiting"}), "wait")

    def test_waiting_omits_answered_and_ended_items(self):
        self.assertIsNone(state.waiting("build", {"key": "w1", "state": "answered"}))
        self.assertIsNone(state.waiting("build", {"key": "w1", "state": "done"}))
        self.assertEqual(state.waiting("build", {"key": "w1", "state": "open"})["key"], "w1")


class Shown(Desks):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.w = self.host.workers["build"]
        self.put("item.put", title="Faster picker", repo=REPO, issue=75, stage="queued", **CONTEXT)
        self.key = self.put("card.put", title="Two windows", body="Start?", buttons=["Start", "Not now"], **CONTEXT)["key"]

    def put(self, cmd, **p):
        out = self.host.provider_call(f"provider.build.{cmd}", p)
        self.assertTrue(out["ok"], out)
        return out

    def view(self, **p):
        out = self.host.provider_call("provider.desks.view", p)
        self.assertTrue(out["ok"], out)
        return out


class View(Shown):
    def test_the_view_names_the_tab_strip_in_registry_order_and_one_desk_per_tab(self):
        self.w.store.items["d1"] = {"key": "d1", "title": "Finished", "state": "done", "closedAt": iso(datetime.now(timezone.utc)), "result": "merged"}
        out = self.view()
        tabs = out["tabs"]
        self.assertEqual([(t["desk"], t["title"]) for t in tabs],
                         [("_needs", "Needs you"), ("build", "Build"), ("notes", "Notes")])
        self.assertEqual(tabs[0]["needs"], 1)
        self.assertEqual(out["active"], "_needs")
        build = self.view(tab="build")
        self.assertEqual(build["active"], "build")
        rows = [r for s in build["sections"] for r in s["rows"]]
        self.assertTrue(rows and all((r.get("open") or {}).get("desk") == "build" for r in rows))
        self.assertFalse(any("Notes desk" in (s.get("title") or "") for s in build["sections"]))
        self.assertEqual([t["desk"] for t in build["tabs"]], [t["desk"] for t in tabs])
        done = next(s for s in build["sections"] if s.get("title") == "Done")
        self.assertEqual((done["group"]["desks"], done["note"]), (["build"], "1"))

    def test_loose_prs_are_counted_per_desk_tab_and_shared_by_desks_that_see_them(self):
        pr = {"repo": "acme/widgets", "num": 5, "title": "Loose work", "told": True}
        other = {"repo": "acme/build", "num": 6, "title": "Only build", "told": True}
        self.put("item.put", title="Build only", repo="acme/build", stage="queued", **CONTEXT)  # build's items: acme/widgets and acme/build
        n = self.host.workers["notes"]
        n.store.items["n1"] = {"key": "n1", "title": "Notes item", "state": "active", "stage": "new", "repo": "acme/widgets"}
        self.w.store.data["look"]["loose"] = {"acme/widgets#5": pr, "acme/build#6": other}
        n.store.data["look"]["loose"] = {"acme/widgets#5": pr}
        build = next(s for s in self.view(tab="build")["sections"] if s.get("title") == "Open PRs on no item")
        self.assertEqual((build["note"], len(build["rows"])), ("2", 2))
        notes = next(s for s in self.view(tab="notes")["sections"] if s.get("title") == "Open PRs on no item")
        self.assertEqual((notes["note"], [r["text"] for r in notes["rows"]]), ("1", ["widgets#5 Loose work"]))

    def test_a_group_is_open_as_the_desk_tab_keeps_it(self):
        self.put("item.put", title="Queued build", repo=REPO, stage="queued", **CONTEXT)
        out = self.host.provider_call("provider.notes.item.put", {**CONTEXT, "title": "Queued notes", "repo": REPO, "stage": "queued"})
        self.assertTrue(out["ok"], out)
        self.w.store.data["listFolds"] = {"queued": False}  # Build keeps Queued open
        self.host.workers["notes"].store.data["listFolds"] = {"queued": True}
        build = next(s for s in self.view(tab="build")["sections"] if s.get("title") == "Queued")
        notes = next(s for s in self.view(tab="notes")["sections"] if s.get("title") == "Queued")
        self.assertEqual((build["group"]["open"], build["group"]["desks"]), (True, ["build"]))
        self.assertEqual((notes["group"]["open"], notes["group"]["desks"]), (False, ["notes"]))

    def test_one_desk_hides_the_tabs(self):
        root = Path(self.tmp.name) / "one"
        (root / "build").mkdir(parents=True)
        roster.save(root, ["build"])
        host = Host({"build": DESK}, io.StringIO(), io.StringIO(), gh=self.gh, root=root)
        host.call = lambda m, p=None, **k: {"value": None} if m == "config.get" else {"sessions": []} if m == "sessions.list" else {"projects": []} if m == "projects.list" else {}
        host.disk_free_gb = lambda: 500.0
        with mock.patch.object(W.Worker, "spawn", lambda *a, **k: None):
            host.start()
            out = host.provider_call("provider.desks.view", {})
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["tabs"], out["active"]), ([], "_needs"))
        rows = [r for s in out["sections"] for r in s["rows"]]
        self.assertTrue(any((r.get("open") or {}).get("desk") == "build" for r in rows))

    def test_a_picture_is_its_name_length_size_and_file(self):
        it = self.w.store.items[self.key]
        it["card"].update(session="S1", media=[{"file": "demo/run.mp4", "caption": "The run", "secs": 12}, {"file": "a.png", "kept": "w2/1-0.png"},
                                               {"file": "gone.png"}])
        film, copy = self.w.session_dir("S1") / "demo" / "run.mp4", self.w.media_dir / "w2" / "1-0.png"
        for at, size in ((film, 3000), (copy, 10)):
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_bytes(b"x" * size)
        self.assertEqual(texts(self.view(desk="build", key=self.key)["sections"], "Pictures and video"),
                         ["run.mp4 · The run · 12 seconds · 3 KB", str(film), "a.png · 1 KB", str(copy), "gone.png · its file is gone"])

    def test_a_card_has_its_pictures_first_and_the_reason_under_its_text(self):
        self.w.store.items[self.key]["card"].update(media=[{"file": "a.png"}], why="All checks pass.")
        rows = [r["text"] for s in self.view(desk="build", key=self.key)["sections"] for r in s["rows"]]
        at = [next(i for i, x in enumerate(rows) if t in x) for t in ("a.png", "Start?", "All checks pass.", "Your reply")]
        self.assertEqual(at, sorted(at))

    def test_the_list_has_each_desk_its_cards_and_the_groups(self):
        out = self.view()
        self.assertEqual(out["head"], "1 needs you")
        desk = out["sections"][0]
        self.assertEqual((desk["title"], desk["note"]), ("Build desk", "1 needs you"))
        self.assertEqual(desk["rows"][-1], {"text": "Two windows", "sub": "Start?", "note": "0m", "open": {"desk": "build", "key": self.key}})
        self.assertEqual(desk["open"], {"desk": "build", "key": "desk"})
        self.assertEqual((out["sections"][1]["title"], out["sections"][1]["note"]), ("Notes desk", "Idle"))
        (queued,) = [s for s in out["sections"] if s["title"] == "Queued"]
        self.assertEqual((queued["note"], queued["fold"], queued["rows"][0]["text"]), ("1", True, "Build · widgets#75 Faster picker"))
        self.host.handle("desk.set", {"desk": "notes", "enabled": False, "origin": "dashboard"})
        self.assertEqual(list(self.host.workers), ["build"])
        (queued,) = [s for s in self.view()["sections"] if s["title"] == "Queued"]
        self.assertEqual(queued["rows"][0]["text"], "widgets#75 Faster picker")

    def test_each_job_is_under_its_desk_with_one_status_and_its_time_and_those_left_for_now_are_last(self):
        ago = lambda **k: iso(datetime.now(timezone.utc) - timedelta(**k))
        self.w.store.items.clear()
        self.w.store.items.update({
            "p": {"key": "p", "title": "Old links", "state": "active", "parked": True, "history": [{"n": 1, "at": "2026-11-23T12:00:00Z"}]},
            "a": {"key": "a", "num": 5746, "title": "Split view", "state": "active", "stage": "running tests", "stageAt": ago(minutes=8),
                  "asks": {"text": "DONE-tests 7dcaf77", "session": "S1"}},  # a report: the stage stays
            "b": {"key": "b", "title": "From before", "state": "active", "stage": "build"}})
        self.w.store.data["sessions"]["S1"] = {"session": "S1", "key": "a", "lastStatus": "Running"}
        desk = self.view()["sections"][0]
        self.assertEqual((desk["title"], desk["note"]), ("Build desk", "Waiting on 1 Session"))
        rows = [r["text"] for r in desk["rows"] if r.get("style") != "warn"]
        jobs = list(zip(rows[::2], rows[1::2]))
        self.assertEqual(jobs[-1], ("Old links", "Left for now · asked 23 Nov"))
        self.assertCountEqual(jobs[:-1], [("#5746 Split view", "Session working"), ("From before", "Build")])
        self.assertEqual(desk["rows"][-2]["open"], {"desk": "build", "key": "p"})
        self.assertNotIn("In progress", [s.get("title") for s in self.view()["sections"]])

    def test_a_row_shows_its_last_answer_after_the_orchestrator_read_it(self):
        it = self.w.store.items[self.key]
        self.assertEqual(self.host.waiting()[0]["key"], self.key)
        self.w.handle("answer", {"key": self.key, "card": 1, "button": "Start", "origin": "dashboard"})
        self.assertEqual(self.host.waiting(), [])
        row = next(r for r in view.grouped(self.w, {})["wait"] if r["open"]["key"] == self.key)
        self.assertRegex(row["aside"], r"^Sending \d+[mhd] ago: Start$")
        it["answer"].pop("holdUntil", None)
        self.w.take_answer(it)
        self.assertNotIn("lastAnswer", state.summary({**it, "state": "done"}))
        it["stage"] = "waiting"
        row = next(r for r in view.grouped(self.w, {})["waiting"] if r["open"]["key"] == self.key)
        self.assertRegex(row["aside"], r"^Answered \d+[mhd] ago: Start$")
        self.assertTrue(any("Answered " in x["text"] and "Start" in x["text"]
                            for x in lines({"sections": [{"rows": [row]}]}, 80, compact=True)))
        it["waits"] = {"for": "the CI run", "since": "2026-12-14T09:00:00Z"}  # what it needs now comes first
        row = next(r for g in view.grouped(self.w, {}).values() for r in g if r["open"]["key"] == self.key)
        self.assertRegex(row["aside"], r"^Waits for the CI run, \d+[mhd] · Answered \d+[mhd] ago: Start$")

    def test_a_late_item_whose_session_works_keeps_its_dot(self):
        key = self.put("item.put", title="The cache", **CONTEXT)["key"]
        self.w.store.items[key]["due"] = {"what": "Starts", "at": "2026-12-14T09:00:00Z", "late": True}
        self.w.store.data["sessions"]["S1"] = {"session": "S1", "key": key, "state": "running", "lastStatus": "Running"}
        (row,) = view.grouped(self.w, {})["late"]
        self.assertTrue(row.get("live"))

    def test_many_that_wait_are_sorted_to_the_last_and_keep_their_question(self):
        items, one = self.w.store.items, self.w.store.items[self.key]
        for i in range(200):
            at = f"2026-01-{1 + i // 24:02}T{i % 24:02}:00:00Z"
            items[f"c{i}"] = {**copy.deepcopy(one), "key": f"c{i}", "title": f"{i} " + "long " * 20, "card": {**one["card"], "at": at}}
        self.w.store.data["orch"]["order"] = [f"c{i}" for i in reversed(range(200))]
        self.assertLess(len(self.host.waiting()), 200)  # what the page gets is cut
        rows = self.view(order="time")["sections"][0]["rows"]
        self.assertEqual([r["open"]["key"] for r in rows], [*(f"c{i}" for i in range(200)), self.key])
        for at in ({"order": "time"}, {"desk": "build", "key": "desk"}):
            rows = [r for s in self.view(**at)["sections"] for r in s["rows"] if r.get("open", {}).get("key", "").startswith("c")]
            self.assertTrue(all(r["sub"] == "Start?" and r["note"] for r in rows), at)

    def test_card_sessions_mark_archived_sessions(self):
        it = self.w.store.items[self.key]
        it["session"] = "S2"
        self.w.store.data["sessions"].update({
            "S1": {"session": "S1", "key": self.key, "title": "old", "created": "2026-12-14T08:00:00Z",
                   "lastStatus": "Stopped", "state": "archived", "archived": True},
            "S2": {"session": "S2", "key": self.key, "title": "new", "created": "2026-12-14T09:00:00Z",
                   "lastStatus": "Running", "state": "running"},
        })
        def rows():
            return [r["text"] for s in self.view(desk="build", key=self.key)["sections"] if s.get("title") == "Sessions" for r in s["rows"]]
        self.assertEqual(rows(), ["new: Running", "old: Stopped · archived"])
        self.w.store.data["sessions"].clear()
        self.w.items_lose("S2", "removed")
        self.assertEqual(rows(), ["Work session gone"])

    def test_looking_changes_nothing(self):
        self.look("p1", "build", key=self.key)
        before, sent = copy.deepcopy(self.w.store.data), len(self.calls)
        for p in ({}, {"desk": "build", "key": "w1"}, {"desk": "notes", "key": "w9"}, {"desk": "gone", "key": "w1"}, {"desk": [], "key": {}}):
            self.view(**p)
        self.assertEqual((self.w.store.data, len(self.calls)), (before, sent))
        self.assertEqual(texts(self.view(desk="build", key="gone")["sections"]), ["This item is not there any more."])

    def test_a_card_whole(self):
        self.put("item.update", key=self.key, text="Found the **cause**.")
        self.put("card.put", key=self.key, body="See [the PR](https://github.com/acme/widgets/pull/1).", questions=[
            ask("Scope", "One file or two?", "One", "Two", rec="Two"), ask("Tests", "Which tests?", "Unit", "e2e", multi=True)])
        out = self.view(desk="build", key=self.key)
        s = out["sections"]
        self.assertEqual(out["page"], f"/plugins/agent-of-empires.desks/desks?link=build.{self.key}")
        self.assertEqual(texts(s)[:2], ["Two windows", "Build desk · new · Needs you · Card 2"])
        self.assertIn({"text": "https://github.com/acme/widgets/pull/1", "indent": 2, "open": {"url": "https://github.com/acme/widgets/pull/1"}},
                      [r for x in s for r in x["rows"]])
        self.assertEqual(texts(s, "1. Scope: One file or two?"), ["Two (recommended)", "One", "Other"])
        self.assertEqual(texts(s, "2. Tests: Which tests?"), ["Unit", "e2e", "Other"])
        self.assertEqual([(r["open"]["q"], r["open"].get("label"), r["open"].get("multi")) for x in s for r in x["rows"]
                          if (r.get("open") or {}).get("act") in ("pick", "other")],
                         [("q1", "Two", None), ("q1", "One", None), ("q1", None, None), ("q2", "Unit", True), ("q2", "e2e", True), ("q2", None, True)])
        self.assertEqual(texts(s, "Your answer"), ["Your reply", "[ Send the answer ]"])
        self.assertEqual(out["form"]["questions"][0], {"id": "q1", "header": "Scope", "labels": ["Two", "One"]})
        self.assertTrue(texts(s, "Updates")[0].endswith("Found the cause."))
        self.assertIn("replaced by the next card", texts(s, "Earlier cards")[0])

    def test_an_answer_the_pr_and_the_drafts(self):
        it = self.w.store.items[self.key]
        it.update(pr=9, repo=REPO, watch={"pr": f"{REPO}#9", "state": "open", "ci": "failure", "reviewers": {"robin": "APPROVED"}})
        it["card"].update(media=[{"file": "demo/after.png", "caption": "After"}], outdated=True, replies=[
            {"i": 1, "pr": 9, "path": "a.py", "line": 3, "inReplyTo": 77, "body": "**Done** <!-- seen -->\n[a](mailto:b)"},
            {"i": 2, "pr": 9, "commentUrl": "javascript:alert(1)", "body": "No."}])
        sections = self.view(desk="build", key=self.key)["sections"]
        self.assertIn("PR #9 · The desk: fix CI", texts(sections))
        self.assertEqual(texts(sections, "All about its PR"), ["PR #9: open · CI failing · 1 approval"])
        self.assertIn("The PR has new commits since this card.", texts(sections))
        self.assertEqual(texts(sections, "Drafts"), [
            "Reply 1 · PR #9 · review thread · a.py:3", f"What it answers: https://github.com/{REPO}/pull/9#discussion_r77",
            "**Done** <!-- seen -->", "[a](mailto:b)", "Edit reply 1", "Skip reply 1", "Reply 2 · PR #9 · comment on the PR", "No.",
            "Edit reply 2", "Skip reply 2"])
        self.assertEqual(texts(sections, "Your answer"), ["Your reply", "[ Start ]", "[ Not now ]", "[ Send the reply alone ]"])
        self.assertEqual(texts(sections, "Pictures and video"), ["after.png · After"])
        it.update(state="answered", answer={"n": 1, "at": "2026-12-10T12:00:00Z", "button": "Start", "text": "Keep it small.\n" + "word " * 100 + "END"})
        got = texts(self.view(desk="build", key=self.key)["sections"])
        i = got.index("You answered:")
        self.assertEqual(got[i + 1:i + 6], ["Start", "Your words: Keep it small.", "word " * 100 + "END", "The orchestrator has not read it yet.", "[ Undo ]"])
        acts = {(r.get("open") or {}).get("act") for x in self.view(desk="build", key=self.key)["sections"] for r in x["rows"]}
        self.assertEqual((acts, "form" in self.view(desk="build", key=self.key)), ({None, "undo", "ask"}, False))
        self.assertEqual(self.view()["head"], "Nothing needs you")
        self.w.take_answer(it)
        self.assertIn("word " * 100 + "END", texts(self.view(desk="build", key=self.key)["sections"], "Earlier cards"))
        self.put("item.end", key=self.key, **{"as": "dropped", "why": "Not needed."})
        self.assertIn("Dropped", texts(self.view(desk="build", key=self.key)["sections"])[1])

    def test_a_change_to_the_instructions_is_a_card_that_shows_it(self):
        key = self.put("instructions.put", text=self.w.instructions() + "\nNever force push.", why="No force pushes.")["key"]
        self.assertEqual(self.view()["head"], "2 need you")
        out = self.view(desk="build", key=key)["sections"]
        (change,) = [s for s in out if s.get("title") == "Change"]
        self.assertIn({"text": "+Never force push.", "style": "add"}, change["rows"])
        self.assertIn("No force pushes.", texts(out))
        self.assertLess({"[ Approve ]", "[ Discard ]"}, {*texts(out, "Your answer")})

    def test_what_its_session_asks_shows_on_its_row_and_its_card(self):
        self.w.store.items[self.key]["asks"] = {"text": "QUESTION: which base?", "session": "S1", "at": "2026-12-18T12:00:00Z"}
        self.w.store.items[self.key].update(card=None, state="active")  # an open card's question would rank first
        (row,) = [r for g in view.grouped(self.w, {}).values() for r in g if r["open"]["key"] == self.key]
        self.assertEqual(row["aside"], "Asks: QUESTION: which base?")
        self.assertTrue(texts(self.view(desk="build", key=self.key)["sections"])[2].endswith("Its session asks: QUESTION: which base?"))
        drawn = lines({"sections": [{"rows": [row]}]}, 60, compact=True)
        self.assertEqual([(x["text"], x["style"], "do" in x) for x in drawn][-1], ("    Asks: QUESTION: which base?", "code", False))
        for text in ("NEED-rust-slot: 40 min", "DONE-APPROVE2 d7b4418b"):  # for the orchestrator
            self.w.store.items[self.key]["asks"]["text"] = text
            (row,) = [r for g in view.grouped(self.w, {}).values() for r in g if r["open"]["key"] == self.key]
            self.assertNotIn("aside", row)
        self.assertTrue(texts(self.view(desk="build", key=self.key)["sections"])[2].endswith("Its session says: DONE-APPROVE2 d7b4418b"))

    def test_a_message_to_the_desk_says_where_its_answer_is_on_all_and_in_the_desks_list(self):
        self.w.handle("ask", {"text": "Which PRs wait on CI?", "origin": "dashboard", "desk": "build"})
        (key,) = [k for k, it in self.w.store.items.items() if it.get("stage") == "asked"]
        for want in ("You asked · answering · 0m", "You asked · answered in a card · 0m"):
            for how in ({}, {"desk": "build", "key": "desk"}):
                rows = [r for s in self.view(**how)["sections"] for r in s["rows"]]
                self.assertEqual([want in (r["text"], r.get("aside")) for r in rows].count(True), 1, how)
            self.put("card.put", key=key, body="None do.", buttons=["Got it"])
        self.w.store.items[key]["asks"] = {"text": "DONE-LOOKUP", "session": "S1", "at": "2026-12-14T09:00:00Z"}  # for the orchestrator
        for how in ({}, {"desk": "build", "key": "desk"}):
            rows = [r for s in self.view(**how)["sections"] for r in s["rows"]]
            self.assertEqual([want in (r["text"], r.get("aside")) for r in rows].count(True), 1, how)

    def test_the_pr_line_stands_out_as_on_the_page(self):
        asks = {"state": "CHANGES_REQUESTED"}
        for x, want in (({"ci": "failure"}, True), ({"conflict": True}, True), ({"changes": 1}, True), ({"changes": 0, "ci": "success"}, False),
                        ({"moves": [asks]}, True), ({"changes": 1, "moves": [{**asks, "headMoved": True}]}, False),
                        ({"moves": [{**asks, "youPosted": True}, {**asks, "you": True}, {"state": "APPROVED"}]}, False)):
            self.assertEqual(view.stands_out(x), want, x)

    def test_an_answer_is_shown_whole(self):
        a = {"answers": [{"header": "Reply", "picks": ["Yes"]}], "text": "but only after CI is green"}
        self.assertEqual([r["text"] for r in view.answer_rows(a)], ["Reply: Yes", "Your words: but only after CI is green"])


class Act(Shown):
    """desks.act: what the maintainer sends in the terminal, checked and stored as what comes from the page."""

    def act(self, method="answer", **p):
        out = by_terminal(self.host, {"method": method, "desk": "build", **p})
        return out.get("error") or out

    def test_an_answer_is_kept_with_where_it_came_from_and_undone(self):
        it = self.w.store.items[self.key]
        self.assertEqual(self.act(key=self.key, card=1, button="Start", text="Small", origin="dashboard"), {"ok": True})
        self.assertEqual({k: it["answer"][k] for k in ("button", "text", "from")}, {"button": "Start", "text": "Small", "from": "terminal"})
        self.assertIn("You answered in the terminal:", texts(self.view(desk="build", key=self.key)["sections"]))
        self.assertIn("answered this card already", self.act(key=self.key, card=1, button="Start"))
        self.assertEqual(self.act("undo", key=self.key), {"ok": True})
        self.assertIsNone(it["answer"])
        self.assertIn("Too late to undo", self.act("undo", key=self.key))
        self.assertEqual(self.act(key=self.key, card=1, text="No"), {"ok": True})
        self.w.take_answer(it)
        self.assertEqual(it["history"][-1]["answer"]["from"], "terminal")
        self.assertEqual(state.record(it["history"][-1])["answer"]["from"], "terminal")
        self.assertIn("You answered in the terminal:", texts(self.view(desk="build", key=self.key)["sections"], "Earlier cards"))

    def test_an_undo_takes_back_only_the_answer_it_showed(self):
        it = self.w.store.items[self.key]
        self.act(key=self.key, card=1, text="No")
        do = next(r["open"] for s in self.view(desk="build", key=self.key)["sections"] for r in s["rows"] if r["text"] == "[ Undo ]")
        self.w.take_answer(it)
        self.put("card.put", key=self.key, body="And now?", buttons=["Yes"])
        self.act(key=self.key, card=2, button="Yes")
        it["answer"]["at"] = "2099-01-01T00:00:00Z"  # the two would be the same second here
        self.assertIn("a newer answer", self.act("undo", key=self.key, at=do["at"]))
        self.assertEqual(it["answer"]["button"], "Yes")
        self.assertEqual(self.act("undo", key=self.key, at=it["answer"]["at"]), {"ok": True})

    def test_one_that_fails_on_the_way_may_have_been_taken(self):
        for method, p in (("ask", {"text": "What is next?"}), ("answer", {"key": self.key, "card": 1, "text": "No"})):
            with mock.patch.object(self.w, "save", side_effect=OSError("disk full")):
                out = by_terminal(self.host, {"method": method, "desk": "build", **p})
            self.assertEqual((out["ok"], out["lost"]), (False, True))
            with mock.patch.object(aoe, "signed"), mock.patch.object(aoe, "called", return_value=out), self.assertRaisesRegex(aoe.Failed, "failed on it"):
                aoe.act({})
        self.assertIn("What is next?", [x["title"] for x in self.w.store.items.values()])

    def test_the_page_s_answer_says_nothing_of_the_terminal(self):
        self.w.handle("answer", {"key": self.key, "card": 1, "button": "Start", "origin": "dashboard"})
        self.assertNotIn("from", self.w.store.items[self.key]["answer"])

    def test_what_the_page_refuses_is_refused_in_the_same_words(self):
        for p in ({"card": 2, "button": "Start"}, {"card": 1, "button": "Merge"}, {"card": 1}, {"card": 1, "replies": [{"i": 7, "skip": True}]}):
            with self.subTest(p):
                why = self.act(key=self.key, **p)
                self.w.msgs.clear()
                self.w.handle("answer", {"key": self.key, "origin": "dashboard", **p})
                self.assertEqual(why, self.w.msgs[self.key][0])
                self.assertEqual(self.act(key=self.key, **p), why)  # and again, though the words are the same
        self.assertIsNone(self.w.store.items[self.key].get("answer"))
        self.assertEqual(self.act(key="w99", card=1, text="x"), "That card is gone.")

    def test_questions_to_the_card_and_to_the_desk(self):
        self.assertEqual(self.act("ask", key=self.key, card=1, text="Why two?"), {"ok": True})
        it = self.w.store.items[self.key]
        self.assertEqual((it["feed"][-1]["text"], it["feed"][-1]["card"], it["state"]), ("Why two?", 1, "open"))
        self.assertEqual(self.act("ask", text="What is next?"), {"ok": True})
        new = next(x for x in self.w.store.items.values() if x["title"] == "What is next?")
        self.assertIn("From: You asked in the terminal", texts(self.view(desk="build", key=new["key"])["sections"], "About"))
        self.assertIn("20,001 characters", self.act("ask", text="x" * 20_001))

    def test_nothing_else_and_only_on_a_desk_that_is_there(self):
        before = copy.deepcopy(self.w.store.data)
        for p in ({"method": "layout.set"}, {"method": "desk.open"}, {"method": "__tick__"}, {"method": ["answer"]}, {"desk": 3}, {"desk": "nope"}):
            self.assertIn("Nothing sent", self.act(**{"method": "ask", "text": "x", **p}), p)
        self.assertFalse(by_terminal(self.host, None)["ok"])
        self.assertEqual(self.w.store.data, before)
        self.host.handle("desk.set", {"desk": "notes", "enabled": False, "origin": "dashboard"})
        self.assertIn("off", self.act("ask", desk="notes", text="x"))

    def test_any_other_origin_is_still_refused(self):
        for origin in ("token", "socket", None):
            self.w.handle("answer", {"key": self.key, "card": 1, "button": "Start", "origin": origin})
        self.assertIsNone(self.w.store.items[self.key].get("answer"))

    def test_each_desk_that_is_set_up_can_be_asked(self):
        (s,) = [x for x in self.view()["sections"] if x["title"] == "Orchestrators"]
        asks = [r["open"] for r in s["rows"] if r["open"].get("act") == "ask"]
        self.assertEqual([a["hint"] for a in asks if a["desk"] == "build"], [""])
        self.w.handle("desk.pause", {"paused": True, "origin": "dashboard"})
        (s,) = [x for x in self.view()["sections"] if x["title"] == "Orchestrators"]
        self.assertIn("paused: your question waits", next(r["open"]["hint"] for r in s["rows"] if r["open"].get("desk") == "build"))


class Signed(Shown):
    """desks.act takes only what the terminal view signed: the dashboard's access link alone can make the call too."""
    def setUp(self):
        super().setUp()
        self.file = self.host.root / "terminal.key"
        self.call = {"method": "answer", "desk": "build", "key": self.key, "card": 1, "button": "Start"}

    def signed(self, **p):
        with mock.patch.dict(os.environ, DESK_DATA_DIR=str(self.host.root)):
            return aoe.signed({**self.call, **p})

    def refused(self, params):
        self.assertEqual(self.host.provider_call("provider.desks.act", params), {"ok": False, "error": seal.REFUSED})
        self.assertIsNone(self.w.store.items[self.key].get("answer"))

    def test_a_call_with_no_signature_or_a_wrong_one_is_refused(self):
        good = self.signed()
        for p in (None, [], "x", self.call, {**self.call, "key": self.file.read_text()}, {"call": good["call"]}, {**good, "sign": ""}, {**good, "sign": None},
                  {**good, "sign": "é\ud800"}, {**good, "sign": "0" * 64}, {**good, "call": good["call"].replace("Start", "Not now")}, {**good, "call": {}},
                  {**good, "call": "\ud800"}):
            with self.subTest(p):
                self.refused(p)
        self.assertTrue(self.host.provider_call("provider.desks.act", good)["ok"])

    def test_a_signature_is_good_once_and_for_a_minute(self):
        good = self.signed()
        self.assertTrue(self.host.provider_call("provider.desks.act", good)["ok"])
        self.assertTrue(by_terminal(self.host, {"method": "undo", "desk": "build", "key": self.key})["ok"])
        self.refused(good)
        late = self.signed()
        for shift in (61, -61):
            with mock.patch.object(seal.time, "time", return_value=time.time() + shift):
                self.refused(late)
        self.assertTrue(self.host.provider_call("provider.desks.act", late)["ok"])

    def test_the_key_is_the_user_s_alone_and_new_with_each_worker_or_when_its_file_is_gone(self):
        first = self.file.read_text()
        self.assertEqual((len(first), self.file.stat().st_mode & 0o777), (64, 0o600))
        self.view()
        self.assertEqual(self.file.read_text(), first)
        old = self.signed()
        self.file.unlink()
        self.view()
        second = self.file.read_text()
        self.file.chmod(0o644)
        self.view()
        third = self.file.read_text()
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.host.seal = seal.Seal(self.host.root)
        self.refused(self.signed())  # the file is of the worker before
        self.view()
        self.assertEqual(len({first, second, third, self.file.read_text()}), 4)
        self.refused(old)

    def test_the_key_shows_nowhere(self):
        with mock.patch("sys.stderr") as err:
            self.file.unlink()
            self.view()
            key, good = self.file.read_text(), self.signed()
            out = [good, *(self.host.provider_call("provider.desks.act", p) for p in (good, good, self.call))]
            out += [self.view(), self.view(desk="build", key=self.key)]
        self.assertNotIn(key, json.dumps(out) + str(err.mock_calls) + json.dumps(self.calls, default=str))
        for f in self.host.root.rglob("*"):
            if f.is_file() and f != self.file:
                self.assertNotIn(key.encode(), f.read_bytes(), f)

    def test_a_key_that_can_not_be_written_sends_nothing(self):
        old = self.signed()
        self.file.unlink()
        with mock.patch.object(seal, "write_text", side_effect=OSError("no space")):
            self.view()
        self.refused(old)

    def test_worker_and_program_look_in_the_same_folder(self):
        env = {k: v for k, v in os.environ.items() if k != "DESK_DATA_DIR"}
        with mock.patch.dict(os.environ, {**env, "HOME": self.tmp.name}, clear=True):
            new = seal.Seal(store.data_dir(aoe.PLUGIN))
            new.ready()
            self.assertEqual(new.opened(aoe.signed(self.call)), self.call)

    def test_both_read_a_relative_folder_from_the_home_folder(self):
        home, plugin = Path(self.tmp.name), Path(store.__file__).parent.parent
        with mock.patch.dict(os.environ, HOME=str(home), DESK_DATA_DIR="desks-data"):
            with contextlib.chdir(plugin):  # where aoe starts the worker
                new = seal.Seal(store.data_dir(aoe.PLUGIN))
                self.assertEqual(new.path, home / "desks-data" / seal.FILE)
                new.path.parent.mkdir()
                new.ready()
            for at in (home, plugin):  # aoe starts the program at home, a person anywhere
                with self.subTest(at), contextlib.chdir(at):
                    self.assertEqual(new.opened(aoe.signed(self.call)), self.call)

    def test_the_program_sends_nothing_without_the_key(self):
        self.file.unlink()
        with mock.patch.dict(os.environ, DESK_DATA_DIR=str(self.host.root)), mock.patch.object(aoe, "run") as run:
            self.assertIn("Nothing sent", "".join(aoe.act(self.call)))
        run.assert_not_called()

    def test_what_no_command_line_takes_is_refused_and_not_lost(self):
        with mock.patch.dict(os.environ, DESK_DATA_DIR=str(self.host.root), AOE_BIN="true"):
            self.assertIn("too long", "".join(aoe.act({**self.call, "text": "x" * 4_000_000})))


class Plain(Case):
    def test_markdown_and_html_as_rows(self):
        for text, want in (
                ("**Plan** for `a *b*`\n\n\n1. _Read_ it\n- [x] done", ["Plan for a *b*", "", "1. _Read_ it", "• ☑ done"]),
                ("| a | b |\n|---|---|\n| c | d |", ["a | b", "c | d"]),
                ("<table><tr><th>a</th><th>b</th></tr></table>", ["a | b"]),
                ("<details><summary>More</summary>x<br>y</details>", ["More", "x", "y"]),
                ("<!-- hidden\nnote -->\nshown", ["shown"]), ("use `<br>` and `<!-- x -->`", ["use <br> and <!-- x -->"]),
                ("a < b, Vec<T> &amp; <script>", ["a < b, Vec<T> & <script>"]),
                ("```\n# not a head\n```", ["# not a head"]),
                ("![shot](https://x.y/a.png)", ["shot", "https://x.y/a.png"])):
            self.assertEqual([r["text"] for r in plain.rows(text)], want, text)

    def test_only_web_addresses_open_and_each_shows_itself(self):
        for text, want in (
                ("[a](https://x.y/w_(z)) b", ["https://x.y/w_(z)"]), ("see https://x.y/a, ok", ["https://x.y/a"]),
                ("[https://github.com](https://evil.example)", ["https://evil.example"]),
                ("<a title='t' href='https://evil.example/x'>https://github.com</a>", ["https://evil.example/x"]),
                ("[a](javascript:alert(1)) [b](file:///etc/passwd) [c](/plugins) <a href='ssh://h'>d</a>", []),
                ("[GitHub](https://github.com@evil.example/a) https://github.com\\@evil.example https://x.y/@me", ["https://x.y/@me"])):
            rows = [r for r in plain.rows(text) if r.get("open")]
            self.assertEqual([(r["text"], r["open"]["url"]) for r in rows], [(u, u) for u in want], text)

    def test_odd_text_takes_no_time(self):
        for text in ("<a href='", "<img alt='"):
            start = time.perf_counter()
            plain.rows(text * 888)
            self.assertLess(time.perf_counter() - start, 0.5, text)


del Desks, Shown  # its own tests run in test_desks
