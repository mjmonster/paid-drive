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
        api: async (path, {method = 'GET', body} = {}) => { if (method !== 'GET') sent.push([method, path.split('?')[0], JSON.parse(JSON.stringify(body))]); return path.includes('chooser') ? data.chooser : path.includes('tuning') ? {tuning: body} : {...data.about, intro: body}; }};
      const input = (form, name, value, type = 'text') => { const target = {name, value, type, checked: value === true, closest: s => s === form ? target : null}; return b.fire(document, 'input', {target}); };
      const submit = form => { const target = {id: form.slice(1), closest: s => s === form ? target : null}; return b.fire(document, 'submit', {target}); };
    """

    def editor(self, script, **data):
        return run(self.OPEN + script, dir=str(ADMIN_JS), assets=str(ROOT / "app/static"), **data)

    # `edit` types into a piece of text on the page itself and leaves it, as in the profile page editor.
    EDIT = """
      const retuned = [], screen = () => b.find('#introPage').innerHTML;
      const start = (about = {}) => PDIntroEditor.open(root, ctx, {intro: data.about.intro, usual: data.about.usual_intro, name: '小<阿>', avatar: 'a1', tuning: {...data.about.tuning, unlock_cents: 990}, saved: true, retuned: t => retuned.push(t), ...about});
      const field = (name, innerText) => { const target = {dataset: {introField: name}, innerText, textContent: innerText, classList: {toggle() {}, add() {}, remove() {}}, closest: s => s === '[data-intro-field]' ? target : null, blur() { this.left = true; }}; return target; };
      const edit = async (name, text) => { const target = field(name, text); await b.fire(document, 'input', {target}); await b.fire(document, 'focusout', {target}); return target; };
      const save = () => b.click('intro', {intro: 'save'});
    """

    def intro(self, script, **data):
        return self.editor(self.EDIT + script, about=self.companion(), **data)

    def test_her_page_itself_is_the_editor(self):
        html = self.intro("start(); return [root.innerHTML, screen()];")
        self.assertNotIn("<textarea", html[0])
        for name in ("line", "bio", "tags.0", "chat.0", "chat.1", "chat.2", "heading", "button", "price", "replies"):
            self.assertIn(f'data-intro-field="{name}"', html[1], name)
        self.assertIn("小&lt;阿&gt;", html[1])
        self.assertNotIn("data-do", html[1])          # nothing on it unlocks or leaves
        self.assertEqual(html[1].count("contenteditable"), html[1].count("data-intro-field"))

    def test_the_page_a_fan_sees_can_not_be_edited(self):
        fan = self.intro("return PDLook.detail({name: '阿', avatar: 'a1', intro: data.about.intro}, {unlocked: false, left: 0, unlock: {replies: 20, price_cents: 990}}, id => id);")
        self.assertNotIn("contenteditable", fan)
        self.assertIn("¥9.9 解锁", fan)

    def test_what_is_typed_on_the_page_is_what_the_server_accepts(self):
        result = self.intro("""
          start(); await edit('line', ' 来聊   云 '); await edit('bio', '喜欢傍晚。'); await edit('chat.1', '真的假的'); await edit('tags.0', '爱拍云'); await edit('button', '解锁她');
          await save(); return {sent, toasts, retuned};
        """)
        method, path, body = result["sent"][0]
        self.assertEqual((method, path), ("PUT", "/api/companion/intro"))
        self.assertEqual((body["line"], body["bio"], body["chat"][1]["text"], body["tags"][0], body["button"]), ("来聊 云", "喜欢傍晚。", "真的假的", "爱拍云", "解锁她"))
        self.assertEqual(self.call("PUT", "/api/companion/intro?slug=alpha-collection", body).status_code, 200)
        self.assertEqual(result["sent"][1:], [["told"]])      # the price was not touched, so it is not sent
        self.assertEqual(result["retuned"], [])

    def test_the_price_and_the_replies_are_changed_in_place_and_nothing_else_of_the_settings(self):
        result = self.intro("start(); await edit('price', '¥12.5'); await edit('replies', '30'); await save(); return {sent, retuned};")
        put = next(call for call in result["sent"] if call[1:2] == ["/api/companion/tuning"])
        self.assertEqual((put[2]["unlock_cents"], put[2]["unlock_replies"], put[2]["context"], put[2]["trial_rounds"]), (1250, 30, 20, 0))
        self.assertEqual(self.call("PUT", "/api/companion/tuning?slug=alpha-collection", put[2]).status_code, 200)
        self.assertEqual(len(result["retuned"]), 1)

    def test_a_price_that_makes_no_sense_is_put_back_and_an_empty_one_is_not_free(self):
        result = self.intro("start(); const texts = []; for (const typed of ['abc', '-3', '99999']) texts.push((await edit('price', typed)).textContent); const blank = (await edit('price', '')).textContent; await save(); return {texts, blank, toasts, sent};")
        self.assertEqual(result["texts"], ["9.9"] * 3)
        self.assertEqual(result["blank"], "9.9")
        self.assertFalse([call for call in result["sent"] if "tuning" in str(call[1:2])])

    def test_with_no_fee_set_yet_it_asks_for_one_instead_of_inventing_it(self):
        html = self.intro("start({tuning: {...data.about.tuning, unlock_cents: null}}); return screen();")
        self.assertRegex(html, r'data-intro-field="price"[^>]*></span>')

    def test_text_that_is_too_long_or_missing_is_named_and_never_cut(self):
        result = self.intro("""
          start(); await edit('line', '长'.repeat(21)); await save(); const long = [toasts.at(-1), sent.length];
          await edit('line', ''); await save(); return {long, empty: toasts.at(-1), sent: sent.length};
        """)
        self.assertEqual((result["long"][0][1], result["long"][1], result["sent"]), (True, 0, 0))
        self.assertIn("一句话介绍", result["long"][0][0])
        self.assertIn("20", result["long"][0][0])
        self.assertIn("一句话介绍", result["empty"][0])

    def test_tags_are_added_and_an_emptied_one_goes_away(self):
        result = self.intro("""
          start(); await b.click('intro', {intro: 'tag'}); const more = (screen().match(/data-intro-field="tags/g) || []).length; await edit('tags.3', '夜猫子');
          await edit('tags.0', ''); await save(); return {more, tags: sent[0][2].tags, none: screen().includes('+ 标签')};
        """)
        self.assertEqual((result["more"], result["tags"], result["none"]), (4, ["会讲冷笑话", "爱聊吃的", "夜猫子"], True))

    def test_messages_are_added_removed_and_change_sides(self):
        result = self.intro("""
          start(); await b.click('intro', {intro: 'say', me: ''}); await edit('chat.3', '那你呢'); await b.click('intro', {intro: 'side', n: '0'}); await b.click('intro', {intro: 'drop', n: '1'});
          await edit('chat.0', '你先说'); await save(); return {chat: sent[0][2].chat, html: screen()};
        """)
        self.assertEqual(result["chat"], [{"me": False, "text": "你先说"}, {"me": True, "text": "还在，就是有点糊"}, {"me": False, "text": "那你呢"}])
        for label in ("+ 粉丝说", "+ 她说", "删除这句", "换成"):
            self.assertIn(label, result["html"])

    def test_an_emptied_message_goes_away_but_the_last_one_has_to_be_filled(self):
        result = self.intro("start(); for (const n of [2, 1]) await edit('chat.' + n, ''); await edit('chat.0', ''); await save(); return [sent.length, toasts.at(-1)[0]];")
        self.assertEqual(result[0], 0)
        self.assertIn("聊天示例", result[1])

    def test_six_messages_are_the_most(self):
        html = self.intro("start(); for (let i = 3; i < 6; i += 1) { await b.click('intro', {intro: 'say', me: '1'}); await edit('chat.' + i, '话'); } await b.click('intro', {intro: 'view'}); await b.click('intro', {intro: 'view'}); return screen();")
        self.assertIn('data-intro-field="chat.5"', html)
        self.assertNotIn("+ 她说", html)

    def test_the_chat_can_be_replaced_by_a_text_a_picture_or_nothing(self):
        result = self.intro("""
          start(); const pages = {}, puts = () => sent.filter(c => c[0] === 'PUT').at(-1)[2];
          await b.click('intro', {intro: 'show', show: 'text'}); await edit('note', '晚上聊得最久。'); pages.text = screen(); await save(); const text = puts();
          await b.click('intro', {intro: 'show', show: 'picture'}); pages.empty = screen(); await save(); const refused = toasts.at(-1)[0];
          const target = {files: [{name: 'pic', size: 9}], closest: s => s === '#introExtra' ? target : null}; await b.fire(document, 'change', {target}); pages.picture = screen(); await save(); const picture = puts();
          await b.click('intro', {intro: 'show', show: 'none'}); pages.none = screen(); await save(); const none = puts();
          return {pages, text, refused, picture, none};
        """)
        self.assertEqual((result["text"]["show"], result["text"]["note"], len(result["text"]["chat"])), ("text", "晚上聊得最久。", 3))
        self.assertNotIn("chat.0", result["pages"]["text"])
        self.assertIn("图片", result["refused"])
        self.assertEqual((result["picture"]["show"], result["picture"]["picture"]), ("picture", "new-pic"))
        self.assertIn("/m/new-pic", result["pages"]["picture"])
        self.assertEqual(result["none"]["show"], "none")
        self.assertNotIn('data-intro-field="heading"', result["pages"]["none"])

    def test_a_fan_sees_what_was_chosen_without_any_of_the_tools(self):
        page = lambda **more: self.intro("return PDLook.detail({name: '阿', avatar: 'a1', intro: {...data.about.intro, ...data.more}}, {unlocked: false, left: 0, unlock: {replies: 20, price_cents: 990}}, id => '/m/' + id);", more=more)
        self.assertIn("&lt;b&gt;", page(show="text", note="<b>x"))
        self.assertIn("/m/pic", page(show="picture", picture="pic"))
        self.assertNotIn("大概是这样", page(show="none"))
        for show in ("chat", "text", "none"):
            self.assertNotRegex(page(show=show), "data-intro|删除|换成")

    def test_enter_finishes_a_field_and_pasted_text_loses_its_formatting(self):
        result = self.intro("""
          start(); const target = field('line', 'x'); let stopped = 0; const pasted = []; document.execCommand = (...a) => pasted.push(a);
          await b.fire(document, 'keydown', {target, key: 'Enter', preventDefault: () => { stopped += 1; }});
          await b.fire(document, 'paste', {target, preventDefault: () => { stopped += 1; }, clipboardData: {getData: kind => kind === 'text/plain' ? '纯文字' : '<b>x</b>'}});
          return {left: target.left, stopped, pasted};
        """)
        self.assertEqual(result, {"left": True, "stopped": 2, "pasted": [["insertText", False, "纯文字"]]})

    def test_a_picture_is_changed_and_moved_on_the_page(self):
        result = self.intro("""
          start(); const target = {files: [{name: 'x', size: 9}], closest: s => s === '#introFile' ? target : null};
          await b.fire(document, 'change', {target});
          const slide = {value: '20', closest: s => s === '#introY' ? slide : null}; await b.fire(document, 'input', {target: slide}); await save();
          await b.click('intro', {intro: 'avatar'}); await save();
          return sent.filter(call => call[0] === 'PUT').map(call => [call[2].media, call[2].y]);
        """)
        self.assertEqual(result, [["new-x", 20], [None, 20]])

    def test_a_first_draft_can_be_saved_as_it_stands_and_the_draft_can_be_had_back(self):
        result = self.intro("start({saved: false}); const html = root.innerHTML; await save(); await edit('line', '改过'); await b.click('intro', {intro: 'reset'}); await save(); return {html, lines: sent.filter(c => c[0] === 'PUT').map(c => c[2].line)};")
        self.assertIn("草稿", result["html"])
        self.assertEqual(result["lines"], ["什么都能聊，也爱听你说"] * 2)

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
