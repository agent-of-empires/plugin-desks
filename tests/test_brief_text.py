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
AT = (19, {
    ("build", False): "7d35811e0d8d1533f445b18e2b065ac3d6791d7a9a9ff332474d8d3fe7af421f",
    ("build", True): "12bfb44e81f7d4c61699b4f094290bf48f75d60f3cc1b55ba370c006096a6f1c",
    ("review", False): "717d013d7576227027271dc467f60dba4ca39e09197166e7deb5ef3fbd26d93d",
    ("review", True): "069a09c7fcd251871870a97a19a73b43b2cdf5aac9719781c119d1ccadd64e91",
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
