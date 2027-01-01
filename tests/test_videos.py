"""Short videos: upload, conversion, who may watch, and download.

Conversion tests run the real ffmpeg on tiny generated clips; they are skipped
where it is not installed (the Docker image has it, so deploys always run them).
"""
from dataclasses import replace
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app import page as pages
from app.db import Database
from app.videos import VideoError, Videos
from test_app import IsolatedProject
from test_creators import CreatorHarness
from test_image_variants import opened, photo
from test_page_admin import ADMIN, ORIGIN, PNG
from test_page_scripts import NODE, run

FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
CLIPS = {}


def clip(seconds=1, size="1920x1080", audio=True, extra=()):
    """A generated MOV, as a phone would send it (made once per shape)."""
    key = (seconds, size, audio, tuple(extra))
    if key not in CLIPS:
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "clip.mov"
            sound = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"] if audio else []
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=10:duration={seconds}",
                            *sound, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", *extra, str(out)], check=True)
            CLIPS[key] = out.read_bytes()
    return CLIPS[key]


def sharpest_edge(response):
    """Biggest brightness step between neighbouring pixels: high in a real picture, tiny in a blur."""
    image = opened(response).convert("L")
    data, width = image.tobytes(), image.width
    return max(abs(data[i] - data[i + 1]) for i in range(len(data) - 1) if (i + 1) % width)


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         check=True, capture_output=True).stdout
    data = json.loads(out)
    return {s["codec_type"]: s for s in data["streams"]}, data["format"]


@unittest.skipUnless(FFMPEG, "ffmpeg is needed to convert videos")
class ConversionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = Database(self.root / "test.sqlite3")
        self.videos = Videos(self.root / "videos", self.db)

    def add(self, data, kind="public"):
        with self.videos.incoming() as upload:
            upload.write(data)
            return self.videos.add(upload, "alpha", kind)

    def test_a_phone_clip_becomes_a_720p_mp4_that_starts_before_it_is_fully_loaded(self):
        video = self.add(clip())
        self.assertEqual(self.videos.get(video)["status"], "processing")
        self.assertTrue(self.videos.convert_next())
        row = self.videos.get(video)
        self.assertEqual((row["status"], row["seconds"]), ("ready", 1))
        streams, _ = probe(self.videos.file(video))
        self.assertEqual((streams["video"]["codec_name"], streams["video"]["width"], streams["video"]["height"]), ("h264", 1280, 720))
        self.assertEqual((streams["video"]["pix_fmt"], streams["audio"]["codec_name"]), ("yuv420p", "aac"))
        data = self.videos.file(video).read_bytes()
        self.assertLess(data.index(b"moov"), data.index(b"mdat"))
        self.assertTrue(self.videos.poster(video).read_bytes().startswith(b"\xff\xd8\xff"))
        self.assertEqual([p.suffix for p in sorted((self.root / "videos").iterdir())], [".jpg", ".mp4"], "the original is gone")

    def test_busy_footage_stays_light_enough_for_two_viewers(self):
        noise = ["-vf", "noise=alls=60:allf=t", "-r", "30"]
        video = self.add(clip(seconds=8, size="1280x720", extra=noise))
        self.videos.convert_next()
        _, whole = probe(self.videos.file(video))
        self.assertLess(int(whole["bit_rate"]), 1_300_000)

    def test_portrait_small_and_silent_clips_keep_their_shape(self):
        for size, expected in (("1080x1920", (720, 1280)), ("320x240", (320, 240))):
            with self.subTest(size=size):
                video = self.add(clip(size=size, audio=False))
                self.videos.convert_next()
                streams, _ = probe(self.videos.file(video))
                self.assertEqual((streams["video"]["width"], streams["video"]["height"]), expected)
                self.assertNotIn("audio", streams)

    def test_too_long_or_not_a_video_is_refused_and_leaves_nothing_behind(self):
        for data, reason in ((clip(seconds=62, size="64x64"), "60 秒"), (b"not a video at all" * 50, "MP4"),
                             (b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n", "MP4")):
            with self.subTest(reason=reason), self.assertRaisesRegex(VideoError, reason):
                self.add(data)
        self.assertEqual(list((self.root / "videos").iterdir()), [])
        self.assertFalse(self.videos.convert_next())

    def test_a_clip_a_few_frames_over_a_minute_is_accepted(self):
        self.assertTrue(self.add(clip(seconds=60, size="64x64", extra=("-t", "60.5"))))

    def test_a_failed_conversion_says_so_and_can_be_retried(self):
        broken, fine = self.add(clip()), self.add(clip())
        source = self.root / "videos" / f"{broken}.source"
        good = source.read_bytes()
        source.write_bytes(b"damaged")
        while self.videos.convert_next():
            pass
        self.assertEqual([self.videos.get(v)["status"] for v in (broken, fine)], ["failed", "ready"])
        source.write_bytes(good)
        self.assertTrue(self.videos.retry(broken))
        self.assertFalse(self.videos.retry(fine), "only a failed video can be retried")
        self.videos.convert_next()
        self.assertEqual(self.videos.get(broken)["status"], "ready")

    def test_stopping_the_app_mid_conversion_leaves_the_video_queued_for_the_next_start(self):
        video = self.add(clip(seconds=30, size="1920x1080"))
        worker = threading.Thread(target=self.videos.convert_next)
        worker.start()
        deadline = time.monotonic() + 10
        while not list((self.root / "videos").glob("*.mp4.part")) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.videos.stop()
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.videos.get(video)["status"], "processing")
        self.assertFalse(self.videos.convert_next(), "a stopped app starts nothing new")
        # The next start sweeps half-written files and keeps the queued original.
        Videos(self.root / "videos", self.db)
        self.assertEqual([p.name for p in (self.root / "videos").iterdir()], [f"{video}.source"])

    @unittest.skipUnless(FFMPEG and b" zscale " in subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True).stdout,
                         "this ffmpeg has no zscale filter")
    def test_iphone_hdr_becomes_ordinary_colour(self):
        tags = "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc"
        video = self.add(clip(size="640x360", extra=("-vf", tags)))
        source, _ = probe(self.root / "videos" / f"{video}.source")
        self.assertEqual(source["video"]["color_transfer"], "arib-std-b67", "the test clip must really be HDR")
        self.videos.convert_next()
        self.assertEqual(self.videos.get(video)["status"], "ready")
        streams, _ = probe(self.videos.file(video))
        self.assertEqual((streams["video"]["pix_fmt"], streams["video"].get("color_transfer")), ("yuv420p", "bt709"))


