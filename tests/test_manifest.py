"""aoe-plugin.toml against the schema in aoe's plugin API docs (plugin-api.md; AOE_DOCS),
and, when AOE_SRC names an agent-of-empires checkout, against the aoe-plugin-api crate."""
import os
import re
import subprocess
import tomllib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
# aoe's plugin API docs, kept outside the repo: AOE_DOCS names the folder that holds plugin-api.md
DOC = Path(os.environ.get("AOE_DOCS") or ROOT.parent / "aoe-review-desk-reference" / "aoe-docs") / "plugin-api.md"
M = tomllib.loads((ROOT / "aoe-plugin.toml").read_text())

TOP = {"id", "name", "version", "api_version", "description", "aoe_version", "capabilities", "command_groups",
       "screenshots", "suggestions", "setting_defaults", "agent_integrations", "provider_calls", "commands",
       "keybinds", "settings", "ui", "status", "themes", "runtime", "hooks", "icon", "icon_asset"}
UI_KEYS = {"slot", "id", "title", "icon", "entry", "deep_link", "placement", "split_view", "lazy"}


def documented_capabilities():
    text = DOC.read_text() if DOC.exists() else ""
    section = text.split("## Capabilities", 1)[1].split("\n## ", 1)[0]
    return set(re.findall(r"^\| `([a-z._]+)` \|", section, re.M))


