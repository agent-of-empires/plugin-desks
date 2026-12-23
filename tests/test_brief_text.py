"""The orchestrators' briefs, word for word as at a brief version. A running orchestrator hears of a change
only through a desk_core/changes.py entry, so a brief that reads differently needs a new version; then take
the new digests from this test's message."""
import hashlib
import re
import unittest

from desk_core import changes, definition
from desk_core.orchestrator import ONCE, brief_text
from desks import registry
from tests.helpers import cfg

# sha256 of the brief, {(desk, with instructions)}
AT = (43, {
    ("build", False): "039288e8869c4f0c0bb1481036a50cfdd34232a8623eda8a536807a523036cc5",
    ("build", True): "8bee034f565aaf52490ae90b077f0c658a4727097a1563615407bc5cb4d6c689",
    ("review", False): "841b900f24613a86cc95a891d39bf06330bcdc63e16c744a93a74dcee6167d64",
    ("review", True): "fc7fae4a2c80047ff042caa1830e9e0bcd258c6041012e0e58d2204469332934",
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
        new = [*ONCE, "loose_prs", "unread", "not_asked_again", "otherPrs", "settled", "due", "waits"]
        self.assertEqual([x for x in new if not re.search(rf"\b{re.escape(x)}\b", told)], [])

    def test_a_desk_read_from_either_form_of_definition_has_the_same_brief(self):
        desks = registry()
        for form in (definition.starter, lambda did, on: definition.full(desks[did], on, desks)):
            read = {did: definition.desk_of(form(did, True), did, desks) for did in desks}
            self.assertEqual(digests(read), AT[1])


if __name__ == "__main__":
    unittest.main()
