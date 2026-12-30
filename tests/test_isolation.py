"""No test reaches the installed aoe or what it keeps (tests/__init__.py)."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests import SCRATCH

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "TMUX_TMPDIR")


class Isolation(unittest.TestCase):
    def test_a_run_leaves_the_folders_it_was_started_with_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            own = {name: str(Path(tmp) / name) for name in FOLDERS}
            for folder in (*own.values(), f"{tmp}/bin"):
                os.mkdir(folder)
            installed = Path(tmp) / "bin" / "aoe"  # it makes its folder on any call
            installed.write_text('#!/bin/sh\nmkdir -p "$XDG_CONFIG_HOME/agent-of-empires"\n')
            installed.chmod(0o755)
            env = {**{k: v for k, v in os.environ.items() if k != "AOE_BIN"}, **own, "PATH": f"{tmp}/bin:{os.environ['PATH']}"}
            before = sorted(Path(tmp).rglob("*"))
            # by name, and as CI finds them; these tests read an orchestrator's pane and history
            for how in (["tests.test_robust"], ["discover", "-s", "tests", "-p", "test_robust.py"]):
                with self.subTest(how):
                    ran = subprocess.run([sys.executable, "-m", "unittest", *how], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
                    self.assertEqual(ran.returncode, 0, ran.stderr[-2000:])
                    self.assertEqual(sorted(Path(tmp).rglob("*")), before)

    def test_every_folder_is_the_scratch_one(self):
        for name in FOLDERS:
            self.assertTrue(Path(os.environ[name]).is_relative_to(SCRATCH), name)

    def test_one_that_runs_aoe_from_the_path_fails_and_is_named(self):
        class Stray(unittest.TestCase):
            def test_it(self):
                subprocess.run(["aoe", "list"], capture_output=True)
        result = unittest.TestResult()
        Stray("test_it").run(result)
        ((_, said),) = result.failures
        self.assertRegex(said, r"Stray\.test_it ran: aoe list")
