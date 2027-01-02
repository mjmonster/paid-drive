"""The import key and imported posts in the portal's 「新版」 tab, with the real script under Node."""
import unittest

import test_account_page as pages
from test_page_scripts import NODE
from test_wechat_import_site import HER, LINK, ImportHarness

pages.FILES["social_admin"] = "admin_static/social.js"


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ImportTabTests(ImportHarness):
    def tab(self, script, **data):
        return pages.run("""b.serve({}); await b.load(data.files.render, data.files.social_admin); const calls = [];
          const api = async (path, {method = 'GET'} = {}) => { calls.push([method, path]); return structuredClone(path.endsWith('/gallery') ? data.posts : method === 'POST' ? {...data.social, key: 'pdi_<new>'} : method === 'DELETE' ? {...data.social, import_key_at: null} : data.social); };
          await PDSocialAdmin.open(b.find('#app'), {api, base: '/portal', toast() {}, active: () => true}); await b.settle();
          const part = () => b.find('#soImport').innerHTML, press = so => b.click('so', {so});""" + script,
                         social=self.ok(self.portal("GET")), posts=self.ok(self.portal("GET", "/gallery")), **data)

    def test_the_first_key_takes_one_tap_and_is_shown_until_the_tab_is_opened_again(self):
        self.ok(self.portal("DELETE", "/import-key"))
        got = self.tab("const before = part(); await press('key'); await b.fire(document, 'submit', {target: {id: 'soWordsForm', elements: new Proxy({}, {get: () => ({value: ''})})}}); return {before, after: part(), calls};")
        self.assertIn("生成导入密钥", got["before"])
        self.assertNotIn("停用密钥", got["before"])
        self.assertIn("pdi_&lt;new&gt;", got["after"])
        self.assertIn(["POST", "/api/social/import-key"], got["calls"])

    def test_replacing_or_ending_a_key_in_use_takes_two_taps(self):
        for action, method in (("rekey", "POST"), ("unkey", "DELETE")):
            with self.subTest(action=action):
                got = self.tab("await press(data.action); const once = calls.length; await press(data.action); return [once, calls.slice(once)];", action=action)
                self.assertEqual(got, [2, [[method, "/api/social/import-key"]]])

    def test_the_admin_can_change_every_text_of_it(self):
        self.ok(self.words(import_renew="换一把钥匙", import_title="搬运文章"))
        shown = self.tab("return part();")
        self.assertIn("换一把钥匙", shown)
        self.assertIn("搬运文章", shown)
        self.assertNotRegex(shown, r"\{[^}]*\}")

    def test_an_imported_post_says_where_it_came_from(self):
        self.leftover(source=LINK, account="<山间>", rights="repost")
        shown = self.tab("return b.find('#soGallery').innerHTML;")
        self.assertIn(f'href="{LINK}"', shown)
        self.assertIn("&lt;山间&gt;", shown)
        self.assertIn("同意转载", shown)

    def test_an_article_for_an_uploader_is_listed_with_her_name_and_where_it_came_from(self):
        self.assertNotIn("原文", self.tab("return part();"))
        self.ok(self.plan(uploader=HER, account="<山间>"))
        self.ok(self.words(import_hers="搬到主页的"))
        shown = self.tab("return part();")
        for text in ("搬到主页的", self.names()[HER], "海边的下午", "&lt;山间&gt;", f'href="{LINK}"'):
            self.assertIn(text, shown)