class UploadWithoutConverterTests(unittest.TestCase):
    def test_a_server_without_ffmpeg_says_so(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"PATH": ""}):
            videos = Videos(Path(folder) / "videos", Database(Path(folder) / "t.sqlite3"))
            with videos.incoming() as upload, self.assertRaisesRegex(VideoError, "ffmpeg"):
                upload.write(b"x")
                videos.add(upload, "alpha", "public")


class VideoPostRules(IsolatedProject):
    def setUp(self):
        super().setUp()
        self.collection = dict(self.collections[0], subtitle="", description="", creator="作者")
        self.content = pages.seed(self.collection)

    def clean(self, post, items, videos):
        self.content["posts"] = pages.seed(self.collection)["posts"]
        self.content["posts"][post]["items"] = items
        return pages.validate(self.content, self.collection, {}, videos)["posts"][post]["items"]

    def test_videos_follow_the_post_like_uploaded_pictures(self):
        self.assertEqual(self.clean(0, ["image-1", {"video": "v"}], {"v": "public"}), ["image-1", {"video": "v"}])
        self.assertEqual(self.clean(1, [{"video": "v", "preview": True}], {"v": "private"}), [{"video": "v", "preview": True}])
        self.assertEqual(self.clean(0, [{"video": "v", "preview": True, "seconds": 9}], {"v": "public"}), [{"video": "v"}])
        for post, videos, reason in ((0, {"v": "private"}, "公开"), (1, {"v": "public"}, "私密"), (1, {}, "视频")):
            with self.subTest(post=post), self.assertRaisesRegex(ValueError, reason):
                self.clean(post, [{"video": "v"}], videos)

    def test_a_video_cannot_be_used_where_a_picture_belongs(self):
        self.content["cover"]["image"] = "v"
        with self.assertRaises(ValueError):
            self.clean(0, [], {"v": "public"})

    def test_exported_starting_pages_leave_videos_out(self):
        self.content["posts"][0]["items"] = ["image-1", {"video": "v"}]
        self.start_app()
        from app.db import Database
        db = Database(self.settings.database_path)
        with db.transaction() as con:
            pages.store(con, "alpha", self.content)
            target = pages.export_seed(con, self.app.state.catalog.get("alpha"), self.root / "content")
        self.assertEqual(json.loads(target.read_text("utf-8"))["posts"][0]["items"], ["image-1"])


