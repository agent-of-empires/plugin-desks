"""A card's pictures: the previews in the page state, the large forms sent to the pages that ask, and what
card.put says of a file that can't be shown."""
import base64
import json
import os
import subprocess
import time
import unittest
from unittest import mock

from desk_core import media, state as S
from tests.base import CONTEXT, Case
from tests.helpers import page_of, png

# the tests' runners set it, so that a runner that lost its ffmpeg fails instead of skipping these
needs_ffmpeg = unittest.skipUnless(media.has_ffmpeg() or os.environ.get("NEEDS_FFMPEG"), "no ffmpeg here")


class CardCase(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.d = self.w.aoe_dir / "artifacts" / "S1"
        self.w.host.open_desk({"desk": "build", "by": "p1.1"})

    def put(self, *files, **card):
        out = self.run_("card.put", **{"key": "w1", "body": "b", "media": [{"file": f} for f in files], **card})
        self.assertTrue(out["ok"], out)
        return out

    def page(self):
        return page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1], "build")

    def focus(self, key="w1"):
        self.w.focus({"key": key})
        return self.page()["media"]

    def request(self, **q):
        return self.w.host.provider_call("provider.desks.media", {"desk": "build", "at": 0, **q})

    def whole(self, ref):
        got, n = b"", 0
        while len(got) < ref["size"]:
            r = self.request(id=ref["id"], at=len(got))
            self.assertEqual((r["at"], r["size"]), (len(got), ref["size"]))
            got, n = got + base64.b64decode(r["b"]), n + 1
        return got, n