class Manifest(unittest.TestCase):
    def test_top_level_and_identity(self):
        self.assertLessEqual(set(M), TOP)
        self.assertEqual(M["id"], "dev.njbrake.desks")
        self.assertRegex(M["id"], r"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+$")
        self.assertFalse(M["id"].startswith(("aoe.", "agent-of-empires.")))
        self.assertRegex(M["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(M["api_version"], 43)
        # API 43 came after the 1.28.0 release, in a main that still calls itself 1.28.0: api_version
        # is what refuses the release, and this range lets a build of that main install the plugin
        self.assertEqual(M["aoe_version"], ">=1.28.0, <2.0.0")

    @unittest.skipUnless(DOC.exists(), "reference docs not present")
    def test_capabilities_documented_and_as_designed(self):
        caps = M["capabilities"]
        self.assertEqual(len(caps), len(set(caps)))
        self.assertLessEqual(set(caps), documented_capabilities())
        self.assertEqual(set(caps), {"runtime.worker", "session.read", "session.message", "process.spawn", "net",
                                     "fs.read", "fs.write"})

    def test_nothing_needs_api_above_43(self):
        # split_view needs 43, sidebar placement 41. Still unused above 35: 36
        # launch.blocked_markers, 37 acp tables / acp.agent.provide, 38 free_text_options,
        # 42 adapter_args.
        self.assertNotIn("agent_integrations", M)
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
        from desk_core.commands import handlers
        prefixes = "|".join(d.prefix for d in registry().values())
        for c in M["provider_calls"]:
            self.assertRegex(c["name"], rf"^({prefixes})\.[a-z_.]+$")
            self.assertLessEqual(set(c), {"name", "timeout_ms", "max_bytes"})
            self.assertTrue(1 <= c["timeout_ms"] <= 60000, c)  # the host refuses the manifest past 60000
        every = {}
        for desk in registry().values():  # every desk's commands, on or off: an off desk's refuse
            every.update(desk.commands())
            self.assertEqual(set(handlers(desk)), set(desk.commands()))  # every command has a handler
        self.assertEqual({c["name"]: c["timeout_ms"] for c in M["provider_calls"]}, every)


    def test_ui_slots_and_their_api_versions(self):
        # slot -> the api_version that introduced it (plugin-api.md, UI slots table)
        minimum = {"page": 16, "home-pane": 13}
        # no header-start chip: each desk page is a sidebar row, not a header chip
        # a page per desk (its own 64 KiB of page state), no Desks page, then the home pane
        from desks import registry
        self.assertEqual([(u["slot"], u["id"]) for u in M["ui"]],
                         [*[("page", d) for d in registry()], ("home-pane", "desk")])
        for u in M["ui"]:
            self.assertLessEqual(set(u), UI_KEYS)
            self.assertLessEqual(minimum[u["slot"]], M["api_version"])
        self.assertEqual(set(M["ui"][-1]), {"slot", "id"})

    @unittest.skipUnless(DOC.exists(), "reference docs not present")
    def test_slot_minimum_versions_match_the_docs(self):
        text = DOC.read_text()
        self.assertRegex(text, r"\| `home-pane` \| global \|[^\n]*api_version >= 13")

    def test_pages(self):
        from desks import registry
        pages = [u for u in M["ui"] if u["slot"] == "page"]
        self.assertEqual([(p["id"], p["title"]) for p in pages], [(d.id, d.title) for d in registry().values()])
        self.assertEqual({p["entry"] for p in pages}, {"page/desk.html"})  # one page, opened on each desk
        for page in pages:
            self.assertLessEqual(set(page), UI_KEYS)
            self.assertEqual(page["placement"], "sidebar")  # desktop sidebar; api_version >= 41
            self.assertIs(page["split_view"], True)  # the orchestrator's pane; api_version >= 43
            self.assertTrue(page["deep_link"])
            self.assertRegex(page["icon"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertNotIn("..", pages[0]["entry"])
        self.assertTrue((ROOT / pages[0]["entry"]).is_file())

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
        self.assertNotRegex(html, r"<(script|img|link|iframe|video)[^>]+(src|href)=")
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
        # the maintainer is gh's login and the desk instructions are edited on the page; the only other
        # settings are each desk's session cap and the shape of the orchestrator's own session, and the worker reads every one of them
        from desk_core.config import ORCH_SETTINGS, cap_key, cap_label
        from desk_core.host import setting_key, setting_label
        from desks import registry
        decl = {s["key"]: s for s in M["settings"]}
        on = [setting_key(d) for d in registry().values()]
        self.assertEqual(on, ["desk_build", "desk_review"])
        caps = [cap_key(d) for d in registry().values()]
        self.assertEqual(sorted(decl), sorted([*ORCH_SETTINGS, *on, *caps]))
        for d in registry().values():  # 0, as an unset integer shows: the desk's own number
            s = decl[cap_key(d)]
            self.assertEqual((s["type"], s["label"], s["default"], s["min"]), ("integer", cap_label(d), 0, 0))
        # one switch per desk, on by default, described by the desk's own line
        for d in registry().values():
            s = decl[setting_key(d)]
            self.assertEqual((s["type"], s["label"], s["default"]), ("bool", setting_label(d), True))
            self.assertTrue(s["description"].startswith(d.about), s["description"])
        self.assertEqual([decl[k]["label"] for k in on], ["Build desk on", "Review desk on"])
        keys = {"key", "label", "description", "type", "options", "min", "max", "default", "advanced",
                "multiline", "option_source", "depends_on", "fields", "item_id_key", "min_items",
                "max_items", "per_project"}
        for s in M["settings"]:
            self.assertLessEqual(set(s), keys, s["key"])  # the documented keys only (plugin-api.md)
            self.assertTrue(s["label"].startswith("Orchestrator session: ") or s["key"] in [*on, *caps])
            self.assertNotIn("default", {k for k in s if s.get("type") not in ("bool", "integer")} - {"key"})
        sources = {k: (s.get("option_source"), s.get("depends_on"), s.get("advanced", False))
                   for k, s in decl.items() if s["type"] == "dynamic_select"}
        self.assertEqual(sources, {
            "orchestrator_agent": ("acp.agents", None, False),
            "orchestrator_model": ("acp.models", ["orchestrator_agent"], True),
            "orchestrator_mode": ("acp.modes", ["orchestrator_agent"], True)})
        self.assertEqual(decl["orchestrator_dir"]["type"], "string")
        self.assertNotIn("orchestrator_sandbox", decl)
        self.assertIn("must not be a repository a desk builds in", decl["orchestrator_dir"]["description"])

    @unittest.skipUnless(os.environ.get("AOE_SRC"), "set AOE_SRC to an agent-of-empires checkout to run the crate parser")
    def test_crate_parser_accepts_it(self):
        r = subprocess.run([str(ROOT / "tools" / "validate_manifest.sh"), os.environ["AOE_SRC"]],
                           capture_output=True, text=True, timeout=900)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OK dev.njbrake.desks", r.stdout)



class Versions(unittest.TestCase):
    """release-please bumps three version fields together; release.yml refuses a tag they disagree with."""

    def test_version_fields_agree(self):
        import json
        import desks
        page = json.loads((ROOT / "page-src" / "package.json").read_text())["version"]
        rp = json.loads((ROOT / ".release-please-manifest.json").read_text())["."]
        self.assertEqual({M["version"], desks.__version__, page, rp}, {"0.1.0"} if M["version"] == "0.1.0" else {M["version"]})


if __name__ == "__main__":
    unittest.main()
