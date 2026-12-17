"""The terminal program: nothing it draws controls the terminal, it fits any size, and no access token leaves aoe.py."""
import contextlib
import json
import os
import pty
import re
import select
import signal
import stat
import subprocess
import tempfile
import termios
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from desk_terminal import aoe
from desk_terminal.__main__ import App, keys
from desk_terminal.screen import Pane, lines
from desk_terminal.text import cells, clean, wrap
from tests.test_worker_contract import ROOT, build_plugin

SGR = re.compile(r"\x1b\[[0-9;]*m")
HOSTILE = "a\x1b[2J\x1b]0;title\x07\x1bPx\x1b\\\x9b5mb\u202ec\r\nd\x00\u200b"


def card(k, **more):
    return {"text": f"{k} A title", "sub": "Merge it?", "open": {"desk": "build", "key": k}, **more}


LIST = {"ok": True, "head": "2 need you", "page": "/desks", "sections": [
    {"title": "Build desk", "note": "2 need you", "rows": [card("w1"), card("w2", text="w2 日本語のタイトル 🎉 " * 5)]},
    {"title": "Parked", "note": "1", "fold": True, "rows": [{"text": "w3 Later", "open": {"desk": "build", "key": "w3"}}]}]}
CARD = {"ok": True, "head": "2 need you", "page": "/desks?link=build.w1", "sections": [
    {"rows": [{"text": "w1 A title", "style": "title"}, {"text": HOSTILE}, {"text": "x " * 300},
              {"text": "https://x.y/1", "open": {"url": "https://x.y/1"}}]},
    {"title": "Sessions", "rows": [{"text": "w1: plan", "open": {"session": "abc", "profile": "work"}}]}]}


class Text(unittest.TestCase):
    def test_clean_leaves_nothing_that_controls_the_terminal(self):
        self.assertEqual(clean(HOSTILE), "abc d")
        self.assertEqual(clean("\x1b[31mred\x1b[0m \x1b(B\tok"), "red     ok")

    def test_wrap_counts_cells(self):
        self.assertEqual(wrap("one two three", 7), ["one two", "three"])
        self.assertEqual(wrap("日本語日本", 5), ["日本", "語日", "本"])
        self.assertEqual(wrap("", 5), [""])


