"""The session cap: a setting per desk, checked when a session is planned and when it is attached. A desk
from before the setting keeps the number its instructions named, read once at the update."""
import json
import unittest

from desk_core.config import cap_in
from tests.base import REPO, Case
from tests.live import BUILD, FIX, REVIEW, live


class Update(Case):
    def test_both_live_desks_keep_their_cap_and_the_orchestrator_hears_what_was_taken(self):
        for desk, cap, line in ((BUILD, 4, "- Keep at most 4 work sessions at a time."),
                                (REVIEW, 6, "- Keep at most 6 review sessions at a time.")):
            with self.subTest(desk.id):
                w, run = live(self, desk)
                st = run("state")
                self.assertEqual((st["sessionCap"], "before it was a setting" in st["sessionCapFrom"]), (cap, True))
                (note,) = run("events")["notes"]
                self.assertIn(f'It is {cap}, taken from this line of them: "{line}". Tell the maintainer', note)
                self.assertIn(f'"{desk.title}: sessions at a time"', note)

    def test_it_is_read_once(self):
        _, run = live(self, BUILD)
        run("instructions.put", text="Keep at most 9 work sessions at a time.", why="more")
        w, run = live(self, BUILD)  # a restart
        self.assertEqual(run("state")["sessionCap"], 4)
        self.assertEqual(sum("session cap" in n for n in run("events")["notes"]), 1)

    def test_the_setting_wins_and_0_leaves_it_to_the_desk(self):
        settings = {"cap_build": 2}
        w, run = live(self, BUILD, settings=settings)
        self.assertEqual((run("state")["sessionCap"], run("state")["sessionCapFrom"]), (2, "the setting"))
        for value, cap in ((7, 7), (0, 4), ("8", 4), (True, 4)):
            settings["cap_build"] = value
            w.handle("plugin.settings.changed", {"changed_keys": ["cap_build"]})
            self.assertEqual(run("state")["sessionCap"], cap, value)

    def test_instructions_that_name_none_give_the_default_and_say_so(self):
        path = self.tmp.name + "/build.json"
        data = json.loads((FIX / "build-store-23a20b7.json").read_text())
        with open(path, "w") as f:
            json.dump({**data, "instructions": "Ask first."}, f)
        _, run = live(self, BUILD)
        self.assertEqual((run("state")["sessionCap"], run("state")["sessionCapFrom"]), (3, "the default"))
        self.assertIn("It is 3, the default: no cap could be read in them.", run("events")["notes"][0])

    def test_a_desk_set_up_after_the_update_takes_nothing_from_its_text(self):
        self.w.store.data["instructions"] = None
        self.w.take_cap()
        self.run_("instructions.put", text="Keep at most 8 work sessions at a time.", why="Set up")
        self.w.take_cap()
        self.assertEqual((self.run_("state")["sessionCap"], self.w.store.data["orch"]["notes"]), (3, []))


class Read(unittest.TestCase):
    def test_what_is_read_as_a_cap(self):
        for text, n in (("- Keep at most 3 work sessions at a time.", 3), ("Keep at most **5** work sessions", 5),
                        ("At most three review sessions at a time, review and issue together", 3),
                        ("at most 2 sandboxed work sessions", 2), ("Run one session.", None), ("", None),
                        ("At most two sessions per PR.", None), ("At most two sessions per PR. At most six work sessions.", 6),
                        # the number a desk had is the one it keeps, also where that reading was off
                        ("At most 2 review sessions per PR. Keep at most 6 work sessions.", 2)):
            self.assertEqual(cap_in(text)[0], n, text)
        self.assertEqual(cap_in("a\n- At most **3** sessions, always.\nb")[1], "- At most **3** sessions, always.")


class Attach(Case):
    def test_plans_made_under_the_cap_do_not_pass_it_at_attach(self):
        self.w.settings["cap_build"] = 2
        plans = []
        for i in range(3):
            key = self.run_("item.put", title=f"t{i}", repo=REPO)["key"]
            plans.append(self.run_("session.plan", key=key)["plan"]["attach"])
            self.listed.append({"id": f"S{i}", "title": "x", "tool": "claude", "status": "Running"})
        out = [self.run_("session.attach", **{**a, "session": f"S{i}"}) for i, a in enumerate(plans)]
        self.assertEqual([o["ok"] for o in out], [True, True, False])
        self.assertIn("2 sessions count toward the cap of 2", out[2]["error"])
        self.assertIn("S2 is in aoe and the desk does not follow it", out[2]["error"])
        # one it takes on, for a new item, is refused before the item is made
        self.assertFalse(self.run_("session.attach", session="S2", title="Taken on")["ok"])
        self.assertEqual((len(self.w.store.items), self.w.counted_sessions()), (3, 2))
        self.run_("session.forget", session="S0")
        self.assertTrue(self.run_("session.attach", **{**plans[2], "session": "S2"})["ok"])

    def test_one_back_from_the_trash_is_not_counted_twice(self):
        self.w.settings["cap_build"] = 1
        self.started()
        self.w.on_lifecycle({"session_id": "S1", "kind": "trashed", "at": "t"})
        self.assertEqual(self.w.counted_sessions(), 1)  # restored, and the desk has not heard
        self.assertTrue(self.run_("session.attach", key="w1", session="S1", role="work")["ok"])
