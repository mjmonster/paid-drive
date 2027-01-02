"""The scripts of the new app, run in Node on what they are given. Layout and the feel of swiping are looked at in a browser."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from app import social_words

NODE = shutil.which("node")
ROOT = Path(__file__).resolve().parents[1]
WORDS = {text.name: text.usual for text in social_words.TEXTS}
HER = {"name": "桃桃<b>汽水", "slug": "peach", "avatar": None, "sells": "plans", "has": False}


def picture(width=400, height=500, **more):
    return {"src": "/page-media/a", "width": width, "height": height, "tone": "#c86432", **more}


def post(**more):
    return {"id": "p1", "creator": HER, "text": "沿着河走了一圈", "at": 1, "time": "", "locked": 0, "pictures": [picture()], **more}


def run(script, **data):
    source = ("require(%s); const fs = require('fs'); const data = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
              "for (const f of ['render', 'subscribe', 'social_view']) (0, eval)(fs.readFileSync(%s + f + '.js', 'utf8'));\n"
              "const V = window.PDSocialView; V.words(data.words);\n"
              "process.stdout.write(JSON.stringify((() => {%s})()), () => process.exit(0));"
              % (json.dumps(str(ROOT / "tests/browser_stub.js")), json.dumps(str(ROOT / "app/static") + "/"), script))
    out = subprocess.run([NODE, "-e", source], input=json.dumps({"words": WORDS, **data}), capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ViewTests(unittest.TestCase):
    def test_each_post_goes_into_the_shorter_column(self):
        tall, flat = post(id="tall", pictures=[picture(100, 300)]), post(id="flat", pictures=[picture(300, 100)])
        flat2 = post(id="flat2", pictures=[picture(300, 100)])
        self.assertEqual(run("const c = V.columns(2); return data.posts.map(p => c.place(p));", posts=[tall, flat, flat2]), [0, 1, 1])

    def test_a_picture_of_unknown_size_still_has_a_place(self):
        card = run("return V.card(data.post);", post=post(pictures=[picture(None, None)]))
        self.assertIn('data-ratio="0.8"', card)

    def test_a_card_loads_the_small_copy_and_only_when_needed(self):
        card = run("return V.card(data.post);", post=post())
        self.assertIn("/page-media/a?size=feed", card)
        self.assertIn('loading="lazy"', card)
        self.assertIn('href="/p/peach/p1"', card)

    def test_names_and_texts_cannot_bring_in_markup(self):
        shown = run("return V.card(data.post) + V.viewer(data.post) + V.uploaders({subscribed: [data.her], more: []}) + V.uploader(data.her);",
                    post=post(text="<img src=x onerror=1>"), her={**HER, "signature": "<i>x", "background": None, "chat": None, "tags": ["<u>"], "pictures": [], "locked": 0, "plan": None, "bought": False, "wechat": None, "mine": False})
        for raw in ("<b>汽水", "<img src=x", "<i>x", "<u>"):
            with self.subTest(raw=raw):
                self.assertNotIn(raw, shown)

    def test_a_post_without_an_uploader_names_nobody(self):
        shown = run("return V.card(data.post) + V.viewer(data.post);", post=post(creator=None))
        self.assertIn('href="/p/-/p1"', shown)
        self.assertNotIn("/u/", shown)
        self.assertNotIn(WORDS["subscribe"], shown)

    def test_a_locked_picture_takes_a_place_of_its_own_and_offers_the_plans(self):
        shown = run("return V.viewer(data.post);", post=post(locked=2))
        self.assertEqual(shown.count(WORDS["locked"]), 2)
        self.assertEqual(shown.count('<span class="s-dot'), 3)
        self.assertIn('data-do="plans"', shown)

    def test_sold_once_leads_to_her_own_page_and_not_on_sale_has_no_button(self):
        once = run("return V.viewer(data.post);", post=post(locked=1, creator={**HER, "sells": "once"}))
        self.assertIn('href="/c/peach#buy"', once)
        closed = run("return V.viewer(data.post);", post=post(locked=1, creator={**HER, "sells": None}))
        self.assertNotIn(WORDS["locked_button"], closed)

    def test_who_has_her_posts_already_is_not_asked_to_subscribe(self):
        self.assertNotIn(WORDS["subscribe"] + "<", run("return V.viewer(data.post);", post=post(creator={**HER, "has": True})))

    def test_many_pictures_are_counted_instead_of_dotted(self):
        shown = run("return V.viewer(data.post);", post=post(locked=20))
        self.assertNotIn('class="s-dot', shown)
        self.assertIn("1 / 21", shown)

    def test_where_a_swipe_ends(self):
        ends = run("return data.swipes.map(([i, n, dx, ms]) => V.settle(i, n, dx, 360, ms));", swipes=[
            [0, 3, -120, 900], [1, 3, 120, 900], [0, 3, -40, 900], [0, 3, -40, 100], [0, 3, 200, 900], [2, 3, -200, 900], [1, 3, 3, 50]])
        self.assertEqual(ends, [1, 0, 0, 1, 0, 2, 1])

    def test_what_is_seen_first_on_her_page_does_not_wait(self):
        her = {**HER, "avatar": "face", "signature": "", "background": "/page-media/bg", "chat": None, "tags": [], "pictures": [picture()], "locked": 0, "plan": None, "bought": False, "wechat": None, "mine": False}
        self.assertNotIn("lazy", run("return V.uploader(data.her);", her=her))

    def test_the_first_cards_in_chat_and_mine_do_not_wait_but_later_ones_do(self):
        her = {**HER, "avatar": "face", "signature": "", "background": "/page-media/bg", "chat": None}
        few, many = run("return [[data.her], Array(5).fill(data.her)].map(subscribed => V.uploaders({subscribed, more: []}));", her=her)
        self.assertNotIn("lazy", few)
        self.assertIn("lazy", many)
        sub = {"name": "x", "days_left": 6, "expires_at": 1798200000, "features": [], "daily_replies": 0, "creator": her}
        self.assertNotIn("lazy", run("return V.me(data.mine);", mine={"user": {"username": "a", "nickname": "b", "email": None}, "pages": [], "subscriptions": [sub]}))

    def test_the_chat_page_is_a_plain_list_of_faces_without_big_pictures(self):
        her = {**HER, "avatar": "face", "signature": "晚点见", "background": "/page-media/bg", "chat": "/c/peach/chat"}
        shown = run("return V.uploaders({subscribed: [data.her], more: [data.her]});", her=her)
        self.assertNotIn("/page-media/bg", shown)
        self.assertEqual(shown.count('class="s-row"'), 2)
        self.assertEqual(shown.count('href="/c/peach/chat"'), 1)   # only who they subscribe to has the chat button here

    def test_the_other_uploaders_are_folded_away_only_for_who_subscribes_to_someone(self):
        her = {**HER, "signature": "", "background": None, "chat": None}
        shown = run("return [V.uploaders({subscribed: [], more: [data.her]}), V.uploaders({subscribed: [data.her], more: [data.her]})];", her=her)
        self.assertEqual([part.count(" hidden") for part in shown], [0, 1])

    def test_the_blanks_in_a_text_are_filled(self):
        mine = {"user": {"username": "fan_0482", "nickname": "糖糖", "email": None}, "pages": [], "subscriptions": [
            {"name": "内容会员", "days_left": 6, "expires_at": 1798200000, "features": ["posts"], "daily_replies": 0, "creator": None}]}
        shown = run("return V.me(data.mine);", mine=mine)
        self.assertIn("用户名 fan_0482，只有你能看到", shown)
        self.assertIn("还剩 6 天", shown)
        self.assertNotRegex(shown, r"\{[^}]*\}")

    def test_every_text_the_scripts_use_is_one_the_admin_can_change(self):
        import re
        used = set(re.findall(r"\b[wt]\('(\w+)'", "".join((ROOT / "app/static" / name).read_text("utf-8") for name in ("social_view.js", "social_poll.js", "social_talk.js", "social.js"))))
        self.assertTrue(used)
        self.assertEqual(used - set(WORDS), set())
        said_by_the_server = set(re.findall(r'"(refused_\w+)"', "".join((ROOT / "app" / name).read_text("utf-8") for name in ("direct_rules.py", "direct_web.py"))))
        self.assertEqual(said_by_the_server - set(WORDS), set())
        self.assertEqual(set(WORDS) - used - said_by_the_server, set())

    def test_the_portal_warns_while_nobody_can_register(self):
        from test_page_scripts import run as browser
        shown = browser("""
          await b.load(data.root + '/static/render.js', data.root + '/admin_static/social.js');
          const at = async (stage, accounts_open) => {
            const state = {stage, accounts_open, preview: null, words: {}, fields: [], backgrounds: [], uploaders: [], top: {creators: [], posts: 3}, top_most: {creators: 10, posts: 10}};
            await PDSocialAdmin.open(b.find('#root'), {api: async path => path.endsWith('gallery') ? {posts: []} : state, active: () => true, base: '', toast() {}});
            return b.find('#soStage').innerHTML.includes('还不能注册'); };
          return [await at('off', false), await at('preview', false), await at('on', false), await at('off', true), await at('on', true)];""", root=str(ROOT / "app"))
        self.assertEqual(shown, [True, True, True, False, False])

    def test_the_pages_hold_no_chinese_text_of_their_own(self):
        import re
        for name in ("social_view.js", "social_poll.js", "social_talk.js", "social.js", "social.html"):
            source = re.sub(r"/\*.*?\*/|<!--.*?-->|(?<!:)//[^\n]*", "", (ROOT / "app/static" / name).read_text("utf-8"), flags=re.S)
            blanks = re.sub(r"\b(?:人数|天数|套餐|价格|用户名|日期|数量|原因)\b", "", source)
            with self.subTest(name=name):
                self.assertEqual(re.findall(r"[\u4e00-\u9fff]+", blanks), [])