class Asked(CardCase):
    def test_a_page_s_request_gets_the_picture_and_its_original_in_slices_and_the_state_stays_as_it_is(self):
        raw = png(noise=90_000)
        (self.d / "a.png").write_bytes(raw)
        with mock.patch.object(media, "convert", lambda *a: {"full": ("webp", b"sharp" * 100)}):
            self.put("a.png")
        shown = self.focus()
        self.assertEqual((shown["key"], shown["n"]), ("w1", 1))
        (m,) = shown["items"]
        self.assertEqual((m["full"]["size"], m["orig"]["size"], m["orig"]["type"]), (500, len(raw), "image/png"))
        sent = len(self.calls)
        with mock.patch("desk_core.host.SLICE", 40_000):
            self.assertEqual(self.whole(m["full"]), (b"sharp" * 100, 1))
            self.assertEqual(self.whole(m["orig"]), (raw, -(-len(raw) // 40_000)))
        self.assertEqual(len(self.calls), sent)
        self.assertNotIn("1-1", json.dumps(m))
        self.run_("card.drop", key="w1")
        self.w.push()
        self.assertEqual(self.request(id=m["orig"]["id"]), {"gone": True})

    def test_a_request_names_a_shown_picture_by_its_id_and_nothing_else(self):
        (self.d / "a.png").write_bytes(png())
        self.put("a.png")
        fid = self.focus()["items"][0]["full"]["id"]
        self.assertIn("b", self.request(id=fid))
        for q in ({"id": "w1/1-1.png"}, {"id": None}, {"id": [fid]}, {"id": fid, "desk": "review"}, {"id": fid, "desk": ["build"]},
                  {"id": fid, "at": -1}, {"id": fid, "at": "0"}, {"id": fid, "at": 1 << 40}):
            self.assertEqual(self.request(**q), {"gone": True}, q)
        self.assertEqual(self.w.host.provider_call("provider.desks.media", []), {"gone": True})

    def test_an_original_is_named_only_where_it_shows_more_and_is_not_too_large(self):
        raw = png(noise=90_000)
        (self.d / "a.png").write_bytes(raw)
        self.put("a.png")  # small enough to go as it is
        self.assertNotIn("orig", self.focus()["items"][0])
        with mock.patch.object(media, "convert", lambda *a: {"full": ("webp", b"sharp")}):
            for most, named in ((len(raw), True), (len(raw) - 1, False)):
                with mock.patch.object(media, "ORIG_MAX", most):
                    self.put("a.png")
                    self.assertEqual("orig" in self.focus()["items"][0], named)

    def test_a_page_on_another_card_than_the_one_in_focus_asks_for_its_media(self):
        (self.d / "a.png").write_bytes(png())
        self.put("a.png")
        self.w.focus({"key": None})
        got = self.request(key="w1")
        self.assertNotIn("media", self.page())
        self.assertEqual((got["key"], got["n"], len(got["items"])), ("w1", 1, 1))
        self.assertIn("full", got["items"][0])
        self.assertEqual(self.request(key="nope"), {"key": "nope", "n": None, "items": []})
        self.assertEqual(self.request(key="w1", desk="review"), {"gone": True})

class Warned(CardCase):
    def test_card_put_names_each_file_that_does_not_show(self):
        (self.d / "ok.png").write_bytes(png())
        (self.d / "bad.png").write_bytes(b"not a picture")
        (self.d / "log.txt").write_text("x")
        out = self.put("ok.png", "bad.png", "log.txt")
        self.assertEqual(len(out["warnings"]), 2, out)
        self.assertIn(f"media: bad.png: can't be shown: {media.UNREADABLE}", out["warnings"])
        self.assertIn("log.txt: it shows as a name only", out["warnings"][1])
        kinds = [(m["kind"], "full" in m, m.get("why")) for m in self.focus()["items"]]
        self.assertEqual(kinds, [("image", True, None), ("image", False, media.UNREADABLE), ("file", False, "not an image or a video")])

    def test_over_the_size_the_desk_takes(self):
        (self.d / "a.png").write_bytes(png(noise=5000))
        with mock.patch.object(media, "READ_MAX", 1000):
            out = self.put("a.png")
        self.assertIn("a.png: can't be shown: over", out["warnings"][0])

    def test_without_ffmpeg_a_video_is_a_sentence_and_a_picture_goes_as_it_is(self):
        (self.d / "a.webm").write_bytes(b"\x1a\x45\xdf\xa3" + b"0" * 99)
        (self.d / "a.png").write_bytes(png(noise=300_000))
        (self.d / "huge.png").write_bytes(png(noise=media.PLAY_MAX + 50_000))
        with mock.patch.object(media.shutil, "which", lambda _: None):
            out = self.put("a.webm", "a.png", "huge.png")
            items = self.focus()["items"]
        self.assertEqual(len(out["warnings"]), 2)
        self.assertEqual((items[0]["kind"], items[0]["why"]), ("video", media.NO_FFMPEG))
        self.assertEqual(items[1]["full"]["size"], len((self.d / "a.png").read_bytes()))
        self.assertIn("too large to show as it is", items[2]["why"])

    @needs_ffmpeg
    def test_a_card_with_no_session_shows_the_orchestrators_own_picture_also_after_it_was_replaced(self):
        self.w.orch.st["session"] = "O1"
        own = self.run_("state")["orchestrator"]["folder"]
        os.makedirs(own)
        (self.d / "a.png").write_bytes(png())
        with open(own + "/own.png", "wb") as f:
            f.write(png(8, 8))
        os.symlink(self.d / "a.png", own + "/link.png")
        new = self.run_("card.put", title="t", body="b", media=[{"file": "own.png"}, {"file": "link.png"}], **CONTEXT)
        self.assertEqual(len(new["warnings"]), 1)  # the checks are the same: no symlink
        self.assertIn("link.png", new["warnings"][0])
        with mock.patch.object(media, "put", return_value=False):  # no room for a copy: read from the folder it was in
            self.put("own.png")
        self.w.orch.st["session"] = "O2"
        self.w.media.clear()
        for key in (new["key"], "w1"):
            self.assertEqual([(m["name"], "src" in m) for m in self.focus(key)["items"]], [("own.png", True)])
        self.put("a.png")  # not one of the orchestrator's: the item's own session, as before
        self.assertEqual(self.item()["card"]["mediaFrom"], "S1")
        for sid, named in (("S1", {"session": "S1"}), ("O2", {})):  # a warning names the folder that was meant
            (warning,) = self.put("none.png", **named)["warnings"]
            self.assertIn(f"{sid}; left out", warning)

    def test_an_item_answered_while_its_files_were_read_keeps_its_card(self):
        (self.d / "a.png").write_bytes(png())
        self.put("a.png", buttons=["Go"])
        real = media.prepare

        def prepare(*a):
            self.assertEqual(self.answer(button="Go"), "")
            return real(*a)
        with mock.patch.object(media, "prepare", prepare):
            out = self.run_("card.put", key="w1", body="new", media=[{"file": "a.png"}])
        self.assertIn("changed while its media was read", out["error"])
        self.assertEqual((self.item()["card"]["n"], self.item()["answer"]["button"]), (1, "Go"))

    def test_a_pr_taken_off_while_the_files_were_read_refuses_the_card(self):
        (self.d / "a.png").write_bytes(png())
        self.run_("item.put", key="w1", pr=12)
        real = media.prepare

        def prepare(*a):
            self.assertTrue(self.run_("item.put", key="w1", pr="")["ok"])
            return real(*a)
        with mock.patch.object(media, "prepare", prepare):
            out = self.run_("card.put", key="w1", body="Merge it?", buttons=["Merge"], media=[{"file": "a.png"}])
        self.assertIn("its PRs changed while the card's media was read", out["error"])
        self.assertIsNone(self.item().get("card"))

    def test_one_that_fails_after_the_reply_is_an_event(self):
        (self.d / "a.png").write_bytes(png())
        with mock.patch.object(media, "convert", side_effect=media.Bad("no sharp picture could be made of it")):
            self.put("a.png")
            self.w.make_media("w1")  # not tried again
        (ev,) = [e for e in self.read()["events"] if e["type"] == "media_failed"]
        self.assertEqual((ev["key"], ev["card"], ev["file"], ev["why"]), ("w1", 1, "a.png", "no sharp picture could be made of it"))
        (m,) = self.focus()["items"]
        self.assertEqual((m["why"], "wait" in m), ("no sharp picture could be made of it", False))

    def test_one_that_took_too_long_to_read_is_looked_at_again_with_more_time(self):
        (self.d / "a.png").write_bytes(png())
        real, times = media.look, []

        def look(data, name, limit=media.LOOK_TIME):
            times.append(limit)
            if len(times) < 2:
                raise media.Slow(f"reading it took more than {limit} seconds")
            return {**real(data, name), "w": 7}
        with mock.patch.object(media, "look", look):
            out = self.put("a.png")
        self.assertEqual(times, [media.LOOK_TIME, media.PLAY_TIME])
        self.assertIn("a.png: reading it took more than 6 seconds; the desk goes on with it", out["warnings"][0])
        self.assertIn("an event says so", out["warnings"][0])
        (m,) = self.focus()["items"]
        self.assertEqual((m["w"], "full" in m, "why" in m, "wait" in m), (7, True, False, False))
        self.assertFalse([e for e in self.read()["events"] if e["type"] == "media_failed"])

    def test_a_probe_out_of_time_is_not_a_bad_file(self):
        def run(argv, timeout):
            time.sleep(timeout)  # killed at its timeout
        with mock.patch.object(media, "run", run), mock.patch.object(media, "has_ffmpeg", lambda: True):
            with self.assertRaises(media.Slow) as e:
                media.look(png(), "a.png", 0.05)
        self.assertEqual(str(e.exception), "reading it took more than 0.05 seconds")

    def test_ffmpeg_is_asked_again_for_its_encoders_after_it_failed_to_name_them(self):
        media._encoders.cache_clear()
        self.addCleanup(media._encoders.cache_clear)
        with mock.patch.object(media, "run", side_effect=[None, b" V..... libwebp  x\n"]) as run:
            self.assertEqual(media.encoders(), set())
            self.assertIn("libwebp", media.encoders())
            self.assertIn("libwebp", media.encoders())
        self.assertEqual(run.call_count, 2)

    def test_a_result_for_a_card_replaced_meanwhile_is_dropped(self):
        (self.d / "a.png").write_bytes(png())
        self.put("a.png")
        self.put("a.png")
        before = sorted(self.w.media_dir.glob("*/*"))
        self.w.media_made(key="w1", n=1, i=0, kept="w1/1-1.png", forms={"full": ("png", b"x")}, look=None, failed=None)
        self.assertEqual(sorted(self.w.media_dir.glob("*/*")), before)


class InThePayload(unittest.TestCase):
    def data(self, body=2000, done=0):
        def it(key, **kw):
            return {"key": key, "title": "t" * 60, "state": "done", "feed": [], "history": [], "updatedAt": "1", **kw}
        items = {f"d{i}": it(f"d{i}", result="r" * 300) for i in range(done)}
        items["w1"] = it("w1", state="open", card={"n": 1, "body": "x" * body, "buttons": [{"label": "Go"}], "media": [{}] * 4})
        return {"items": items, "orch": {"order": []}}

    MEDIA = {"key": "w1", "n": 1, "items": [{"kind": "image", "name": f"{i}.png", "src": "data:" + "A" * 2750,
                                          "full": {"id": "a" * 16, "type": "image/webp", "size": 9}} for i in range(4)]}

    def test_four_previews_show_however_long_the_list_and_the_text_stays_whole(self):
        for done in (0, 100, 400):
            p = S.build(self.data(done=done), "w1", media=self.MEDIA)
            self.assertLessEqual(S.size(p), S.LIMIT - S.MARGIN)
            self.assertEqual((len(p["focus"]["card"]["body"]), [bool(m.get("src")) for m in p["media"]["items"]]), (2000, [True] * 4))
            self.assertEqual(p["focus"]["card"]["media"], 4)

    def test_a_card_with_no_room_beside_its_text_keeps_the_text_and_the_ids(self):
        p = S.build(self.data(body=56_000), "w1", media=self.MEDIA)
        self.assertEqual((len(p["focus"]["card"]["body"]), "cut" in p["focus"]["card"]), (56_000, False))
        self.assertEqual([("src" in m, "full" in m) for m in p["media"]["items"]], [(False, True)] * 4)


    def test_pictures_never_cost_a_row_however_full_the_desk(self):
        full = 0
        for rows in range(0, 420, 7):
            data = self.data()
            for i in range(rows):
                data["items"][f"o{i}"] = {"key": f"o{i}", "title": "t" * 60, "state": "open", "updatedAt": "1", "note": "n" * (i % 3 * 90)}
            data["items"]["w1"]["feed"] = [{"at": "1", "by": "orch", "text": "f" * 300}] * 9
            keys = lambda p: [r["key"] for r in p["items"]]
            alone = S.build(data, "w1")
            p = S.build(data, "w1", media=self.MEDIA)
            self.assertEqual((keys(p), p["omitted"]), (keys(alone), alone["omitted"]), rows)
            self.assertEqual(p["focus"]["card"], alone["focus"]["card"])
            self.assertLessEqual(S.compact(p), S.LIMIT - S.MARGIN)
            self.assertEqual([m["full"]["id"] for m in p["media"]["items"]], ["a" * 16] * 4)
            full += bool(alone["omitted"])
        self.assertGreater(full, 10)

@needs_ffmpeg
class WithFfmpeg(CardCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not media.has_ffmpeg():
            raise AssertionError("NEEDS_FFMPEG is set, and ffmpeg or ffprobe is not on the PATH")

    def test_a_phone_s_photo_and_recording_have_the_size_they_show_at(self):
        # EXIF: a big-endian TIFF with one entry, Orientation 6 (turn right to show)
        exif = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x400", "-frames:v", "1",
                        str(self.d / "flat.jpg")], check=True, stdin=subprocess.DEVNULL)
        raw = (self.d / "flat.jpg").read_bytes()
        (self.d / "photo.jpg").write_bytes(raw[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + raw[2:])
        self.clip("flat.mp4", 1, "-pix_fmt", "yuv420p")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-display_rotation", "90", "-i", str(self.d / "flat.mp4"), "-c", "copy",
                        str(self.d / "turned.mp4")], check=True, stdin=subprocess.DEVNULL)
        self.put("flat.jpg", "photo.jpg", "flat.mp4", "turned.mp4")
        self.assertEqual([(m["w"], m["h"]) for m in self.focus()["items"]], [(640, 400), (400, 640)] * 2)

    def clip(self, name, secs, *more):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=size=640x400:rate=10:duration={secs}",
                        *more, str(self.d / name)], check=True, stdin=subprocess.DEVNULL)

    def test_a_large_screenshot_gets_a_preview_and_a_sharp_form_within_the_limits(self):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=2880x1800", "-vf", "noise=alls=8",
                        "-frames:v", "1", str(self.d / "a.png")], check=True, stdin=subprocess.DEVNULL)
        self.assertNotIn("warnings", self.put("a.png"))
        (m,) = self.focus()["items"]
        self.assertEqual((m["w"], m["h"]), (2880, 1800))
        self.assertLessEqual(len(base64.b64decode(m["src"].split(",")[1])), media.PREVIEW_MAX)
        self.assertLessEqual(m["full"]["size"], media.FULL_MAX)
        self.assertEqual(m["orig"]["size"], (self.d / "a.png").stat().st_size)
        self.assertNotIn("wait", m)

    def test_a_slow_measure_of_the_preview_is_not_a_bad_file_either(self):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x400", "-frames:v", "1",
                        str(self.d / "a.png")], check=True, stdin=subprocess.DEVNULL)
        real, probes = media.run, []

        def run(argv, timeout):
            if argv[0] == "ffprobe":
                probes.append(argv)
                if len(probes) == 2:
                    time.sleep(timeout)  # killed at its timeout
                    return None
            return real(argv, timeout)
        with mock.patch.object(media, "run", run), self.assertRaises(media.Slow):
            media.look((self.d / "a.png").read_bytes(), "a.png", 3)
        self.assertEqual(len(probes), 2)

    def test_a_long_recording_read_only_after_the_reply_is_an_event(self):
        self.clip("long.mp4", 45, "-pix_fmt", "yuv420p")
        real = media.look

        def look(data, name, limit=media.LOOK_TIME):
            if limit == media.LOOK_TIME:
                raise media.Slow("reading it took more than 6 seconds")
            return real(data, name, limit)
        with mock.patch.object(media, "look", look), mock.patch.object(media, "FILM_SECONDS", 30):
            self.put("long.mp4")
        (ev,) = [e for e in self.read()["events"] if e["type"].startswith("media_")]
        self.assertEqual((ev["type"], ev["key"], ev["card"], ev["file"]), ("media_shortened", "w1", 1, "long.mp4"))
        self.assertIn("shortened: the first 30 of 45 seconds. Cut the recording", ev["why"])

    def streams(self, data):
        (self.d / "out.mp4").write_bytes(data)
        out = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_entries", "stream=codec_name,pix_fmt,width:format=duration",
                              str(self.d / "out.mp4")], check=True, capture_output=True).stdout
        got = json.loads(out)
        return [s["codec_name"] for s in got["streams"]], got["streams"][0], float(got["format"]["duration"])

    def test_a_recording_is_kept_as_an_mp4_with_its_sound_and_beside_it_the_moving_picture(self):
        self.clip("long.webm", 45, "-f", "lavfi", "-i", "sine=duration=45", "-c:v", "libvpx", "-deadline", "realtime", "-c:a", "libopus")
        self.clip("short.mp4", 2, "-pix_fmt", "yuv420p")
        self.assertNotIn("warnings", self.put("long.webm", "short.mp4"))
        long, short = self.focus()["items"]
        self.assertEqual([(m.get("secs"), m.get("note"), m.get("why")) for m in (long, short)], [(45, None, None), (None, None, None)])
        for m in (long, short):
            self.assertTrue(m["poster"] and m["still"])
            self.assertLessEqual(m["play"]["size"], media.PLAY_MAX)
            self.assertEqual(m["film"]["type"], "video/mp4")
        codecs, v, secs = self.streams(self.whole(long["film"])[0])
        self.assertEqual((codecs, v["pix_fmt"], v["width"], round(secs)), (["h264", "aac"], "yuv420p", 640, 45))

    def test_one_longer_than_the_desk_shows_is_cut_and_says_so(self):
        self.clip("long.mp4", 45, "-pix_fmt", "yuv420p")
        with mock.patch.object(media, "FILM_SECONDS", 40):
            out = self.put("long.mp4")
        self.assertIn("long.mp4: shortened: the first 40 of 45 seconds.", out["warnings"][0])
        (m,) = self.focus()["items"]
        self.assertEqual((m["note"], m["secs"]), ("Shortened: the first 40 of 45 seconds.", 45))
        self.assertAlmostEqual(self.streams(self.whole(m["film"])[0])[2], 40, delta=0.5)
        with mock.patch.object(media, "encoders", lambda: media._encoders() - {"libx264"}):  # no MP4: the moving picture's 30
            self.assertIn("long.mp4: shortened: the first 30 of 45 seconds.", self.put("long.mp4")["warnings"][0])
        self.assertNotIn("film", self.focus()["items"][0])

    def tries(self, raw, name, most=media.FILM_MAX):
        """The width each try at an MP4 asked for, 0 for a copy, and what came of it."""
        seen, real = [], media.made

        def made(argv, dst, most, timeout):
            if dst.endswith("film.mp4"):
                seen.append(0 if "copy" in argv else 1280 if "min(1280,iw)" in argv[argv.index("-vf") + 1] else 1920)
            return real(argv, dst, most, timeout)
        with mock.patch.object(media, "made", made), mock.patch.object(media, "FILM_MAX", most):
            return seen, media.convert(raw, name)

    def test_an_mp4_that_plays_everywhere_is_not_encoded_again_and_one_too_large_is_tried_smaller(self):
        self.clip("a.mp4", 2, "-pix_fmt", "yuv420p")
        self.clip("b.webm", 2, "-c:v", "libvpx", "-deadline", "realtime")
        self.clip("c.gif", 1)
        a, b, c = [(self.d / n).read_bytes() for n in ("a.mp4", "b.webm", "c.gif")]
        seen, got = self.tries(a, "a.mp4")
        self.assertEqual((seen, self.streams(got["film"][1])[0]), ([0], ["h264"]))
        self.assertEqual(self.tries(b, "b.webm")[0], [1920])
        size = len(media.convert(b, "b.webm")["film"][1])
        seen, got = self.tries(b, "b.webm", size - 1)
        self.assertEqual((seen, len(got["film"][1]) < size), ([1920, 1920], True))
        seen, got = self.tries(a, "a.mp4", 1000)
        self.assertEqual((seen, sorted(got)), ([0, 1920, 1920, 1280], ["play", "still"]))
        self.assertEqual(sorted(self.tries(c, "c.gif")[1]), ["play", "still"])

    def test_with_no_mp4_the_moving_picture_shows_and_the_orchestrator_hears_what_it_leaves_out(self):
        self.clip("long.mp4", 45, "-pix_fmt", "yuv420p")
        real = media.put
        for what in (mock.patch.object(media, "film", lambda *a: None),
                     mock.patch.object(media, "put", lambda root, rel, *a: ".film." not in rel and real(root, rel, *a))):
            with what:
                self.assertNotIn("warnings", self.put("long.mp4"))
            (m,) = self.focus()["items"]
            self.assertEqual((m["note"], "film" in m, "why" in m, "secs" in m), ("Shortened: the first 30 of 45 seconds.", False, False, False))
            (ev,) = [e for e in self.read()["events"] if e["type"].startswith("media_")]
            self.assertEqual((ev["type"], ev["card"]), ("media_shortened", self.item()["card"]["n"]))
            self.w.store.data["orch"]["events"] = []

    def test_each_build_of_ffmpeg_makes_a_moving_picture(self):
        self.clip("a.mp4", 2, "-pix_fmt", "yuv420p")
        raw = (self.d / "a.mp4").read_bytes()
        for has, ext in (({"libsvtav1"}, "avif"), ({"libwebp", "libwebp_anim"}, "webp"), (set(), "gif")):
            if has <= media.encoders():
                with mock.patch.object(media, "encoders", lambda: has):
                    got = media.convert(raw, "a.mp4", 1.0)
                self.assertEqual((got["play"][0], got["still"][0]), (ext, "webp" if "libwebp" in has else "jpg"))

    def test_a_video_that_makes_no_moving_picture_keeps_its_still_frame(self):
        self.clip("a.mp4", 1, "-pix_fmt", "yuv420p")
        with mock.patch.object(media, "moving", lambda *a: None):
            self.put("a.mp4")
            (m,) = self.focus()["items"]
            self.assertEqual(("film" in m, "why" in m, "wait" in m), (True, False, False))  # the MP4 is enough
            with mock.patch.object(media, "film", lambda *a: None):
                self.put("a.mp4")
        (m,) = self.focus()["items"]
        self.assertTrue(m["still"])
        self.assertIn("only a frame of it shows", m["why"])

    def test_too_many_pixels_is_refused_before_it_is_decoded(self):
        (self.d / "a.png").write_bytes(png())
        with mock.patch.object(media, "PIXELS_MAX", 10):
            self.assertIn("pixels is too many", self.put("a.png")["warnings"][0])


if __name__ == "__main__":
    unittest.main()
