"""A disk that is almost full takes nothing new, and what can't be saved is taken back with its reason."""
import errno
import json
from types import SimpleNamespace
from unittest import mock

from desk_core import space, view
from tests.test_desks import Desks

FULL = OSError(errno.ENOSPC, "No space left on device")
NOT_SENT = "Not sent: the disk is full. What you typed is still here. Free some space, then send it again."
UNCHANGED = "Nothing changed: the disk is full. Free some space, then try again."


def left(mb, of=500_000):
    return mock.patch("os.statvfs", return_value=SimpleNamespace(f_bavail=mb, f_blocks=of, f_frsize=1 << 20))


class Space(Desks):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.w = self.host.workers["build"]
        self.key = self.put_card("build", "First")
        self.host.handle("__tick__", {})

    def act(self, method, desk="build", **p):
        self.host.handle(method, {"desk": desk, "origin": "dashboard", **p})
        return self.w.msgs.get(p.get("key") or "", ("",))[0]

    def run_(self, name, **p):
        return self.host.provider_call(f"provider.build.{name}", p)

    def saved(self):
        return json.loads(self.w.store.path.read_text())

    def test_almost_full_it_takes_nothing_new_and_goes_on_by_itself(self):
        before = self.saved()["items"]
        with left(40):
            self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), NOT_SENT)
            self.act("ask", key=self.key, text="Why?")
            self.act("ask", text="What is next?")
            self.assertEqual([self.w.msgs[k][0] for k in (f"ask:{self.key}", "ask:")], [NOT_SENT] * 2)
            for _ in range(3):
                self.assertIn(UNCHANGED, self.run_("item.put", title="A thing", about="x", origin="y")["error"])
            self.assertTrue(self.run_("item.end", key=self.put_card("build", "Over"), why="x", **{"as": "dropped"})["ok"], "it makes room")
            self.host.handle("__tick__", {})
            self.assertEqual({k: v for k, v in self.saved()["items"].items() if k in before}, before)
            self.assertEqual(self.shown()["desks"]["diskLeft"], 40)
            for p in ({}, {"desk": "build", "key": "desk"}):
                rows = [r["text"] for s in view.view(self.host, p)["sections"] for r in s["rows"]]
                self.assertIn("The disk is almost full (40 MB free), so Desks takes no answers right now.", " ".join(rows))
        self.host.handle("__tick__", {})
        self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), "")
        self.assertEqual([e["type"] for e in self.run_("events")["events"]].count("room"), 1)

    def test_almost_full_is_100_mb_or_a_tenth_of_a_small_volume_and_never_one_of_no_known_size(self):
        for mb, of, short in ((99, 500_000, 99), (100, 500_000, None), (60, 64, None), (5, 64, 5), (0, 0, None)):
            with left(mb, of):
                self.assertEqual(space.short(self.root), short, (mb, of))

    def test_a_desk_that_cannot_be_saved_closes_no_other(self):
        other, notes = self.put_card("notes", "Second"), self.host.workers["notes"]
        with mock.patch.object(self.w.store, "save", side_effect=PermissionError(errno.EACCES, "Permission denied")):
            self.act("answer", key=self.key, card=1, button="Start")
            self.assertIn("(Permission denied)", self.run_("item.put", title="A thing", about="x", origin="y")["error"])
            self.act("answer", "notes", key=other, card=1, button="Start")
            self.assertEqual((notes.msgs, notes.store.items[other]["answer"]["button"]), ({}, "Start"))
            self.assertTrue(self.host.provider_call("provider.notes.item.put", {"title": "A thing", "about": "x", "origin": "y"})["ok"])
            self.act("desk.set", enabled=False)  # what is only in memory would go with it
            self.assertEqual(self.on(), ["build", "notes"])
            self.act("desk.set", "notes", enabled=False)
            self.assertEqual(self.on(), ["build"])

    def test_an_answer_to_a_desk_started_anew_or_removed_says_so(self):
        self.w.store.closed = True
        self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"),
                         "Not sent: the desk can't save right now (it was started anew or removed). What you typed is still here. Send it again later.")

    def test_almost_full_no_setting_changes_and_each_says_so_in_its_place(self):
        with left(0):
            for method, key, p in (("desk.pause", "pause", {"paused": True}), ("desk.schedule", "schedule", {"schedule": None}), ("notify.set", "notify", {"on": True}),
                                   ("orch.set", "orch", {}), ("desk.set", "power", {"enabled": False}), ("notify.every", "manage", {"every": 30})):
                self.act(method, **p)
                self.assertEqual(self.w.msgs[key][0], UNCHANGED, method)
            self.act("desk.move", to="notes", after=True, by="p.1")
            self.act("desks.message", desks=["build"], text="Hi", by="p.2")
            self.assertEqual((self.host.named["p.1"], self.host.named["p.2"]), (UNCHANGED, NOT_SENT))
        self.assertEqual((self.on(), list(self.host.registry)), (["build", "notes"], ["build", "notes"]))

    def test_an_answer_whose_save_fails_is_taken_back(self):
        why = "Not sent: the desk can't save right now (Permission denied). What you typed is still here. Send it again later."
        for error, said in ((FULL, NOT_SENT), (PermissionError(errno.EACCES, "Permission denied"), why)):
            with mock.patch.object(self.w.store, "save", side_effect=error):
                self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), said)
                self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), said, "again")
                self.assertIn(said.split(". ")[0].removeprefix("Not sent"), self.run_("item.put", title="A thing", about="x", origin="y")["error"])
                self.assertEqual(list(self.w.store.items), [self.key], "no command runs until a save works")
            it = self.w.store.items[self.key]
            self.assertEqual((it["state"], it["answer"], self.w.orch.st["events"]), ("open", None, []))
        self.assertEqual(self.act("answer", key=self.key, card=1, button="Start"), "")
        self.assertEqual(self.saved()["items"][self.key]["answer"]["button"], "Start")

    def test_one_answer_to_several_cards_goes_to_the_desks_that_could_save_it(self):
        other = self.put_card("notes", "Second")
        with mock.patch.object(self.w.store, "save", side_effect=FULL):
            self.act("answer", "all", label="x", by="p.1", button="Start", cards=[["build", self.key, 1], ["notes", other, 1]])
        self.assertEqual(self.host.labels.said, {"by": "p.1", "n": 1, "note": f"Sent to 1 of 2 cards. Not to First: {NOT_SENT}"})
        self.assertIsNone(self.w.store.items[self.key]["answer"])

    def test_a_desk_that_cannot_start_on_a_full_disk_says_so_and_starts_once_there_is_room(self):
        with mock.patch("desk_core.store.write_json", side_effect=FULL):
            self.restart()
            self.assertEqual(self.page("build")["why"], "The disk is full. Nothing was lost, and it starts by itself once there is room.")
        self.host.handle("__tick__", {})
        self.assertIn(self.key, self.host.workers["build"].store.items)