class Screen(unittest.TestCase):
    def setUp(self):
        self.did = []
        self.app = App({k: lambda *a, k=k: self.did.append((k, *a)) or f"{k} done" for k in ("url", "page", "session")})
        self.app.took(None, LIST, None, "")

    def draw(self, cols=80, rows=24):
        return [SGR.sub("", x) for x in self.app.draw(cols, rows)]

    def open(self):
        self.app.press("enter")
        self.app.took(("build", "w1"), LIST, CARD, "")

    def test_every_size_is_filled_and_never_passed(self):
        for reading in (False, True):
            for cols, rows in ((32, 22), (41, 21), (80, 24), (160, 50), (10, 4), (3, 1)):
                got = self.draw(cols, rows)
                self.assertEqual(len(got), rows, (cols, rows))
                for x in got:
                    self.assertLessEqual(cells(x), cols, x)
                    self.assertEqual(clean(x), x)
            self.open()
        self.assertNotIn("\x1b[2J", "".join(self.app.draw(80, 24)))

    def test_narrow_stacks_and_wide_stands_side_by_side(self):
        self.assertFalse(any("x x x" in x for x in self.draw()))
        self.open()
        self.assertFalse(any("Build desk" in x for x in self.draw()))
        wide = self.draw(160, 50)
        self.assertTrue(any("Build desk" in x for x in wide) and any("x x x" in x for x in wide))
        self.app.press("back")
        self.assertTrue(any("Build desk" in x for x in self.draw()))

    def test_wide_shows_the_selected_card_and_opening_it_does_not_lose_the_selection(self):
        self.draw(160, 50)
        self.assertEqual(self.app.open, ("build", "w1"))
        self.app.press("down")
        self.draw(160, 50)
        self.assertEqual(self.app.open, ("build", "w2"))
        self.app.took(None, {**LIST, "sections": [{"title": "New", "rows": [card("w0")]}, *LIST["sections"]]}, None, "")
        self.draw(160, 50)
        self.assertEqual(self.app.open, ("build", "w2"))

    def test_keys_open_folds_links_sessions_and_the_page(self):
        self.draw()
        for k in ("down", "down", "enter"):
            self.app.press(k)
        self.assertTrue(any("w3 Later" in x for x in self.draw()))
        self.app.press("next")
        self.assertEqual(self.app.open, ("build", "w1"))
        self.app.took(("build", "w1"), LIST, CARD, "")
        self.draw()
        self.app.press("browser")
        for _ in range(2):
            for _ in range(12):
                if self.app.right.target():
                    break
                self.app.press("down")
                self.draw()
            self.app.press("enter")
            self.draw()
            self.app.press("down")
            self.draw()
        self.assertEqual(self.did, [("page", "/desks?link=build.w1"), ("url", "https://x.y/1"), ("session", "abc", "work")])

    def test_a_lost_worker_shows_a_line_and_keeps_what_was_read(self):
        self.app.took(None, None, None, "no local daemon is running")
        got = self.draw()
        self.assertEqual(got[:2], ["2 need you", "No answer from the desks, trying again: no local daemon is running"])
        self.assertTrue(any("w1 A title" in x for x in got))
        self.app.took(None, LIST, None, "")
        self.assertNotIn("No answer", "".join(self.draw()))

    def test_a_card_left_is_shown_from_its_top(self):
        self.draw(80, 12)
        self.open()
        self.draw(80, 12)
        self.app.press("pgdn")
        self.draw(80, 12)
        self.assertGreater(self.app.right.top, 0)
        self.app.press("back")
        self.draw(160, 8)
        self.assertEqual(self.app.right.top, 0)

    def test_keys_in_one_read_are_told_apart(self):
        self.assertEqual(keys("\x1b[B\x1bOA\x1b[1;5Zjq\x03\r\x1b"), ["down", "up", "down", "enter", "back"])

    def test_a_card_scrolls_where_nothing_is_near(self):
        pane = Pane(3)
        pane.show(lines({"sections": [{"rows": [{"text": str(i)} for i in range(40)] + [{"text": "u", "open": {"url": "u"}}]}]}, 20), 10)
        pane.move(1)
        self.assertEqual((pane.top, pane.target()), (1, None))
        for _ in range(40):
            pane.move(1)
        self.assertEqual(pane.target(), {"url": "u"})


class Aoe(unittest.TestCase):
    def ran(self, code=0, out="", err=""):
        p = mock.patch.object(aoe.subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, err))
        self.addCleanup(p.stop)
        return p.start()

    def test_no_access_token_is_returned(self):
        self.ran(out="https://u:p@desk.example:8443/base/?token=SECRET&x=1#t\n")
        self.assertEqual(aoe.page_url("/desks?link=build.w1"), "https://desk.example:8443/base/desks?link=build.w1")
        for out in ("", "\n", "http://[\n", "file:///x\n"):
            self.ran(out=out)
            with self.assertRaises(aoe.Failed):
                aoe.page_url("/desks")
        self.ran(1, err="\x1b[31mError: no reply from http://h:1/api?token=SECRET now\nmore")
        with self.assertRaises(aoe.Failed) as e:
            aoe.view()
        self.assertEqual(str(e.exception), "no reply from http://h:1/api now")

    def test_a_look_never_starts_the_daemon(self):
        run = self.ran(out=json.dumps(LIST))
        self.assertEqual(aoe.view("build", "w1"), LIST)
        self.assertEqual(run.call_args.kwargs["env"]["AOE_NO_AUTOSTART"], "1")

    def test_only_web_addresses_reach_the_browser(self):
        seen = {k: v for k, v in os.environ.items() if k not in ("TMUX_PANE", "SSH_CONNECTION", "SSH_TTY")}
        with mock.patch.object(aoe.subprocess, "Popen") as popen, mock.patch.object(aoe.shutil, "which", return_value="/bin/x"), \
                mock.patch.object(aoe.sys, "platform", "linux"), mock.patch.dict(os.environ, {**seen, "DISPLAY": ":0"}, clear=True):
            for u in ("javascript:alert(1)", "file:///etc/passwd", "-a", "https://x.y/a b", "https://x.y\n"):
                aoe.browse(u)
            popen.assert_not_called()
            aoe.browse("https://x.y/a")
            self.assertEqual(popen.call_args.args[0][1], "https://x.y/a")

    def test_a_mac_over_ssh_shows_the_address_instead(self):
        with mock.patch.object(aoe.subprocess, "Popen") as popen, mock.patch.object(aoe.shutil, "which", return_value="/bin/x"), \
                mock.patch.object(aoe.sys, "platform", "darwin"), mock.patch.object(aoe, "run") as run, \
                mock.patch.dict(os.environ, {"TMUX_PANE": "%1", "SSH_CONNECTION": "from its start"}):
            run.return_value = "SSH_CONNECTION=10.0.0.1 22 10.0.0.2 22\n"
            self.assertIn("No browser here", aoe.browse("https://x.y/a"))
            popen.assert_not_called()
            run.return_value = "-SSH_CONNECTION\n"  # attached since on the Mac itself
            self.assertEqual(aoe.browse("https://x.y/a"), "Opened https://x.y/a")

    def test_a_session_opens_only_from_full_screen(self):
        with mock.patch.dict(os.environ, {"TMUX_PANE": "%1"}), mock.patch.object(aoe, "run") as run:
            run.side_effect = lambda *a: "0\n" if "display-message" in a else ""
            self.assertIn("Tab for full screen", aoe.attach("abcdef123456"))
            run.side_effect = lambda *a: "1\n" if "display-message" in a else "aoe_plan_abcdef12\naoe_other_99999999\n" if "list-sessions" in a else ""
            self.assertEqual(aoe.attach("abcdef123456", "work"), "")
            self.assertEqual([c.args for c in run.call_args_list[-2:]],
                             [("tmux", "set-window-option", "-t", "=aoe_plan_abcdef12:", "window-size", "latest"),
                              (os.environ.get("AOE_BIN") or "aoe", "-p", "work", "session", "attach", "abcdef123456")])


