"""The portal's forms for the choosing page, an uploader's introduction and her fee, run under Node on what the server returns."""
import unittest

from test_companion_choose import ChooseHarness
from test_page_admin import ADMIN
from test_page_scripts import NODE, ROOT, run

ADMIN_JS = ROOT / "app/admin_static"


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class ChooseEditorTests(ChooseHarness):
    OPEN = """
      const toasts = [], sent = [], root = b.find('#box');
      await b.load(data.files.render, data.assets + '/companion_look.js', data.dir + '/companion_choose_editor.js');
      const ctx = {slug: 'alpha-collection', toast: (m, bad) => toasts.push([m, Boolean(bad)]), media: id => '/m/' + id, upload: async file => 'new-' + file.name, saved: async () => sent.push(['told']),
        api: async (path, {method = 'GET', body} = {}) => { if (method !== 'GET') sent.push([method, path.split('?')[0], JSON.parse(JSON.stringify(body))]); return path.includes('chooser') ? data.chooser : {...data.about, intro: body}; }};
      const input = (form, name, value, type = 'text') => { const target = {name, value, type, checked: value === true, closest: s => s === form ? target : null}; return b.fire(document, 'input', {target}); };
      const submit = form => { const target = {id: form.slice(1), closest: s => s === form ? target : null}; return b.fire(document, 'submit', {target}); };
    """

    def editor(self, script, **data):
        return run(self.OPEN + script, dir=str(ADMIN_JS), assets=str(ROOT / "app/static"), **data)

    def test_the_introduction_opens_filled_in_and_what_is_typed_is_what_the_server_accepts(self):
        about = self.companion()
        result = self.editor("""
          PDIntroEditor.open(root, ctx, {intro: data.about.intro, usual: data.about.usual_intro, name: '小<阿>', avatar: 'a1', tuning: data.about.tuning, saved: false});
          const first = root.innerHTML;
          for (const [name, value, type] of [['line', '来聊云'], ['tags', '爱拍云，慢热, 散步'], ['bio', '喜欢傍晚。'], ['talk.1', '真的假的'], ['y', '20', 'range']]) await input('#introForm', name, value, type);
          const phone = b.find('#introScreen').innerHTML;
          await submit('#introForm');
          return {first, phone, sent, toasts};
        """, about=about)
        for text in ("什么都能聊", "草稿", "上传图片", "小&lt;阿&gt;"):
            self.assertIn(text, result["first"] + result["phone"])
        for text in ("来聊云", "爱拍云", "喜欢傍晚", "真的假的"):
            self.assertIn(text, result["phone"])
        method, path, body = result["sent"][0]
        self.assertEqual((method, path, body["tags"], body["y"]), ("PUT", "/api/companion/intro", ["爱拍云", "慢热", "散步"], 20))
        self.assertEqual(self.call("PUT", "/api/companion/intro?slug=alpha-collection", body).status_code, 200)
        self.assertEqual(result["sent"][1], ["told"])

    def test_a_picture_can_be_uploaded_or_her_avatar_used_again(self):
        result = self.editor("""
          PDIntroEditor.open(root, ctx, {intro: data.about.intro, usual: data.about.usual_intro, name: '阿', avatar: 'a1', tuning: data.about.tuning, saved: true});
          const target = {files: [{name: 'x', size: 9}], closest: s => s === '#introFile' ? target : null};
          await b.fire(document, 'change', {target}); await submit('#introForm');
          await b.click('intro', {intro: 'avatar'}); await submit('#introForm');
          return sent.filter(call => call[0] === 'PUT').map(call => call[2].media);
        """, about=self.companion())
        self.assertEqual(result, ["new-x", None])

    def test_the_choosing_page_is_arranged_and_shown_beside_the_form(self):
        self.open_up()
        result = self.editor("""
          await PDChooserEditor.open(root, ctx); await b.settle();
          const first = root.innerHTML + b.find('#chooserPeople').innerHTML, before = b.find('#chooserScreen').innerHTML;
          await input('#chooserForm', 'title', '想和谁聊');
          await b.click('chooser', {chooser: 'down', id: 'alpha'});
          const phone = b.find('#chooserScreen').innerHTML;
          await submit('#chooserForm');
          return {first, before, phone, sent};
        """, chooser=self.chooser())
        for text in ("选一位来聊", "所有UP主共用", "¥9.9", "20 条"):
            self.assertIn(text, result["first"])
        self.assertIn("想和谁聊", result["phone"])
        self.assertNotIn("data-do", result["phone"])   # a picture of the page, not the page
        body = result["sent"][0][2]
        self.assertEqual((body["title"], body["order"][:2]), ("想和谁聊", ["beta", "alpha"]))
        self.assertEqual(self.call("PUT", "/api/companion/chooser", body).status_code, 200)

    def test_the_page_is_switched_on_and_off_at_once_without_saving_or_losing_what_is_being_typed(self):
        self.open_up()
        result = self.editor("""
          await PDChooserEditor.open(root, ctx); await b.settle();
          const before = b.find('#chooserSwitch').innerHTML;
          await input('#chooserForm', 'title', '还没保存');
          data.chooser = {...data.chooser, chooser: {...data.chooser.chooser, on: false}};
          await b.click('chooser', {chooser: 'on'}); await b.settle();
          const off = b.find('#chooserSwitch').innerHTML, screen = b.find('#chooserScreen').innerHTML, sent1 = sent.at(-1);
          await submit('#chooserForm');
          return {before, off, screen, sent1, later: sent.at(-1)};
        """, chooser=self.chooser())
        self.assertIn('aria-checked="true"', result["before"])
        self.assertIn("已开启", result["before"])
        self.assertIn('aria-checked="false"', result["off"])
        self.assertIn("直接", result["off"])
        self.assertIn("解锁", result["screen"])        # what a fan gets instead: her introduction
        self.assertIn("ac-detail", result["screen"])
        self.assertEqual((result["sent1"][2]["on"], result["sent1"][2]["title"]), (False, "选一位来聊"))
        self.assertEqual((result["later"][2]["on"], result["later"][2]["title"]), (False, "还没保存"))
        self.assertEqual(self.call("PUT", "/api/companion/chooser", result["sent1"][2]).status_code, 200)

    def test_someone_who_is_not_ready_is_listed_with_the_reason_and_cannot_be_shown(self):
        self.open_up("alpha-collection")
        html = self.editor("await PDChooserEditor.open(root, ctx); await b.settle(); return [b.find('#chooserPeople').innerHTML, b.find('#chooserScreen').innerHTML];", chooser=self.chooser())
        self.assertIn("还差", html[0])
        self.assertRegex(html[0], r'data-id="beta"[^>]*disabled')
        self.assertEqual(html[1].count("ac-person-words"), 1)


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class StylesTests(ChooseHarness):
    def test_the_new_scripts_are_served_to_the_portal_only(self):
        self.assertEqual(self.client.get(ADMIN + "/companion-choose-editor.js").status_code, 200)
        self.assertIn("companion-choose-editor.js", self.client.get(ADMIN).text)
        self.assertEqual(self.client.get("/assets/companion_choose_editor.js").status_code, 404)