class VideoHarness(CreatorHarness):
    def send(self, data, kind="public", csrf=None, client=None, **headers):
        return (client or self.client).post(ADMIN + "/api/videos", params={"slug": "alpha-collection", "kind": kind}, content=data,
                                            headers={"X-CSRF-Token": csrf or self.csrf, **ORIGIN, **headers})

    def publish(self, locked=True, preview=False, convert=True):
        """Upload a clip, put it in alpha's locked (or free) post and save; returns its id."""
        response = self.send(clip(), "private" if locked else "public")
        self.assertEqual(response.status_code, 200, response.text)
        video = response.json()["id"]
        entry = {"video": video, **({"preview": True} if preview else {})}
        saved = self.edit("alpha-collection", lambda c: c["posts"][1 if locked else 0]["items"].append(entry))
        self.assertEqual(saved.status_code, 200, saved.text)
        if convert:
            self.app.state.videos.convert_next()
        return video

    def status(self, video):
        return self.client.get(ADMIN + "/api/videos", params={"slug": "alpha-collection"}).json()["videos"][video]


@unittest.skipUnless(FFMPEG, "ffmpeg is needed to convert videos")
class VideoAccessTests(VideoHarness):
    def test_a_free_video_plays_for_everyone_in_pieces(self):
        video = self.publish(locked=False)
        visitor = self.other_client()
        self.assertIn({"video": video, "seconds": 1, "cover": None, "playable": True}, self.bootstrap(visitor)["page"]["posts"][0]["items"])
        whole = visitor.get(f"/video/{video}")
        self.assertEqual((whole.status_code, whole.headers["content-type"], whole.headers["accept-ranges"]), (200, "video/mp4", "bytes"))
        self.assertIn("public", whole.headers["cache-control"])
        part = visitor.get(f"/video/{video}", headers={"Range": "bytes=0-1"})   # how iPhones begin
        self.assertEqual((part.status_code, part.content, part.headers["content-range"]),
                         (206, whole.content[:2], f"bytes 0-1/{len(whole.content)}"))
        poster = visitor.get(f"/video/{video}/poster", params={"size": "thumb"})
        self.assertEqual((poster.status_code, poster.headers["content-type"]), (200, "image/webp"))

    def test_a_paid_video_is_for_buyers_only(self):
        video = self.publish()
        visitor = self.other_client()
        locked = self.bootstrap(visitor)["page"]["posts"][1]
        self.assertEqual((locked["items"], locked["locked_count"]), ([], 3))
        self.assertEqual(locked["locked_videos"], [2], "the third hidden tile is a video; nothing else is told")
        self.assertNotIn(video, json.dumps(self.bootstrap(visitor)))
        for path in (f"/video/{video}", f"/video/{video}/poster", f"/video/{video}/poster?size=thumb", f"/video/{video}?download=1"):
            for headers in ({}, {"Range": "bytes=0-1"}):
                response = visitor.get(path, headers=headers)
                self.assertEqual((response.status_code, response.headers["cache-control"]), (403, "private, no-store"), path)
        self.buy_demo("beta", client=visitor)
        self.assertEqual(visitor.get(f"/video/{video}").status_code, 403, "another page's buyer")
        self.buy_demo(client=visitor)
        self.assertIn({"video": video, "seconds": 1, "cover": None, "playable": True}, self.bootstrap(visitor)["page"]["posts"][1]["items"])
        self.assertTrue(visitor.get(f"/video/{video}").headers["cache-control"].startswith("private, max-age="))
        saved = visitor.get(f"/video/{video}", params={"download": "1"})
        self.assertEqual(saved.status_code, 200)
        self.assertRegex(saved.headers["content-disposition"], r'^attachment; filename=".+\.mp4"')

    def test_a_preview_shows_the_poster_but_never_the_video(self):
        video = self.publish(preview=True)
        visitor = self.other_client()
        self.assertEqual(self.bootstrap(visitor)["page"]["posts"][1]["items"],
                         [{"video": video, "preview": True, "seconds": 1, "cover": None, "playable": False}])
        self.assertEqual(visitor.get(f"/video/{video}/poster").status_code, 200)
        self.assertEqual(visitor.get(f"/video/{video}").status_code, 403)

    def test_a_video_still_converting_is_not_on_the_public_page(self):
        video = self.publish(locked=False, convert=False)
        self.assertEqual(self.status(video)["status"], "processing")
        self.assertNotIn(video, json.dumps(self.bootstrap(self.other_client())))
        self.assertEqual(self.client.get(f"/video/{video}").status_code, 404)
        self.app.state.videos.convert_next()
        self.assertEqual(self.status(video), {"status": "ready", "seconds": 1, "cover": None})
        self.assertIn(video, json.dumps(self.bootstrap(self.other_client())))

    def test_a_buyer_can_hand_the_download_to_another_browser_for_a_while(self):
        """WeChat cannot save files, and the browser it opens has no purchase."""
        video = self.publish()
        buyer, browser = self.other_client(), self.other_client()
        self.assertEqual(self.post(f"/api/videos/{video}/link", client=buyer).status_code, 403)
        order = self.buy_demo(client=buyer)
        self.assertEqual(buyer.post(f"/api/videos/{video}/link").status_code, 403, "needs the CSRF token")
        url = self.post(f"/api/videos/{video}/link", client=buyer).json()["url"]
        self.assertTrue(url.startswith("http://testserver/video/"))
        for _ in range(2):   # download managers ask more than once
            response = browser.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("attachment", response.headers["content-disposition"])
        other = self.publish()
        self.assertEqual(browser.get(url.replace(video, other)).status_code, 403, "good for one video only")
        self.assertEqual(browser.get(f"/video/{video}").status_code, 403)
        self.assertEqual(self.post("/api/access/redeem", {"token": url.split("token=")[1]}, client=browser).status_code, 400,
                         "it does not unlock the page")
        with patch("app.access.time.time", return_value=time.time() + 31 * 60):
            self.assertEqual(browser.get(url).status_code, 403, "expired")
        self.execute("UPDATE purchases SET revoked_at=1 WHERE order_id=?", (order["id"],))
        self.assertEqual(browser.get(url).status_code, 403, "revoked")


