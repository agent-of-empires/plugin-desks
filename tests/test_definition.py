"""definition.json: both forms read back, a full one carries every Desk field, and one that is no definition is
refused in words with the file left as it is."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from desk_core import convert, definition
from desk_core.definition import Bad
from desks import registry
from desks.review import convert as review_convert

DESKS = registry()


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_a_starter_holds_the_choice_only_and_its_words_come_from_the_plugin(self):
        definition.save(self.root, "build", definition.starter("build", False))
        desk, saved = definition.load(self.root, "build", DESKS)
        self.assertIs(desk, DESKS["build"])
        self.assertEqual(saved, {"version": 1, "starter": "build", "enabled": False})

    def test_each_starter_round_trips_through_the_full_form(self):
        for did, desk in DESKS.items():
            with self.subTest(did):
                definition.save(self.root, did, definition.full(desk, True, DESKS))
                read, saved = definition.load(self.root, did, DESKS)
                self.assertIsNot(read, desk)
                self.assertEqual(read, desk)  # every field, the conversion among them
                self.assertEqual((saved["version"], saved["enabled"], saved["convert"]), (1, True, did))
        self.assertIs(definition.load(self.root, "build", DESKS)[0].convert, convert.store)
        self.assertIs(definition.load(self.root, "review", DESKS)[0].convert, review_convert.store)

    def test_a_desk_that_is_no_starter_loads_with_the_shared_prefix_and_no_conversion(self):
        release = {**definition.full(DESKS["build"], True, DESKS), "id": "release", "prefix": "desk", "convert": None}
        definition.save(self.root, "release", release)
        desk, _ = definition.load(self.root, "release", DESKS)
        self.assertEqual((desk.id, desk.prefix, desk.convert), ("release", "desk", None))

    def test_none_is_no_definition_and_a_damaged_file_stays_as_it_is(self):
        self.assertIsNone(definition.load(self.root, "build", DESKS))
        p = definition.path(self.root, "build")
        p.parent.mkdir()
        for body in (b"", b'{"version": 1, "star', b"\xff\xfe", b"[" * 100_000):
            p.write_bytes(body)
            with self.assertRaisesRegex(Bad, "can't be read"):
                definition.load(self.root, "build", DESKS)
            self.assertEqual(p.read_bytes(), body)

    def test_a_write_that_fails_leaves_the_file_before_it(self):
        definition.save(self.root, "build", definition.starter("build", True))
        p = definition.path(self.root, "build")
        before = p.read_bytes()
        with mock.patch("os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            definition.save(self.root, "build", definition.starter("build", False))
        self.assertEqual((p.read_bytes(), [x.name for x in p.parent.iterdir()]), (before, ["definition.json"]))
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)


class Refused(unittest.TestCase):
    def bad(self, d, did="build"):
        with self.assertRaises(Bad) as e:
            definition.desk_of(d, did, DESKS)
        return str(e.exception)

    def test_what_is_no_starter_definition(self):
        good = definition.starter("build", True)
        for change, says in (({"version": 2}, '"version" is 2, and this version of the plugin reads 1'),
                             ({"version": True}, '"version" is true'), ({"enabled": "yes"}, '"enabled" is "yes"'),
                             ({"starter": "review"}, '"starter" is "review", not the starter of the folder build'),
                             ({"title": "Mine"}, 'an unknown field "title"')):
            self.assertIn(says, self.bad({**good, **change}))
        self.assertIn('no field "enabled"', self.bad({"version": 1, "starter": "build"}))
        self.assertIn("not the starter of the folder release", self.bad(definition.starter("release", True), "release"))
        self.assertIn("not an object", self.bad([good]))

    def test_what_is_no_full_definition(self):
        good = definition.full(DESKS["build"], True, DESKS)
        self.assertEqual(definition.desk_of(good, "build", DESKS), DESKS["build"])

        def change(where, value):
            d = copy.deepcopy(good)
            at = d
            for k in where[:-1]:
                at = at[k]
            at[where[-1]] = value
            return d
        for where, value, says in (
                (["id"], "other", '"id" is "other", in the folder build'), (["prefix"], "desk", 'not "build"'),
                (["title"], "x" * 41, "41 characters, more than 40"), (["title"], "a\nb", "not one line"),
                (["orchTitle"], "--yes", "not one line"), (["group"], " ", "not a text"),
                (["icon"], "Hammer!", "a lucide icon's name"), (["issuesUrl"], "javascript:x", "an https link"),
                (["itemPrefix"], "ww", "one lower case letter"), (["convert"], "eval", '"convert" is "eval", not "build", "review" or null'),
                (["convert"], ["build"], '"convert" is ["build"]'), (["rules"], "x" * 12001, "more than 12000"),
                (["setup"], "Questions only.", 'no line "---"'), (["stages"], [], "not a list of 1 to 12"),
                (["stages", 1, "id"], "working", '"stages" has "working" twice'), (["stages", 0, "group"], "later", 'not "waiting" or "queued"'), (["stages", 0], "idea", '"stages[0]" is "idea", not an object'),
                (["roles", 0, "name"], "spy", 'not "work" or "review"'), (["roles", 1, "name"], "work", '"roles" has "work" twice'),
                (["roles", 0, "files", 0, "name"], "../x", "a lower case file name"),
                (["roles", 0, "files", 0, "urgent"], 1, "not true or false"),
                (["roles", 0, "brief"], "x" * 8001, "more than 8000"),
                (["roles", 0, "brief"], "Send {", '"roles[0].brief"'), (["roles", 0, "brief"], "Read {secret}", "has {secret}"),
                (["roles", 0, "brief"], "{title.__class__}", "has {title.__class__}"),
                (["roles", 0, "brief"], "{title:>999999999}", "has {title}"),
                (["roles", 0, "branch"], "x/{repo}", "it fills {key}, {slug}")):
            with self.subTest(where=where, value=str(value)[:30]):
                self.assertIn(says, self.bad(change(where, value)))
        for k in definition.FULL:
            if k != "version":
                self.assertIn(f'no field "{k}"', self.bad({n: v for n, v in good.items() if n != k}))
        self.assertIn("a reserved name", self.bad({**good, "id": "removed"}, "removed"))
        self.assertIn("a reserved name", self.bad({**good, "id": "orchestrator"}, "orchestrator"))  # the shared orchestrator folder


if __name__ == "__main__":
    unittest.main()
