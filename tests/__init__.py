import atexit
import os
import shutil
import tempfile
import unittest
from pathlib import Path

# No test may reach the installed aoe or what it keeps, also not from a process it starts: these run in a scratch
# folder. All of them, since aoe looks in XDG_CONFIG_HOME before HOME. A test that needs the real home asks for REAL_HOME.
REAL_HOME = os.environ.get("HOME", "")
SCRATCH = Path(tempfile.mkdtemp(prefix="desks-tests-"))
atexit.register(shutil.rmtree, SCRATCH, ignore_errors=True)
for _name, _dir in (("HOME", "home"), ("XDG_CONFIG_HOME", "home/.config"), ("XDG_DATA_HOME", "home/.local/share"),
                    ("XDG_STATE_HOME", "home/.local/state"), ("XDG_CACHE_HOME", "home/.cache"), ("TMUX_TMPDIR", "tmux"),
                    ("DESK_AOE_DIR", "aoe")):
    (SCRATCH / _dir).mkdir(parents=True, exist_ok=True)
    os.environ[_name] = str(SCRATCH / _dir)
for _name in ("TMUX", "TMUX_PANE", "CLAUDE_CONFIG_DIR"):  # these lead back to the real ones
    os.environ.pop(_name, None)
os.environ["AOE_BIN"] = "/usr/bin/false"
# what calls `aoe` by its name all the same gets this one, and the test fails
CALLS = SCRATCH / "aoe-calls"
_aoe = SCRATCH / "bin" / "aoe"
_aoe.parent.mkdir()
_aoe.write_text(f"""#!/bin/sh
echo "${{DESKS_TEST:-a test}} ran: aoe $*" >> '{CALLS}'
echo "no test may run aoe from PATH" >&2
exit 97
""")
_aoe.chmod(0o755)
os.environ["PATH"] = f"{_aoe.parent}{os.pathsep}{os.environ.get('PATH', os.defpath)}"


def _no_aoe():
    if CALLS.exists():
        said = CALLS.read_text()
        CALLS.unlink()
        raise AssertionError(f"aoe was run from PATH, not through AOE_BIN:\n{said}")


_run = unittest.TestCase.run


def _watched(self, result=None):
    os.environ["DESKS_TEST"] = self.id()
    self.addCleanup(_no_aoe)
    return _run(self, result)


unittest.TestCase.run = _watched
# test machines have small disks: no disk floor, except in the tests of the floor itself
os.environ["DESK_DISK_FLOOR_GB"] = "0"
os.environ["DESK_SANDBOX_DISK_FLOOR_GB"] = "0"  # and no test asks a container runtime
# a whole-repo discovery imports desk_core (a package) before this file: the floor it read then
# goes too
from desk_core import config as _config, orchestrator as _orchestrator, worker as _worker  # noqa: E402

for _m in (_config, _orchestrator, _worker):
    _m.DISK_FLOOR_GB = 0.0
_config.SANDBOX_DISK_FLOOR_GB = _orchestrator.SANDBOX_DISK_FLOOR_GB = 0.0


# a fresh desk in a test is set up unless the test clears its instructions
from desk_core import store as _store  # noqa: E402

_load = _store.Store.load


def _set_up(self):
    fresh = not self.path.exists()
    d = _load(self)
    if fresh:
        d["instructions"] = "Test desk rules.\n- Keep at most 3 work sessions at a time."
    return d


_store.Store.load = _set_up