@unittest.skipUnless(FFMPEG, "ffmpeg is needed to convert videos")
class VideoUploadTests(VideoHarness):
    def test_only_the_admin_may_upload_or_look_at_the_list(self):
        stranger = self.other_client()
        self.assertEqual(self.send(b"x", client=stranger).status_code, 401)
        self.assertEqual(self.send(b"x", csrf="wrong").status_code, 403)
        self.assertEqual(stranger.get(ADMIN + "/api/videos").status_code, 401)

    def test_uploads_over_the_limits_are_refused(self):
        with patch("app.videos.MAX_BYTES", 1000):
            for body in (b"x" * 1001, iter([b"x" * 600, b"x" * 600])):   # announced, and streamed without a length
                response = self.send(body)
                self.assertEqual((response.status_code, "200 MB" in response.text), (413, True), response.text)
        self.assertIn("60 秒", self.send(clip(seconds=62, size="64x64")).json()["detail"])
        self.assertEqual(self.send(b"\x89PNG" * 40).status_code, 415)
        self.assertEqual(list((self.root / "videos").glob("*")), [])

    def test_a_nearly_full_disk_refuses_uploads(self):
        with patch("app.videos.shutil.disk_usage") as usage:
            usage.return_value.free = 500 * 1024 * 1024
            self.assertEqual(self.send(clip()).status_code, 507)

    def test_the_admin_can_watch_and_retry(self):
        video = self.publish(convert=False)
        (self.root / "videos" / f"{video}.source").rename(self.root / "kept")
        (self.root / "videos" / f"{video}.source").write_bytes(b"damaged")
        self.app.state.videos.convert_next()
        self.assertEqual(self.status(video)["status"], "failed")
        (self.root / "kept").replace(self.root / "videos" / f"{video}.source")
        self.assertEqual(self.call("POST", f"/api/videos/{video}/retry").status_code, 200)
        self.app.state.videos.convert_next()
        self.assertEqual(self.client.get(ADMIN + f"/api/videos/{video}").headers["content-type"], "video/mp4")
        self.assertEqual(self.client.get(ADMIN + f"/api/videos/{video}/poster?size=thumb").status_code, 200)
        self.assertEqual(self.other_client().get(ADMIN + f"/api/videos/{video}").status_code, 401)

    def cover(self, video, body, csrf=None, client=None):
        return (client or self.client).post(ADMIN + f"/api/videos/{video}/poster", content=body,
                                            headers={"X-CSRF-Token": csrf or self.csrf, **ORIGIN})

    def test_the_admin_can_replace_the_cover_and_browsers_see_the_new_one(self):
        video = self.publish(preview=True)
        visitor = self.other_client()
        before = visitor.get(f"/video/{video}/poster?size=thumb").content
        response = self.cover(video, photo(900, 1600))
        self.assertEqual((response.status_code, response.json()), (200, {"cover": 1}), response.text)
        # Covers are cached for a year, so a new one needs a new address.
        self.assertEqual(self.bootstrap(visitor)["page"]["posts"][1]["items"][0]["cover"], 1)
        self.assertEqual(self.status(video)["cover"], 1)
        after = visitor.get(f"/video/{video}/poster?v=1&size=thumb")
        self.assertNotEqual(after.content, before)
        self.assertEqual(opened(after).size, (405, 720))
        self.assertEqual(self.cover(video, photo(300, 300)).json(), {"cover": 2})

    def test_without_a_chosen_cover_only_a_blur_is_ever_sent(self):
        video = self.publish(preview=True)
        visitor = self.other_client()
        for query in ("", "?size=thumb", "?size=display", "?v=blur&size=thumb", "?v=1"):
            response = visitor.get(f"/video/{video}/poster{query}")
            self.assertEqual(response.status_code, 200)
            self.assertLess(sharpest_edge(response), 12, query)
            self.assertAlmostEqual(opened(response).width / opened(response).height, 16 / 9, delta=0.02)
        self.cover(video, photo(1600, 900))
        self.assertGreater(sharpest_edge(visitor.get(f"/video/{video}/poster?v=1&size=thumb")), 30)

    def test_the_admin_can_switch_the_thumbnail_on_and_off(self):
        video = self.publish(preview=True)
        visitor = self.other_client()
        switch = lambda show, **who: self.call("PUT", f"/api/videos/{video}/cover", {"show": show}, **who)
        poster = lambda v: visitor.get(f"/video/{video}/poster?v={v}&size=thumb")
        self.assertEqual(switch(True).json(), {"cover": 0})   # the video's own frame
        self.assertEqual(self.bootstrap(visitor)["page"]["posts"][1]["items"][0]["cover"], 0)
        self.assertGreater(sharpest_edge(poster(0)), 30)
        self.assertEqual(switch(False).json(), {"cover": None})
        self.assertIsNone(self.bootstrap(visitor)["page"]["posts"][1]["items"][0]["cover"])
        self.assertLess(sharpest_edge(poster(0)), 12, "the old address gives nothing away either")
        self.assertEqual(poster(0).headers["cache-control"], "private, no-store", "nor is the blur kept under that address")
        self.assertIn("max-age", poster("blur").headers["cache-control"])
        self.assertEqual(self.cover(video, photo(1600, 900)).json(), {"cover": 1}, "choosing a picture switches it on")
        switch(False)
        self.assertEqual(switch(True).json(), {"cover": 1}, "the chosen picture is kept while off")
        self.assertEqual(switch(True, csrf="wrong").status_code, 403)
        self.assertEqual(switch(True, client=self.other_client()).status_code, 401)
        self.assertEqual(self.call("PUT", "/api/videos/missing/cover", {"show": True}).status_code, 404)

    def test_a_cover_chosen_before_the_switch_existed_stays_visible(self):
        video = self.publish()
        self.cover(video, photo(90, 90))
        self.execute("UPDATE videos SET show_cover=NULL")   # what the new column holds for older rows
        self.assertEqual(self.status(video)["cover"], 1)

    def test_a_cover_must_be_a_picture_up_to_4_mb_from_the_admin(self):
        video = self.publish()
        for body, code in ((b"nope", 415), (PNG, 415), (b"\xff\xd8\xff" + b"x" * 5 * 1024 * 1024, 413)):
            self.assertEqual(self.cover(video, body).status_code, code)
        self.assertEqual(self.cover(video, photo(90, 90), csrf="wrong").status_code, 403)
        self.assertEqual(self.cover(video, photo(90, 90), client=self.other_client()).status_code, 401)
        self.assertEqual(self.cover("missing", photo(90, 90)).status_code, 404)
        self.assertIsNone(self.status(video)["cover"])

    def test_the_running_app_converts_uploads_by_itself(self):
        self.start_app(replace(self.settings, run_background_jobs=True, mail_mode="disabled"))
        self.csrf = self.login()
        video = self.send(clip()).json()["id"]
        deadline = time.monotonic() + 15
        while self.status(video)["status"] == "processing" and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(self.status(video)["status"], "ready")