class Started(unittest.TestCase):
    def test_it_runs_nothing_from_the_folder_it_starts_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin, project = Path(tmp) / "plugin", Path(tmp) / "project"
            plugin.mkdir()
            build_plugin(plugin)
            for name in ("json.py", "desk_terminal/__init__.py", "desk_terminal/__main__.py"):
                (project / name).parent.mkdir(parents=True, exist_ok=True)
                (project / name).write_text("print('PLANTED')")
            for path in ("", "/x:", "."):  # an empty part is the current folder
                got = subprocess.run([plugin / ".aoe-build/bin/desk-terminal"], cwd=project, env={**os.environ, "PYTHONPATH": path},
                                     capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
                self.assertNotIn("PLANTED", got.stdout)
                self.assertIn("needs a terminal", got.stderr)

    def until(self, fd, want):
        out, end = b"", time.monotonic() + 20
        while want not in out:
            self.assertLess(time.monotonic(), end, out)
            if select.select([fd], [], [], 1)[0]:
                out += os.read(fd, 65536)
        return out

    def test_the_manifest_command_finds_the_built_program_and_its_rule_the_count(self):
        (agent,) = tomllib.loads((ROOT / "aoe-plugin.toml").read_text())["agent_integrations"]
        for folder in (".config/agent-of-empires", ".agent-of-empires"):  # Linux, and a Mac
            with self.subTest(folder), tempfile.TemporaryDirectory() as tmp:
                plugin = Path(tmp) / folder / "plugins" / "dev.njbrake.desks"
                plugin.mkdir(parents=True)
                build_plugin(plugin)
                fake = Path(tmp) / "aoe"
                fake.write_text(f"#!/bin/sh\ncat <<'E'\n{json.dumps(LIST)}\nE\n")
                fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
                pid, fd = pty.fork()
                if not pid:
                    os.execve("/bin/sh", ["sh", "-c", agent["command"]], {"HOME": tmp, "PATH": os.environ["PATH"], "AOE_BIN": str(fake),
                                                                        "LANG": "C.UTF-8"})
                termios.tcsetwinsize(fd, (24, 80))
                try:
                    out = self.until(fd, b"w1 A title")
                    os.killpg(pid, signal.SIGTERM)
                    self.until(fd, b"\x1b[?1049l")  # the terminal is given back
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
                    os.close(fd)
                first = SGR.sub("", out.decode().rsplit("\x1b[H", 1)[1]).split("\r\n")[0]
                self.assertRegex(first, agent["detection"]["pane"][0]["regex"])
        for text, want in (("1 needs you", True), ("12 need you", True), ("Nothing needs you", False), ("  3 need you", False)):
            self.assertEqual(bool(re.search(agent["detection"]["pane"][0]["regex"], text)), want, text)


if __name__ == "__main__":
    unittest.main()
