"""The skill's script, run as an agent runs it: a made-up WeChat article goes in, and the site's own import addresses take it."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from app.access import now
from test_wechat_import_site import LINK, ImportHarness

SCRIPT = Path(__file__).parents[1] / ".agents/skills/wechat-import/scripts/wechat_import.py"
if not SCRIPT.parents[3].is_dir():
    # A deploy.sh from before the skill tests the release that brings it, and does not hand this folder to the container.
    raise unittest.SkipTest("the .agents folder is not here")
spec = importlib.util.spec_from_file_location("wechat_import", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

HOST = "https://mmbiz.qpic.cn/sz_mmbiz_jpg/"


def jpeg(width=900, height=1200, mark=True, seed=1) -> bytes:
    """A photo: grey, with a red strip along the lowest 8% where an account's mark would be."""
    image = Image.new("RGB", (width, height), (90, 90, 90 + seed))
    if mark:
        image.paste((255, 0, 0), (0, round(height * 0.92), width, height))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=95)
    return out.getvalue()


def article(body, title="海边的下午", account="山间摄影"):
    return f"""<html><head><meta property="og:title" content="{title}"></head><body><h1 id="activity-name"> {title} </h1>
      <a id="js_name"> {account} </a><div id="js_content" style="visibility:hidden">{body}</div><p>页面底部 https://mp.weixin.qq.com/other</p>
      <img data-src="{HOST}outside/640"><script>var x = "<p>no</p>";</script></body></html>"""


def img(name):
    return f'<section><img class="rich_pages" data-src="{HOST}{name}/640?wx_fmt=jpeg&amp;from=appmsg"></section>'


class SkillHarness(ImportHarness):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        settings = patch.dict(os.environ, {"PAIDDRIVE_IMPORT_HOME": str(self.folder / "settings"), "PAIDDRIVE_IMPORT_KEY": self.key, "PAIDDRIVE_URL": "https://testserver"})
        settings.start()
        self.addCleanup(settings.stop)
        self.pages, self.pictures, self.asked = {}, {"a": jpeg(seed=1), "b": jpeg(seed=2)}, []

    def wechat(self, request):
        self.asked.append(str(request.url))
        if request.url.host == "mp.weixin.qq.com":
            return httpx.Response(200, text=self.pages[str(request.url)])
        name = request.url.path.split("/")[2]
        return httpx.Response(200, content=self.pictures[name]) if name in self.pictures else httpx.Response(404)

    def run_tool(self, *words):
        """(exit code, what it said)"""
        said = io.StringIO()
        with contextlib.redirect_stdout(said), httpx.Client(transport=httpx.MockTransport(self.wechat), follow_redirects=True) as web:
            code = tool.main([str(word) for word in words], web=web, site=self.other_client())
        return code, said.getvalue()

    def collect(self, body=None, link=LINK, **about):
        self.pages[link] = article(body if body is not None else "<p>风很大。</p>" + img("a") + img("b"), **about)
        code, said = self.run_tool("collect", link, "--out", self.folder / "out")
        self.assertEqual(code, 0, said)
        return Path(json.loads(said)["folder"])

    def post(self, folder):
        return json.loads((folder / "post.json").read_text("utf-8"))


