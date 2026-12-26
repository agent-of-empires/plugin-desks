"""The command form the orchestrator is shown, run by a real shell: what the plugin gets is the JSON as it was
written, whatever quotes it holds."""
import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import mock

from desk_core import worker
from desk_core.orchestrator import brief_text, cli, command
from desk_core.worker import Worker
from tests.base import Case
from tests.live import BUILD, REVIEW

AOE = """aoe() { while [ "$1" != --params ]; do shift; done; printf '%s' "$2"; }\n"""
FORM = re.compile(r"^\{ aoe .*<<'JSON'\n(.*)\nJSON$", re.M)
HARD = {"body": "It's `x`, $HOME, \"q\", a \\ and 'two'\nJSON lines", "buttons": ["Done", "Can't do it"]}


class Form(Case):
    def shown(self):
        for desk in (BUILD, REVIEW):
            for rules in ("Rules.", ""):
                cfg = {**self.w.cfg, "desk_instructions": rules}
                yield brief_text(cfg, desk, ""), cfg, desk
        yield (Path(__file__).parent.parent / "docs/guide.md").read_text(), cfg, desk

    def test_every_shown_command_runs_as_written_and_holds_any_text(self):
        shells = [s for s in ("sh", "dash", "bash", "zsh") if shutil.which(s)]
        for text, *_ in self.shown():
            (m,) = FORM.finditer(text)
            self.assertIn("'", m.group(1))  # its own example has the apostrophe that broke the old form
            for written in (m.group(1), json.dumps(HARD)):
                for shell in shells:
                    script = AOE + m.group(0).replace(m.group(1), written)
                    out = subprocess.run([shell, "-c", script], capture_output=True, text=True, timeout=10)
                    self.assertEqual((out.returncode, json.loads(out.stdout)), (0, json.loads(written)), (shell, out.stderr))

    def test_no_shown_command_may_start_a_daemon(self):
        for text, cfg, desk in self.shown():
            shown = [*re.findall(r"aoe (?:-p \S+ )?plugin call .*?--params", text), command(cfg, desk, "events")]
            self.assertGreater(len(shown), 1)
            for line in shown:
                self.assertEqual(line.count("--no-autostart"), 1, line)

    def test_the_desks_own_aoe_calls_never_start_a_daemon(self):
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(worker.subprocess, "run", return_value=done) as run:
            Worker.run_aoe(self.w, ["-p", "work", "session", "show", "S1"])
        self.assertEqual(run.call_args.args[0][1:], ["--no-autostart", "-p", "work", "session", "show", "S1"])
        self.assertEqual(cli({"aoe": "/bin/aoe", "profile": "work"}), ["/bin/aoe", "--no-autostart", "-p", "work"])

    def test_the_suggested_start_never_starts_a_daemon(self):
        self.assertEqual(self.w.suggest_add("/p", "T")["aoe add"].split()[:3], ["aoe", "add", "--no-autostart"])
        self.w.cfg["profile"] = "work"
        self.assertEqual(self.w.suggest_add("/p", "T")["aoe add"].split()[:5], ["aoe", "-p", "work", "add", "--no-autostart"])

    def test_no_quoted_json_is_shown_to_fill_in(self):
        for text, *_ in self.shown():
            self.assertNotIn("--params '<json>'", text)