@unittest.skipUnless(FFMPEG and NODE, "ffmpeg and Node are needed")
class VideoPageTests(VideoHarness):
    """The real page scripts, on what the server returns."""
    OPEN = """
      location.pathname = '/c/alpha-collection';
      Object.defineProperty(globalThis, 'navigator', {value: {userAgent: data.agent || 'Safari'}, configurable: true});
      b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}, [`POST /api/videos/${data.video}/link`]: {url: 'http://t/video/x?token=abc', minutes: 30}});
      await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);
      const html = b.find('#app').innerHTML;
      const player = Object.assign(b.find('video'), {log: [], play() { this.log.push('play'); return Promise.resolve(); },
        pause() { this.log.push('pause'); }, removeAttribute(n) { this.log.push('drop ' + n); }, load() { this.log.push('load'); }});
      const picture = {dataset: {src: '/media/alpha/v1/image-1', title: ''}};
      const film = {dataset: {src: '/video/' + data.video, title: '', video: '1', poster: `/video/${data.video}/poster`}};
      const modal = () => b.find('#modalContent').innerHTML;
      // The stub's click makes its own button, which the page treats as the first tile.
      const open = tile => { document.querySelectorAll = () => tile === film ? [film, picture] : [picture, film];
        return b.click('action', {action: 'lightbox', ...tile.dataset}); };
    """

    def page(self, script, video, client=None, **data):
        return run(self.OPEN + script, page=self.bootstrap(client or self.other_client()), video=video, **data)

    def test_the_page_shows_a_poster_and_loads_no_video(self):
        video = self.publish(locked=False)
        html = self.page("return html;", video)
        self.assertNotIn("<video", html)
        self.assertRegex(html, rf'data-action="lightbox"[^>]*data-src="/video/{video}"[^>]*data-video="1"')
        self.assertRegex(html, rf'<img src="/video/{video}/poster\?v=blur&amp;size=thumb"[^>]*loading="lazy"')
        self.assertIn("0:01", html)
        self.assertNotRegex(html, rf'\ssrc="/video/{video}"')

    def test_videos_are_tagged_and_pictures_are_not_even_while_locked(self):
        video = self.publish()
        tag = '<span class="video-tag">'
        html = self.page("return html;", video)
        grid = html[html.index("grid-locked"):]
        tiles = grid[:grid.index("locked-mask")].split('<div class="ph ')[1:]
        self.assertEqual([tag in t for t in tiles], [False, False, True])
        buyer = self.other_client()
        self.buy_demo(client=buyer)
        tiles = self.page("return html;", video, buyer).split('<button class="ph ')[1:]
        self.assertEqual([tag in t for t in tiles], [f"/video/{video}" in t for t in tiles])
        self.assertEqual(sum(tag in t for t in tiles), 1)

    def test_a_replaced_cover_is_used_in_the_tile_and_the_player(self):
        video = self.publish(locked=False)
        self.client.post(ADMIN + f"/api/videos/{video}/poster", content=photo(90, 90), headers={"X-CSRF-Token": self.csrf, **ORIGIN})
        html = self.page("return html;", video)
        self.assertIn(f'src="/video/{video}/poster?v=1&amp;size=thumb"', html)
        self.assertIn(f'data-poster="/video/{video}/poster?v=1"', html)
        opened_html = self.page("film.dataset.poster = `/video/${data.video}/poster?v=1`; await open(film); return modal();", video)
        self.assertIn(f'poster="/video/{video}/poster?v=1&amp;size=display"', opened_html)

    def test_tapping_plays_it_and_closing_stops_the_loading(self):
        video = self.publish(locked=False)
        result = self.page("""
          await open(film);
          const opened = modal();
          const started = [...player.log];
          await b.fire(b.find('#modal'), 'close');
          return {opened, started, after: player.log};
        """, video)
        self.assertRegex(result["opened"], rf'<video [^>]*src="/video/{video}"')
        for part in ("playsinline", "controls", f'poster="/video/{video}/poster?size=display"'):
            self.assertIn(part, result["opened"])
        self.assertEqual(result["started"], ["play"])
        self.assertEqual(result["after"], ["play", "pause", "drop src", "load"])

    def test_swiping_onto_a_video_waits_for_a_tap(self):
        video = self.publish(locked=False)
        result = self.page("""
          await open(picture);
          await b.click('action', {action: 'next-image'});
          return {html: modal(), log: player.log};
        """, video)
        self.assertIn('preload="none"', result["html"])
        self.assertEqual(result["log"], [])

    def test_a_locked_preview_offers_the_purchase_instead_of_playing(self):
        video = self.publish(preview=True)
        html = self.page("return html;", video)
        self.assertRegex(html, rf'data-action="purchase"[^>]*><img src="/video/{video}/poster')
        self.assertNotIn(f'data-src="/video/{video}"', html)

    def test_buyers_download_directly_but_wechat_gets_a_link_for_another_browser(self):
        video = self.publish()
        buyer = self.other_client()
        self.buy_demo(client=buyer)
        plain = self.page("await open(film); return modal();", video, buyer)
        self.assertRegex(plain, rf'href="/video/{video}\?download=1"[^>]*download')
        result = self.page("""
          await open(film);
          const before = modal();
          await b.click('action', {action: 'video-link', src: film.dataset.src});
          return {before, after: modal()};
        """, video, buyer, agent="Mozilla/5.0 MicroMessenger/8.0")
        self.assertNotIn("download=1", result["before"])
        self.assertIn('data-action="video-link"', result["before"])
        self.assertIn("http://t/video/x?token=abc", result["after"])
        self.assertIn("30 分钟", result["after"])
        self.assertIn("浏览器", result["after"])


