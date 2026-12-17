"""Which price each purchase button on page A sells, checked by running the real page
renderer (app/static/render.js) under Node on what /api/bootstrap returns.

With level 1 on, the big price card, the bottom bar and the locked posts sell the
posts only; the small green button at the top is the one place that sells WeChat.
Skipped where Node is not installed (the renderer is browser JavaScript).
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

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
  orderReference: 'R1', downloadUrl: '', mediaUrl: id => '/page-media/' + id,
  item: id => items.get(id), itemUrl: id => (items.get(id) || {}).url || '',
};
process.stdout.write(JSON.stringify({page: PDPage.render(data.page, ctx), dock: PDPage.dock(data.page, ctx)}));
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
                "dock": result["dock"]}

    def test_visitors_get_wechat_only_from_the_top_button(self):
        r = self.render()
        self.assertEqual(tiers(r["hero"]), ["wechat"])
        self.assertEqual(tiers(r["card"]), ["content"])
        self.assertRegex(r["card"], r'class="pay-price"><i>¥</i><span[^>]*>9</span>')
        self.assertEqual(set(tiers(r["posts"])), {"content"})
        self.assertEqual(tiers(r["dock"]), ["content"])
        self.assertIn("<span>9</span>", r["dock"])

    def test_content_buyers_are_offered_wechat_only_at_the_top(self):
        self.order("content")
        r = self.render()
        self.assertEqual(tiers(r["hero"]), ["wechat"])
        self.assertEqual(r["card"], "")
        self.assertEqual(tiers(r["dock"]), [])

    def test_with_one_price_every_button_sells_wechat(self):
        content = self.admin_page()["content"]
        content["content_price_cents"] = None
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        r = self.render()
        self.assertEqual(tiers(r["card"]), ["wechat"])
        self.assertRegex(r["card"], r'class="pay-price"><i>¥</i><span[^>]*>12</span>')
        self.assertEqual(tiers(r["dock"]), ["wechat"])
        self.assertIn("<span>12</span>", r["dock"])


if __name__ == "__main__":
    unittest.main()
