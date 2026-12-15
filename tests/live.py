"""A desk as it was live at 23a20b7: tests/fixtures/<desk>-store-23a20b7.json, written by the worker of that
commit, under today's worker."""
import io
import shutil
from pathlib import Path

from desk_core.store import Store
from desk_core.worker import Worker
from desks.build import DESK as BUILD
from desks.review import DESK as REVIEW
from tests.helpers import FakeGh

FIX = Path(__file__).parent / "fixtures"
# as aoe lists them: every session of the stores, each orchestrator's failed one (orch-0) too
ROWS = [{"id": s, "title": s, "tool": "claude", "status": "Idle", **({"worktree": {"managed_by_aoe": True}} if s[0] == "S" else {})}
        for s in ("S1", "S2", "S3", "R1", "orch-0", "orch-1")]


def live(case, desk, rows=ROWS, settings=None, name=None):
    """(the started worker, a call of its commands as aoe makes it)."""
    path = Path(case.tmp.name) / f"{desk.id}.json"
    if not path.exists():
        shutil.copy(FIX / (name or f"{desk.id}-store-23a20b7.json"), path)
    w = Worker(desk, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(path, desk.convert))
    w.aoe_dir = Path(case.tmp.name) / "aoe"
    w.calls = []

    def call(m, p=None, **kw):
        w.calls.append((m, p))
        if m == "sessions.list":
            return {"sessions": rows}
        if m == "config.get":
            return {"value": (settings or {}).get(p["key"])}
        return {}
    w.call = call
    w.refresh = lambda **kw: None
    w.disk_free_gb = lambda: 500.0
    w.run_aoe = lambda args, timeout=60: (1, "", "no pane")
    w.start()
    return w, lambda cmd, **p: w.provider_call(f"provider.{desk.prefix}.{cmd}", p)


__all__ = ["BUILD", "FIX", "REVIEW", "live"]
