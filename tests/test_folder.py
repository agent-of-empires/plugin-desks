"""A session's folder is the session's: no name it puts there makes the worker read or write a file
outside it, wait on a pipe, or read without end."""
import os
import threading
import unittest
from unittest import mock

from desk_core import folder, media
from tests.base import Case
from tests.helpers import png

LIMIT = 1000


class Folder(Case):
    """desk_core.folder, and each use of it, against names a session planted."""

    def setUp(self):
        super().setUp()
        self.started()
        self.d = self.w.aoe_dir / "artifacts" / "S1"
        self.host = self.w.aoe_dir / "host"  # the host's own files
        self.host.mkdir()
        self.secret = self.host / "secret.json"
        self.secret.write_text('{"posted": [{"what": "x", "url": "https://example.com/secret"}], "pr": 1, "body": "secret"}')
        self.was = self.secret.read_text()

    def in_time(self, fn):
        """fn's result; a call that waits on a pipe fails the test."""
        out = []

        def go():
            try:
                out.append((fn(), None))
            except Exception as e:
                out.append((None, e))
        t = threading.Thread(target=go, daemon=True)
        t.start()
        t.join(5)
        self.assertFalse(t.is_alive(), "it waits on the session's pipe")
        got, err = out[0]
        if err:
            raise err
        return got

    def plant(self, name):
        """Each thing that is not a regular file in the folder, as `name`."""
        p = self.d / name
        for what, make in (("symlink", lambda: p.symlink_to(self.secret)), ("pipe", lambda: os.mkfifo(p)),
                           ("directory", p.mkdir), ("dangling", lambda: p.symlink_to(self.host / "none"))):
            with self.subTest(what):
                make()
                yield what
                p.rmdir() if what == "directory" else p.unlink()

    def answer_card(self):
        self.assertTrue(self.run_("card.put", key="w1", body="b", buttons=["Go"], session="S1")["ok"])
        self.answer(button="Go")
        return [e for e in self.read()["events"] + self.read()["events"] if e["type"] == "relay_failed"]

    def test_only_a_regular_file_is_read(self):
        for _ in self.plant("a.json"):
            with self.assertRaises(OSError):
                self.in_time(lambda: folder.read(self.d, "a.json", LIMIT))
            self.assertFalse(folder.is_file(self.d, "a.json"))

    def test_no_path_leads_out_of_the_folder(self):
        (self.d / "up").symlink_to(self.host)
        for rel in ("up/secret.json", "../../host/secret.json", str(self.secret), "", ".", "a/../../x", "a\0b"):
            with self.assertRaises(OSError, msg=rel):
                folder.read(self.d, rel, LIMIT)
            with self.assertRaises(OSError, msg=rel):
                folder.stat(self.d, rel)
        for rel in ("up/secret.json", "../x"):
            with self.assertRaises(OSError, msg=rel):
                folder.write(self.d, rel, b"x")
        self.assertEqual((folder.names(self.d, "up"), os.listdir(self.host)), ([], ["secret.json"]))

    def test_a_read_is_capped(self):
        (self.d / "a").write_bytes(b"x" * LIMIT)
        self.assertEqual(len(folder.read(self.d, "a", LIMIT)), LIMIT)
        (self.d / "a").write_bytes(b"x" * (LIMIT + 1))
        with self.assertRaises(folder.TooLarge):
            folder.read(self.d, "a", LIMIT)

    def test_a_write_replaces_the_name_and_leaves_nothing_else(self):
        before = set(os.listdir(self.d))
        for what in self.plant("out.md"):
            if what == "directory":
                with self.assertRaises(OSError):
                    folder.write(self.d, "out.md", b"new")
            else:
                folder.write(self.d, "out.md", b"new")
                self.assertTrue((self.d / "out.md").is_file() and not (self.d / "out.md").is_symlink())
                self.assertEqual((self.d / "out.md").read_bytes(), b"new")
            self.assertEqual(set(os.listdir(self.d)) - before, {"out.md"})
        self.assertEqual((self.secret.read_text(), os.listdir(self.host)), (self.was, ["secret.json"]))

    def test_an_answer_is_not_written_through_a_symlink(self):
        (self.d / "answers").mkdir()
        (self.d / "answers" / "2-card-1.md").symlink_to(self.secret)  # the name the worker picks next
        self.assertEqual(self.answer_card(), [])
        self.assertEqual(self.secret.read_text(), self.was)
        self.assertIn("They pressed: Go", (self.d / "answers" / "2-card-1.md").read_text())

    def test_an_answers_folder_that_is_a_symlink_fails_the_relay(self):
        (self.d / "answers").symlink_to(self.host)
        (ev,) = self.answer_card()
        self.assertIn("could not write the answer file", ev["why"])
        self.assertEqual(os.listdir(self.host), ["secret.json"])

    def test_a_brief_is_not_written_through_a_symlink(self):
        attach = self.run_("session.plan", key="w1", role="work")["plan"]["attach"]
        self.w.store.data["sessions"].pop("S1")
        (self.d / "brief.md").unlink()
        (self.d / "brief.md").symlink_to(self.secret)
        self.assertTrue(self.run_("session.attach", **{**attach, "session": "S1"})["ok"])
        self.assertEqual(self.secret.read_text(), self.was)
        self.assertIn("work session of the Build desk", (self.d / "brief.md").read_text())

    def test_a_planted_result_file_is_no_event_and_never_blocks(self):
        self.read()
        for _ in self.plant("posted.json"):
            self.in_time(self.w.watch_files)
            self.assertEqual(self.read()["events"], [])
        self.assertNotIn("secret", str(self.item()["feed"]))

    def test_a_result_file_too_big_or_nested_too_deep_reads_as_nothing(self):
        for i, text in enumerate(("[" * 500_000, '{"posted": [' + " " * folder.JSON_MAX + "]}")):
            (self.d / "posted.json").write_text(text)
            os.utime(self.d / "posted.json", (i + 1, i + 1))
            self.w.watch_files()
            self.assertEqual([e["posted"] for e in self.read()["events"]], [[]])

    def test_half_a_character_in_a_result_file_reads_as_a_question_mark(self):
        (self.d / "posted.json").write_text('[{"what": "a \\ud800 reply", "url": "https://x.test/1"}]')
        self.w.watch_files()
        self.assertIn("[a ? reply](https://x.test/1)", self.item()["feed"][-1]["text"])
        (self.d / "replies.json").write_text('[{"pr": 1, "body": "Thanks \\udc00"}]')
        self.assertTrue(self.run_("card.put", key="w1", body="b", session="S1", replies=True, buttons=["Post all"])["ok"])
        self.assertEqual(self.item()["card"]["replies"][0]["body"], "Thanks ?")

    def test_planted_replies_are_not_shown(self):
        for _ in self.plant("replies.json"):
            out = self.in_time(lambda: self.run_("card.put", key="w1", body="b", session="S1", replies=True))
            self.assertIn("wrote no replies.json", out["error"])

    def test_planted_media_is_not_shown(self):
        pic = self.host / "pic.png"
        pic.write_bytes(b"\x89PNG secret")
        (self.d / "a.png").symlink_to(pic)
        (self.d / "up").symlink_to(self.host)
        picks = [{"file": f, "caption": "c"} for f in ("a.png", "up/pic.png", str(pic))]
        out = self.run_("card.put", key="w1", body="b", session="S1", media=picks)
        self.assertEqual((len(out["warnings"]), self.item()["card"]["media"]), (3, []))
        # one that turns into a symlink after the card was written
        self.assertEqual([m["why"] for m in media.load(self.d, picks)[0]], ["the session's file is gone"] * 3)
        self.assertEqual(media.prepare(self.d, picks)[0], [{"why": media.UNREADABLE}] * 3)
        media.keep(self.w.media_dir, "w1", {"n": 1, "media": picks}, self.d, set)
        self.assertEqual((list(self.w.media_dir.glob("*/*")), [p.get("kept") for p in picks]), ([], [None] * 3))

    def test_ffmpeg_gets_a_copy_never_a_path_in_the_folder_and_only_the_format_the_bytes_say(self):
        (self.d / "a.png").write_bytes(png())
        (self.d / "list.png").write_bytes(b"#EXTM3U\n#EXTINF:1,\n/etc/passwd\n")  # a playlist names other files
        runs = []

        def run(argv, timeout):
            runs.append(argv)
            return b'{"streams": [{"width": 4, "height": 3}]}' if argv[0] == "ffprobe" else None
        with mock.patch.multiple(media, run=run, has_ffmpeg=lambda: True, encoders=lambda: {"libwebp"}):
            media.prepare(self.d, [{"file": "a.png"}, {"file": "list.png"}])
        self.assertTrue(runs)
        for argv in runs:
            src = argv[argv.index("-i") + 1]
            self.assertFalse(src.startswith(str(self.d)))
            self.assertEqual((argv[argv.index("-f") + 1], argv[argv.index("-protocol_whitelist") + 1]), ("png_pipe", "file"))

    def test_a_name_swapped_between_the_check_and_the_open_is_refused(self):
        (self.d / "a.json").write_text("{}")
        real = os.open

        def swap(path, *a, **kw):
            if path == "a.json":
                (self.d / "a.json").unlink()
                (self.d / "a.json").symlink_to(self.secret)
            return real(path, *a, **kw)
        self.assertTrue(folder.is_file(self.d, "a.json"))
        with mock.patch("desk_core.folder.os.open", swap), self.assertRaises(OSError):
            folder.read(self.d, "a.json", LIMIT)


if __name__ == "__main__":
    unittest.main()
