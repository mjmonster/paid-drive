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
        ("render", "static/render.js"), ("app", "static/app.js"), ("subscribe", "static/subscribe.js"), ("visits", "static/visits.js"), ("creators", "admin_static/creators.js"),
        ("settlements", "admin_static/settlements.js"), ("orders", "admin_static/orders.js"), ("stats", "admin_static/stats.js"),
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

    def test_new_pictures_in_a_locked_post_are_all_locked(self):
        posts = self.pictures("await upload({edit: 'add-images', i: '1'}, 9, 9); return saved();", [])
        self.assertEqual(posts[1]["items"], [{"media": "new-1"}, {"media": "new-2"}])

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

    def test_locking_a_free_post_locks_every_picture(self):
        posts = self.pictures("await b.click('edit', {edit: 'toggle-lock', i: '0'}); return saved();", ["image-1", "image-2"], post=0)
        self.assertEqual((posts[0]["locked"], posts[0]["items"]), (True, ["image-1", "image-2"]))

    # 2030-01-01 20:00 in Beijing is 12:00 UTC, whatever clock the admin's computer keeps.
    SCHEDULE = PICTURES + """
      const press = button => b.click('edit-schedule', {editSchedule: button});
      const plan = async (i, when) => { await b.click('edit', {edit: 'schedule', i}); b.find('#scheduleAt').value = when; await press('save'); };
    """

    def test_a_post_is_scheduled_in_beijing_time_and_labelled_with_it(self):
        post = self.open(self.SCHEDULE + "await b.click('edit', {edit: 'add-post'}); await plan('0', '2030-01-01T20:00'); return (await saved())[0];")
        self.assertEqual((post["publish_at"], post["time"]), (1893499200, "01-01 20:00"))

    def test_a_label_the_admin_wrote_is_kept(self):
        self.edit("alpha-collection", lambda c: c["posts"][0].update(time="元旦"))
        post = self.open(self.SCHEDULE + "await plan('0', '2030-01-01T20:00'); return (await saved())[0];")
        self.assertEqual(post["time"], "元旦")

    def test_a_scheduled_post_can_be_published_now(self):
        post = self.open(self.SCHEDULE + "await plan('0', '2030-01-01T20:00'); await b.click('edit', {edit: 'schedule', i: '0'}); await press('now'); return (await saved())[0];")
        self.assertEqual((post["publish_at"], post["time"]), (None, "刚刚"))

    def test_a_time_gone_by_or_missing_is_refused_and_the_window_stays_open(self):
        for when in ("2020-01-01T20:00", "", "2030-01-01T20:10"):   # the timer looks at :00 and :30 only
            with self.subTest(when=when):
                self.assertEqual(self.open(self.SCHEDULE + """
                  await plan('0', data.when);
                  return [b.find('#scheduleDialog').open, b.find('#scheduleMessage').textContent !== '', b.find('#saveBtn').disabled];
                """, when=when), [True, True, True])

    def test_scheduled_posts_are_marked_in_the_editor_and_missing_from_the_previews(self):
        def later(content):
            content["posts"][0].update(text="元旦快乐", publish_at=1893499200)
            content["schedule"].update(badge="还没发", queue="排队中", button="定个时间")
        self.assertEqual(self.edit("alpha-collection", later).status_code, 200)
        edit, visitor, buyer = self.open("""
          const views = [b.find('#app').innerHTML];
          for (const view of ['visitor', 'buyer']) { await b.click('view', {view}); views.push(b.find('#app').innerHTML); }
          return views;
        """)
        self.assertIn("还没发 2030-01-01 20:00", edit)
        self.assertIn("排队中", edit)
        self.assertIn('data-field="schedule.button"', edit)
        for page in (visitor, buyer):
            self.assertNotIn("元旦快乐", page)
            self.assertNotIn("schedule.", page)

    def test_an_edited_post_carries_the_label_unless_it_is_emptied(self):
        for label, marks in (("改过", 1), ("", 0)):
            with self.subTest(label=label):
                self.edit("alpha-collection", lambda c: (c["posts"][0].update(text="改了" + label), c["feed"].update(edited_label=label)))
                edit, visitor = self.open("""
                  const edit = b.find('#app').innerHTML;
                  await b.click('view', {view: 'visitor'});
                  return [edit, b.find('#app').innerHTML];
                """)
                self.assertEqual(visitor.count('class="post-edited"'), marks)
                self.assertIn('data-field="feed.edited_label"', edit)

    def test_arrows_move_only_posts_without_a_time_past_each_other(self):
        def three(content):
            content["posts"].append({"id": "timed", "text": "", "locked": False, "items": [], "publish_at": 1700000000})
        self.edit("alpha-collection", three)
        posts = self.open(self.PICTURES + """
          await b.click('edit', {edit: 'down', i: '0'});   // the one with a time: stays
          await b.click('edit', {edit: 'up', i: '1'});     // the first without: nothing above it to pass
          await b.click('edit', {edit: 'down', i: '1'});
          return saved();
        """)
        self.assertEqual([p["id"] for p in posts], ["timed", "p-paid-1", "p-free"])

    def test_pinning_a_post_unpins_the_other_and_a_second_click_unpins_it(self):
        for clicks, expected in (("0", [True, False]), ("01", [False, True]), ("011", [False, False])):
            with self.subTest(clicks=clicks):
                self.assertEqual(self.open(self.PICTURES + """
                  for (const i of data.clicks) await b.click('edit', {edit: 'toggle-pin', i});
                  return (await saved()).map(p => p.pinned);
                """, clicks=clicks), expected)

    def test_reordering_steps_over_the_pinned_post(self):
        content = self.admin_page()["content"]   # stored directly: saved before posts had times, which is when arrows apply
        content["posts"][1]["pinned"] = True
        content["posts"].append({**content["posts"][0], "id": "p-3", "items": []})
        self.edit("alpha-collection", lambda c: None)
        self.execute("UPDATE pages SET content_json=? WHERE collection_id='alpha'", (json.dumps(content),))
        order = self.open(self.PICTURES + "await b.click('edit', {edit: 'down', i: '0'}); return (await saved()).map(p => p.id);")
        self.assertEqual(order, ["p-3", "p-paid-1", "p-free"])

    # The first badge's title has the caret. As in Chrome, redrawing the page blurs the focused
    # field first, and a redraw started from inside that blur makes the outer one throw.
    BADGE_TITLE = """
      const app = b.find('#app'), field = b.find('#badge-title'), fields = [field];
      field.dataset = {field: 'profile.highlights.0.title', kind: 'plain'};
      field.blur = () => {
        if (document.activeElement !== field) return;
        document.activeElement = null;
        for (const fn of field.listeners.blur) fn({currentTarget: field});
      };
      app.querySelectorAll = s => s === '[data-field]' ? fields.splice(0) : [];
      let draws = 0;
      Object.defineProperty(app, 'innerHTML', {get: () => '', set() {
        const mine = ++draws;
        field.blur();
        if (draws !== mine) throw new Error('moved in a blur event handler');
      }});
      b.find('#saveBtn').click = () => b.fire(b.find('#saveBtn'), 'click');
      const emptyTitle = async () => {
        document.activeElement = field;
        field.innerText = '';
        await b.fire(field, 'input', {currentTarget: field});
      };
      const sent = () => b.calls.filter(c => c.key.startsWith('PUT')).map(c => c.body.content.profile.highlights.map(h => h.title));
    """

    def empty_first_badge(self, script):
        badges = [{"icon": "tag", "title": t, "sub": f"{t} sub"} for t in "ABC"]
        self.edit("alpha-collection", lambda c: c["profile"].update(highlights=badges))
        page = self.admin_page()
        saved = json.loads(json.dumps(page["content"]))
        del saved["profile"]["highlights"][0]
        opened = self.OPEN.replace("await b.load", self.BADGE_TITLE + "await b.load").replace("{content: data.page.content}", "{content: data.saved}")
        return run(opened + script, page=page, saved=saved, creators=[])

    def test_saving_with_the_keyboard_removes_only_the_badge_whose_title_was_emptied(self):
        result = self.empty_first_badge("""
          await emptyTitle();
          await b.fire(document, 'keydown', {metaKey: true, key: 's'});
          await b.settle();
          const toast = b.find('#toast').textContent;
          await b.fire(b.find('#saveBtn'), 'click');
          return {sent: sent(), toast};
        """)
        self.assertEqual(result, {"sent": [["B", "C"], ["B", "C"]], "toast": "已保存，公开页已更新。"})

    def test_a_save_finishing_while_a_title_is_empty_keeps_the_other_badges(self):
        result = self.empty_first_badge("""
          await emptyTitle();
          await b.fire(b.find('#saveBtn'), 'click');
          const toast = b.find('#toast').textContent;
          await b.fire(b.find('#saveBtn'), 'click');
          return {last: sent().at(-1), toast};
        """)
        self.assertEqual(result, {"last": ["B", "C"], "toast": "已保存，公开页已更新。"})

    def badges(self, script):
        self.edit("alpha-collection", lambda c: c["profile"].update(
            highlights=[{"icon": "tag", "title": "闲置出售", "sub": "小裙子"}, {"icon": "tag", "title": "语音聊天", "sub": "加微信"}]))
        return self.open("""
          const page = () => b.find('#app').innerHTML;
          const profile = async () => { await b.fire(b.find('#saveBtn'), 'click'); return b.calls.findLast(c => c.key.startsWith('PUT')).body.content.profile; };
        """ + script)

    def test_the_badges_can_be_switched_off_and_their_text_is_kept(self):
        result = self.badges("""
          const checked = () => page().match(/data-edit="toggle-highlights"[^>]*aria-checked="(\\w+)"/)?.[1];
          const before = checked();
          await b.click('edit', {edit: 'toggle-highlights'});
          const after = checked(), editable = page().includes('profile.highlights.1.sub');
          await b.click('view', {view: 'visitor'});
          const visitor = page().includes('语音聊天');
          const saved = await profile();
          return {before, after, editable, visitor, on: saved.highlights_on, titles: saved.highlights.map(h => h.title)};
        """)
        self.assertEqual(result, {"before": "true", "after": "false", "editable": True, "visitor": False,
                                  "on": False, "titles": ["闲置出售", "语音聊天"]})

    def test_the_price_card_can_be_switched_off_and_on_and_its_text_is_kept(self):
        self.edit("alpha-collection", lambda c: c["offer"].update(button="马上解锁"))
        result = self.open("""
          const page = () => b.find('#app').innerHTML;
          const toggle = () => b.click('edit', {edit: 'toggle-offer'});
          const checked = () => page().match(/data-edit="toggle-offer"[^>]*aria-checked="(\\w+)"/)?.[1];
          const offer = async () => { await b.fire(b.find('#saveBtn'), 'click'); return b.calls.findLast(c => c.key.startsWith('PUT')).body.content.offer; };
          const seen = async () => { await b.click('view', {view: 'visitor'}); const shown = page().includes('马上解锁'); await b.click('view', {view: 'edit'}); return shown; };
          const before = [checked(), await seen()];
          await toggle();
          const off = [checked(), await seen()], editable = page().includes('data-field="offer.button"');
          await toggle();
          const again = [checked(), await seen()];
          await toggle();
          const saved = await offer();   // the stub answers a save with the page as it was, so this comes last
          return {before, off, editable, again, on: saved.on, button: saved.button};
        """)
        self.assertEqual(result, {"before": ["true", True], "off": ["false", False], "editable": True, "again": ["true", True],
                                  "on": False, "button": "马上解锁"})

    def test_a_badges_icon_is_changed_by_clicking_it(self):
        result = self.badges("""
          const icon = () => page().match(/data-edit="swap-highlight-icon" data-i="1"[^>]*>(<svg.*?<\\/svg>)/)?.[1];
          const before = icon();
          await b.click('edit', {edit: 'swap-highlight-icon', i: '1'});
          const changed = Boolean(before) && icon() !== before;
          await b.click('edit', {edit: 'swap-highlight-icon', i: '1'});
          const back = icon() === before;
          await b.click('edit', {edit: 'swap-highlight-icon', i: '1'});
          return {changed, back, saved: (await profile()).highlights.map(h => h.icon)};
        """)
        self.assertEqual(result, {"changed": True, "back": True, "saved": ["tag", "chat"]})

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
class SettlementScriptTests(CreatorHarness):
    """The 「结算」 tab. `pay` submits the open creator's payout form."""
    OPEN = EditorScriptTests.OPEN.replace("data.files.creators,", "data.files.creators, data.files.settlements,") + """
      const history = {creators: data.earnings.creators, orders_limit: 200, orders: [], payouts: data.payouts || []};
      const replies = {[`GET ${data.base}/api/earnings`]: data.earnings, [`GET ${data.base}/api/earnings/alpha`]: history,
        [`POST ${data.base}/api/payouts`]: history, [`POST ${data.base}/api/payouts/p1/cancel`]: history};
      b.serve(replies);
      const posts = () => b.calls.filter(c => c.key.startsWith('POST'));
      const pay = async (amount, note = '') => {
        const form = {closest: s => s === '#payoutForm' ? form : null, elements: {amount: {value: amount}, note: {value: note}}};
        await b.fire(document, 'submit', {target: form});
      };
      await b.click('view', {view: 'settlements'});
    """

    def open(self, script, **data):
        self.order(self.other_client(), "alpha-collection", "alpha")   # 12.00
        return run(self.OPEN + script, page=self.admin_page(), creators=self.client.get(ADMIN + "/api/creators").json(),
                   earnings=self.client.get(ADMIN + "/api/earnings").json(), **data)

    def test_the_tab_shows_what_each_creator_is_owed(self):
        html = self.open("return b.find('#app').innerHTML;")
        self.assertIn("待结算", html)
        self.assertIn("¥12.00", html)

    def test_a_payout_is_sent_in_cents_after_a_second_click(self):
        result = self.open("""
          await b.click('settle', {settle: 'open', id: 'alpha'});
          await pay('4.35', '转账 1');
          const first = posts().length;
          await pay('4.35', '转账 1');
          return {first, sent: posts().map(c => c.body)};
        """)
        self.assertEqual(result["first"], 0)
        sent, = result["sent"]
        self.assertRegex(sent.pop("id"), "^[0-9a-f]{32}$")
        self.assertEqual(sent, {"creator_id": "alpha", "amount_cents": 435, "note": "转账 1"})

    def test_changing_the_amount_asks_for_confirmation_again(self):
        self.assertEqual(self.open("""
          await b.click('settle', {settle: 'open', id: 'alpha'});
          await pay('4'); await pay('5');
          return posts().length;
        """), 0)

    def test_an_unclear_amount_is_never_sent(self):
        self.assertEqual(self.open("""
          await b.click('settle', {settle: 'open', id: 'alpha'});
          for (const amount of ['', '0', '-1', '1.234', '1,000', 'abc']) { await pay(amount); await pay(amount); }
          return posts().length;
        """), 0)

    def test_a_retry_after_a_failure_reuses_the_id_and_the_next_payout_gets_a_new_one(self):
        ids = self.open("""
          await b.click('settle', {settle: 'open', id: 'alpha'});
          b.serve({});
          await pay('4'); await pay('4');
          b.serve(replies);
          await pay('4'); await pay('4');
          await pay('4'); await pay('4');
          return posts().map(c => c.body.id);
        """)
        self.assertEqual(len(ids), 3)
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[1], ids[2])

    def test_cancelling_takes_two_clicks_and_notes_are_escaped(self):
        payout = {"id": "p1", "amount_cents": 400, "note": "<img src=x>", "created_by": "owner", "created_at": 1, "cancelled_at": None}
        result = self.open("""
          await b.click('settle', {settle: 'open', id: 'alpha'});
          const html = b.find('#app').innerHTML;
          await b.click('settle', {settle: 'cancel', id: 'p1'});
          const first = posts().length;
          await b.click('settle', {settle: 'cancel', id: 'p1'});
          return {html, first, sent: posts().map(c => c.key)};
        """, payouts=[payout])
        self.assertNotIn("<img src=x>", result["html"])
        self.assertEqual((result["first"], result["sent"]), (0, [f"POST {ADMIN}/api/payouts/p1/cancel"]))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class StatsScriptTests(CreatorHarness):
    """The 「数据」 tab, and what the public page reports about where a visitor came from."""
    OPEN = EditorScriptTests.OPEN.replace("data.files.creators,", "data.files.creators, data.files.stats,") + """
      b.serve({[`GET ${data.base}/api/stats`]: data.stats});
      await b.click('view', {view: 'stats'});
    """

    def open(self, script, **data):
        return run(self.OPEN + script, page=self.admin_page(), creators=self.client.get(ADMIN + "/api/creators").json(), **data)

    def stats(self):
        self.post("/api/stats/event", {"collection_id": "alpha", "kind": "view", "src": "douyin"}, self.other_client())
        return self.client.get(ADMIN + "/api/stats").json()

    def test_the_tab_shows_visitors_and_their_sources(self):
        html = self.open("return b.find('#app').innerHTML;", stats=self.stats())
        for text in ("访客", "新访客", "转化率", "访客来源", "抖音"):
            self.assertIn(text, html)
        self.assertNotIn("style=", html)   # the site's security policy blocks inline styles

    def test_the_tab_shows_how_long_visitors_stay(self):
        stats = self.stats()
        for seconds, shown in ((45, "45 秒"), (60, "1 分"), (125, "2 分 5 秒"), (None, "—")):
            with self.subTest(seconds=seconds):
                stats["totals"].update(stay_seconds=seconds, quick_leave=None if seconds is None else 0.25)
                html = self.open("return b.find('#app').innerHTML;", stats=stats)
                self.assertIn(f'停留时长</span><span class="stat-value">{shown}<', html)
                self.assertIn(f'很快离开</span><span class="stat-value">{"—" if seconds is None else "25.0%"}<', html)

    def test_the_tab_shows_registered_users(self):
        stats = self.stats()
        totals = {"registered": 12, "new": 5, "active_today": 3, "active_week": 7, "active_month": None, "paying": 4, "never_bought": 8, "repeat": 1, "average_cents": 2985,
                  "subscribers": 2, "new_subscribers": 1, "expiring": 1, "ended": 4, "renewed": 3, "renewal": 0.75}
        stats["users"] = {"since": "2027-01-01", "totals": totals, "steps": {"since": "2027-01-01", "visitors": 20, "opened": 10, "tried": 6, "done": 5, "paid": 2},
                          "returned": [{"after": 1, "users": 4, "back": 1}, {"after": 7, "users": 0, "back": 0}, {"after": 30, "users": 0, "back": 0}],
                          "sources": [{"source": "x", "label": "<img src=x>", "registered": 5, "paying": 2, "revenue_cents": 3980}],
                          "days": [{"day": "2026-12-31", "new": 0, "active": None, "buyers": 0, "new_subscribers": 0}, {"day": "2027-01-01", "new": 5, "active": 3, "buyers": 2, "new_subscribers": 1}]}
        html = self.open("return b.find('#app').innerHTML;", stats=stats)
        for label, value in (("注册用户", "12"), ("今日活跃", "3"), ("30 天活跃", "—"), ("从未付款", "8"), ("人均消费", "¥29.85"), ("续订率", "75.0%")):
            self.assertIn(f'{label}</span><span class="stat-value">{value}<', html)
        for part in ("打开注册页", "50.0%", "1 天后", "25.0%", "&lt;img src=x&gt;", "¥39.80", "从 2027-01-01 开始记录"):
            self.assertIn(part, html)
        self.assertNotIn("<img src=x>", html)
        self.assertNotIn("style=", html)

    def test_one_page_says_where_the_registered_users_are_and_an_empty_site_shows_no_steps(self):
        stats = self.stats()
        self.assertNotIn("打开注册页", self.open("return b.find('#app').innerHTML;", stats=stats))
        stats["users"] = None
        html = self.open("return b.find('#app').innerHTML;", stats=stats)
        self.assertIn("选择「全部主页」查看", html)
        self.assertNotIn("今日活跃", html)

    def test_the_tab_shows_the_steps_of_the_new_app_and_its_best_posts(self):
        stats = self.stats()
        self.assertNotIn("新版：", self.open("return b.find('#app').innerHTML;", stats=stats))   # nobody used it: nothing to show
        stats["app"] = {"visitors": 4, "steps": [{"step": "posts", "visitors": 4, "times": 9}, {"step": "plans", "visitors": 1, "times": 1}],
                        "posts": [{"by": "桃桃", "text": "<b>海边", "visitors": 3, "plans": 1, "pay": 0}, {"by": None, "text": None, "visitors": 1, "plans": 0, "pay": 0}]}
        html = self.open("return b.find('#app').innerHTML;", stats=stats)
        for text in ("新版：", "看动态", "打开订阅窗口", "25.0%", "&lt;b&gt;海边", "已删除"):
            self.assertIn(text, html)

    def test_source_names_from_links_are_escaped(self):
        stats = self.stats()
        stats["sources"][0]["label"] = "<img src=x>"
        self.assertNotIn("<img src=x>", self.open("return b.find('#app').innerHTML;", stats=stats))

    def report(self, search, referrer="", path="/c/beta-collection"):
        return run("""
          Object.assign(location, {pathname: data.path, search: data.search, host: 'shop.example'});
          document.referrer = data.referrer;
          b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}});
          await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);
          return b.calls.find(c => c.key === 'POST /api/stats/event').body;
        """, page=self.visit("beta-collection").json(), search=search, referrer=referrer, path=path)

    def test_the_page_reports_its_tag_and_the_linking_site_only(self):
        self.assertEqual(self.report("?src=douyin&from=singlemessage", "https://www.baidu.com/s?wd=private+words"),
                         {"collection_id": "beta", "kind": "view", "src": "douyin", "referrer": "www.baidu.com"})

    def test_our_own_pages_and_the_cashier_are_not_sources(self):
        plain = {"collection_id": "beta", "kind": "view", "src": None, "referrer": None}
        self.assertEqual(self.report("", "https://shop.example/c/alpha-collection"), plain)
        self.assertEqual(self.report("", ""), plain)
        self.assertEqual(self.report("?out_trade_no=1", "https://zpayz.cn/pay", path="/payment/return"), plain)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class StayScriptTests(CreatorHarness):
    """How the public page measures time in use. `pass(n)` lets n seconds go by."""

    def reported(self, script):
        return run("""
          let clock = 1e12; const everySecond = [];
          Date.now = () => clock;
          globalThis.setInterval = (fn, ms) => { if (ms === 1000) everySecond.push(fn); return 1; };
          const pass = n => { for (let i = 0; i < n; i += 1) { clock += 1000; everySecond.forEach(fn => fn()); } };
          const show = async state => { document.visibilityState = state; await b.fire(document, 'visibilitychange'); };
          location.pathname = '/c/beta-collection';
          b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}, 'POST /api/stats/stay': {}});
          await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);
        """ + script + """
          await b.settle();
          return b.calls.filter(c => c.key === 'POST /api/stats/stay').map(c => c.body);
        """, page=self.visit("beta-collection").json())

    def seconds(self, script):
        return [body["seconds"] for body in self.reported(script)]

    def test_time_is_reported_when_the_visitor_leaves(self):
        self.assertEqual(self.reported("pass(12); await show('hidden');"), [{"collection_id": "beta", "seconds": 12}])

    def test_time_in_the_background_does_not_count(self):
        self.assertEqual(self.seconds("pass(5); await show('hidden'); pass(600); await show('visible'); pass(7); await show('hidden');"), [5, 7])

    def test_a_long_visit_is_reported_as_it_goes(self):
        self.assertEqual(self.seconds("pass(70);"), [30, 30])   # an app may be killed without a goodbye

    def test_a_page_left_open_and_untouched_stops_counting_after_two_minutes(self):
        self.assertEqual(sum(self.seconds("pass(3600); await show('hidden');")), 120)
        self.assertEqual(sum(self.seconds("pass(3600); await b.fire(document, 'scroll'); pass(10); await show('hidden');")), 130)

    def test_leaving_is_reported_once(self):
        self.assertEqual(self.seconds("pass(5); await show('hidden'); await b.fire(window, 'pagehide');"), [5])
        self.assertEqual(self.seconds("pass(5); await b.fire(window, 'pagehide');"), [5])   # older browsers only say this


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ScrollCueTests(CreatorHarness):
    def cue_shown(self, pay_top, button=".pay-btn"):
        return run("""
          location.pathname = '/c/beta-collection';
          b.find('#scrollCue').rect = {left: 370, right: 416, top: 856, bottom: 914};
          b.find('#app ' + data.button).rect = {left: 30, right: 400, top: data.top, bottom: data.top + 44};
          b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}});
          await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);
          return b.find('#scrollCue').classList.contains('is-on');
        """, page=self.visit("beta-collection").json(), top=pay_top, button=button)

    def test_the_cue_steps_aside_when_it_would_cover_the_pay_button(self):
        self.assertEqual((self.cue_shown(816), self.cue_shown(806), self.cue_shown(950)), (False, False, True))

    def test_the_cue_steps_aside_for_a_buyers_zip_button_too(self):
        self.assertFalse(self.cue_shown(816, ".owned-card .btn"))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class NewAppLinkTests(CreatorHarness):
    """The new app leads here for what is sold on this page, and has a way back."""
    def arrive(self, hash="", social={"back": "回去"}, path="/c/beta-collection", **page_has):
        page = {**self.visit("beta-collection").json(), **page_has}
        page["site"]["social"] = social
        return run("""
          Object.assign(location, {pathname: data.path, hash: data.hash});
          let back = '';
          for (const top of ['#app .cover-top', '#app .bpage', '#app .return-recovery']) b.find(top).insertAdjacentHTML = (where, html) => { back += html; };
          window.PDBPage = {render: () => '', layout() {}};
          b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}});
          await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);
          return {modal: b.find('#modalContent').innerHTML, back};
        """, page=page, hash=hash, path=path)

    def test_a_link_for_her_wechat_or_her_posts_opens_the_payment_window(self):
        for hash in ("#wechat", "#buy"):
            with self.subTest(hash=hash):
                self.assertIn("去支付宝付款", self.arrive(hash)["modal"])
        self.assertEqual(self.arrive()["modal"], "")

    def test_there_is_a_way_back_only_while_the_new_app_is_open(self):
        self.assertIn('href="/u/beta-collection"', self.arrive()["back"])
        self.assertNotIn("/u/", self.arrive(social=None)["back"])

    def test_every_kind_of_page_has_the_way_back_in_the_admins_word(self):
        for path, more, to in (("/c/beta-collection", {}, "/u/beta-collection"), ("/c/beta-collection", {"variant": "b", "bpage": {"texts": [], "offers": []}}, "/u/beta-collection"), ("/payment/return", {}, "/")):
            with self.subTest(path=path, more=more):
                back = self.arrive(path=path, **more)["back"]
                self.assertIn(f'href="{to}"', back)
                self.assertIn('aria-label="回去"', back)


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
          await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);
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



