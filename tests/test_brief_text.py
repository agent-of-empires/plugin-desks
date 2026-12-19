"""The orchestrators' briefs, word for word as at a brief version. A running orchestrator hears of a change
only through a desk_core/changes.py entry, so a brief that reads differently needs a new version; then take
the new digests from this test's message."""
import hashlib
import unittest

from desk_core import changes, definition
from desk_core.orchestrator import brief_text
from desks import registry
from tests.helpers import cfg

# sha256 of the brief, {(desk, with instructions)}
AT = (30, {
    ("build", False): "57abc40ee1ebec2e8704e2853b6e4a8587045e5e9d61726b043df479d61966cd",
    ("build", True): "ca7695d7b41cd36f33504e5893de05d51c2122eb65aef211478b14e3dbfb504c",
    ("review", False): "2fd64fc524973bdcd1457d7b6b68550f379f7ccf3be191effe3a67fe2710f422",
    ("review", True): "7f21b19ddbf97f1e186e6074e10b1f1c5e0178972a8c8f46b1c3df50bdcac15d",
})


def digests(desks):
    return {(d.id, done): hashlib.sha256(brief_text(cfg(desk_instructions="Rules." if done else "", profile="work"), d,
                                                    "A note.").encode()).hexdigest()
            for d in desks.values() for done in (False, True)}


class BriefText(unittest.TestCase):
    def test_both_briefs_read_as_they_did(self):
        self.assertEqual((changes.VERSION, digests(registry())), AT)

    def test_a_desk_read_from_either_form_of_definition_has_the_same_brief(self):
        desks = registry()
        for form in (definition.starter, lambda did, on: definition.full(desks[did], on, desks)):
            read = {did: definition.desk_of(form(did, True), did, desks) for did in desks}
            self.assertEqual(digests(read), AT[1])


if __name__ == "__main__":
    unittest.main()
