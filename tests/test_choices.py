"""What a desk's settings offer to choose from (desk_core/choices.py)."""
import json
import unittest
from unittest import mock

from desk_core import choices, commands
from desk_core.rpc import HostError
from tests.base import Case

AGENTS = """Supported AI coding agents:

  ✓ claude       installed
  ✗ droid        not installed -- npm install -g droid
  ✓ gemini       installed
      ⚠ deprecated since 2026-06-18: use another one
  ✓ desks        installed (plugin: agent-of-empires.desks)
  ✓ goose        installed (plugin: acme.goose)

4/5 agents installed.
"""
SETTINGS = {"session.custom_agents": {"My agent": "/opt/bin/claude --model opus", "empty": "", "--help": "claude"}, "session.agent_detect_as": None}
OPUS = {"id": "opus", "display_name": "Opus"}


def catalog(*models, status="discovered"):
    return {"agents": [{"id": "claude", "catalog_status": status, "models": [{"id": "default", "display_name": "Default"}, *models] if models else []}]}


class Command(Case):
    """What the orchestrator offers in the setup's questions, by `build.choices`."""
    def ask(self, got, **p):
        self.w.choices = lambda agent, probe, again, wait: self.asked.append((agent, probe)) or {
            "agents": [{"id": "claude"}], "models": [], "gone": {}, "reading": False, **got}
        return commands.run(self.w, "build.choices", p)

    def test_it_lists_what_there_is_and_says_what_it_could_not_read(self):
        self.asked, self.aoe = [], {"work": []}
        self.assertEqual(self.ask({}), {"ok": True, "profiles": [{"id": "main", "default": True}, {"id": "work"}], "agents": [{"id": "claude"}]})
        opus = [{"id": "opus", "name": "Opus"}]
        self.assertEqual(self.ask({"models": opus}, agent="claude"), {"ok": True, "agent": "claude", "models": opus})
        self.assertEqual(self.asked, [(None, False), ("claude", True)])
        for models in ("later", [], None, "failed", "reading"):  # no list: it says what to ask instead
            got = self.ask({"models": models}, agent="claude")
            self.assertEqual((got["models"], bool(got["note"])), ([], True))
        self.assertIn("does not list this agent", self.ask({"gone": {"mine": {"mark": "Not in the list"}}}, agent="mine")["note"])
        self.assertIn("droid is not installed", self.ask({"gone": {"droid": {"mark": "Not installed"}}}, agent="droid")["error"])
        self.w.run_aoe = lambda args, timeout=60: (1, "", "no config")
        got = self.ask({"agents": "failed"})
        self.assertEqual([x in got["note"] for x in ("aoe's profiles could not", "aoe's agents could not")], [True, True])


class ChoicesTest(unittest.TestCase):
    def setUp(self):
        self.agents, self.rpc, self.asked, self.argv = AGENTS, {"acp.capabilities.get": catalog(OPUS)}, [], []
        self.c = choices.Choices(lambda: "aoe", self.call)
        patch = mock.patch.object(choices, "run", self.run_aoe)
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, method, params=None):
        self.asked.append((method, params))
        got = self.rpc[method]
        if isinstance(got, Exception):
            raise got
        return got

    def run_aoe(self, argv):
        self.argv.append(argv)
        if argv[-1] == "agents":
            return (0, self.agents, "") if self.agents else (1, "", "no config")
        return 0, f"{argv[-1]} = {json.dumps(SETTINGS[argv[-1]])}\n", ""

    def test_the_agents_are_the_installed_ones_and_the_custom_ones_that_can_be_saved(self):
        got = self.c.look("claude", {"droid", "clade", "claude"}, "work", wait=5)
        self.assertEqual(got["agents"], [{"id": "claude"}, {"id": "gemini", "deprecated": True}, {"id": "goose"}, {"id": "My agent", "custom": True}])
        self.assertEqual({x: g["mark"] for x, g in got["gone"].items()}, {"droid": "Not installed", "clade": "Not in the list"})
        self.assertTrue(all(a[:3] == ["aoe", "-p", "work"] for a in self.argv), self.argv)
        # with the structured view on, only what has one
        got = self.c.look("claude", {"goose"}, acp=True, profile="work", wait=5)
        self.assertEqual(([a["id"] for a in got["agents"]], got["gone"]["goose"]["mark"]), (["claude", "My agent"], "No structured view"))

    def test_a_custom_agent_has_the_models_of_the_one_it_starts(self):
        self.assertEqual(self.c.look("My agent", wait=5)["models"], [{"id": "opus", "name": "Opus"}])
        self.assertEqual(self.c.look("goose", wait=5)["models"], [])  # aoe has none for it

    def test_the_agent_itself_is_asked_while_its_models_are_looked_at_so_a_new_one_shows(self):
        self.assertEqual(len(self.c.look("claude", wait=5)["models"]), 1)
        self.assertNotIn("acp.capabilities.probe", dict(self.asked))
        self.rpc["acp.capabilities.probe"] = catalog(OPUS, {"id": "opus-next", "display_name": "Opus Next"}, {"id": "two words"})
        for _ in range(2):  # once an hour
            self.assertEqual([m["id"] for m in self.c.look("claude", probe=True, wait=5)["models"]], ["opus", "opus-next"])
        self.assertEqual([p for m, p in self.asked if m.endswith("probe")], [{"agent_id": "claude"}])

    def test_an_agent_that_never_ran_has_its_models_later(self):
        self.rpc = {"acp.capabilities.get": catalog(status="undiscovered"), "acp.capabilities.probe": catalog(status="undiscovered")}
        self.assertIsNone(self.c.look("claude", wait=5)["models"])  # nobody looks at them yet
        self.assertEqual(self.c.look("claude", probe=True, wait=5)["models"], "later")
        self.rpc["acp.capabilities.probe"] = catalog(OPUS)  # its sign-in is fixed: it is asked again within minutes, not an hour
        self.assertEqual(self.c.look("claude", probe=True, wait=5)["models"], "later")
        with mock.patch.object(choices.time, "monotonic", return_value=choices.time.monotonic() + choices.SILENT + 1):
            self.assertEqual(self.c.look("claude", probe=True, wait=5)["models"], [{"id": "opus", "name": "Opus"}])

    def test_an_agent_that_could_not_be_asked_is_not_started_again_at_once(self):
        self.rpc = {"acp.capabilities.get": catalog(status="undiscovered"), "acp.capabilities.probe": HostError({"message": "timed out"})}
        now = choices.time.monotonic()
        for later, asked in ((0, 1), (choices.RETRY + 1, 1), (choices.SILENT + 1, 2)):  # it may have started before the time was up
            with mock.patch.object(choices.time, "monotonic", return_value=now + later):
                self.assertEqual(self.c.look("claude", probe=True, again=True, wait=5)["models"], "unasked")
            self.assertEqual([m for m, _ in self.asked].count("acp.capabilities.probe"), asked)

    def test_a_list_that_can_not_be_read_says_so_and_is_read_again_on_request(self):
        self.agents, self.rpc["acp.capabilities.get"] = "", HostError({"message": "forbidden"})
        got = self.c.look("claude", {"claude"}, wait=5)
        self.assertEqual((got["agents"], got["models"], got["gone"], got["reading"]), ("failed", "failed", {}, False))
        self.agents, self.rpc["acp.capabilities.get"] = AGENTS, catalog(OPUS)
        self.assertEqual(self.c.look("claude", wait=5)["agents"], "failed")
        got = self.c.look("claude", again=True, wait=5)
        self.assertEqual((len(got["agents"]), len(got["models"])), (4, 1))
