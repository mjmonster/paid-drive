"""Which price each purchase button on page A sells, checked by running the real page
renderer (app/static/render.js) under Node on what /api/bootstrap returns.

With level 1 on, the big price card and the locked posts sell the
posts only; WeChat is sold at the top: by the small green button and, when the admin
adds them, the sell-point badges.
Skipped where Node is not installed (the renderer is browser JavaScript).
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from test_page_admin import ADMIN, ORIGIN, PNG
from test_tiers import TierHarness

NODE = shutil.which("node")
RENDER_JS = Path(__file__).resolve().parents[1] / "app" / "static" / "render.js"
RUNNER = """
const fs = require('fs');
globalThis.window = globalThis;
eval(fs.readFileSync(process.argv[1], 'utf8'));
const data = JSON.parse(fs.readFileSync(0, 'utf8'));
const items = new Map((data.collection.items || []).map(i => [i.id, i]));
const level = data.access.level;
const ctx = {
  editing: false, unlocked: Boolean(level), wechat: level === 'wechat', pending: false,
  orderReference: data.access.order_reference, downloadUrl: data.collection.download_url, mediaUrl: id => '/page-media/' + id,
  item: id => items.get(id), itemUrl: id => (items.get(id) || {}).url || '',
};
process.stdout.write(JSON.stringify({page: PDPage.render(data.page, ctx)}));
"""


def tiers(html):
    return re.findall(r'data-action="purchase" data-tier="(\w+)"', html)


def part(html, start, end):
    return html[html.index(start):html.index(end, html.index(start))] if start in html else ""


@unittest.skipUnless(NODE, "Node is needed to run the page renderer")
class PurchaseButtonTests(TierHarness):
    def render(self):
        data = self.view()
        out = subprocess.run([NODE, "-e", RUNNER, str(RENDER_JS)], input=json.dumps(data),
                             capture_output=True, text=True, check=True)
        result = json.loads(out.stdout)
        page = result["page"]
        return {"hero": part(page, '<header class="hero">', "</header>"),
                "card": part(page, '<div class="pay-card">', "</section>"),
                "posts": part(page, "data-posts", "</section>"),
                "peers": part(page, "data-peers", "</section>"), "page": page}

    def test_visitors_get_wechat_only_from_the_top_button(self):
        r = self.render()
        self.assertEqual(tiers(r["hero"]), ["wechat"])
        self.assertEqual(tiers(r["card"]), ["content"])
        self.assertRegex(r["card"], r'class="pay-price"><i>¥</i><span[^>]*>9</span>')
        self.assertEqual(set(tiers(r["posts"])), {"content"})
        self.assertNotIn("整套 ZIP", r["page"])

    def pin(self, *keep):
        """Pin the locked post; with ``keep`` only the posts at those positions stay on the page."""
        content = self.client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"}).json()["content"]
        content["posts"][1]["pinned"] = True
        content["posts"] = [content["posts"][i] for i in keep] if keep else content["posts"]
        saved = self.save(content, self.login())
        self.assertEqual(saved.status_code, 200, saved.text)

    def test_a_pinned_post_has_its_own_section_above_the_latest_posts(self):
        self.assertNotIn("置顶", self.render()["page"])
        self.pin()
        page = self.render()["page"]
        pinned, latest = part(page, "data-pinned", "</section>"), part(page, "data-posts", "</section>")
        self.assertLess(page.index("置顶"), page.index("最新动态"))
        self.assertIn('data-post-index="1"', pinned)
        self.assertEqual(set(tiers(pinned)), {"content"})   # still locked, still sells
        self.assertIn('data-post-index="0"', latest)
        self.assertNotIn('data-post-index="1"', latest)     # moved, not shown twice

    def test_no_empty_latest_section_when_the_only_post_is_pinned(self):
        self.pin(1)
        page = self.render()["page"]
        self.assertIn("data-pinned", page)
        self.assertNotIn("最新动态", page)

    def badges(self):
        """The sell-point badges as drawn: [(element, action, tier)]."""
        found = re.findall(r'<(\w+)[^>]*class="hl"([^>]*)>', self.render()["hero"])
        attribute = lambda attributes, name: (re.findall(rf'data-{name}="(\w+)"', attributes) or [None])[0]
        return [(element, attribute(rest, "action"), attribute(rest, "tier")) for element, rest in found]

    def test_badges_are_real_buttons_that_sell_wechat_until_it_is_bought(self):
        content = self.admin_page()["content"]
        content["profile"]["highlights"] = [{"icon": "chat", "title": "语音聊天", "sub": ""}]
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        self.assertEqual(self.badges(), [("button", "purchase", "wechat")])
        self.order("content")
        self.assertEqual(self.badges(), [("button", "purchase", "wechat")])
        self.buyer = self.other_client()
        self.order("wechat")
        self.assertEqual(self.badges(), [("button", "contact", None)])
        self.buyer = self.other_client()
        self.client.patch(ADMIN + "/api/creators/alpha", json={"status": "draft"}, headers={"X-CSRF-Token": self.csrf, **ORIGIN})
        self.assertEqual(self.badges(), [("div", None, None)])

    def test_content_buyers_are_offered_wechat_only_at_the_top(self):
        self.order("content")
        r = self.render()
        self.assertEqual(tiers(r["hero"]), ["wechat"])
        self.assertEqual(r["card"], "")

    def test_buyers_always_find_the_zip_and_their_order_number_on_the_page(self):
        for tier in ("content", "wechat"):
            with self.subTest(tier):
                self.buyer = self.other_client()
                order = self.order(tier).json()
                r = self.render()
                self.assertIn('href="/files/alpha/v1/download"', r["page"])
                self.assertIn(order["reference"], r["page"])

    def test_a_page_that_is_not_for_sale_offers_no_purchase(self):
        self.client.patch(ADMIN + "/api/creators/alpha", json={"status": "draft"}, headers={"X-CSRF-Token": self.csrf, **ORIGIN})
        r = self.render()
        self.assertEqual((tiers(r["page"]), r["card"]), ([], ""))
        self.assertIn("暂未开放", r["posts"])

    def test_the_creator_row_links_to_the_other_pages(self):
        self.assertEqual(re.findall(r'href="([^"]+)"', self.render()["peers"]), ["/c/beta-collection"])

    def test_visitors_see_which_picture_is_the_preview_and_buyers_do_not(self):
        content = self.admin_page()["content"]
        content["posts"][1]["items"] = [{"item": "image-4", "preview": True}, "image-5"]
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        posts = self.render()["posts"]
        self.assertEqual(re.findall(r'<img src="([^"?]+)[^>]*><span class="preview-tag">预览</span>', posts), ["/media/alpha/v1/image-4"])
        self.order("content")
        self.assertNotIn("预览</span>", self.render()["posts"])

    def locked_post(self, previews, hidden):
        """The locked post's picture grids for a visitor: [(columns, tiles)], a tile being 'preview', 'locked' or '+N'."""
        data = self.view()
        data["page"]["posts"] = [{**data["page"]["posts"][1], "items": [{"media": f"m{i}", "preview": True} for i in range(previews)],
                                  "locked_count": hidden, "locked_videos": []}]
        out = subprocess.run([NODE, "-e", RUNNER, str(RENDER_JS)], input=json.dumps(data), capture_output=True, text=True, check=True)
        posts = part(json.loads(out.stdout)["page"], "data-posts", "</section>")
        self.assertEqual(tiers(posts), ["content"], "the unlock button is there once")
        grids = []
        for piece in posts.split('<div class="grid grid-')[1:]:
            tiles = re.findall(r'class="ph (has-img|ph-[a-f])".*?(\+\d+</span>|(?=class="ph )|$)', piece, re.S)
            grids.append((int(piece[0]), ["preview" if kind == "has-img" else more[:-7] or "locked" for kind, more in tiles]))
        return grids

    def test_previews_and_locked_pictures_share_one_grid(self):
        self.assertEqual(self.locked_post(1, 8), [(3, ["preview"] + ["locked"] * 8)])
        self.assertEqual(self.locked_post(1, 1), [(2, ["preview", "locked"])])
        self.assertEqual(self.locked_post(0, 9), [(3, ["locked"] * 9)])

    def test_the_shared_grid_stops_at_nine_and_counts_the_rest(self):
        self.assertEqual(self.locked_post(1, 20), [(3, ["preview"] + ["locked"] * 7 + ["+13"])])

    def test_a_post_showing_every_picture_still_offers_its_locked_text(self):
        self.assertEqual(self.locked_post(2, 0), [(2, ["preview", "preview"])])

    def test_with_one_price_every_button_sells_wechat(self):
        content = self.admin_page()["content"]
        content["content_price_cents"] = None
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        r = self.render()
        self.assertEqual(tiers(r["card"]), ["wechat"])
        self.assertRegex(r["card"], r'class="pay-price"><i>¥</i><span[^>]*>12</span>')

    def test_the_price_card_can_be_switched_off_while_the_other_buttons_still_sell(self):
        content = self.admin_page()["content"]
        content["offer"]["on"] = False
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        r = self.render()
        self.assertEqual(r["card"], "")
        self.assertEqual(tiers(r["hero"]), ["wechat"])
        self.assertEqual(set(tiers(r["posts"])), {"content"})
        self.assertEqual(self.order("content").status_code, 200)

    def test_a_page_saved_before_the_switch_keeps_its_price_card(self):
        content = self.admin_page()["content"]
        content["offer"].pop("on", None)
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        self.assertIs(self.admin_page()["content"]["offer"]["on"], True)
        self.assertEqual(tiers(self.render()["card"]), ["content"])

    def test_row_avatars_are_small_and_wait_until_they_scroll_into_view(self):
        media = self.client.post(ADMIN + "/api/uploads", params={"slug": "beta-collection"}, content=PNG, headers={"X-CSRF-Token": self.csrf, **ORIGIN}).json()["id"]
        page = self.client.get(ADMIN + "/api/page", params={"slug": "beta-collection"}).json()["content"]
        page["profile"]["avatar"] = media
        self.client.put(ADMIN + "/api/page", params={"slug": "beta-collection"}, json={"content": page}, headers={"X-CSRF-Token": self.csrf, **ORIGIN})
        self.assertRegex(self.render()["peers"], r'<img src="/page-media/\w+\?size=avatar"[^>]* loading="lazy"')


if __name__ == "__main__":
    unittest.main()
