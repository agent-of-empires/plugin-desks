"""How a desk of the maintainer's own runs, from its definition file: its commands name it, its session cap is on
its page, and its orchestrator hears when the definition changed."""
import json
import re
from dataclasses import replace

from desk_core import definition
from desk_core.orchestrator import brief_text
from tests.test_desks import DESK, Desks


class Own(Desks):
    def setUp(self):
        super().setUp()
        self.define()
        self.chosen("build", "release")
        self.host.start()
        self.w = self.host.workers["release"]

    def define(self, **change):
        desk = replace(DESK, id="release", title="Release desk", prefix="desk", icon="rocket", convert=None,
                       rules='- Show the notes with {P}.card.put {{"key", "body"}} before anything is tagged.')
        (self.root / "release").mkdir(parents=True, exist_ok=True)
        definition.save(self.root, "release", definition.full(replace(desk, **change), True, self.host.templates))

    def test_every_command_its_brief_writes_out_names_the_desk(self):
        brief = brief_text(self.w.cfg, self.w.desk, "")
        calls = re.findall(r"desk\.[a-z.]+ (\{.{0,30})", brief)
        self.assertGreater(len(calls), 10)
        self.assertEqual([c for c in calls if not c.startswith('{"desk": "release"')], [])
        for at in re.finditer("<<'JSON'\n", brief):
            self.assertTrue(brief[at.end():].startswith('{"desk": "release"'))
        self.assertIn('- Show the notes with desk.card.put {"desk": "release", "key", "body"}', brief)
        self.assertIn("the desk's status details on the Desks page", brief)
        self.assertIn('''--params '{"desk": "release"}\'''', self.w.orch.events_cmd())

    def test_its_session_cap_is_three_until_its_page_changes_it(self):
        state = lambda: self.host.provider_call("provider.desk.state", {"desk": "release"})  # noqa: E731
        self.assertEqual(self.page("release")["ctx"]["cap"], 3)
        self.assertNotIn("cap", self.page("build")["ctx"])
        self.assertFalse(any(m == "config.get" and p["key"] == "cap_release" for m, p in self.calls))
        for n, origin in ((5, "token"), (0, "dashboard"), (101, "dashboard"), (True, "dashboard"), ("5", "dashboard")):
            self.host.handle("cap.set", {"desk": "release", "n": n, "origin": origin})
            self.assertIn("cap", self.page("release")["ctx"]["msgs"])
        self.assertEqual(self.w.session_cap()[0], 3)
        self.host.handle("cap.set", {"desk": "release", "n": 1, "origin": "dashboard"})
        self.assertEqual((self.page("release")["ctx"]["cap"], "1" in json.dumps(state()["sessionCap"])), (1, True))
        self.w.store.data["sessions"]["S1"] = {"session": "S1", "key": "w1", "role": "work", "files": {}}
        self.assertIn("cap of 1", self.w.cap_reached())
        self.assertIn("status details on the Desks page", self.w.cap_reached())
        self.host.handle("cap.set", {"desk": "build", "n": 9, "origin": "dashboard"})  # a starter's is a setting
        self.assertNotEqual(self.host.workers["build"].session_cap()[0], 9)

    def test_its_orchestrator_hears_once_that_the_definition_changed(self):
        def heard():
            self.host.workers.clear()
            self.host.start()
            o = self.host.workers["release"].store.data["orch"]
            return [e["note"] for e in o["events"] if e["type"] == "desk_changed"]
        self.listed = [{"id": "O1", "title": "Release orchestrator", "status": "Idle"}]
        self.w.store.data["orch"].update({"session": "O1", "briefed": True})
        self.w.save()
        self.assertEqual(heard(), [])
        self.define(rules="- New rules.")
        (note,) = heard()
        self.assertIn('desk.brief --params \'{"desk": "release"}\'', note)
        self.assertEqual(len(heard()), 1)
        self.assertNotIn("definition", self.host.workers["build"].store.data["orch"])  # a starter's store is as it was

    def test_a_refused_click_says_how_to_sign_in(self):
        self.host.handle("desk.pause", {"desk": "release", "paused": True, "origin": "token"})
        said = self.page("release")["ctx"]["msgs"]["pause"]
        self.assertIn("opened with the access link alone, which an agent on this machine can hold too", said)
        self.assertIn("aoe serve --auth passphrase", said)
        self.assertIsNone(self.w.paused())