@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class CheckoutEmailTests(CreatorHarness):
    def pay(self, email):
        page = self.visit("alpha-collection").json()
        page["site"]["mode"] = "live"
        return run("""
          location.pathname = '/c/alpha-collection';
          window.open = () => ({close() {}, location: {}});
          b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {},
            'POST /api/orders': {id: 'o1', reference: 'R1', status: 'pending', collection_slug: 'alpha-collection', pay_url: 'https://pay/1'}});
          await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);
          await b.click('action', {action: 'purchase', tier: 'wechat'});
          const shown = b.find('#modalContent').innerHTML;
          const form = {dataset: {form: 'checkout', tier: 'wechat'}, elements: {email: {value: data.email}}, reportValidity: () => true, querySelector: () => b.find("#payButton")};
          form.closest = () => form;
          await b.fire(document, 'submit', {target: form});
          return {shown, sent: b.calls.find(c => c.key === 'POST /api/orders').body};
        """, page=page, email=email)

    def test_a_buyer_may_leave_an_email_and_does_not_have_to(self):
        given = self.pay(" fan@example.com ")
        self.assertIn('name="email"', given["shown"])
        self.assertIn("选填", given["shown"])
        self.assertEqual(given["sent"]["email"], "fan@example.com")
        self.assertNotIn("email", self.pay("")["sent"])


if __name__ == "__main__":
    unittest.main()
