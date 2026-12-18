"""The command form the orchestrator is shown, run by a real shell: what the plugin gets is the JSON as it was
written, whatever quotes it holds."""
import json
import re
import shutil
import subprocess
from pathlib import Path

from desk_core import changes
from desk_core.orchestrator import brief_text, fill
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
            yield fill(next(t for v, t, _ in changes.CHANGES if v == 11), cfg, desk), cfg, desk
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

    def test_no_quoted_json_is_shown_to_fill_in(self):
        for text, *_ in self.shown():
            self.assertNotIn("--params '<json>'", text)
