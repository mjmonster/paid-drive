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
              "(async () => {%s})().then(r => process.stdout.write(JSON.stringify(r), () => process.exit(0)), e => {console.error(e); process.exit(1);})"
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

    # Post 1 is locked. `upload` picks files through the real file input; saved() is what 保存 sends.
    PICTURES = """
      const json = JSON.parse; JSON.parse = v => typeof v === 'string' ? json(v) : v;   // the stub parses every body; these are files
      b.find('#fileInput').click = () => {};
      let sent = 0;
      const upload = async (button, ...sizes) => {
        await b.click('edit', button);
        const inner = globalThis.fetch;
        globalThis.fetch = async (path, options) => path.includes('/api/uploads')
          ? {ok: true, status: 200, json: async () => ({id: 'new-' + ++sent})} : inner(path, options);
        await b.fire(b.find('#fileInput'), 'change', {target: {files: sizes.map(size => ({name: 'a.png', size, type: 'image/png'}))}});
        globalThis.fetch = inner;
      };
      const saved = async () => {
        await b.fire(b.find('#saveBtn'), 'click');
        return b.calls.filter(c => c.key.startsWith('PUT')).at(-1).body.content.posts;
      };
    """

    def pictures(self, script, items, post=1):
        self.edit("alpha-collection", lambda c: c["posts"][post].update(items=items))
        return self.open(self.PICTURES + script)

    def test_the_first_picture_of_a_locked_post_is_the_preview(self):
        posts = self.pictures("await upload({edit: 'add-images', i: '1'}, 9, 9, 9); return saved();", [])
        self.assertEqual(posts[1]["items"], [{"media": "new-1", "preview": True}, {"media": "new-2"}, {"media": "new-3"}])

    def test_pictures_added_later_stay_locked_even_when_the_preview_was_cancelled(self):
        posts = self.pictures("await upload({edit: 'add-images', i: '1'}, 9); return saved();", ["image-4"])
        self.assertEqual(posts[1]["items"], ["image-4", {"media": "new-1"}])

    def test_pictures_in_a_free_post_carry_no_preview_mark(self):
        posts = self.pictures("await upload({edit: 'add-images', i: '0'}, 9); return saved();", [], post=0)
        self.assertEqual(posts[0]["items"], [{"media": "new-1"}])

    def test_changing_a_preview_picture_keeps_it_the_preview(self):
        posts = self.pictures("""
          await upload({edit: 'replace-image', i: '1', j: '0'}, 9);
          await upload({edit: 'replace-image', i: '1', j: '1'}, 9);
          return saved();
        """, [{"item": "image-4", "preview": True}, "image-5"])
        self.assertEqual(posts[1]["items"], [{"media": "new-1", "preview": True}, {"media": "new-2"}])

    def test_locking_a_free_post_leaves_its_first_picture_as_the_preview(self):
        posts = self.pictures("await b.click('edit', {edit: 'toggle-lock', i: '0'}); return saved();", ["image-1", "image-2"], post=0)
        self.assertEqual((posts[0]["locked"], posts[0]["items"]), (True, [{"item": "image-1", "preview": True}, "image-2"]))

    def test_the_editor_sends_pictures_up_to_5_mb(self):
        result = self.pictures("""
          await upload({edit: 'add-images', i: '1'}, 5 * 1024 * 1024);
          const within = sent;
          await upload({edit: 'add-images', i: '1'}, 5 * 1024 * 1024 + 1);
          return {within, sent, message: b.find('#toast').textContent};
        """, [])
        self.assertEqual((result["within"], result["sent"]), (1, 1))
        self.assertIn("5 MB", result["message"])

    def test_an_unlocked_post_is_called_public_not_free(self):
        result = self.open("""
          const bars = [], create = document.createElement;
          const article = i => ({...create('article'), dataset: {postIndex: i}, prepend: bar => bars.push(bar.innerHTML)});
          b.find('#app').querySelectorAll = s => s === '[data-post-index]' ? [article('0'), article('1')] : [];
          await b.click('view', {view: 'edit'});
          await b.click('edit', {edit: 'toggle-lock', i: '1'});
          return {bars: bars.slice(0, 2), message: b.find('#toast').textContent};
        """)
        self.assertIn("🔓 公开", result["bars"][0])
        self.assertIn("🔒 付费", result["bars"][1])
        self.assertIn("改成公开", result["message"])
        self.assertNotIn("免费", json.dumps(result, ensure_ascii=False))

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
