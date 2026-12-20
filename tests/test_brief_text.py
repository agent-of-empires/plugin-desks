"""The orchestrators' briefs, word for word as at a brief version. A running orchestrator hears of a change
only through a desk_core/changes.py entry, so a brief that reads differently needs a new version; then take
the new digests from this test's message."""
import hashlib
import re
import unittest

from desk_core import changes, definition, fields
from desk_core.orchestrator import ONCE, brief_text
from desks import registry
from tests.helpers import cfg

# sha256 of the brief, {(desk, with instructions)}
AT = (35, {
    ("build", False): "3c90eaed241e3c82758b80976dd2034ec95baa3bb47840adc456b45baffe34d5",
    ("build", True): "0c9e7de3ecb8c07d2e1fe6a439d22120c63dc9746a29409c1fa49a9c64684e2c",
    ("review", False): "549fd72b548e987eea02e6d748442d484d4381fbe037830c35e38b7548ea3d0d",
    ("review", True): "3b37edc8c1023e0146d4b215ef919f0418d23b1c6fd7631bdcc6ccee9ca44cc7",
})


def digests(desks):
    return {(d.id, done): hashlib.sha256(brief_text(cfg(desk_instructions="Rules." if done else "", profile="work"), d,
                                                    "A note.").encode()).hexdigest()
            for d in desks.values() for done in (False, True)}


class BriefText(unittest.TestCase):
    def test_both_briefs_read_as_they_did(self):
        self.assertEqual((changes.VERSION, digests(registry())), AT)

    def test_one_briefed_by_0_6_0_hears_of_every_command_and_event_since(self):
        told = " ".join(c["text"] for c in changes.since(25, "build"))
        new = [*ONCE, "contradictions", "loose_prs", "unread", "not_asked_again", *fields.COMMANDS["approval.put"],
               "approval.put", "otherPrs", "settled", "due", "waits"]
        self.assertEqual([x for x in new if not re.search(rf"\b{re.escape(x)}\b", told)], [])

    def test_a_desk_read_from_either_form_of_definition_has_the_same_brief(self):
        desks = registry()
        for form in (definition.starter, lambda did, on: definition.full(desks[did], on, desks)):
            read = {did: definition.desk_of(form(did, True), did, desks) for did in desks}
            self.assertEqual(digests(read), AT[1])


if __name__ == "__main__":
    unittest.main()
