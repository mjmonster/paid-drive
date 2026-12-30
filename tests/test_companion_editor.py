"""The portal's editor for how an uploader's AI chat looks, run under Node on what the server returns."""
import json
import unittest

from test_companion_look import LookHarness
from test_page_admin import ADMIN
from test_page_scripts import NODE, ROOT, run

ADMIN_JS = ROOT / "app/admin_static"


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class EditorTests(LookHarness):
    OPEN = """
      const toasts = [], sent = [], root = b.find('#cpLookBox'), clone = v => JSON.parse(JSON.stringify(v));
      await b.load(data.files.render, data.assets + '/companion_look.js', data.dir + '/companion_look_editor.js');
      const E = window.PDLookEditor;
      const ctx = {slug: data.slug || 'alpha', toast: (m, bad) => toasts.push([m, Boolean(bad)]), visitor: () => '<div class="phone"></div>', media: id => '/m/' + id, upload: async file => 'new-' + file.name,
        api: async (path, {method, body}) => { sent.push([method, path.split('?')[0], clone(body)]); if (data.refuse) throw new Error(data.refuse); return {...data.about, look: body}; }};
      E.open(root, ctx, {...clone(data.about), name: '小阿', avatar: null, cover: 'c1'});
      E.show(data.part || 'box');
      const input = (name, value, type = 'text') => { const target = {name, value, type, checked: value === true, closest: s => s === '#cpLook' ? target : null}; return b.fire(document, 'input', {target}); };
      const save = () => { const target = {id: 'cpLook', closest: s => s === '#cpLook' ? target : null}; return b.fire(document, 'submit', {target}); };
      const saved = async () => { await save(); return sent.at(-1)[2]; };
    """

    def editor(self, script, **data):
        about = self.companion()
        return run(self.OPEN + script, dir=str(ADMIN_JS), assets=str(ROOT / "app/static"), about={k: about[k] for k in ("look", "usual_look", "gradients", "tuning")}, **data)

    def accepted(self, look):
        response = self.call("PUT", "/api/companion/look?slug=alpha-collection", look)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["look"]

    def test_what_is_typed_is_what_the_server_accepts(self):
        look = self.editor("""
          await input('box.on', true, 'checkbox'); await input('box.title', '来聊聊'); await input('box.x', '10', 'number'); await input('box.source', 'gradient', 'radio'); await input('box.gradient', 'pine', 'radio');
          await input('background.dim', '40', 'range'); await input('background.bubbles', 'dark', 'radio');
          await input('texts.lines.1', '第二条'); await input('texts.placeholder', '跟我说说');
          return saved();
        """)
        stored = self.accepted(look)
        self.assertEqual((stored["box"]["on"], stored["box"]["title"], stored["box"]["x"], stored["box"]["gradient"]), (True, "来聊聊", 10, "pine"))
        self.assertEqual((stored["background"]["dim"], stored["background"]["bubbles"], stored["texts"]["lines"][1], stored["texts"]["placeholder"]), (40, "dark", "第二条", "跟我说说"))

    def test_an_uploaded_picture_is_chosen_for_the_part_it_was_uploaded_for(self):
        look = self.editor("""
          const target = {files: [{name: 'a', size: 9}], dataset: {lookFile: 'background'}, closest: s => s === '[data-look-file]' ? target : null};
          await b.fire(document, 'change', {target});
          return saved();
        """)
        self.assertEqual((look["background"]["source"], look["background"]["media"], look["box"]["source"]), ("upload", "new-a", "cover"))

    def test_the_box_can_be_dragged_and_resized_but_never_off_the_page(self):
        result = self.editor("""
          b.find('#lkBox').rect = {left: 0, top: 0, right: 136, bottom: 50, width: 136, height: 50};   // 170 x 62 shown at 80%
          const drag = async (grab, dx, dy) => {
            const target = {dataset: {grab}, focus() {}, setPointerCapture() {}, closest: s => s === '[data-grab]' ? target : null};
            await b.fire(document, 'pointerdown', {target, clientX: 0, clientY: 0, pointerId: 1});
            await b.fire(document, 'pointermove', {target, clientX: dx, clientY: dy});
            await b.fire(document, 'pointerup', {target});
            await b.fire(document, 'pointermove', {target, clientX: 0, clientY: 0});   // let go: no longer follows
            const {x, y, w, h} = (await saved()).box; return [x, y, w, h];
          };
          return [await drag('move', -80, 80), await drag('size', 40, 20), await drag('move', 9999, -9999), await drag('size', -9999, -9999)];
        """)
        self.assertEqual(result, [[102, 202, 170, 62], [102, 202, 220, 87], [170, 0, 220, 87], [170, 0, 124, 52]])
        for x, y, w, h in result:
            self.accepted({**self.look(), "box": {**self.look()["box"], "x": x, "y": y, "w": w, "h": h}})

    def test_the_arrow_keys_move_the_box(self):
        box = self.editor("""
          const target = {dataset: {grab: 'move'}, closest: s => s === '[data-grab]' ? target : null};
          await b.fire(document, 'keydown', {target, key: 'ArrowDown'}); await b.fire(document, 'keydown', {target, key: 'ArrowLeft'});
          return (await saved()).box;
        """)
        self.assertEqual((box["x"], box["y"]), (198, 106))

    def test_a_refusal_is_shown_and_nothing_typed_is_lost(self):
        result = self.editor("""
          await input('texts.lines.0', '和你聊天的是她'); await save();
          E.show('background'); E.show('texts');
          return {toasts, html: root.innerHTML};
        """, part="texts", refuse="第一条必须写明对方是 AI。")
        self.assertEqual(result["toasts"], [["第一条必须写明对方是 AI。", True]])
        self.assertIn("和你聊天的是她", result["html"])

    def test_the_ai_notice_is_shown_as_the_page_behind_its_link(self):
        shown = self.editor("E.show('texts'); return {form: root.innerHTML, phone: b.find('#lkScreen').innerHTML};", part="texts")
        self.assertNotIn("texts.button", shown["form"])
        self.assertIn("18+", shown["form"])
        self.assertIn("她看不到你们的聊天", shown["phone"])
        self.assertNotIn("先不聊了", shown["phone"])

    def test_the_usual_settings_come_back_for_the_open_part_only(self):
        look = self.editor("""
          await input('box.title', '改了'); await input('background.dim', '60', 'range');
          await b.click('look', {look: 'reset'});
          return saved();
        """)
        self.assertEqual((look["box"]["title"], look["background"]["dim"]), ("AI 分身来了", 60))
