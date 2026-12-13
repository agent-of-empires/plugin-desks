"""The review desk's worker and commands as its tests use them: a ReviewWorker on the Review
desk's declaration, and commands.run with the review desk's own helpers beside the core's."""
from desk_core import commands as _core
from desks.review import DESK
from desks.review import commands as _own
from desks.review.worker import ReviewWorker


class Worker(ReviewWorker):
    def __init__(self, *a, **kw):
        super().__init__(DESK, *a, **kw)


class _Commands:
    """desk_core.commands with desks/review/commands.py's names on top."""

    def __getattr__(self, name):
        return getattr(_own, name) if hasattr(_own, name) else getattr(_core, name)

    @staticmethod
    def run(w, name, params):
        return _core.run(w, name, params)


commands = _Commands()


def brief_text(cfg, memory):
    """The Review orchestrator's brief (desk_core.orchestrator.brief_text on the Review desk)."""
    from desk_core.orchestrator import brief_text as core
    return core(cfg, DESK, memory)
