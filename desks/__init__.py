"""The desks this plugin holds. Each is a module under desks/ whose DESK declares it on desk_core
(docs/framework.md); the core loads the ones that are on by name."""
import importlib

__version__ = "0.15.0"  # x-release-please-version
NAMES = ("build", "review")  # in the order the page lists them


def load(name):
    return importlib.import_module(f"desks.{name}").DESK


def registry():
    return {n: load(n) for n in NAMES}
