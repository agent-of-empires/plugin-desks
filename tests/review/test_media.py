"""Images and videos in a PR or issue (description, comments, reviews, review comments), people's
only, reach the review session as files listed in its brief. The session picks the few that show
the change (results "media", with captions), the orchestrator may change that pick on
review.card.put, and the focused card shows only the pick: data: URLs, poster frames or links."""
import base64
import json
import os
import tempfile
import unittest

from desks.review import media as M
from desk_core.state import LIMIT, MARGIN
from desk_core.state import build as core_build
from desks.review import DESK


def build(data, focus=None, **kw):
    return core_build(DESK, data, focus, **kw)
from tests.review import test_worker as tw
from tests.review.test_worker import K17, REPO

UUID1 = "11111111-2222-3333-4444-555555555555"
UUID2 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
PRIVATE = f"https://private-user-images.githubusercontent.com/9/123-{UUID1}.png?jwt=abc"
HTML = (f'<p><a href="{PRIVATE}"><img src="{PRIVATE}" alt="the new screen"></a>'
        f'<img class="emoji" src="https://github.githubassets.com/images/icons/emoji/x.png">'
        f'<video src="https://private-user-images.githubusercontent.com/9/124-{UUID2}.mov?jwt=abc"></video>'
        f'<img src="{PRIVATE}"></p>')
MARKDOWN = f"![the new screen](https://github.com/user-attachments/assets/{UUID1})\n" \
           f"https://github.com/user-attachments/assets/{UUID2}"


class Find(unittest.TestCase):
    def test_images_and_videos_in_order_with_their_lasting_links(self):
        items = M.find(HTML, MARKDOWN)
        self.assertEqual([i["kind"] for i in items], ["image", "video"])  # the emoji and the repeat are gone
        self.assertEqual(items[0]["link"], f"https://github.com/user-attachments/assets/{UUID1}")
        self.assertEqual(items[0]["alt"], "the new screen")
        self.assertEqual(items[1]["link"], f"https://github.com/user-attachments/assets/{UUID2}")

    def test_a_signed_src_is_never_the_link(self):
        (item,) = M.find(f'<img src="{PRIVATE}">')
        self.assertEqual(item["link"], "")

    def test_a_link_to_a_video_file_counts(self):
        (item,) = M.find('<a href="https://user-images.githubusercontent.com/1/demo.mp4">demo</a>')
        self.assertEqual(item["kind"], "video")

    def test_at_most_a_few(self):
        html = "".join(f'<img src="https://camo.githubusercontent.com/{i}">' for i in range(20))
        self.assertEqual(len(M.find(html)), M.ITEMS_MAX)


def src(html, markdown="", where="description", by="alice", at="2026-12-01T00:00:00Z", bot=False):
    return {"where": where, "by": by, "bot": bot, "at": at, "html": html, "markdown": markdown}


def img(n):
    return f'<img src="https://camo.githubusercontent.com/{n}">'


class Collect(unittest.TestCase):
    def test_comments_follow_the_description_newest_last_each_marked(self):
        items = M.collect([src(img("d")), src(img("late"), where="comment", by="carol", at="2026-12-05T00:00:00Z"),
                           src(img("early"), where="review comment", by="bob", at="2026-12-02T00:00:00Z")])
        self.assertEqual([(i["src"][-5:], i["by"], i["where"]) for i in items],
                         [("com/d", "alice", "description"), ("early", "bob", "review comment"),
                          ("/late", "carol", "comment")])

    def test_over_the_cap_the_description_stays_and_the_newest_comments_fill_the_rest(self):
        desc = src("".join(img(f"d{i}") for i in range(3)))
        comments = [src(img(f"c{i}"), where="comment", at=f"2026-12-{10 + i}T00:00:00Z") for i in range(10)]
        items = M.collect([desc, *comments])
        self.assertEqual(len(items), M.ITEMS_MAX)
        self.assertEqual([i["src"].rsplit("/", 1)[1] for i in items], ["d0", "d1", "d2", "c5", "c6", "c7", "c8", "c9"])

    def test_the_same_file_twice_counts_once(self):
        items = M.collect([src(img("x")), src(img("x"), where="comment", by="bob")])
        self.assertEqual([i["by"] for i in items], ["alice"])

    def test_bots_are_left_out_before_anything_is_downloaded(self):
        for user in ({"login": "coderabbitai[bot]", "type": "Bot"}, {"login": "renovate[bot]"}, {"login": "ci", "type": "Bot"}):
            self.assertTrue(M.is_bot(user), user)
        self.assertFalse(M.is_bot({"login": "botanist", "type": "User"}))
        items = M.collect([src(img("bot-desc"), bot=True), src(img("bot"), where="comment", by="coderabbitai[bot]", bot=True),
                           src(img("human"), where="comment", by="carol", at="2026-12-03T00:00:00Z")])
        self.assertEqual([(i["by"], i["url"]) for i in items], [("carol", "https://camo.githubusercontent.com/human")])

    def test_each_item_is_named_by_a_lasting_url(self):
        (image, video) = M.collect([src(HTML, MARKDOWN)])
        self.assertEqual(image["url"], f"https://github.com/user-attachments/assets/{UUID1}")
        self.assertEqual(M.asset_id(image["url"]), image["id"])
        self.assertEqual(M.asset_id(video["url"]), UUID2)

    def test_a_source_reads_githubs_answer(self):
        s = M.source({"user": {"login": "bob"}, "submitted_at": "t", "body_html": "<p/>", "body": "b"}, "review")
        self.assertEqual(s, {"where": "review", "by": "bob", "bot": False, "at": "t", "html": "<p/>", "markdown": "b"})
        self.assertTrue(M.source({"user": {"login": "coderabbitai[bot]", "type": "Bot"}}, "comment")["bot"])
        self.assertEqual(M.label({"by": "bob", "where": "review comment"}), "@bob in a review comment")


