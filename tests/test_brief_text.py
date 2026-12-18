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
AT = (20, {
    ("build", False): "4babb4df12f24e980aee7d1bcf5d79480f321a337c1d21aafe711c5ddba221ab",
    ("build", True): "d9e9dff3a27ed0192959a984f83f18c6ce79ce37c93789a090b7ac4bc5f70ace",
    ("review", False): "a478bd0fd001481a92484cb22aff90c117617c432bec4c291032f25b2b83ee4b",
    ("review", True): "da836665798f6dcd5155f9a2d4a059b912e7aa71ddbefe4912575f4bfc5de9bb",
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
