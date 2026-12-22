"""The real browser scripts (app/static, app/admin_static) run under Node on what the
server returns. Skipped where Node is not installed.
"""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from test_creators import CreatorHarness
from test_page_admin import ADMIN

NODE = shutil.which("node")
ROOT = Path(__file__).resolve().parents[1]


def run(script, **data):
    source = ("const b = require(%s); const data = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n"
              "(async () => {%s})().then(r => process.stdout.write(JSON.stringify(r)), e => {console.error(e); process.exit(1);})"
              % (json.dumps(str(ROOT / "tests/browser_stub.js")), script))
    files = {name: str(ROOT / "app" / path) for name, path in (
        ("render", "static/render.js"), ("app", "static/app.js"), ("creators", "admin_static/creators.js"),
        ("editor", "admin_static/editor.js"))}
    out = subprocess.run([NODE, "-e", source], input=json.dumps({"files": files, "base": ADMIN, **data}),
                         capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class EditorScriptTests(CreatorHarness):
    OPEN = """
      b.find('#editorScript').dataset.base = data.base;
      b.serve({[`GET ${data.base}/api/me`]: {csrf_token: 'x'}, [`GET ${data.base}/api/page`]: data.page,
        [`PUT ${data.base}/api/page`]: {content: data.page.content}, [`GET ${data.base}/api/creators`]: data.creators,
        [`PATCH ${data.base}/api/creators/alpha`]: data.creators});
      await b.load(data.files.render, data.files.creators, data.files.editor);
    """

    def open(self, script, **data):
        return run(self.OPEN + script, page=self.admin_page(), creators=self.client.get(ADMIN + "/api/creators").json(), **data)

    def test_removing_an_image_can_be_saved(self):
        image = self.upload(self.csrf).json()["id"]
        self.edit("alpha-collection", lambda c: c["cover"].update(image=image))
        result = self.open("""
          await b.click('edit', {edit: 'remove-media'}, {'.media-bar': {dataset: {slot: 'cover.image'}}});
          const disabled = b.find('#saveBtn').disabled;
          await b.fire(b.find('#saveBtn'), 'click');
          return {disabled, saved: b.calls.find(c => c.key.startsWith('PUT'))?.body.content.cover.image};
        """)
        self.assertEqual(result, {"disabled": False, "saved": None})

    def test_the_creators_tab_lists_everyone_and_says_what_a_draft_needs(self):
        self.create()
        html = self.open("await b.click('view', {view: 'creators'}); return b.find('#app').innerHTML;")
        self.assertIn("小夏", html)
        self.assertIn('value="alpha-collection"', html)
        self.assertRegex(html, "还差.*价格")

    def test_editing_a_page_from_the_list_ends_in_that_pages_editor(self):
        self.create()
        page = self.client.get(ADMIN + "/api/page", params={"slug": "xiaoxia"}).json()
        html = self.open("""
          await b.click('view', {view: 'creators'});
          b.serve({[`GET ${data.base}/api/page`]: data.next, [`GET ${data.base}/api/creators`]: data.creators});
          await b.click('creator', {creator: 'edit', id: data.next.collection.id});
          return b.find('#app').innerHTML;
        """, next=page)
        self.assertIn('data-field="price"', html)

    def test_removing_a_creator_takes_two_clicks(self):
        result = self.open("""
          await b.click('view', {view: 'creators'});
          const button = {creator: 'removed', id: 'alpha'};
          await b.click('creator', button);
          const first = b.calls.filter(c => c.key.startsWith('PATCH')).length;
          await b.click('creator', button);
          return {first, sent: b.calls.filter(c => c.key.startsWith('PATCH')).map(c => c.body)};
        """)
        self.assertEqual(result, {"first": 0, "sent": [{"status": "removed"}]})


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ScrollCueTests(CreatorHarness):
    def cue_shown(self, pay_top, button=".pay-btn"):
        return run("""
          location.pathname = '/c/beta-collection';
          b.find('#scrollCue').rect = {left: 370, right: 416, top: 856, bottom: 914};
          b.find('#app ' + data.button).rect = {left: 30, right: 400, top: data.top, bottom: data.top + 44};
          b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}});
          await b.load(data.files.render, data.files.app);
          return b.find('#scrollCue').classList.contains('is-on');
        """, page=self.visit("beta-collection").json(), top=pay_top, button=button)

    def test_the_cue_steps_aside_when_it_would_cover_the_pay_button(self):
        self.assertEqual((self.cue_shown(816), self.cue_shown(806), self.cue_shown(950)), (False, False, True))

    def test_the_cue_steps_aside_for_a_buyers_zip_button_too(self):
        self.assertFalse(self.cue_shown(816, ".owned-card .btn"))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ParkedOrderTests(CreatorHarness):
    """An unfinished payment on one creator's page, then a tap on another creator."""

    def visit_beta_with_parked_order(self, order):
        page = self.visit("beta-collection").json()
        page["site"]["mode"] = "live"
        return run("""
          location.pathname = '/c/beta-collection';
          b.store.set('paiddrive.pendingOrder', 'o1');
          b.serve({'GET /api/bootstrap': data.page, 'POST /api/orders/o1/refresh': data.order, 'POST /api/stats/event': {}});
          await b.load(data.files.render, data.files.app);
          await b.fire(document, 'visibilitychange');
          await b.click('action', {action: 'purchase', tier: 'wechat'});
          return {modal: b.find('#modalContent').innerHTML, bootstraps: b.calls.filter(c => c.key === 'GET /api/bootstrap').length};
        """, page=page, order=order)

    def test_a_pending_order_from_another_page_does_not_take_over_checkout(self):
        order = {"id": "o1", "reference": "R1", "status": "pending", "collection_slug": "alpha-collection", "pay_url": "https://pay/1"}
        modal = self.visit_beta_with_parked_order(order)["modal"]
        self.assertIn('data-form="checkout"', modal)
        self.assertNotIn("R1", modal)

    def test_a_pending_order_for_this_page_is_still_offered(self):
        order = {"id": "o1", "reference": "R1", "status": "pending", "collection_slug": "beta-collection", "pay_url": "https://pay/1"}
        self.assertIn("R1", self.visit_beta_with_parked_order(order)["modal"])

    def test_a_parked_order_that_was_paid_opens_what_was_bought(self):
        order = {"id": "o1", "reference": "R1", "status": "paid", "collection_slug": "alpha-collection", "pay_url": None}
        self.assertEqual(self.visit_beta_with_parked_order(order)["bootstraps"], 2)


if __name__ == "__main__":
    unittest.main()
