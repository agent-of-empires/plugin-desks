"""aoe-plugin.toml against the schema in aoe's plugin API docs (plugin-api.md; AOE_DOCS),
and, when AOE_SRC names an agent-of-empires checkout, against the aoe-plugin-api crate."""
import os
import re
import subprocess
import tomllib
import unittest
from pathlib import Path

from desk_core.config import PLUGIN_ID
from tests import REAL_HOME


ROOT = Path(__file__).resolve().parent.parent
# aoe's plugin API docs, kept outside the repo: AOE_DOCS names the folder that holds plugin-api.md
DOC = Path(os.environ.get("AOE_DOCS") or ROOT.parent / "aoe-review-desk-reference" / "aoe-docs") / "plugin-api.md"
M = tomllib.loads((ROOT / "aoe-plugin.toml").read_text())

TOP = {"id", "name", "version", "api_version", "description", "aoe_version", "capabilities", "command_groups",
       "screenshots", "suggestions", "setting_defaults", "agent_integrations", "provider_calls", "commands",
       "keybinds", "settings", "ui", "status", "themes", "runtime", "hooks", "icon", "icon_asset"}
UI_KEYS = {"slot", "id", "title", "icon", "entry", "deep_link", "placement", "split_view", "web_images", "terminal", "lazy", "search"}


def documented_capabilities():
    text = DOC.read_text() if DOC.exists() else ""
    section = text.split("## Capabilities", 1)[1].split("\n## ", 1)[0]
    return set(re.findall(r"^\| `([a-z._]+)` \|", section, re.M))


