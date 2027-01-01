"""What the desk still bounds in code: the disk floor, the sessions counted until purged,
an ended item kept 14 days, the page payload under the host's cap, a card's
media read from its session's folder, and a session gone from aoe leaving its item and card."""
import io
import shutil
from datetime import timedelta
from unittest import mock

import desk_core.worker as W
from desk_core import media, state as S
from desk_core.times import iso
from desks.build import DESK
from tests.base import CONTEXT, REPO, Case
from tests.helpers import page_of, png


class Floors(Case):
    def test_a_plan_under_the_disk_floor_is_refused_and_the_page_shows_it(self):
        key = self.work_item()
        floor, W.DISK_FLOOR_GB = W.DISK_FLOOR_GB, 40
        self.addCleanup(setattr, W, "DISK_FLOOR_GB", floor)
        self.w.disk_free_gb = lambda: 12.0
        self.assertIn("disk low, 12 GB free (the floor is 40 GB)", self.run_("session.plan", key=key)["error"])
        self.w.push()
        page = page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1])
        self.assertEqual(page["status"]["disk"], {"freeGB": 12, "floorGB": 40, "low": True})
        self.w.disk_free_gb = lambda: 40.0
        self.assertTrue(self.run_("session.plan", key=key)["ok"])

    def test_a_trashed_session_counts_until_purged_and_forgotten(self):
        self.started()
        self.assertEqual(self.w.counted_sessions(), 1)
        self.listed[0]["trashed"] = True
        self.w.sync_sessions()
        self.assertEqual(([p["id"] for p in self.w.to_purge()], self.w.counted_sessions()), (["S1"], 1))
        self.listed.clear()
        self.w.sync_sessions()
        self.assertTrue(self.run_("session.forget", session="S1")["ok"])
        self.assertEqual(self.w.counted_sessions(), 0)


