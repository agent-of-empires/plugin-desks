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

# Every card needs its item's context ("about", "origin"): a test that is not about that guard
# writes its cards with this one, filling only what it did not send. A test of the guard sends
# "bare": True and gets the command as the orchestrator would send it.
from desk_core import commands as _commands  # noqa: E402

CONTEXT = {"about": "A change the maintainer asked for, built in a session.", "origin": "Your New work"}
_run = _commands.run


def _with_context(w, name, params, *a, **kw):
    if name.endswith(".card.put") and isinstance(params, dict):
        params = dict(params)
        bare = params.pop("bare", False)
        if not bare and ("kind" in params or "draft" in params or "body" in params):
            # the Review desk fills the origin of a PR, issue or merge card itself
            review = name.startswith("review.") and params.get("kind") in (None, "pr", "issue", "stale", "merge")
            for k, v in CONTEXT.items():
                if k not in params and not (k == "origin" and review):
                    params[k] = v
    return _run(w, name, params, *a, **kw)


_commands.run = _with_context