class CollectTests(SkillHarness):
    def test_the_words_and_pictures_of_the_article_and_nothing_around_it(self):
        post = self.post(self.collect())
        self.assertEqual((post["title"], post["account"], post["source"], post["text"]), ("海边的下午", "山间摄影", LINK, "海边的下午\n\n风很大。"))
        self.assertEqual([picture["use"] for picture in post["pictures"]], [True, True])
        self.assertFalse(any("outside" in url for url in self.asked))

    def test_the_largest_copy_is_asked_for(self):
        self.collect(img("a"))
        self.assertIn(f"{HOST}a/0?wx_fmt=jpeg&from=appmsg", self.asked)

    def test_wechat_links_ids_and_invitations_go_and_the_photographer_stays(self):
        post = self.post(self.collect("<p>摄影：林一</p><p>更多照片在<a href='https://mp.weixin.qq.com/s/abc'>这里</a>，https://mp.weixin.qq.com/s/abc123 看看。</p>"
                                      "<p>今天的海很蓝。长按识别二维码关注我们！</p><p>加微信：linyi_photo88</p><p>点击阅读原文</p><mp-common-profile>名片</mp-common-profile>" + img("a")))
        self.assertEqual(post["text"], "海边的下午\n\n摄影：林一\n更多照片在这里， 看看。\n今天的海很蓝。")
        for gone in ("https://mp.weixin.qq.com/s/abc123", "长按识别二维码关注我们！", "加微信：linyi_photo88", "点击阅读原文"):
            self.assertIn(gone, post["removed"])

    def test_ordinary_sentences_are_left_alone(self):
        text = "我们在微信上聊了很久。\n请关注天气变化。\n她喜欢扫雪。"
        self.assertEqual(tool.strip_wechat(text), (text, []))

    def test_pictures_that_are_no_photos_are_left_out_with_a_reason(self):
        gif = io.BytesIO()
        Image.new("RGB", (600, 600)).save(gif, "GIF")
        self.pictures |= {"icon": jpeg(80, 80), "banner": jpeg(1000, 120), "moving": gif.getvalue()}
        post = self.post(self.collect("".join(map(img, ("a", "icon", "banner", "moving", "a")))))
        self.assertEqual([picture["use"] for picture in post["pictures"]], [True, False, False, False, False])
        self.assertTrue(all(picture["why"] for picture in post["pictures"][1:]))

    def test_a_qr_code_is_left_out(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("opencv is not installed")
        code = cv2.resize(cv2.QRCodeEncoder.create().encode("https://u.wechat.com/abc"), (600, 600), interpolation=cv2.INTER_NEAREST)
        self.pictures["qr"] = cv2.imencode(".png", cv2.copyMakeBorder(code, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=255))[1].tobytes()
        a, qr = self.post(self.collect(img("a") + img("qr")))["pictures"]
        self.assertEqual((a["use"], qr["use"]), (True, False))
        self.assertIn("二维码", qr["why"])

    def test_a_picture_post_without_an_article_body(self):
        self.pages[LINK] = """<meta property="og:title" content="两张照片"><meta property="og:description" content="海边\\x0a散步">
          <script>var nickname = htmlDecode("山间摄影"); window.picture_page_info_list = [
          {cdn_url: '%sa/0?wx_fmt=jpeg', watermark_info: {cdn_url: '%sother/0'}, width: '900'}, {share_cover: {cdn_url: '%sother/0'}, cdn_url: JsDecode('%sb/0?wx_fmt=jpeg\\x26amp;x=1')}].slice(0, 20);</script>""" % ((HOST,) * 4)
        code, said = self.run_tool("collect", LINK, "--out", self.folder / "out")
        self.assertEqual(code, 0, said)
        post = self.post(Path(json.loads(said)["folder"]))
        self.assertEqual((post["account"], post["text"], len(post["pictures"])), ("山间摄影", "两张照片\n\n海边\n散步", 2))

    def test_when_wechat_asks_for_a_check_it_says_what_to_do_and_a_saved_page_works(self):
        self.pages[LINK] = "<html><p>当前环境异常，完成验证后即可继续访问。</p></html>"
        code, said = self.run_tool("collect", LINK, "--out", self.folder / "out")
        self.assertEqual(code, 1)
        self.assertIn("--html", said)
        saved = self.folder / "saved.html"
        saved.write_text(article("<p>风很大。</p>" + img("a")), "utf-8")
        self.assertEqual(self.run_tool("collect", LINK, "--html", saved, "--out", self.folder / "out")[0], 0)

    def test_what_cannot_be_read_is_said(self):
        for page, word in (("<p>该内容已被发布者删除</p>", "删除"), (article("<p>只有字</p>"), "图片")):
            with self.subTest(word=word):
                self.pages[LINK] = page
                code, said = self.run_tool("collect", LINK, "--out", self.folder / "out")
                self.assertEqual(code, 1)
                self.assertIn(word, said)
        self.assertEqual(self.run_tool("collect", "https://example.com/s/abc", "--out", self.folder / "out")[0], 1)

    def test_pictures_come_only_from_wechat(self):
        post = self.post(self.collect(img("a") + '<img data-src="https://127.0.0.1/secret"><img data-src="https://qpic.cn.example.com/x/0">'))
        self.assertEqual(len(post["pictures"]), 1)
        self.assertFalse(any("127.0.0.1" in url or "example.com" in url for url in self.asked))


class PublishTests(SkillHarness):
    def ready(self, rights="own", **about):
        folder = self.collect(**about)
        self.ok_tool("account", about.get("account", "山间摄影"), rights)
        return folder

    def ok_tool(self, *words):
        code, said = self.run_tool(*words)
        self.assertEqual(code, 0, said)
        return said

    def prepare(self, *folders):
        """The code of what was shown."""
        return json.loads(self.ok_tool("prepare", *folders))["code"]

    def shown(self, folder):
        return [Image.open(path) for path in sorted((folder / "成品").iterdir())]

    def test_nothing_is_prepared_before_someone_said_the_pictures_may_be_used(self):
        folder = self.collect()
        code, said = self.run_tool("prepare", folder)
        self.assertEqual(code, 1)
        self.assertIn("山间摄影", said)
        self.assertFalse((folder / "成品").exists())

    def test_without_permission_the_article_is_skipped_and_the_others_go_on(self):
        refused = self.ready("none")
        other = self.ready("own", link=LINK[:-1] + "h", account="我的号")
        said = json.loads(self.ok_tool("prepare", refused, other))
        self.assertEqual([item["folder"] for item in said["posts"]], [str(other)])
        self.assertEqual(said["skipped"], [str(refused)])

    def test_the_lowest_8_percent_goes_when_the_account_agreed(self):
        for rights in ("own", "agreed"):
            with self.subTest(rights=rights):
                folder = self.ready(rights)
                self.prepare(folder)
                for image in self.shown(folder):
                    self.assertEqual(image.size, (900, 1104))
                    self.assertLess(image.convert("RGB").getpixel((450, 1095))[0], 120)

    def test_permission_to_repost_keeps_the_mark_and_names_the_account(self):
        folder = self.ready("repost")
        self.prepare(folder)
        self.assertEqual([image.size for image in self.shown(folder)], [(900, 1200)] * 2)
        self.assertIn("图文来源：山间摄影", (folder.parent / "预览.html").read_text("utf-8"))

    def test_one_picture_can_keep_its_lower_edge_or_be_left_out(self):
        folder = self.ready()
        post = self.post(folder)
        post["pictures"][0]["crop"], post["pictures"][1]["use"] = False, False
        (folder / "post.json").write_text(json.dumps(post), "utf-8")
        self.prepare(folder)
        self.assertEqual([image.size for image in self.shown(folder)], [(900, 1200)])

    def test_a_photo_taken_sideways_loses_the_edge_that_is_seen_as_the_lowest(self):
        out, turned = io.BytesIO(), Image.Exif()
        turned[0x0112] = 6
        Image.new("RGB", (1200, 900)).save(out, "JPEG", exif=turned)
        self.pictures["a"] = out.getvalue()
        folder = self.ready(body=img("a"))
        self.prepare(folder)
        self.assertEqual([image.size for image in self.shown(folder)], [(900, 1104)])

    def test_the_times_are_by_day_in_the_next_24_hours_and_half_an_hour_apart(self):
        for hour in range(0, 24, 5):
            start = 1_800_000_000 - 1_800_000_000 % 86400 + hour * 3600
            taken = [start + 6 * 3600]
            times = tool.random_times(15, start, taken, 24, random.Random(hour))
            with self.subTest(hour=hour):
                self.assertEqual(len(times), 15)
                for at in times:
                    self.assertTrue(start < at <= start + 86400)
                    minutes = (at + 8 * 3600) % 86400 // 60
                    self.assertTrue(8 * 60 <= minutes <= 23 * 60 + 30, minutes)
                every = sorted(times + taken)
                self.assertGreaterEqual(min(b - a for a, b in zip(every, every[1:])), 1800)
        self.assertNotEqual(tool.random_times(3, start, [], 24, random.Random(1)), tool.random_times(3, start, [], 24, random.Random(2)))

    def test_too_many_posts_for_one_day_need_a_longer_time(self):
        with self.assertRaisesRegex(tool.Stop, "--hours"):
            tool.random_times(60, 1_800_000_000, [], 24, random.Random(1))
        self.assertEqual(len(tool.random_times(60, 1_800_000_000, [], 96, random.Random(1))), 60)

    def test_preparing_again_keeps_the_times_that_were_shown(self):
        folder = self.ready()
        self.prepare(folder)
        at = self.post(folder)["publish_at"]
        self.prepare(folder)
        self.assertEqual(self.post(folder)["publish_at"], at)

    def test_what_was_shown_is_published_at_its_time(self):
        folder = self.ready()
        code = self.prepare(folder)
        self.ok_tool("publish", folder, "--code", code)
        listed = self.ok(self.portal("GET", "/gallery"))["posts"][0]
        self.assertEqual((listed["source"], listed["account"], listed["rights"], listed["publish_at"]), (LINK, "山间摄影", "own", self.post(folder)["publish_at"]))
        self.assertEqual(self.nobodys(), [])
        self.days = 2
        post, = self.nobodys()
        self.assertEqual((post["text"], [(p["width"], p["height"]) for p in post["pictures"]]), ("海边的下午\n\n风很大。", [(900, 1104)] * 2))

    def test_nothing_is_published_that_was_not_shown(self):
        folder = self.ready()
        code = self.prepare(folder)
        self.assertEqual(self.run_tool("publish", folder, "--code", "00000000")[0], 1)
        post = self.post(folder)
        (folder / "post.json").write_text(json.dumps({**post, "text": "换了"}), "utf-8")
        self.assertEqual(self.run_tool("publish", folder, "--code", code)[0], 1)
        (folder / "post.json").write_text(json.dumps(post), "utf-8")
        next((folder / "成品").iterdir()).write_bytes(self.pictures["a"])
        self.assertEqual(self.run_tool("publish", folder, "--code", code)[0], 1)
        self.assertEqual(self.ok(self.portal("GET", "/gallery"))["posts"], [])

    def test_publishing_again_adds_nothing_twice(self):
        folder = self.ready()
        code = self.prepare(folder)
        self.ok_tool("publish", folder, "--code", code)
        self.ok_tool("publish", folder, "--code", code)
        self.assertEqual(len(self.ok(self.portal("GET", "/gallery"))["posts"]), 1)
        self.assertIn("已经导入过", self.ok_tool("prepare", self.ready()))

    def test_taking_back_the_permission_stops_what_was_prepared(self):
        folder = self.ready()
        code = self.prepare(folder)
        self.ok_tool("account", "山间摄影", "none")
        self.assertEqual(self.run_tool("publish", folder, "--code", code)[0], 1)

    def test_a_wrong_key_is_said_and_never_shown(self):
        folder = self.ready()
        code = self.prepare(folder)
        with patch.dict(os.environ, {"PAIDDRIVE_IMPORT_KEY": "pdi_wrong"}):
            result, said = self.run_tool("publish", folder, "--code", code)
        self.assertEqual(result, 1)
        self.assertIn("密钥", said)
        self.assertNotIn("pdi_wrong", said)

    def test_a_key_is_never_sent_without_encryption(self):
        folder = self.ready()
        with patch.dict(os.environ, {"PAIDDRIVE_URL": "http://example.com"}):
            self.assertEqual(self.run_tool("prepare", folder)[0], 1)


del ImportHarness
