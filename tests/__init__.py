import os
import tempfile

# no test may reach the real aoe: the orchestrator's create runs this instead, and session
# artifact folders go to a scratch folder (the worker subprocesses inherit both)
os.environ["AOE_BIN"] = "/usr/bin/false"
os.environ["DESK_AOE_DIR"] = tempfile.mkdtemp(prefix="desk-aoe-")
# nor the host's real plugin data: a desk imports its old plugin's folder from there on its first
# start, so a machine with those plugins installed would import the maintainer's own desks
os.environ["DESK_LEGACY_DIR"] = tempfile.mkdtemp(prefix="desk-legacy-")
# test machines have small disks: no disk floor, except in the tests of the floor itself
os.environ["DESK_DISK_FLOOR_GB"] = "0"
# a whole-repo discovery imports desk_core (a package) before this file: the floor it read then
# goes too
from desk_core import config as _config, orchestrator as _orchestrator, worker as _worker  # noqa: E402

for _m in (_config, _orchestrator, _worker):
    _m.DISK_FLOOR_GB = 0.0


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