class Bounds(Case):
    def test_an_ended_item_goes_14_days_after_it_closed(self):
        key = self.work_item()
        self.run_("item.end", key=key, **{"as": "done"}, why="Merged.")
        it = self.item(key)
        self.w.prune()
        self.assertIn(key, self.w.store.items)
        it["closedAt"] = iso(W.now() - timedelta(days=15))
        self.w.prune()
        self.assertNotIn(key, self.w.store.items)

    def test_records_and_reports_are_bounded(self):
        key = self.work_item()
        for i in range(W.HISTORY_MAX + 3):
            self.run_("card.put", key=key, body=f"card {i}", buttons=["Go"])
        self.assertEqual(len(self.item(key)["history"]), W.HISTORY_MAX)
        self.run_("card.drop", key=key)
        n = self.item(key)["history"][-1]["n"]
        for i in range(14):
            self.run_("item.update", key=key, card=n, text=f"r{i}")
        self.assertEqual(len(self.item(key)["history"][-1]["reports"]), 10)

    def test_the_payload_stays_under_the_cap_and_keeps_the_focused_card(self):
        for i in range(200):
            self.w.store.items[f"w{i}"] = {"key": f"w{i}", "title": "t" * 80, "state": "done", "stage": "done",
                                           "about": "a" * 900, "feed": [{"at": "x", "by": "orch", "text": "f" * 900}] * 30,
                                           "history": [], "updatedAt": "1"}
        self.w.store.items["w1"].update(state="open", card={"n": 1, "body": "The body. " * 150, "buttons": [{"label": "Go"}]})
        p = S.build(self.w.store.data, "w1", {}, limit=60_000)
        self.assertLessEqual(S.size(p), 60_000)
        self.assertEqual(p["focus"]["card"]["n"], 1)
        self.assertIn("w1", [x["key"] for x in p["items"]])
        self.assertGreater(p["omitted"], 0)

    def test_omitted_done_counts_only_the_done_cards_left_out(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": "1"}
        p = S.build(self.w.store.data, None, {}, limit=8_000, desk=self.w.desk)
        self.assertEqual(p["omittedDone"], 200)
        self.assertEqual(p["omitted"], 200)
        self.assertFalse([x for x in p["items"] if x.get("group") == "done"])

    def test_the_page_can_read_the_done_cards_the_worker_left_out(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": "1"}
        self.w.host.open_desk({"desk": "build", "by": "p1.1"})
        page = page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1], "build")
        self.assertGreater(page["omittedDone"], 0)
        got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
        self.assertEqual([r["key"] for r in got["rows"]], [f"d{i}" for i in range(200)])
        self.assertEqual(set(got["rows"][0]), {"key", "title", "result", "closedAt"})
        self.assertFalse(got["more"])

    def test_the_omitted_done_cards_come_in_pages_that_fit_one_reply(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": "1"}
        self.w.host.open_desk({"desk": "build", "by": "p1.1"})
        pages = []
        with mock.patch.object(W, "OMITTED_DONE_BYTES", 2_000):
            got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
            pages.append(got)
            while got["more"]:
                got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True,
                                                                     "from": sum(len(p["rows"]) for p in pages),
                                                                     "snapshotId": got.get("snapshotId")})
                pages.append(got)
        self.assertGreater(len(pages), 1)
        self.assertLess(len(pages[0]["rows"]), 200)
        self.assertFalse(pages[-1]["more"])
        self.assertTrue(all(S.size(p) < 2_100 for p in pages))
        self.assertEqual([r["key"] for p in pages for r in p["rows"]], [f"d{i}" for i in range(200)])

    def test_a_continuation_restarts_when_the_rows_change_between_pages(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": f"{i:03}"}
        self.w.host.open_desk({"desk": "build", "by": "p1.1"})
        rows = []
        with mock.patch.object(W, "OMITTED_DONE_BYTES", 2_000):
            got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
            rows += got["rows"]
            self.assertTrue(got["more"])
            # archiving the session of an already-returned card moves it later by updatedAt
            self.w.store.items["d0"]["updatedAt"] = "999"
            while got["more"]:
                got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True,
                                                                     "from": len(rows), "snapshotId": got.get("snapshotId")})
                if got.get("reset"):
                    rows = []
                rows += got["rows"]
        self.assertEqual([r["key"] for r in rows], [f"d{i}" for i in range(1, 200)] + ["d0"])

    def test_the_omitted_done_revision_changes_with_result_and_close_time(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": f"{i:03}"}
        p1 = S.build(self.w.store.data, None, {}, limit=8_000, desk=self.w.desk)
        rev = p1["omittedDoneRev"]
        self.assertTrue(p1["omittedDone"] and rev)
        got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
        self.assertEqual(got["rev"], rev)
        self.w.store.items["d0"]["result"] = "A different result."
        p2 = S.build(self.w.store.data, None, {}, limit=8_000, desk=self.w.desk)
        self.assertEqual(p2["omittedDone"], p1["omittedDone"])
        self.assertEqual([x["key"] for x in p2["items"]], [x["key"] for x in p1["items"]])
        self.assertNotEqual(p2["omittedDoneRev"], rev)
        got2 = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
        self.assertEqual(got2["rev"], p2["omittedDoneRev"])
        self.w.store.items["d0"]["closedAt"] = "2026-12-02T00:00:00.000Z"
        p3 = S.build(self.w.store.data, None, {}, limit=8_000, desk=self.w.desk)
        self.assertNotEqual(p3["omittedDoneRev"], p2["omittedDoneRev"])

    def test_the_omitted_done_revision_key_stays_within_the_payload_budget(self):
        # 50 active and 20 Done cards: once a Done row is left out the revision key is owed, so its bytes must count
        # in the fit checks, not be added after the last one
        for i in range(50):
            self.w.store.items[f"a{i}"] = {"key": f"a{i}", "title": f"Active {i}", "state": "in_progress",
                                           "stage": "work", "updatedAt": f"{i:03}"}
        for i in range(20):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done",
                                           "stage": "done", "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": f"{i:03}"}
        for limit in range(1_500, 10_000, 17):
            p = S.build(self.w.store.data, None, {}, limit=limit, desk=self.w.desk)
            self.assertLessEqual(S.size(p), limit, limit)
            if p.get("omittedDone"):
                self.assertEqual(len(p.get("omittedDoneRev") or ""), 16, limit)
        p = S.build(self.w.store.data, None, {}, limit=8_010, desk=self.w.desk)
        self.assertTrue(p["omittedDone"])
        self.assertLessEqual(S.size(p), 8_010)

    def test_snapshot_ids_are_unique_across_worker_lifetimes(self):
        for key, at, result in (("a", "000", "A"), ("b", "001", "B"), ("c", "002", "C"), ("d", "003", "D")):
            self.w.store.items[key] = {"key": key, "title": key + " " + "t" * 150, "state": "done", "stage": "done",
                                       "result": result + " " + "r" * 350,
                                       "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": at}
        with mock.patch.object(W, "OMITTED_DONE_BYTES", 1_400):
            first = self.w.omitted_done(0)
            self.assertEqual([r["key"] for r in first["rows"]], ["a", "b"])
            self.assertTrue(first["more"])
            old_id = first["snapshotId"]
            self.w.store.items["a"]["updatedAt"] = "999"
            w2 = W.Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=self.w.store)
            second = w2.omitted_done(0)
            self.assertEqual([r["key"] for r in second["rows"]], ["b", "c"])
            self.assertNotEqual(second["snapshotId"], old_id)
            cont = w2.omitted_done(2, old_id)
            self.assertTrue(cont.get("reset"))
            rows = list(cont["rows"])
            while cont["more"]:
                cont = w2.omitted_done(len(rows), cont["snapshotId"])
                self.assertFalse(cont.get("reset"))
                rows += cont["rows"]
        self.assertEqual([r["key"] for r in rows], ["b", "c", "d", "a"])

    def test_a_missing_worker_fails_the_read_after_a_successful_first_page(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": f"{i:03}"}
        self.w.host.open_desk({"desk": "build", "by": "p1.1"})
        with mock.patch.object(W, "OMITTED_DONE_BYTES", 2_000):
            got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
            self.assertTrue(got["more"])
            self.w.host.workers.pop("build")
            out = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True,
                                                                     "from": len(got["rows"]), "snapshotId": got["snapshotId"]})
            first = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
        self.assertEqual(out.get("ok"), False)
        self.assertTrue(out.get("error"))
        self.assertNotIn("rows", out)
        self.assertEqual(first.get("ok"), False)
        self.assertTrue(first.get("error"))

    def test_a_continuation_restarts_when_its_snapshot_is_missing(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": f"{i:03}"}
        self.w.host.open_desk({"desk": "build", "by": "p1.1"})
        with mock.patch.object(W, "OMITTED_DONE_BYTES", 2_000):
            got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
            self.assertTrue(got["more"])
            first_len, old_id = len(got["rows"]), got["snapshotId"]
            # newer reads push the reader's snapshot out (a worker restart clears them all)
            for _ in range(51):
                self.w.omitted_done(0)
            # archiving d0 moves it last in the fresh order
            self.w.store.items["d0"]["updatedAt"] = "999"
            got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True,
                                                                     "from": first_len, "snapshotId": old_id})
            self.assertTrue(got.get("reset"))
            rows = list(got["rows"])
            while got["more"]:
                got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True,
                                                                         "from": len(rows), "snapshotId": got["snapshotId"]})
                self.assertFalse(got.get("reset"))
                rows += got["rows"]
        self.assertEqual([r["key"] for r in rows], [f"d{i}" for i in range(1, 200)] + ["d0"])

    def test_a_continuation_restarts_when_an_omitted_card_reopens_into_queued(self):
        for i in range(200):
            self.w.store.items[f"d{i}"] = {"key": f"d{i}", "title": f"Done {i} " + "t" * 150, "state": "done", "stage": "done",
                                           "note": "n" * 250, "result": f"r{i} " + "r" * 350,
                                           "closedAt": "2026-12-01T00:00:00.000Z", "updatedAt": f"{i:03}"}
        self.w.host.open_desk({"desk": "build", "by": "p1.1"})
        with mock.patch.object(W, "OMITTED_DONE_BYTES", 2_000):
            got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True})
            self.assertTrue(got["more"])
            first_len, old_id = len(got["rows"]), got["snapshotId"]
            self.assertTrue(self.run_("item.put", key="d0", stage="queued").get("ok"))
            self.assertEqual(S.group_of(self.w.store.items["d0"], self.w.desk), "queued")
            got = self.w.host.provider_call("provider.desks.media", {"desk": "build", "done": True,
                                                                     "from": first_len, "snapshotId": old_id})
            self.assertTrue(got.get("reset"))
            self.assertEqual(got["rows"][0]["key"], "d1")
            self.assertNotIn("d0", [r["key"] for r in got["rows"]])

    def test_a_full_desk_keeps_the_row_of_a_held_answer(self):
        rows = {f"w{i}": {"key": f"w{i}", "title": "t" * 80, "state": "active", "updatedAt": f"{i:03}"} for i in range(200)}
        rows["w199"].update(state="answered", answer={"n": 1, "holdUntil": iso(W.now() + timedelta(seconds=60))})
        p = S.build({"items": rows, "orch": {}}, "w1", limit=9_000)
        self.assertGreater(p["omitted"], 0)
        self.assertTrue(next(x for x in p["items"] if x["key"] == "w199")["holdMs"])


