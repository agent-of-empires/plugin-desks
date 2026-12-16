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
AT = (12, {
    ("build", False): "9581344e1b5fb8371716b3e48298e696a8dff91bdc4c55afd4350ba13753693c",
    ("build", True): "7017a553e013e82e102b27c7c60417dfda5732cc2b71a2f0e84aac1edd2b96c3",
    ("review", False): "daf7f0b279ccb0f25c8c37f569da840c806ef13193471cdc858e5f7a5395eb54",
    ("review", True): "b366c49b078cb34b58c71a07c18c0118bc4456dd2f8b3f92407f00adffd85a83",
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