class Manifest(unittest.TestCase):
    def test_top_level_and_identity(self):
        self.assertLessEqual(set(M), TOP)
        self.assertEqual(M["id"], PLUGIN_ID)
        self.assertRegex(M["id"], r"^agent-of-empires\.[a-z][a-z0-9-]*$")  # reserved: aoe's featured index pins it
        self.assertRegex(M["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(M["api_version"], 75)
        self.assertEqual(M["aoe_version"], ">=1.30.0, <2.0.0")  # the api_version keeps out 1.30.0 itself

    @unittest.skipUnless(DOC.exists(), "reference docs not present")
    def test_capabilities_documented_and_as_designed(self):
        caps = M["capabilities"]
        self.assertEqual(len(caps), len(set(caps)))
        self.assertLessEqual(set(caps), documented_capabilities())
        self.assertEqual(set(caps), {"runtime.worker", "session.read", "session.message", "process.spawn", "net",
                                     "fs.read", "fs.write", "browser_open", "notifications", "session.integration",
                                     "speech.input", "acp.capabilities.read", "acp.capabilities.probe", "search.provide"})

    def test_the_guide_says_that_a_new_permission_needs_an_approval(self):
        guide = (ROOT / "docs/guide.md").read_text()
        self.assertIn("needs your approval", guide)
        self.assertIn(f"aoe plugin update {M['id']}", guide)
        self.assertIn("asks for `browser_open`", guide)
        self.assertIn("ask for `notifications`", guide)
        self.assertIn("asks for `session.integration`", guide)
        self.assertIn("asks for `speech.input`", guide)
        self.assertIn("asks for `acp.capabilities.read` and `acp.capabilities.probe`", guide)
        self.assertIn("asks for `search.provide`", guide)

    def test_only_dictation_and_the_search_need_api_above_43(self):
        # search and search.provide need 75, speech.input 74, split_view 43, sidebar placement 41. Still unused above 35: 36
        # launch.blocked_markers, 37 acp tables / acp.agent.provide, 38 free_text_options,
        # 42 adapter_args. The pane rules of agent_integrations need 39.
        (agent,) = M["agent_integrations"]
        self.assertEqual((agent["tool"], agent["launch"]), ("desks", {"host_only": True}))
        keys = set()

        def walk(v):
            if isinstance(v, dict):
                keys.update(v)
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        walk(M)
        self.assertFalse(keys & {"blocked_markers", "acp", "free_text_options", "adapter_args"})
        self.assertNotIn("acp.agent.provide", M["capabilities"])

    def test_runtime(self):
        rt = M["runtime"]
        self.assertEqual(rt["kind"], "command")
        self.assertIn("/", rt["command"][0])
        self.assertFalse(rt["command"][0].startswith("/"))
        self.assertTrue(rt["command"][0].startswith(".aoe-build/"))
        for step in rt["build"]:
            self.assertLessEqual(set(step), {"command", "platforms"})
            self.assertLessEqual(set(step["platforms"]), {"linux", "macos", "windows"})
            self.assertTrue(step["command"][0] == "python3" or "/" in step["command"][0])

    def test_provider_calls_and_no_suggestions(self):
        # work sessions are the orchestrator's terminal sessions: the desk publishes no Suggested list
        self.assertNotIn("suggestions", M)
        from desks import registry
        from desk_core.commands import CORE, handlers
        prefixes = "|".join(d.prefix for d in registry().values())
        # the page's own, for the pictures: one slice in base64 fits, and a worker that hangs is given up soon
        from desk_core.host import SLICE
        (page, files, panes, look, act, find, *commands) = M["provider_calls"]
        self.assertEqual(panes, {"name": "desks.panes", "timeout_ms": 10000})
        self.assertEqual(look, {"name": "desks.view", "timeout_ms": 10000})
        self.assertEqual(act, {"name": "desks.act", "timeout_ms": 15000})
        self.assertEqual(find, {"name": "desks.find", "timeout_ms": 2000, "max_bytes": 128 * 1024})
        self.assertEqual(page, {"name": "desks.media", "timeout_ms": 10000, "max_bytes": 3 * 1024 * 1024})
        self.assertLess(SLICE * 4 / 3 + 200, page["max_bytes"])
        self.assertEqual(files, {**page, "name": "desks.attach"})
        for c in commands:
            self.assertRegex(c["name"], rf"^(desk|{prefixes})\.[a-z_.]+$")
            self.assertLessEqual(set(c), {"name", "timeout_ms", "max_bytes"})
            self.assertTrue(1 <= c["timeout_ms"] <= 60000, c)  # the host refuses the manifest past 60000
        every = {f"desk.{n}": t for n, (_, t) in CORE.items()}  # any desk's, named in the params
        self.assertEqual(len(every), 15)
        for desk in registry().values():  # every desk's commands, on or off: an off desk's refuse
            every.update(desk.commands())
            self.assertEqual(set(handlers(desk)), set(desk.commands()))  # every command has a handler
        self.assertEqual({c["name"]: c["timeout_ms"] for c in commands}, every)


    def test_ui_slots_and_their_api_versions(self):
        # slot -> the api_version that introduced it (plugin-api.md, UI slots table)
        minimum = {"page": 16, "home-pane": 13}
        # one page for every desk, a desk made later among them, then the home pane; no header-start chip
        self.assertEqual([(u["slot"], u["id"]) for u in M["ui"]], [("page", "desks"), ("home-pane", "desk")])
        for u in M["ui"]:
            self.assertLessEqual(set(u), UI_KEYS)
            self.assertLessEqual(minimum[u["slot"]], M["api_version"])
        self.assertEqual(set(M["ui"][-1]), {"slot", "id"})

    @unittest.skipUnless(DOC.exists(), "reference docs not present")
    def test_slot_minimum_versions_match_the_docs(self):
        text = DOC.read_text()
        self.assertRegex(text, r"\| `home-pane` \| global \|[^\n]*api_version >= 13")

    def test_the_page(self):
        (page,) = [u for u in M["ui"] if u["slot"] == "page"]
        self.assertEqual(page, {"slot": "page", "id": "desks", "title": "Desks", "icon": "layout-grid", "entry": "page/desk.html",
                                "deep_link": True, "placement": "sidebar",  # desktop sidebar; api_version >= 41
                                "split_view": True,  # the orchestrator's pane; api_version >= 43
                                "web_images": True,  # the https images of a card's text; api_version >= 64
                                "terminal": [".aoe-build/bin/desk-terminal", "page"], "search": "desks.find"})  # its row in the terminal; api_version >= 61
        self.assertTrue((ROOT / page["entry"]).is_file())

    def test_worker_publishes_to_the_declared_slots(self):
        """Every ui.state.set the worker sends names a [[ui]] entry (aoe refuses any other)."""
        from desk_core.slots import HOME_ID
        from tests.base import Case
        declared = {(u["slot"], u["id"]) for u in M["ui"]}
        self.assertIn(("home-pane", HOME_ID), declared)
        c = Case()
        c.setUp()
        try:
            c.w.push()
            sent = {(p["slot"], p["id"]) for m, p in c.calls if m == "ui.state.set"}
            self.assertTrue(sent)
            self.assertLessEqual(sent, declared)
        finally:
            c.tearDown()

    def test_page_is_self_contained_and_uses_the_bridge(self):
        html = (ROOT / M["ui"][0]["entry"]).read_text()
        # aoe puts its script in place of this tag, which has to come before the page's own scripts
        tags = re.findall(r'<script\s+src="/plugin-page-bridge\.js"></script>', html)
        self.assertEqual(len(tags), 1)
        self.assertEqual(html.index(tags[0]), html.index("<script"))
        self.assertNotRegex(html.replace(tags[0], ""), r"<(script|img|link|iframe|video)[^>]+(src|href)=")
        self.assertNotRegex(html, r"url\(\s*['\"]?https?:")
        self.assertNotIn("fetch(", html)
        self.assertTrue(html.lower().startswith("<!doctype html>"))
        self.assertIn("<style", html)
        # built from page-src/ (minified): look for names any build keeps
        for needle in ("aoeBridge", "MessageChannel", "ready", "plugins.uiState", "focus", "answer", "selection",
                       "openSession", "cssVars", "--color-surface-950"):
            self.assertIn(needle, html)
        self.assertNotIn("/src/main.tsx", html)  # the dev entry never ships

    def test_settings_are_the_orchestrator_session_ones(self):
        # the maintainer is gh's login and the desk instructions are edited on the page; the worker reads every setting
        from desk_core.config import ORCH_SETTINGS
        decl = {s["key"]: s for s in M["settings"]}
        dream = decl.pop("dream")
        self.assertEqual((dream["type"], dream["default"]), ("bool", True))
        self.assertEqual(sorted(decl), sorted(ORCH_SETTINGS))
        keys = {"key", "label", "description", "type", "options", "min", "max", "default", "advanced",
                "multiline", "option_source", "depends_on", "fields", "item_id_key", "min_items",
                "max_items", "per_project"}
        for s in decl.values():
            self.assertLessEqual(set(s), keys, s["key"])  # the documented keys only (plugin-api.md)
            self.assertTrue(s["label"].startswith("Orchestrator session: "))
            self.assertNotIn("default", s)
        sources = {k: (s.get("option_source"), s.get("depends_on"), s.get("advanced", False))
                   for k, s in decl.items() if s["type"] == "dynamic_select"}
        self.assertEqual(sources, {
            "orchestrator_agent": ("acp.agents", None, False),
            "orchestrator_model": ("acp.models", ["orchestrator_agent"], True)})
        self.assertEqual(decl["orchestrator_acp"]["type"], "bool")

    @unittest.skipUnless(os.environ.get("AOE_SRC"), "set AOE_SRC to an agent-of-empires checkout to run the crate parser")
    def test_crate_parser_accepts_it(self):
        r = subprocess.run([str(ROOT / "tools" / "validate_manifest.sh"), os.environ["AOE_SRC"]],
                           env={**os.environ, "HOME": REAL_HOME},  # cargo and its toolchain are there
                           capture_output=True, text=True, timeout=900)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OK agent-of-empires.desks", r.stdout)



class Versions(unittest.TestCase):
    def test_version_fields_agree(self):
        import json
        import desks

        page = ROOT / "page-src"
        package = json.loads((page / "package.json").read_text())
        lock = json.loads((page / "package-lock.json").read_text())
        release = json.loads((ROOT / ".release-please-manifest.json").read_text())
        versions = {desks.__version__, package["version"], lock["version"], lock["packages"][""]["version"], release["."]}
        self.assertEqual(versions, {M["version"]})


if __name__ == "__main__":
    unittest.main()