class Media(Case):
    def test_long_older_answers_never_cost_the_open_card_its_answer(self):
        four = [{"header": f"Q{i}", "question": "?", "picks": [], "other": "😀" * 601} for i in range(4)]
        it = {"key": "w1", "title": "T", "state": "open", "card": {"n": 9, "body": "Merge it?", "buttons": ["Merge"]},
              "feed": [{"at": iso(W.now()), "by": "session", "text": "Done"}],
              "history": [{"n": n, "body": "Old", "buttons": ["OK"], "answer": {"answers": four}} for n in range(1, 4)]}
        f = S.build({"items": {"w1": it}, "orch": {}}, "w1")["focus"]
        self.assertEqual((f["card"]["body"], f["card"].get("cut"), f.get("cut")), ("Merge it?", None, None))
        self.assertEqual(([h["n"] for h in f["history"]], len(f["feed"])), ([3], 1))  # the oldest made way
        self.assertTrue(all(x["more"] for h in f["history"] for x in h["answer"]["others"]))

    def test_a_card_shows_files_from_its_sessions_folder(self):
        self.started()
        d = self.w.aoe_dir / "artifacts" / "S1"
        (d / "shot.png").write_bytes(png())
        out = self.run_("card.put", key="w1", body="It works.", buttons=["Looks right"],
                        media=[{"file": "shot.png", "caption": "The new row"}, {"file": "gone.mp4"}, {"file": "../x.png"}])
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["warnings"]), 2)  # not files in the session's folder: left out
        self.w.show_media("w1")
        (shot,) = self.w.media["w1"]["items"]
        self.assertEqual((shot["name"], shot["caption"], shot["kind"]), ("shot.png", "The new row", "image"))
        for i in range(5):
            (d / f"{i}.png").write_bytes(png())
        out = self.run_("card.put", key="w1", body="b", media=[{"file": f"{i}.png"} for i in range(5)])
        self.assertIn("at most 4", " ".join(out["warnings"]))
        self.assertEqual(len(self.item()["card"]["media"]), 4)


    def shown(self, key="w1"):
        self.w.media.clear()
        self.w.show_media(key)
        return (self.w.media.get(key) or {"items": []})["items"]

    def shot(self, name="shot.png", noise=0, **card):
        """A card showing one picture its session wrote."""
        (self.w.aoe_dir / "artifacts" / "S1" / name).write_bytes(png(noise=noise))
        out = self.run_("card.put", **{"key": "w1", "body": "b", "media": [{"file": name, "caption": "The row"}], **card})
        self.assertTrue(out["ok"], out)
        return self.item(out["key"])["card"]["media"][0].get("kept")

    def test_a_cards_media_outlives_its_purged_session_and_goes_with_the_item(self):
        self.started()
        self.shot()
        before = self.shown()
        shutil.rmtree(self.w.aoe_dir / "artifacts" / "S1")
        self.purged()
        self.w.sync_sessions()
        self.assertIsNone(self.item().get("session"))
        self.assertEqual((before[0]["kind"], "full" in before[0], self.shown()), ("image", True, before))
        self.run_("item.end", key="w1", **{"as": "done"}, why="Merged.")
        self.assertTrue(list(self.w.media_dir.glob("*/1-1.png.full.*")))
        self.item()["closedAt"] = iso(W.now() - timedelta(days=15))
        self.w.prune()
        self.assertEqual(list(self.w.media_dir.iterdir()), [])

    def test_the_copies_are_capped_and_those_no_open_card_shows_go_first(self):
        self.started()
        size = 2 * len(png())  # its copy, and the form the page gets: the same file, with nothing to shrink it
        with mock.patch.object(media, "KEEP_MAX", 2 * size + 20), mock.patch.object(media.shutil, "which", lambda _: None):
            old = self.shot("a.png")
            key = self.run_("item.put", title="Another", repo=REPO)["key"]
            self.started(sid="S2", key=key)
            (self.w.aoe_dir / "artifacts" / "S2" / "b.png").write_bytes(png())
            self.assertTrue(self.run_("card.put", key=key, body="b", media=[{"file": "b.png"}])["ok"])
            new = self.shot("c.png")  # its first card closed: that copy makes way
            kept = self.item(key)["card"]["media"][0]["kept"]
            self.assertEqual({str(f.relative_to(self.w.media_dir)) for f in self.w.media_dir.glob("*/*")},
                             {kept, f"{kept}.full.png", new, f"{new}.full.png"})
            self.assertNotEqual(old, new)
            self.assertIsNone(self.shot("d.png", noise=4 * size))  # no room beside what the open cards show
        self.assertIn("no room for a copy", self.shown()[0]["why"])

    def test_a_card_from_before_copies_still_shows_and_is_copied_at_start(self):
        self.started()
        self.shot()
        del self.item()["card"]["media"][0]["kept"]  # as 87e03b7 wrote it
        shutil.rmtree(self.w.media_dir)
        self.assertNotIn("full", self.shown()[0])
        self.w.start()
        shutil.rmtree(self.w.aoe_dir / "artifacts" / "S1")
        self.assertIn("full", self.shown()[0])

    def test_a_key_with_a_slash_and_a_hash_names_one_folder(self):
        self.started()
        self.w.store.items["acme/widgets#12"] = {**self.item(), "key": "acme/widgets#12", "card": None}
        self.w.store.data["sessions"]["S1"]["key"] = "acme/widgets#12"
        self.assertEqual(self.shot(key="acme/widgets#12", session="S1"), "acme~widgets~12/1-1.png")
        self.w.forget("acme/widgets#12")
        self.assertEqual(list(self.w.media_dir.iterdir()), [])


class SessionGone(Case):
    def test_a_session_gone_from_aoe_leaves_the_item_and_its_card(self):
        self.started()
        self.run_("card.put", key="w1", body="Still wanted?", buttons=["Yes", "No"], session="S1")
        self.purged()
        self.w.sync_sessions()
        it = self.item()
        self.assertEqual((it["state"], it["card"]["n"], it.get("session")), ("open", 1, None))
        self.assertNotIn("S1", self.w.store.data["sessions"])
        self.answer(button="Yes")
        (a,) = self.run_("events")["answers"]
        self.assertEqual(a["button"], "Yes")
