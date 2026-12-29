"""The baseline ratchet for the TUI UX fitness functions.

A check records only violations outside the baseline; the baseline holds the ones known when each check
landed, and can only shrink. Regenerate it only on purpose, naming the violations a PR retires:

    python3 -m tests.tuiux.baseline --update
"""
import json
import os
import sys
from pathlib import Path

PATH = Path(__file__).with_name("baseline.json")
FOUND = {}


def load():
    return json.loads(PATH.read_text()) if PATH.is_file() else {}


def check(case, ff, found):
    """Ratchet: no violation outside tests/tuiux/baseline.json for this FF."""
    found = list(dict.fromkeys(found))
    if os.environ.get("TUIUX_UPDATE"):
        FOUND.setdefault(ff, set()).update(found)
        return
    known = set(load().get(ff, {}).get("known", []))
    new = [v for v in found if v not in known]
    print(f"\n{ff}: {len(set(found) & known)} known, {len(new)} new")
    if new:
        anchor = ff.lower().replace(" ", "-")
        case.fail(f"{ff}: {len(new)} new violation(s) outside the baseline:\n  " + "\n  ".join(new) +
                  f"\nSee docs/tui-ux.md#{anchor}. Fix the cause, or update the baseline on purpose with "
                  "`python3 -m tests.tuiux.baseline --update` and name what it retires in the PR.")


def _write():
    data = {ff: {"known": sorted(v)} for ff, v in sorted(FOUND.items())}
    PATH.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    if "--update" in sys.argv:
        os.environ["TUIUX_UPDATE"] = "1"
        import unittest
        import tests.tuiux.baseline as ratchet  # the same module object the checks imported
        names = ["tests.test_tuiux_keys", "tests.test_tuiux_layout", "tests.test_tuiux_state"]
        result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames(names))
        ratchet._write()
        sys.exit(0 if result.wasSuccessful() else 1)
    print(__doc__)