@unittest.skipUnless(FFMPEG and NODE, "ffmpeg and Node are needed")
class VideoEditorTests(VideoHarness):
    OPEN = """
      const timers = [];
      globalThis.setTimeout = fn => { timers.push(fn); return timers.length; };
      const sent = [];
      globalThis.XMLHttpRequest = class {
        constructor() { this.upload = {}; }
        open(method, url) { this.url = url; }
        setRequestHeader() {}
        abort() {}
        send(file) { sent.push(this); this.file = file; }
      };
      globalThis.URL.createObjectURL = () => 'blob:x';
      globalThis.URL.revokeObjectURL = () => {};
      b.find('#editorScript').dataset.base = data.base;
      const replies = {[`GET ${data.base}/api/me`]: {csrf_token: 'x'}, [`GET ${data.base}/api/page`]: data.page};
      b.serve(replies);
      // The duration check reads the file through a <video>: answer it with data.seconds.
      const create = document.createElement;
      document.createElement = name => { const el = create(name);
        if (name === 'video') Object.defineProperty(el, 'src', {set() { this.duration = data.seconds ?? 5; queueMicrotask(() => this.onloadedmetadata()); }});
        return el; };
      await b.load(data.files.render, data.files.editor);
      const app = () => b.find('#app').innerHTML;
      const choose = async file => { await b.click('edit', {edit: 'add-video', i: '1'});
        b.fire(b.find('#videoInput'), 'change', {target: {files: [file]}});   // finishes when the upload does
        await b.settle(); };
    """

    def editor(self, script, **data):
        return run(self.OPEN + script, page=self.admin_page(), **data)

    def test_the_upload_window_states_the_limits_before_a_file_is_chosen(self):
        result = self.editor("""
          await b.click('edit', {edit: 'add-video', i: '1'});
          return {open: b.find('#videoDialog').open, text: b.find('#videoLimits').textContent, sent: sent.length};
        """)
        self.assertEqual(result, {"open": True, "text": "支持 MP4/MOV，最长 60 秒，最大 200 MB", "sent": 0})

    def test_files_over_the_limits_are_refused_before_uploading(self):
        for file, seconds in (({"name": "a.mov", "size": 201 * 1024 * 1024}, 5), ({"name": "a.mov", "size": 10}, 75)):
            with self.subTest(seconds=seconds):
                result = self.editor("await choose(data.file); return {sent: sent.length, message: b.find('#videoMessage').textContent};",
                                     file=file, seconds=seconds)
                self.assertEqual(result["sent"], 0)
                self.assertRegex(result["message"], "200 MB|60 秒")

    def test_the_cover_button_sends_the_picture_and_shows_it_at_once(self):
        video = self.publish()
        result = self.editor("""
          const before = app();
          replies[`POST ${data.base}/api/videos/${data.video}/poster`] = {cover: 1};
          b.serve(replies);
          const json = JSON.parse; JSON.parse = v => typeof v === 'string' ? json(v) : v;   // the stub parses every body; this one is a file
          b.find('#fileInput').click = () => {};
          await b.click('edit', {edit: 'video-cover', video: data.video});
          await b.fire(b.find('#fileInput'), 'change', {target: {files: [{name: 'c.jpg', size: 10, type: 'image/jpeg'}]}});
          return {before, after: app(), dirty: !b.find('#saveBtn').disabled};
        """, video=video)
        self.assertNotIn("poster?v=1", result["before"])
        self.assertIn(f"{ADMIN}/api/videos/{video}/poster?v=1", result["after"])
        self.assertFalse(result["dirty"], "the cover is live at once; there is nothing to save")

    def test_the_thumbnail_switch_says_what_it_will_do(self):
        video = self.publish()
        result = self.editor("""
          const before = app();
          replies[`PUT ${data.base}/api/videos/${data.video}/cover`] = {cover: 0};
          b.serve(replies);
          await b.click('edit', {edit: 'toggle-cover', video: data.video});
          return {before, after: app(), sent: b.calls.find(c => c.key.startsWith('PUT')).body};
        """, video=video)
        self.assertIn("poster?v=blur", result["before"])
        self.assertIn("poster?v=0", result["after"])
        self.assertEqual(result["sent"], {"show": True})
        self.assertNotIn("poster?v=blur", result["after"])

    def test_upload_shows_progress_then_the_tile_waits_for_the_conversion(self):
        result = self.editor("""
          await choose({name: 'a.mov', size: 10});
          sent[0].upload.onprogress({lengthComputable: true, loaded: 5, total: 10});
          const progress = b.find('#videoProgress').value;
          Object.assign(sent[0], {status: 200, responseText: JSON.stringify({id: 'v1'})});
          sent[0].onload(); await b.settle();
          const waiting = app();
          replies[`GET ${data.base}/api/videos`] = {videos: {v1: {status: 'ready', seconds: 9}}};
          b.serve(replies);
          for (const fn of timers.splice(0)) await fn();
          await b.settle();
          const ready = app();   // before saving: the scripted save answers with the old page
          replies[`PUT ${data.base}/api/page`] = {content: data.page.content};
          b.serve(replies);
          await b.fire(b.find('#saveBtn'), 'click');
          return {url: sent[0].url, progress, waiting, ready,
            saved: b.calls.find(c => c.key.startsWith('PUT')).body.content.posts[1].items};
        """)
        self.assertEqual(result["url"], ADMIN + "/api/videos?slug=alpha-collection&kind=private")
        self.assertEqual(result["progress"], 50)
        self.assertIn("处理中", result["waiting"])
        self.assertIn(ADMIN + "/api/videos/v1/poster", result["ready"])
        self.assertEqual(result["saved"][-1], {"video": "v1"})


if __name__ == "__main__":
    unittest.main()