def pick(n, caption="", kind="image", url=None, by="alice", where="description"):
    return {"id": n, "url": url or f"https://github.com/user-attachments/assets/{n}", "kind": kind, "by": by,
            "where": where, **({"caption": caption} if caption else {})}


class Show(unittest.TestCase):
    """The page's media: only the pick, in its order, with captions."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fetched, self.reads = [], 0
        self.answer = ("image/png", PNG)
        self.box = M.Media(self.tmp.name, fetch=self.fetch, shrink=lambda data, ext: None, poster=lambda d, e: None)

    def fetch(self, url, cap=M.DOWNLOAD_MAX):
        self.fetched.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def sources(self):
        self.reads += 1
        return [src(HTML, MARKDOWN)]

    def test_the_pick_in_its_order_with_captions(self):
        out = self.box.show([pick(UUID2, "Demo of the retry", kind="video"), pick(UUID1, "After: the new screen")], self.sources)
        self.assertEqual([(i["kind"], i.get("caption")) for i in out], [("video", "Demo of the retry"), ("image", "After: the new screen")])
        self.assertEqual(out[1]["src"], "data:image/png;base64," + base64.b64encode(PNG).decode())
        self.assertEqual((out[1]["by"], out[1]["where"]), ("alice", "description"))
        self.assertIn("can't play inside aoe", out[0]["why"])
        self.assertEqual(out[0]["link"], f"https://github.com/user-attachments/assets/{UUID2}")
        self.assertEqual(self.reads, 1)

    def test_a_cached_image_needs_no_github_read(self):
        self.box.show([pick(UUID1)], self.sources)
        self.box.show([pick(UUID1)], self.sources)
        self.assertEqual((self.reads, len(self.fetched)), (1, 1))

    def test_a_video_poster_is_cached_too(self):
        self.box.poster = lambda data, ext: b"frame"
        (v,) = self.box.show([pick(UUID2, kind="video")], self.sources)
        self.assertEqual(v["poster"], "data:image/jpeg;base64," + base64.b64encode(b"frame").decode())
        self.box.show([pick(UUID2, kind="video")], self.sources)
        self.assertEqual(self.reads, 1)

    def test_a_pick_gone_from_github_or_a_failed_read_is_a_link_with_why(self):
        (gone,) = self.box.show([pick("0" * 24)], self.sources)
        self.assertEqual((gone["why"], gone["link"]), ("no longer on the PR or issue", "https://github.com/user-attachments/assets/" + "0" * 24))

        def broken():
            raise OSError("down")
        out = self.box.show([pick(UUID1), pick("1" * 24)], broken)
        self.assertEqual([i["why"] for i in out], ["could not read it from GitHub (OSError)"] * 2)

    def test_refusals_say_why(self):
        for answer, why in ((("image/svg+xml", b"<svg/>"), "image/svg+xml is not shown here"),
                            (OSError("boom"), "download failed (OSError)"),
                            (("image/png", b"x" * (M.IMAGE_MAX + 1)), "too large to show here")):
            self.answer = answer
            box = M.Media(tempfile.mkdtemp(dir=self.tmp.name), fetch=self.fetch, shrink=lambda d, e: None)
            (item,) = box.show([pick(UUID1)], self.sources)
            self.assertEqual(item["why"], why)
            self.assertNotIn("src", item)

    def test_only_github_hosts_are_fetched(self):
        url = "https://evil.example/x.png"
        (item,) = self.box.show([pick(M.asset_id(url), url=url)], lambda: [src(f'<img src="{url}">')])
        self.assertEqual((self.fetched, item["why"]), ([], "not hosted on GitHub"))

    def test_no_pick_shows_nothing(self):
        self.assertEqual(self.box.show([], self.sources), [])
        self.assertEqual(self.reads, 0)


class ForReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "m")
        self.answers = {"png": ("image/png", PNG), "mov": ("video/quicktime", b"moov" * 10)}
        self.box = M.Media(self.tmp.name + "/cache", fetch=self.fetch, poster=lambda d, e: b"frame")

    def fetch(self, url, cap=M.DOWNLOAD_MAX):
        ctype, data = self.answers["mov" if ".mov" in url else "png"]
        if len(data) > cap:
            raise ValueError("over cap")
        return ctype, data

    def test_every_item_is_downloaded_in_full_and_indexed(self):
        rows = self.box.for_review([src(HTML, MARKDOWN), src(img("c"), where="comment", by="bob", at="2026-12-09")], self.dir)
        self.assertEqual([r.get("file") for r in rows],
                         ["1-description-alice.png", "2-description-alice.mov", "3-comment-bob.png"])
        self.assertEqual(rows[1]["frame"], "2-description-alice-frame.jpg")
        with open(os.path.join(self.dir, "1-description-alice.png"), "rb") as f:
            self.assertEqual(f.read(), PNG)  # in full, not shrunk
        with open(os.path.join(self.dir, "index.json")) as f:
            self.assertEqual(json.load(f), rows)

    def test_the_budget_and_the_clock_bound_it(self):
        self.answers["mov"] = ("video/mp4", b"v" * 1000)
        rows = self.box.for_review([src(HTML, MARKDOWN), src(img("c"), where="comment")], self.dir, budget=2 * len(PNG) + 10)
        self.assertEqual([("file" in r, r.get("why")) for r in rows],
                         [(True, None), (False, "over this review's media budget"), (True, None)])
        rows = self.box.for_review([src(HTML, MARKDOWN)], self.dir, until=0)
        self.assertEqual({r["why"] for r in rows}, {"no time left to download it"})

    def test_only_github_files_and_known_types(self):
        self.answers["png"] = ("text/html", b"<html>")
        rows = self.box.for_review([src('<img src="https://evil.example/x.png">' + img("y"))], self.dir)
        self.assertEqual([r["why"] for r in rows], ["not hosted on GitHub", "text/html is not kept"])

    def test_the_brief_lists_files_and_what_was_left(self):
        from desks.review.prompts import media_section
        text = media_section([{"kind": "image", "by": "bob", "where": "comment", "at": "2026-12-09T00:00:00Z",
                               "file": "1-comment-bob.png", "alt": "new screen", "url": "https://x/i"},
                              {"kind": "video", "by": "", "where": "description", "at": "", "link": "https://x/v",
                               "why": "over this review's media budget"}])
        self.assertIn('- media/1-comment-bob.png: image by @bob in the comment 2026-12-09 ("new screen"), url https://x/i', text)
        self.assertIn("- not downloaded (over this review's media budget): video in the description, url https://x/v", text)
        self.assertIn("user impact and product fit", text)
        self.assertIn('"media": [{"url": <its url below>, "caption": "one line: what it shows"}], at most 4', text)
        self.assertIn("leave out bot images, badges", text)
        self.assertIn("an empty list when none shows the change", text)
        self.assertEqual(media_section([]), "")


class Payload(unittest.TestCase):
    def data(self, body_len=10):
        return {"items": {"7": {"key": "7", "kind": "pr", "num": 7, "title": "t", "state": "open",
                                "card": {"kind": "pr", "n": 1, "body": "x" * body_len}}}, "orch": {"order": []}}

    def test_media_rides_with_the_focused_card(self):
        items = [{"kind": "image", "link": "l", "src": "data:image/png;base64,AA"}]
        p = build(self.data(), "7", media={"key": "7", "items": items})
        self.assertEqual(p["media"], {"key": "7", "items": items})
        self.assertNotIn("media", build(self.data(), "7"))

    def test_an_image_that_does_not_fit_goes_as_its_link(self):
        big = {"kind": "image", "link": "l1", "src": "data:image/png;base64," + "A" * 40000}
        items = [big, dict(big, link="l2")]
        p = build(self.data(), "7", media={"key": "7", "items": items})
        self.assertLessEqual(len(json.dumps(p).encode()), LIMIT - MARGIN)
        self.assertIn("src", p["media"]["items"][0])
        self.assertEqual(p["media"]["items"][1], {"kind": "image", "link": "l2", "why": "too large to show with this card"})

    def test_a_poster_that_does_not_fit_goes_too_and_the_video_keeps_its_why(self):
        big = {"kind": "image", "link": "l1", "src": "data:image/png;base64," + "A" * 40000}
        video = {"kind": "video", "link": "l2", "poster": "data:image/jpeg;base64," + "A" * 40000, "why": "videos can't play inside aoe"}
        p = build(self.data(), "7", media={"key": "7", "items": [big, video]})
        self.assertEqual(p["media"]["items"][1], {"kind": "video", "link": "l2", "why": "videos can't play inside aoe"})


class Worker(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.w.store.items[K17] = {"key": K17, "repo": REPO, "kind": "pr", "num": 17, "title": "t",
                                   "state": "draft_ready", "head": "a" * 40, "head7": "aaaaaaa", "body": "LGTM"}
        self.w.gh[f"repos/{REPO}/issues/17"] = {"body_html": HTML, "body": MARKDOWN, "user": {"login": "alice"}}
        self.w.gh[f"repos/{REPO}/issues/17/comments"] = [
            {"user": {"login": "carol"}, "created_at": "2026-12-03T00:00:00Z", "body_html": img("c"), "body": ""},
            {"user": {"login": "coderabbitai[bot]", "type": "Bot"}, "created_at": "2026-12-03T01:00:00Z",
             "body_html": img("rabbit"), "body": ""}]
        self.w.gh[f"repos/{REPO}/pulls/17/reviews"] = [
            {"user": {"login": "bob"}, "submitted_at": "2026-12-02T00:00:00Z", "body_html": img("r"), "body": ""}]
        self.w.gh[f"repos/{REPO}/pulls/17/comments"] = [
            {"user": {"login": "dan"}, "created_at": "2026-12-04T00:00:00Z", "body_html": img("rc"), "body": ""}]
        self.fetched = []
        self.w.media_box = M.Media(self.tmp.name + "/media", fetch=self.fetch, shrink=lambda d, e: None, poster=lambda d, e: None)

    def fetch(self, url, cap=M.DOWNLOAD_MAX):
        self.fetched.append(url)
        return "image/png", PNG

    def pages(self):
        return [p["payload"] for m, p in self.calls if m == "ui.state.set" and p.get("slot") == "page" and p.get("id") == "review"]

    def run_cmd(self, name, **p):
        from tests.review.compat import commands
        return commands.run(self.w, name, p)

    def reviewed(self, media):
        """A review session that got the media and left its results with this pick."""
        plan = self.w.start_one({"repo": REPO, "kind": "pr", "num": 17})
        self.w.session_row = lambda s: {"id": s, "title": "#17 PR 17", "status": "Running"}
        self.run_cmd("review.session.attach", **{**plan["attach"], "session": "S9"})
        draft = {"kind": "pr_review", "pr": 17, "head": "a" * 40, "verdict": "APPROVE", "what": "Adds a thing.",
                 "rec": "approve", "body": "Approve.", "inline": [], **({"media": media} if media is not None else {})}
        return self.run_cmd("review.card.put", key=K17, section="needs_you", draft=draft)

    def test_a_review_gets_peoples_media_as_files_its_brief_lists(self):
        from pathlib import Path
        plan = self.w.start_one({"repo": REPO, "kind": "pr", "num": 17})
        brief = Path(plan["brief"]).read_text()
        self.assertIn("Media: the screenshots and videos people posted on it", brief)
        self.assertIn("- media/1-description-alice.png: image by @alice in the description", brief)
        self.assertIn("- media/5-review-comment-dan.png: image by @dan in the review comment", brief)
        self.assertNotIn("rabbit", brief)
        self.assertFalse(any("rabbit" in u for u in self.fetched))  # a bot's image is never downloaded
        held = Path(plan["brief"]).parent / f"{plan['attach']['brief']}-media"
        self.assertTrue((held / "1-description-alice.png").is_file())
        # attach moves them next to the brief in the session's artifact folder
        self.w.session_row = lambda s: {"id": s, "title": "#17 PR 17", "status": "Running"}
        self.run_cmd("review.session.attach", **{**plan["attach"], "session": "S9"})
        art = self.w.aoe_dir / "artifacts" / "S9"
        self.assertTrue((art / "media" / "1-description-alice.png").is_file())
        self.assertTrue((art / "media" / "index.json").is_file())
        self.assertFalse(held.exists())

    def test_the_results_pick_is_what_the_card_shows(self):
        out = self.reviewed([{"url": "https://camo.githubusercontent.com/c", "caption": "After: the fixed screen"},
                             {"url": f"https://github.com/user-attachments/assets/{UUID1}", "caption": "Before"}])
        self.assertTrue(out["ok"], out)
        self.assertNotIn("warnings", out)
        c = self.w.store.items[K17]
        self.assertEqual([(m["by"], m["caption"]) for m in c["media"]], [("carol", "After: the fixed screen"), ("alice", "Before")])
        self.calls.clear()
        self.w.focus({"key": K17})
        items = self.pages()[-1]["media"]["items"]
        self.assertEqual([(i["caption"], i["src"][:15]) for i in items],
                         [("After: the fixed screen", "data:image/png;"), ("Before", "data:image/png;")])
        self.assertNotIn("data:image", json.dumps(self.run_cmd("review.state", key=K17)))

    def test_the_orchestrator_changes_the_pick_on_card_put(self):
        self.reviewed([{"url": "https://camo.githubusercontent.com/c", "caption": "After"},
                       {"url": "https://camo.githubusercontent.com/r", "caption": "A review's screen"}])
        out = self.run_cmd("review.card.put", key=K17, media=[
            "https://camo.githubusercontent.com/r",  # a URL alone keeps its caption
            {"url": "https://camo.githubusercontent.com/rc", "caption": "The line it fixes"},
            {"url": "https://camo.githubusercontent.com/rabbit", "caption": "a bot's"},
            "https://evil.example/x.png"])
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["warnings"]), 2)
        self.assertIn("is not one of the item's own images or videos", out["warnings"][0])
        self.assertEqual([m.get("caption") for m in self.w.store.items[K17]["media"]], ["A review's screen", "The line it fixes"])

    def test_at_most_four(self):
        many = [{"url": u, "caption": str(i)} for i, u in enumerate([
            f"https://github.com/user-attachments/assets/{UUID1}", f"https://github.com/user-attachments/assets/{UUID2}",
            "https://camo.githubusercontent.com/c", "https://camo.githubusercontent.com/r", "https://camo.githubusercontent.com/rc"])]
        out = self.reviewed(many)
        self.assertIn("at most 4", out["warnings"][0])
        self.assertEqual([m["caption"] for m in self.w.store.items[K17]["media"]], ["0", "1", "2", "3"])

    def test_an_empty_pick_or_none_shows_no_media_and_scrapes_nothing(self):
        for media in ([], None):
            self.calls.clear()
            out = self.reviewed(media)
            self.assertTrue(out["ok"], out)
            self.assertNotIn("media", self.w.store.items[K17])
            self.w.gh.reads.clear()
            self.w.focus({"key": K17})
            self.assertNotIn("media", self.pages()[-1])
            self.assertEqual([r for r in self.w.gh.reads if "/comments" in r or "/reviews" in r], [])

    def test_the_orchestrator_clears_a_pick_with_an_empty_list(self):
        self.reviewed([{"url": "https://camo.githubusercontent.com/c", "caption": "After"}])
        self.w.focus({"key": K17})
        self.assertIn("media", self.pages()[-1])
        self.assertTrue(self.run_cmd("review.card.put", key=K17, media=[])["ok"])
        self.assertNotIn("media", self.w.store.items[K17])
        self.w.focus({"key": K17})
        self.assertNotIn("media", self.pages()[-1])

    def test_before_a_review_the_card_shows_no_media(self):
        self.w.focus({"key": K17})
        self.assertNotIn("media", self.pages()[-1])
        self.assertEqual(self.fetched, [])
        self.assertNotIn(f"repos/{REPO}/issues/17/comments", "".join(self.w.gh.reads))

    def test_a_results_media_that_is_no_list_is_a_warning(self):
        out = self.reviewed("all of them")
        self.assertTrue(out["ok"], out)
        self.assertIn("gave no list", out["warnings"][0])
        self.assertNotIn("media", self.w.store.items[K17])

    def test_an_item_with_no_media_writes_no_media_section(self):
        from pathlib import Path
        for path in ("issues/17", "issues/17/comments", "pulls/17/reviews", "pulls/17/comments"):
            self.w.gh[f"repos/{REPO}/{path}"] = {"body_html": "<p>text</p>"} if path == "issues/17" else []
        plan = self.w.start_one({"repo": REPO, "kind": "pr", "num": 17})
        self.assertNotIn("Media:", Path(plan["brief"]).read_text())


if __name__ == "__main__":
    unittest.main()
