"""The set of desks: a new install chooses them, one from before keeps what it has, and a desk is added, removed
and brought back at any time (desk_core/roster.py and host.py)."""
import json
import shutil
from unittest import mock

from desk_core import media, roster
from desk_core.config import OLD_PLUGIN_ID
from desk_core.rpc import HostError
from tests.helpers import png
from tests.test_desks import FIX, Desks


class Roster(Desks):
    """The starters here are the Build desk and the tests' Notes desk."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.root)  # nothing was ever set up
        self.ran = []  # the aoe CLI as the host runs it
        self.host.spawn = lambda argv, done, worker=None: self.ran.append(argv)

    def do(self, method, origin="dashboard", **params):
        """A click on the page on all the desks."""
        self.page("manage")
        self.host.handle(method, {"by": "tab.2", **params, "origin": origin})
        return self.shown()

    def ids(self):
        return json.loads((self.root / "registry.json").read_text())["ids"]

    def removed(self):
        return [r["folder"] for r in self.page("manage")["removed"]]


class FirstStart(Roster):
    def test_a_new_install_starts_nothing_and_asks_which_desks(self):
        self.host.start()
        self.assertEqual((self.on(), self.spawned, self.ran), ([], [], []))
        self.assertEqual([p.name for p in self.root.iterdir()], ["terminal.key"])  # nothing is decided for them
        page = self.shown()
        self.assertEqual((page["manage"], [s["id"] for s in page["starters"]], page["desks"]["total"]), (True, ["build", "notes"], 0))
        (row,) = self.home_pane()["blocks"]
        self.assertEqual((row["label"], row["href"]), ("Choose your desks", "/plugins/agent-of-empires.desks/desks"))
        for name in ("build.state", "desk.state"):
            out = self.host.provider_call(f"provider.{name}", {"desk": "build"} if name[0] == "d" else {})
            self.assertFalse(out["ok"])
            self.assertIn("The maintainer", out["error"])

    def test_the_chosen_desks_start_and_the_page_goes_on_to_the_overview(self):
        self.host.start()
        page = self.do("desk.add", starters=["notes", "build", "nope"], by="tab.1")
        self.assertEqual((self.on(), self.ids(), page["acks"]["tab.1"]), (["build", "notes"], ["build", "notes"], "all"))
        self.assertEqual(self.definition("notes"), {"version": 1, "starter": "notes", "enabled": True})
        self.assertTrue(self.host.provider_call("provider.build.state", {})["ok"])
        self.assertEqual(self.page("manage")["starters"], [])

    def test_one_desk_is_enough_and_the_other_can_come_later(self):
        self.host.start()
        self.assertIn("choose a desk", self.do("desk.add", starters=[])["msg"])
        self.assertEqual(self.do("desk.add", starters=["notes"])["acks"]["tab.2"], "notes")
        self.assertEqual((self.on(), [s["id"] for s in self.page("manage")["starters"]]), (["notes"], ["build"]))
        self.assertIn("There is no Build desk", self.host.provider_call("provider.build.state", {})["error"])
        self.do("desk.add", starters=["build", "notes"])
        self.assertEqual((self.on(), self.ids()), (["build", "notes"], ["notes", "build"]))

    def test_an_install_from_before_keeps_its_desks_and_is_not_asked(self):
        for case, files, settings, on in (("a store", ["build"], {}, ["build", "notes"]),
                                          ("a saved setting", [], {"desk_notes": False}, ["build"]),
                                          ("both off", [], {"desk_build": False, "desk_notes": "off"}, [])):
            with self.subTest(case):
                shutil.rmtree(self.root, ignore_errors=True)
                self.host.workers.clear()
                self.host.enabled.clear()
                for did in files:
                    (self.root / did).mkdir(parents=True)
                    shutil.copy(FIX / f"{did}-store-v1.json", self.root / did / "desk.json")
                self.settings = settings
                self.host.start()
                self.assertEqual((self.on(), self.ids()), (on, ["build", "notes"]))
                self.assertNotIn("all", self.shown())

    def test_the_first_start_after_the_update_changes_no_store(self):
        (self.root / "build").mkdir(parents=True)
        (self.root / "notes").mkdir()
        shutil.copy(FIX / "build-store-23a20b7.json", self.root / "build" / "desk.json")
        before = (self.root / "build" / "desk.json").read_bytes()
        for did in ("build", "notes"):
            (self.root / did / "definition.json").write_text(json.dumps({"version": 1, "starter": did, "enabled": False}))
        self.host.start()
        self.assertEqual((self.ids(), (self.root / "build" / "desk.json").read_bytes()), (["build", "notes"], before))
        self.assertEqual((self.asked("build"), self.asked("notes")), (0, 0))

    def test_aoe_not_saying_whether_the_install_is_new_waits(self):
        self.unread = HostError({"code": -32603, "message": "config is locked"})
        self.host.start()
        self.assertEqual((self.on(), self.home_pane()["blocks"][0]["label"]), ([], "No desk is on"))
        self.assertIn("aoe has not said yet", self.shown()["wait"])
        self.assertIn("Nothing added", self.do("desk.add", starters=["build"])["msg"])
        self.unread, self.settings = None, {"desk_notes": False}
        self.host.handle("__tick__", {})
        self.assertEqual((self.on(), self.ids()), (["build"], ["build", "notes"]))
        self.assertNotIn("wait", self.page("manage"))

    def test_data_under_the_old_id_waits_for_its_move_and_nothing_is_made_beside_it(self):
        old = self.root.parent / OLD_PLUGIN_ID
        (old / "build").mkdir(parents=True)
        shutil.copy(FIX / "build-store-v1.json", old / "build" / "desk.json")
        design = {"n": 1, "title": "Docs desk", "state": "failed", "try": 1, "notes": [], "desk": "docs"}
        (old / "designs.json").write_text(json.dumps({"v": 1, "next": 2, "titles": 2, "designs": [design]}))
        self.host.start()
        self.assertEqual((self.on(), self.root.exists()), ([], False))
        self.assertIn(f"move that folder to {self.root}", self.shown()["wait"])
        self.assertIn("move that folder", self.do("design.start", note="a docs desk")["msg"])
        old.rename(self.root)
        self.host.handle("__tick__", {})
        self.assertEqual((self.on(), self.ids()), (["build", "notes"], ["build", "notes"]))
        self.assertEqual(self.host.designer.designs, [design])  # read once moved, so a save keeps them

    def test_only_a_signed_in_click_changes_the_set(self):
        self.host.start()
        said = self.do("desk.add", "token", starters=["build"])["msg"]
        self.assertIn("Refused: Choose desks", said)
        self.assertIn("opened with the access link alone, which an agent on this machine can hold too", said)
        self.assertIn("aoe serve --auth passphrase", said)
        self.do("desk.add", starters=["build"])
        self.assertIn("Refused: Remove a desk", self.do("desk.remove", "token", desk="build") and self.page("manage")["msg"])
        self.assertEqual((self.on(), self.ids()), (["build"], ["build"]))
        self.do("desk.remove", desk="build")
        (folder,) = self.removed()
        self.assertIn("Refused: Bring a desk back", self.do("desk.restore", "socket", folder=folder)["msg"])
        self.assertEqual(self.on(), [])


class Files(Roster):
    """What is on disk decides, whatever happened to it."""

    def test_a_registry_that_cannot_be_read_costs_the_order_alone(self):
        self.host.start()
        self.do("desk.add", starters=["build"])
        self.do("desk.add", starters=["notes"])
        for body in ("{", "[]", '{"v": 1}', '{"v": 1, "ids": 3}', '{"v": 9, "ids": ["notes"]}', '{"v": 1, "ids": [3, "../x", "notes", "notes"]}'):
            with self.subTest(body):
                (self.root / "registry.json").write_text(body)
                self.assertEqual(sorted(roster.read(self.root)), ["build", "notes"])

    def test_a_desk_an_older_version_made_while_it_ran_is_in_the_set(self):
        self.host.start()
        self.do("desk.add", starters=["notes"])
        (self.root / "build").mkdir()
        (self.root / "build" / "definition.json").write_text('{"version": 1, "starter": "build", "enabled": true}')
        self.assertEqual(roster.read(self.root), ["notes", "build"])

    def test_a_folder_taken_away_by_hand_is_no_desk(self):
        self.host.start()
        self.do("desk.add", starters=["build", "notes"])
        shutil.rmtree(self.root / "notes")
        self.assertEqual(roster.read(self.root), ["build"])


class Remove(Roster):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.do("desk.add", starters=["build", "notes"])
        self.w = self.host.workers["build"]
        self.key = self.put_card("build", "Ship it")
        self.w.store.data["orch"].update({"session": "O1", "old": ["O0"], "briefed": True, "memory": "Remember this."})
        self.w.store.data["sessions"]["S1"] = {"session": "S1", "key": self.key, "role": "work", "files": {}}
        self.listed = [{"id": "S1", "status": "Running"}]
        self.w.save_rules("My rules.", "orchestrator", "edit", "as asked")
        self.w.save()

    def test_the_page_says_first_what_the_desk_holds(self):
        self.assertEqual(self.page("manage")["counts"], {"build": [1, 1]})
        self.set("build", False)
        self.assertEqual(self.page("manage")["counts"], {"build": [1, 1]})

    def test_its_orchestrator_is_archived_its_work_goes_on_and_its_folder_is_kept(self):
        for on in (True, False):
            with self.subTest(on=on):
                self.set("build", on)
                self.ran.clear()
                self.calls.clear()
                page = self.do("desk.remove", desk="build", by="tab.1")
                self.assertEqual((page["manage"], list(page["acks"])[-1], [r["id"] for r in page["desks"]["rows"]]), (True, "tab.1", ["notes"]))
                self.assertEqual((self.on(), self.ids(), (self.root / "build").exists()), (["notes"], ["notes"], False))
                # each orchestrator session of its own, and nothing else: S1 is left as it is
                self.assertEqual([a[-3:] for a in self.ran], [["session", "archive", "O1"], ["session", "archive", "O0"]])
                self.assertFalse([p for m, p in self.calls if m == "sessions.message.send"])
                (gone,) = page["removed"]
                self.assertEqual((gone["id"], gone["title"], gone["icon"]), ("build", "Build desk", "hammer"))
                self.assertIn("There is no Build desk", self.host.provider_call("provider.build.state", {})["error"])
                self.do("desk.restore", folder=gone["folder"])
                w = self.w = self.host.workers.get("build") or self.w
                w.store.data["orch"].update({"session": "O1", "old": ["O0"]})
                w.save()
                self.set("build", False)
                (self.root / "build" / "desk.json").write_text(json.dumps(w.store.data))

    def test_bringing_it_back_gives_its_items_rules_and_history(self):
        before = json.loads((self.root / "build" / "desk.json").read_text())
        self.do("desk.remove", desk="build")
        self.spawned.clear()
        (folder,) = self.removed()
        page = self.do("desk.restore", folder=folder, by="tab.1")
        self.assertEqual((page["desk"]["id"], list(page["acks"])[-1], self.on(), self.ids()), ("build", "tab.1", ["build", "notes"], ["notes", "build"]))
        now = self.host.workers["build"].store.data
        for part in ("items", "nextId", "instructions", "rulesHistory", "cap"):
            self.assertEqual(now[part], before[part], part)
        self.assertEqual((now["orch"]["memory"], now["orch"]["session"], now["orch"]["old"]), ("Remember this.", None, []))
        self.assertEqual((list(now["sessions"]), self.removed()), (["S1"], []))

    def test_removing_and_bringing_back_a_desk_leaves_the_shared_orchestrator_folder_alone(self):
        shared = self.root / "orchestrator"
        shared.mkdir()
        (shared / "notes.md").write_text("kept")
        self.assertEqual(self.host.workers["notes"].orch.home, str(shared))
        self.do("desk.remove", desk="build")
        self.assertEqual(((shared / "notes.md").read_text(), self.host.workers["notes"].orch.home), ("kept", str(shared)))
        self.assertEqual(self.removed()[0][:6], "build-")
        self.do("desk.restore", folder=self.removed()[0])
        self.assertEqual(((shared / "notes.md").read_text(), self.removed(), self.on()), ("kept", [], ["build", "notes"]))

    def test_one_turned_off_comes_back_off(self):
        self.set("build", False)
        self.do("desk.remove", desk="build")
        self.assertTrue(self.do("desk.restore", folder=self.removed()[0])["off"])
        self.assertEqual(self.on(), ["notes"])

    def test_a_command_still_running_does_not_make_the_folder_again(self):
        self.do("desk.remove", desk="build")
        self.w.save()
        self.assertFalse((self.root / "build").exists())

    def test_what_was_written_there_since_it_went_is_set_aside_when_it_comes_back(self):
        for again in (False, True):
            with self.subTest(again=again):
                self.do("desk.remove", desk="build")
                late = self.root / "build" / "orchestrator" / "notes.md"
                late.parent.mkdir(parents=True)
                late.write_text("late")
                (folder,) = self.removed()
                self.assertEqual(self.do("desk.restore", folder=folder)["desk"]["id"], "build")
                self.assertEqual(self.host.workers["build"].store.items[self.key]["title"], "Ship it")
                self.assertEqual(self.removed(), [])
        kept = sorted((self.root / "removed").iterdir())
        self.assertEqual([(p / "orchestrator" / "notes.md").read_text() for p in kept], ["late"] * 2)

    def test_a_folder_with_a_desk_s_data_in_its_place_is_left_there(self):
        self.do("desk.remove", desk="build")
        (folder,) = self.removed()
        (self.root / "build").mkdir()
        (self.root / "build" / "desk.json").write_text("{}")
        self.assertIn("holds a desk's data", self.do("desk.restore", folder=folder) and self.page("manage")["msg"])
        self.assertEqual(((self.root / "build" / "desk.json").read_text(), self.removed()), ("{}", [folder]))

    def test_a_card_whose_files_are_read_while_the_desk_goes_is_refused(self):
        self.w.store.items[self.key]["session"] = "S1"
        folder = self.w.session_dir("S1")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "a.png").write_bytes(png())
        real = media.prepare
        for p in ({"key": self.key}, {"title": "New"}):
            def prepare(*a):
                self.do("desk.remove", desk="build")
                return real(*a)
            with self.subTest(p), mock.patch.object(media, "prepare", prepare):
                self.w = self.host.workers["build"]
                if "title" in p:
                    self.w.session_dir = lambda sid: folder
                out = self.host.provider_call("provider.build.card.put", {**p, "body": "b", "media": [{"file": "a.png"}]})
                self.assertIn("the desk was removed while the card's media was read", out.get("error", ""))
                self.assertFalse((self.root / "build").exists())
                self.do("desk.restore", folder=self.removed()[0])
                self.assertIn("build", self.on())

    def test_an_orchestrator_aoe_did_not_archive_is_named_on_the_page(self):
        self.host.spawn = lambda argv, done, worker=None: done(*((1, "", "Error: the session\nis locked\n") if argv[-1] == "O1" else (0, "", "")))
        msg = self.do("desk.remove", desk="build")["msg"]
        self.assertIn("did not archive its orchestrator session, which may still run: O1 (Error: the session is locked).", msg)
        self.assertNotIn("O0", msg)

    def test_a_new_desk_by_that_name_starts_empty_and_keeps_its_place(self):
        self.do("desk.remove", desk="build")
        self.do("desk.add", starters=["build"])
        self.assertEqual(self.host.workers["build"].store.items, {})
        (folder,) = self.removed()
        self.assertIn("Not brought back: the Build desk has its place", self.do("desk.restore", folder=folder) and self.page("manage")["msg"])
        self.do("desk.remove", desk="build")  # twice within a second: both are kept
        self.assertEqual(len(self.removed()), 2)

    def test_every_desk_removed_is_the_choice_again(self):
        for did in ("build", "notes"):
            self.do("desk.remove", desk=did)
        page = self.shown()
        self.assertEqual((self.on(), self.ids(), page["manage"], page["desks"]["total"]), ([], [], True, 0))
        self.assertEqual(self.home_pane()["blocks"][0]["label"], "Choose your desks")
        self.host.registry = {}
        self.host.start()  # a restart asks again and adopts nothing
        self.assertEqual(self.on(), [])

    def test_a_folder_that_cannot_move_leaves_the_desk_working(self):
        with mock.patch.object(roster, "put_away", side_effect=OSError("read-only file system")):
            self.do("desk.remove", desk="build")
        self.assertIn("The Build desk was not removed: read-only file system", self.page("manage")["msg"])
        self.assertEqual((self.on(), self.ids(), self.ran), (["build", "notes"], ["build", "notes"], []))
        self.w.store.data["paused"] = "2026-12-10T10:00:00Z"
        self.w.save()
        self.assertIn("2026-12-10T10:00:00Z", (self.root / "build" / "desk.json").read_text())

    def test_a_name_that_is_no_removed_desk_moves_nothing(self):
        for name in ("../build", "build", "build-20261210-100000/../../x", "job-20261210-100000", None, 3, "build-20261210-100000"):
            with self.subTest(name):
                self.do("desk.remove", desk="build") if name == "build-20261210-100000" else None
                self.do("desk.restore", folder=name)
                self.assertIn("Not brought back", self.page("manage")["msg"])

    def test_many_removed_desks_fit_the_page(self):
        for i in range(400):
            d = self.root / "removed" / f"old{i}-20261210-{i:06d}"
            d.mkdir(parents=True)
            (d / "definition.json").write_text(json.dumps({"title": "é" * 40, "icon": "tag"}))
        page = self.page("manage")
        self.assertLess(len(json.dumps(page).encode()), 64 * 1024)
        self.assertEqual((len(page["removed"]) + page["older"], page["where"]), (400, str(self.root / "removed")))
        self.assertEqual(page["removed"][0]["id"], "old399")
