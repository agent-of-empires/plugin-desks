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
AT = (37, {
    ("build", False): "039288e8869c4f0c0bb1481036a50cfdd34232a8623eda8a536807a523036cc5",
    ("build", True): "cd18f2b1f885e884389a3e066dc11ffab9c5062510c56874695ce6eba491353e",
    ("review", False): "841b900f24613a86cc95a891d39bf06330bcdc63e16c744a93a74dcee6167d64",
    ("review", True): "859133ff88dacfd2d7c0c2d96a483d578ce0fa34d5a28e92e91f279401e16b9f",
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
