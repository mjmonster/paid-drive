"""The phone page of an uploader's AI chat (admin only), run under Node: her page, the notice, the chat, the packs."""
import unittest

from app.chat_terms import ChatTerms
from app.companion_intro import Intro
from app.companion_look import Look, gradients
from test_page_scripts import NODE, ROOT, run

ADMIN_JS = ROOT / "app/admin_static"
LOOK = Look().model_dump()


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class PhonePageTests(unittest.TestCase):
    OPEN = """
      const el = id => b.find('#' + id), base = data.fans ? '' : '/studio', waits = [];
      const shown = {name: '小<阿>', avatar: 'a1', cover: 'c1', look: data.look, gradients: data.gradients, terms: data.terms, model: 'cn-model', slug: 'alpha', intro: data.intro, terms_version: 7, page: null, items: [],
        fan: {id: 'f1', greetings: 1, underage: data.underage || 0}, left: data.left ?? 2, unlocked: data.unlocked ?? true, unlock: {replies: 20, price_cents: data.fee ?? 990}, trial_rounds: data.trial ?? 0, paid: 0, packs: data.packs || [{replies: 100, price_cents: 990}],
        messages: [{id: 1, role: 'assistant', content: '来啦', created_at: 1000}], memories: [{id: 5, kind: 'fact', text: '养了<猫>'}], simulated: !data.live, agreed: data.agreed ?? (data.fans ? !data.newcomer : null), order: data.order || null, support: {title: '联系客服', text: '请提供订单号。', qr: data.qr || null}};
      if (data.withPage) shown.page = {support: {}};
      if (data.subscribe) shown.subscribe = data.subscribe;
      const ORDER = {id: 'o1', reference: '2026', status: 'pending', replies: 100, amount_cents: 990, pay_url: 'https://pay.example/submit.php?x=1'};
      const CARD = (slug, more = {}) => ({slug, name: '小' + slug, picture: 'p-' + slug, y: 30, line: '来<聊>', tags: ['慢热'], unlocked: false, left: 0, unlock: {replies: 20, price_cents: 990}, ...more});
      if (data.many) data.cards = [CARD('alpha', {unlocked: true, left: 12}), CARD('beta')];
      const opened = []; window.open = () => { const tab = {closed: false, location: {}, close() { this.closed = true; }}; opened.push(tab); return data.popup === false ? null : tab; };
      location.assign = url => opened.push(url);
      location.pathname = data.fans ? '/c/alpha/chat' : base + '/companion-preview/alpha'; location.hash = data.hash || ''; location.origin = 'https://x';
      globalThis.history = {replaceState: () => { location.hash = ''; }};
      const fan = `${base}/api/companion/fans/f1`;
      const after = data.unlocked === false && !data.trial ? {...shown, messages: []} : {...shown, left: 1, messages: [...shown.messages, {id: 2, role: 'user', content: '在吗', created_at: 1001}, {id: 3, role: 'assistant', content: '另一句', created_at: 1002}]};
      const replies = {[`GET ${base}/api/me`]: {csrf_token: 'x'}, [`POST ${base}/api/companion/enter`]: shown, [`POST ${base}/api/companion/choose`]: {chooser: {on: data.choosing ?? true, title: '选<一>位', text: '先看看'}, cards: data.cards || [CARD('alpha')]}, [`GET ${fan}`]: after,
        [`POST ${fan}/open`]: shown, [`POST ${fan}/chat`]: data.answer || {reply: '<b>在呀</b>', guard: null, id: 3, left: 1, paid: 0},
        [`POST ${fan}/retry`]: data.retry || {reply: '另一句', guard: null, id: 4}, [`POST ${fan}/orders`]: data.live ? {...shown, left: 0, order: ORDER} : {...shown, left: 100, paid: 100, order: {...ORDER, status: 'paid', pay_url: null}}, [`POST ${fan}/events`]: {},
        [`POST ${base}/api/companion/orders/o1/refresh`]: data.confirmed ? {...shown, left: 100, paid: 100, order: {...ORDER, status: 'paid', pay_url: null}} : {...shown, left: 0, order: ORDER},
        [`PUT ${fan}/greetings`]: {...shown, fan: {...shown.fan, greetings: 0}}, [`DELETE ${fan}/messages`]: shown,
        [`DELETE ${base}/api/companion/memories/5`]: {...shown, memories: []}, [`PUT ${base}/api/companion/messages/3/rating`]: {}};
      if (data.fans) Object.assign(replies, {'GET /api/companion/session': {csrf_token: 'x'}, 'POST /api/companion/agree': {ok: true}, 'POST /api/companion/move': {ok: true}});
      for (const key of data.missing || []) delete replies[key.replace('BASE', base)];
      b.serve(replies);
      globalThis.setTimeout = (fn, ms) => { waits.push(ms); return setImmediate(fn); };   // the waits are recorded, not lived through
      globalThis.clearTimeout = globalThis.setInterval = () => {};
      Math.random = () => data.chance ?? 0;
      const kept = new Map(data.newcomer ? [] : [['chatAdult', '1'], ['chatAgreed', '7']]);
      globalThis.localStorage = {getItem: k => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v)};
      for (const id of ['age', 'choose', 'detail', 'chat', 'help', 'closed', 'sheet']) el(id).hidden = true;   // as in the markup
      let drawn = null;
      await b.load(data.files.render, data.assets + '/companion_look.js');
      if (data.withPage) window.PDPage.render = (view, ctx) => { drawn = ctx; return ''; };
      await b.load(data.assets + '/subscribe.js', data.assets + '/companion_chat.js');
      const act = (name, more = {}) => b.click('do', {do: name, ...more});
      const agree = async () => { await act('enter'); await act('talk'); };   // someone who has consented before
      const consent = () => act('adult');
      const say = async text => { el('text').value = text; await b.fire(el('send'), 'submit'); };
      const told = () => b.calls.filter(c => c.key.endsWith('/events')).map(c => c.body.kind);
      const asked = () => b.calls.filter(c => !c.key.endsWith('/events')).map(c => c.key.replace(base, '')), sheet = () => el('sheet').innerHTML;
    """
    TRIAL_OVER = {"reply": "", "guard": "trial", "id": None, "left": 0, "paid": 0}

    def page(self, script, look=None, **data):
        return run(self.OPEN + script, dir=str(ADMIN_JS), assets=str(ROOT / "app/static"), look=look or LOOK, intro=Intro().model_dump(), gradients=gradients(), **{"terms": ChatTerms().model_dump(), **data})

    # ---- before the chat
    def test_one_notice_comes_first_and_after_it_nothing_else_asks(self):
        result = self.page("""
          const arriving = el('age').hidden;
          await act('enter'); const notice = [el('age').hidden, el('detail').hidden, el('age').innerHTML];
          await consent(); const intro = [el('age').hidden, el('detail').hidden], before = asked();
          await act('talk');
          return {arriving, notice, intro, before, after: asked(), chat: [el('age').hidden, el('chat').hidden], log: el('log').innerHTML, kept: [...kept]};
        """, newcomer=True)
        self.assertTrue(result["arriving"])
        self.assertEqual(result["notice"][:2], [False, True])
        for text in ("18", "我未满 18 周岁", 'data-do="adult">同意协议且年满 18 周岁<', "《AI 聊天说明》", "《服务协议》", "《隐私政策》"):
            self.assertIn(text, result["notice"][2])
        self.assertNotIn("checkbox", result["notice"][2])
        self.assertLess(result["notice"][2].index("《隐私政策》"), result["notice"][2].index('data-do="adult"'))   # what is agreed to stands above the button
        self.assertEqual(result["intro"], [True, False])
        self.assertNotIn("POST /api/companion/fans/f1/open", result["before"])
        self.assertIn("POST /api/companion/fans/f1/open", result["after"])
        self.assertEqual(result["chat"], [True, False])
        self.assertIn("来啦", result["log"])
        self.assertEqual(sorted(result["kept"]), [["chatAdult", "1"], ["chatAgreed", "7"]])

    def test_someone_who_consented_before_is_not_asked_again(self):
        self.assertEqual(self.page("await act('enter'); return [el('age').hidden, el('detail').hidden];"), [True, False])

    def test_having_said_18_once_is_not_enough_when_the_agreements_are_new(self):
        self.assertEqual(self.page("kept.set('chatAgreed', '6'); await act('enter'); return [el('age').hidden, el('detail').hidden];"), [False, True])

    def test_someone_under_18_goes_back_to_her_page_and_cannot_just_try_again(self):
        result = self.page("""
          await act('enter'); await act('minor'); const back = [el('age').hidden, el('chat').hidden];
          await act('enter'); return {back, again: el('age').innerHTML, asked: asked().filter(k => k.includes('open'))};
        """, newcomer=True)
        self.assertEqual(result["back"], [True, True])
        self.assertIn("只对成年人开放", result["again"])
        self.assertNotIn("同意", result["again"])
        self.assertEqual(result["asked"], [])

    def test_the_ai_notice_and_the_agreements_open_from_their_links(self):
        look = {**LOOK, "texts": {**LOOK["texts"], "title": "看<一>下"}}
        result = self.page("await act('enter'); await act('notice'); const ai = sheet(); await act('agreement'); const first = sheet(); await act('privacy'); return [ai, first, sheet(), el('age').hidden];", newcomer=True, look=look)
        for text in ("看&lt;一&gt;下", "不是她本人", "需要先解锁"):
            self.assertIn(text, result[0])
        self.assertIn("服务协议", result[1])
        self.assertIn("模型服务商", result[2])
        self.assertFalse(result[3])

    def test_a_subscriber_sees_the_replies_of_the_day_and_when_there_are_new_ones(self):
        for today, left, count in ((3, 3, "今天还剩 3 条"), (3, 23, "今天还剩 3 条，另有 20 条"), (0, 20, "还剩 20 条回复"), (0, 0, "今天的回复用完了")):
            with self.subTest(today=today, left=left):
                text, packs = self.page("shown.today = {limit: 50, left: data.today}; await agree(); return [el('left').textContent, el('packs').innerHTML];", today=today, left=left, unlocked=True)
                self.assertEqual(text, count)
                self.assertEqual("明天会有新的" in packs, left == 0)

    SUBSCRIBE = {"chat_text": "每天<都>能聊", "chat_button": "订阅后聊天", "sheet_title": "选套餐", "sheet_text": "不自动续费", "done": "订阅成功", "mine": [],
                 "plans": [{"id": "p1", "name": "AI 会员", "creator_id": None, "days": 30, "price_cents": 2990, "original_cents": None, "features": ["posts", "companion"], "daily_replies": 50, "includes": ["付费动态", "AI 聊天，每天 50 条"], "badge": "", "note": "", "button": "订阅"}]}

    def test_with_subscriptions_her_introduction_offers_the_plans_and_no_fee(self):
        got = self.page("""const ORDERED = {id: 's1', reference: '77', status: 'pending', name: 'AI 会员', amount_cents: 2990, expires_at: 1800000000, pay_url: 'https://pay.example/x'};
          b.serve({...replies, 'POST /api/subscriptions': ORDERED, 'POST /api/subscriptions/s1/refresh': {...ORDERED, status: 'paid'}});
          await agree(); const intro = el('detail').innerHTML; await act('plans'); const list = el('sheet').innerHTML; await act('choose-plan', {id: 'p1'}); await b.settle(); return {intro, list, last: el('sheet').innerHTML, tab: opened[0].location.href};""",
                        fans=True, live=True, agreed=True, unlocked=False, left=0, subscribe=self.SUBSCRIBE)
        self.assertIn("每天&lt;都&gt;能聊", got["intro"])
        self.assertIn('data-do="plans"', got["intro"])
        self.assertNotIn("9.9", got["intro"])
        self.assertIn("29.90", got["list"])
        self.assertEqual(got["tab"], "https://pay.example/x")
        self.assertIn("订阅成功", got["last"])

    def test_pictures_on_her_page_are_asked_for_in_one_size(self):
        self.assertEqual(self.page("return window.PDPage.sized(drawn.mediaUrl('m1'), 'avatar');", withPage=True), "/studio/api/page-media/m1?size=avatar")

    def test_a_visitor_who_is_not_an_admin_sees_only_a_message(self):
        result = self.page("return {age: el('age').hidden, notice: el('notice').textContent, asked: asked()};", missing=["GET BASE/api/me"])
        self.assertTrue(result["age"])
        self.assertIn("登录", result["notice"])
        self.assertEqual(result["asked"], ["GET /api/me"])

    # ---- talking
    def test_a_reply_is_shown_as_text(self):
        result = self.page("await agree(); await say('在吗'); return {log: el('log').innerHTML, box: el('text').value};")
        self.assertIn("&lt;b&gt;在呀&lt;/b&gt;", result["log"])
        self.assertEqual(result["box"], "")

    def test_she_waits_a_random_time_that_grows_with_the_reply_and_stays_within_bounds(self):
        def waits(chance, reply):
            return self.page("await agree(); waits.length = 0; await say('在吗'); return waits;", chance=chance,
                             answer={"reply": reply, "guard": None, "id": 3, "left": 1, "paid": 0})
        quiet, whole = waits(0, "好" * 10)[:2]
        self.assertEqual(quiet, 400)
        self.assertTrue(1500 <= whole <= 1600, whole)        # 400 + 800 + 10 x 40, less the time already gone
        self.assertGreater(waits(0, "好" * 50)[1], whole + 1500)
        slowest = waits(0.999, "好" * 300)
        self.assertTrue(1490 <= slowest[0] <= 1500 and slowest[1] <= 7500, slowest)

    def test_what_a_rule_answers_never_waits(self):
        for guard in ("crisis", "minor", "sexual", "trial"):
            with self.subTest(guard=guard):
                waits = self.page("await agree(); waits.length = 0; await say('在吗'); return waits.filter(ms => ms > 400);",
                                  answer={"reply": "请拨 12356", "guard": guard, "id": None, "left": 0, "paid": 0})
                self.assertEqual(waits, [])

    def test_a_failed_message_is_given_back(self):
        result = self.page("await agree(); await say('在吗'); return {box: el('text').value, log: el('log').innerHTML, note: el('note').textContent};",
                           missing=["POST BASE/api/companion/fans/f1/chat"])
        self.assertEqual(result["box"], "在吗")
        self.assertNotIn("在吗", result["log"])
        self.assertTrue(result["note"])

    def test_someone_in_danger_sees_the_help_page_even_with_no_replies_left(self):
        result = self.page("""
          await agree(); const before = el('help').hidden;
          await say('不想活了');
          return {before, help: el('help').hidden, log: el('log').hidden, packs: el('packs').innerHTML, form: el('send').hidden};
        """, left=0, answer={"reply": "请拨 12356", "guard": "crisis", "id": None, "left": 0, "paid": 0})
        self.assertEqual(result, {"before": True, "help": False, "log": True, "packs": "", "form": False})

    def test_someone_underage_can_neither_write_nor_buy(self):
        said = self.page("await agree(); await say('我15岁'); return [el('send').hidden, el('closed').innerHTML, el('packs').innerHTML];",
                         left=0, answer={"reply": "只对成年人开放", "guard": "minor", "id": None, "left": 0, "paid": 0})
        self.assertEqual((said[0], said[2]), (True, ""))
        self.assertIn("只对成年人开放", said[1])
        back = self.page("await agree(); return [el('chat').hidden, el('age').innerHTML];", left=0, underage=1)
        self.assertTrue(back[0])
        self.assertIn("只对成年人开放", back[1])

    def test_a_reply_can_be_rated_and_replaced(self):
        result = self.page("""
          await agree(); await say('在吗');
          await act('up'); const liked = b.calls.at(-1);
          await act('retry');
          return {liked, log: el('log').innerHTML, left: el('left').textContent};
        """)
        self.assertEqual(result["liked"]["body"], {"vote": "up"})
        self.assertIn("另一句", result["log"])
        self.assertNotIn("在呀", result["log"])
        self.assertIn("1", result["left"])

    def test_when_another_reply_breaks_a_rule_the_old_one_stays(self):
        result = self.page("await agree(); await say('在吗'); await act('retry'); return {log: el('log').innerHTML, note: el('note').textContent};",
                           retry={"reply": "x", "guard": "contact", "id": None})
        self.assertIn("在呀", result["log"])
        self.assertIn("保留", result["note"])

    def test_someone_reading_further_up_can_jump_to_the_newest(self):
        result = self.page("""
          await agree(); const log = el('log'), at = async top => { Object.assign(log, {scrollHeight: 2000, clientHeight: 500, scrollTop: top}); await b.fire(log, 'scroll'); return el('newest').hidden; };
          const seen = [await at(1500), await at(200)];
          await act('newest'); return [...seen, log.scrollTop];
        """)
        self.assertEqual(result, [True, False, 2000])

    def test_opening_the_keyboard_keeps_the_newest_message_in_view_unless_reading_further_up(self):
        result = self.page("""
          await agree(); const log = el('log');
          const shrink = async top => { Object.assign(log, {scrollHeight: 2000, clientHeight: 500, scrollTop: top}); await b.fire(log, 'scroll'); log.clientHeight = 200; for (const fn of listeners.resize) fn(); return log.scrollTop; };
          return [await shrink(1500), await shrink(300)];
        """)
        self.assertEqual(result, [2000, 300])

    # ---- choosing whom to talk to
    def test_with_several_uploaders_the_fan_chooses_and_sees_what_each_costs(self):
        result = self.page("await act('enter'); return {html: el('choose').innerHTML, shown: [el('choose').hidden, el('detail').hidden]};", many=True)
        self.assertEqual(result["shown"], [False, True])
        for text in ("选&lt;一&gt;位", "来&lt;聊&gt;", "已解锁 · 还剩 12 条", "¥9.9 解锁", "不是本人", 'data-id="beta"'):
            self.assertIn(text, result["html"])

    def test_choosing_another_uploader_opens_hers_and_going_back_returns_to_the_choice(self):
        result = self.page("""
          await act('enter');
          replies[`POST ${base}/api/companion/enter`] = {...shown, slug: 'beta', name: '小贝', fan: {...shown.fan, id: 'f2'}, unlocked: false, left: 0, messages: []}; b.serve(replies);
          await act('meet', {id: 'beta'});
          const hers = [el('detail').hidden, el('detail').innerHTML, el('name').textContent];
          await act('back');
          return {hers, back: el('choose').hidden, detail: el('detail').hidden, asked: b.calls.filter(c => c.key.includes('enter')).length};
        """, many=True)
        self.assertFalse(result["hers"][0])
        self.assertIn("小贝", result["hers"][1])
        self.assertEqual((result["hers"][2], result["back"], result["detail"], result["asked"]), ("小贝", False, True, 2))

    def test_the_choosing_page_and_the_choice_are_reported_for_the_right_uploader(self):
        result = self.page("""
          await act('enter');
          replies[`POST ${base}/api/companion/enter`] = {...shown, slug: 'beta', fan: {...shown.fan, id: 'f2'}}; b.serve({...replies, [`POST ${base}/api/companion/fans/f2/events`]: {}, [`GET ${base}/api/companion/fans/f2`]: shown});
          await act('meet', {id: 'beta'}); await act('back'); await b.settle();
          return b.calls.filter(c => c.key.endsWith('/events')).map(c => c.key.split('/').at(-2) + ' ' + c.body.kind);
        """, many=True)
        self.assertEqual(result, ["f1 seen", "f1 opened", "f1 agreed", "f1 listed", "f2 viewed", "f2 picked"])

    def test_with_the_choosing_page_off_nothing_about_it_is_reported(self):
        self.assertEqual(self.page("await act('enter'); return told();", many=True, choosing=False), ["seen", "opened", "agreed", "viewed"])

    def test_someone_who_agreed_before_still_counts_as_having_agreed(self):
        self.assertIn("agreed", self.page("await act('enter'); return told();", **self.LOCKED))

    def test_words_not_sent_yet_never_reach_another_uploader(self):
        self.assertEqual(self.page("""
          await act('enter'); await act('meet', {id: 'alpha'}); el('text').value = '只想和你说';
          replies[`POST ${base}/api/companion/enter`] = {...shown, slug: 'beta', fan: {...shown.fan, id: 'f2'}}; b.serve(replies);
          await act('meet', {id: 'beta'}); return el('text').value;
        """, many=True), "")

    def test_with_nobody_to_choose_between_or_the_page_off_her_introduction_comes_at_once(self):
        shown = "await act('enter'); const now = [el('choose').hidden, el('detail').hidden]; await act('back'); return [...now, el('detail').hidden];"
        self.assertEqual(self.page(shown), [True, False, True])
        self.assertEqual(self.page(shown, many=True, choosing=False), [True, False, True])

    def test_leaving_the_chat_returns_to_the_choice(self):
        self.assertEqual(self.page("await act('enter'); await act('meet', {id: 'alpha'}); await act('talk'); const open = el('chat').hidden; await b.fire(el('leave'), 'click'); return [open, el('chat').hidden, el('choose').hidden];", many=True),
                         [False, True, False])

    # ---- the same page for fans
    def test_for_fans_the_choice_opens_at_once_and_nothing_speaks_of_an_admin(self):
        result = self.page("return {choose: el('choose').hidden, html: el('choose').innerHTML, told: told(), title: document.title, asked: asked()};", many=True, fans=True)
        self.assertFalse(result["choose"])
        self.assertIn("/api/companion/media/p-alpha", result["html"])
        self.assertEqual(result["told"], ["opened", "agreed", "listed"])   # who saw the entrance is counted on her page
        self.assertEqual(result["asked"][:2], ["GET /api/companion/session", "POST /api/companion/enter"])

    def test_for_fans_18_comes_first_and_someone_younger_is_sent_back_to_her_page(self):
        result = self.page("const first = [el('age').hidden, el('choose').hidden]; await act('minor'); return {first, went: opened.at(-1)};", many=True, fans=True, newcomer=True)
        self.assertEqual(result, {"first": [False, True], "went": "/c/alpha"})

    def test_a_fans_agreement_is_kept_by_the_site_not_only_by_the_phone(self):
        result = self.page("""
          const asks = !el('age').hidden, before = b.calls.filter(c => c.key.endsWith('/agree')).length;
          await consent(); return {asks, before, sent: b.calls.find(c => c.key.endsWith('/agree')).body, detail: el('detail').hidden, told: told()};
        """, fans=True, agreed=False, **self.LOCKED)   # the phone says yes, the site does not know it
        self.assertEqual((result["asks"], result["before"], result["sent"], result["detail"]), (True, 0, {"version": 7}, False))
        self.assertEqual(result["told"], ["opened", "agreed", "viewed"])

    def test_if_the_agreement_cannot_be_kept_nothing_goes_on(self):
        result = self.page("await consent(); return [el('age').hidden, el('detail').hidden, el('toast').textContent];", fans=True, newcomer=True, missing=["POST /api/companion/agree"])
        self.assertEqual(result[:2], [False, True])
        self.assertTrue(result[2])

    def test_agreements_that_change_during_a_visit_are_asked_for_before_paying(self):
        result = self.page("""
          b.serve({...replies, [`GET ${fan}`]: {...shown, agreed: false}}); await act('meet', {id: 'alpha'});
          await act('unlock'); const first = [el('age').hidden, sheet()];
          await consent(); return {first, then: [el('age').hidden, sheet()]};
        """, fans=True, **self.LOCKED)
        self.assertEqual(result["first"], [False, ""])
        self.assertTrue(result["then"][0])
        self.assertIn("支付宝", result["then"][1])

    def test_leaving_goes_back_to_her_page(self):
        self.assertEqual(self.page("await act('quit'); return opened.at(-1);", many=True, fans=True), "/c/alpha")
        self.assertEqual(self.page("await act('back'); return opened.at(-1);", fans=True), "/c/alpha")

    def test_a_link_for_a_new_phone_is_used_once_and_taken_out_of_the_address(self):
        result = self.page("return {sent: b.calls.find(c => c.key.endsWith('/move')).body, order: asked().slice(0, 3), hash: location.hash};", fans=True, hash="#move=abc")
        self.assertEqual((result["sent"], result["hash"]), ({"code": "abc"}, ""))
        self.assertEqual(result["order"], ["GET /api/companion/session", "POST /api/companion/move", "POST /api/companion/enter"])

    def test_when_she_is_closed_a_fan_reads_that_and_finds_the_way_back(self):
        html = self.page("return el('notice').textContent + el('notice').innerHTML;", fans=True, missing=["POST /api/companion/enter"])
        self.assertIn('href="/c/alpha"', html)
        self.assertNotIn("后台", html)

    # ---- unlocking her
    LOCKED = {"unlocked": False, "left": 0}

    def test_a_locked_uploader_offers_only_her_fee(self):
        html = self.page("await act('enter'); return el('detail').innerHTML;", **self.LOCKED)
        for text in ("¥9.9 解锁", "含 20 条回复", "什么都能聊", "好奇心强"):
            self.assertIn(text, html)
        self.assertNotIn('data-do="talk"', html)
        self.assertNotIn("免费", html)

    def test_a_tap_on_unlock_is_reported_once_whether_or_not_anything_is_paid(self):
        told = self.page("await act('enter'); const before = told(); await act('unlock'); await act('cancel'); await act('unlock'); return [before, told()];", **self.LOCKED)
        self.assertEqual(told, [["seen", "opened", "agreed", "viewed"], ["seen", "opened", "agreed", "viewed", "wanted"]])

    def test_unlocking_leads_straight_to_the_payment(self):
        pay = self.page("await act('enter'); await consent(); await act('unlock'); return [el('age').hidden, sheet()];", newcomer=True, **self.LOCKED)
        self.assertTrue(pay[0])
        for text in ("解锁小&lt;阿&gt;", "¥</small>9.9", "含 20 条", "联系客服", "支付宝"):
            self.assertIn(text, pay[1])

    def test_unlocking_live_opens_the_chat_only_after_zpay_confirms(self):
        result = self.page("""
          await act('enter'); await act('unlock');
          replies[`POST ${fan}/orders`] = {...shown, order: {...ORDER, kind: 'unlock', replies: 20}}; b.serve(replies);
          await act('pay'); const sent = b.calls.find(c => c.key.endsWith('/orders')).body, waiting = [sheet(), el('chat').hidden];
          const paid = {...shown, unlocked: true, left: 20, order: {...ORDER, kind: 'unlock', replies: 20, status: 'paid', pay_url: null}};
          replies[`POST ${base}/api/companion/orders/o1/refresh`] = paid; replies[`POST ${fan}/open`] = paid; b.serve(replies);
          await act('check'); const done = sheet(); await act('talk');
          return {sent, waiting, done, chat: el('chat').hidden, left: el('left').textContent, detail: el('detail').innerHTML};
        """, live=True, **self.LOCKED)
        self.assertEqual({k: result["sent"][k] for k in ("kind", "replies", "price_cents")}, {"kind": "unlock", "replies": 20, "price_cents": 990})
        self.assertIn("解锁小", result["waiting"][0])
        self.assertTrue(result["waiting"][1])
        for text in ("已解锁小", "20 条", "截图", "2026", "开始聊天"):
            self.assertIn(text, result["done"])
        self.assertEqual((result["chat"], result["left"]), (False, "还剩 20 条回复"))
        self.assertIn("继续聊天", result["detail"])

    def test_a_fee_of_zero_opens_her_without_a_payment_window(self):
        result = self.page("""
          replies[`POST ${fan}/orders`] = replies[`POST ${fan}/open`] = {...shown, unlocked: true, left: 20, order: null}; b.serve(replies);
          await act('enter'); const offer = el('detail').innerHTML; await act('unlock');
          return {offer, chat: el('chat').hidden, sheet: sheet(), left: el('left').textContent};
        """, fee=0, **self.LOCKED)
        self.assertIn("免费解锁", result["offer"])
        self.assertEqual((result["chat"], result["sheet"], result["left"]), (False, "", "还剩 20 条回复"))

    def test_a_few_free_messages_first_when_the_admin_allows_them(self):
        result = self.page("""
          await act('enter'); const offer = el('detail').innerHTML; await act('talk');
          const left = el('left').textContent; await say('在吗');
          return {offer, left, end: el('packs').innerHTML, box: el('text').value};
        """, unlocked=False, left=2, trial=5, answer=self.TRIAL_OVER)
        self.assertIn("先免费聊 1 条", result["offer"])   # what the server says is left now
        self.assertEqual(result["left"], "试聊还剩 2 条")
        self.assertIn("试聊结束了", result["end"])
        self.assertIn("¥9.9 解锁", result["end"])
        self.assertNotIn("data-pack", result["end"])
        self.assertEqual(result["box"], "在吗")

    def test_a_payment_that_arrives_after_another_uploader_was_opened_changes_nothing_of_hers(self):
        result = self.page("""
          await act('enter'); await act('meet', {id: 'alpha'}); await act('unlock'); await act('pay'); await act('cancel');
          replies[`POST ${base}/api/companion/enter`] = {...shown, slug: 'beta', name: '小贝', fan: {...shown.fan, id: 'f2'}, unlocked: false, left: 0, order: null}; b.serve(replies);
          const late = act('check'); await act('meet', {id: 'beta'}); await late;
          return [sheet().includes('已'), el('detail').innerHTML.includes('继续聊天')];
        """, many=True, live=True, confirmed=True, **self.LOCKED)
        self.assertEqual(result, [False, False])

    # ---- the trial and the packs
    def test_the_free_replies_left_are_shown(self):
        result = self.page("await agree(); const first = el('left').textContent; await say('在吗'); return [first, el('left').textContent];")
        self.assertIn("2", result[0])
        self.assertIn("1", result[1])

    def test_when_nothing_is_left_the_words_are_given_back_and_packs_offered(self):
        result = self.page("""
          await agree(); const early = el('packs').innerHTML;
          await say('在吗');
          return {early, offer: el('packs').innerHTML, box: el('text').value, note: el('note').textContent, form: el('send').hidden};
        """, answer=self.TRIAL_OVER)
        self.assertEqual((result["early"], result["box"], result["form"]), ("", "在吗", False))
        self.assertIn("没有发送", result["note"])
        for text in ("回复用完了", "100 条", "¥9.9", "模拟", "联系客服"):
            self.assertIn(text, result["offer"])

    def test_buying_goes_through_the_payment_window_and_only_then_adds_replies(self):
        result = self.page("""
          await agree(); await say('在吗');
          await b.click('pack', {pack: '0'}); const pay = sheet(), quiet = asked().length;
          await act('pay'); const waiting = sheet(), still = asked().length;
          await act('paid');
          return {pay, waiting, quiet, still, sent: b.calls.at(-1), left: el('left').textContent, packs: el('packs').innerHTML, done: sheet()};
        """, answer=self.TRIAL_OVER)
        for text in ("100 条", "¥9.9", "不含微信", "联系客服", "模拟"):
            self.assertIn(text, result["pay"])
        self.assertIn("等待付款", result["waiting"])
        self.assertEqual(result["quiet"], result["still"])
        self.assertEqual({k: result["sent"]["body"][k] for k in ("replies", "price_cents")}, {"replies": 100, "price_cents": 990})
        self.assertRegex(result["sent"]["body"]["id"], "^[0-9a-f]{32}$")
        self.assertIn("100", result["left"])
        self.assertEqual(result["packs"], "")
        for text in ("2026", "截图", "复制订单号"):
            self.assertIn(text, result["done"])

    def test_trying_again_after_a_lost_connection_cannot_buy_twice(self):
        ids = self.page("""
          await agree(); await say('在吗');
          const buy = async () => { await b.click('pack', {pack: '0'}); await act('pay'); await act('paid'); };
          await buy(); await buy();
          return b.calls.filter(c => c.key.endsWith('/orders')).map(c => c.body.id);
        """, answer=self.TRIAL_OVER, missing=["POST BASE/api/companion/fans/f1/orders"])
        self.assertEqual((len(ids), len(set(ids))), (2, 1))

    BUY = "await agree(); await say('在吗'); await b.click('pack', {pack: '0'}); await act('pay');"

    def test_live_the_cashier_opens_and_the_replies_come_only_after_zpay_confirms(self):
        result = self.page(self.BUY + """
          const went = opened[0].location.href, waiting = sheet(), before = el('left').textContent;
          replies[`POST ${base}/api/companion/orders/o1/refresh`] = {...shown, left: 100, paid: 100, order: {...ORDER, status: 'paid', pay_url: null}}; b.serve(replies);
          await act('check');
          return {went, waiting, before, left: el('left').textContent, done: sheet()};
        """, answer=self.TRIAL_OVER, live=True)
        self.assertEqual(result["went"], "https://pay.example/submit.php?x=1")
        self.assertIn("等待付款", result["waiting"])
        self.assertNotIn("模拟", result["waiting"])
        self.assertNotIn("100", result["before"])
        self.assertIn("100", result["left"])
        self.assertIn("截图", result["waiting"])   # before going to Alipay is when a page gets lost
        for text in ("已到账", "2026", "截图"):
            self.assertIn(text, result["done"])

    def test_an_email_can_be_left_and_goes_with_the_order(self):
        result = self.page("""
          await agree(); await say('在吗'); await b.click('pack', {pack: '0'}); const pay = sheet();
          el('email').value = ' fan@example.com '; await act('pay');
          return {pay, email: b.calls.find(c => c.key.endsWith('/orders')).body.email};
        """, answer=self.TRIAL_OVER, live=True)
        self.assertIn("选填", result["pay"])
        self.assertEqual(result["email"], "fan@example.com")

    def test_where_no_new_tab_can_open_the_cashier_takes_this_one(self):
        self.assertEqual(self.page(self.BUY + "return opened.at(-1);", answer=self.TRIAL_OVER, live=True, popup=False), "https://pay.example/submit.php?x=1")

    def test_a_failed_order_closes_the_empty_tab_and_says_why(self):
        result = self.page(self.BUY + "return [opened[0].closed, el('toast').textContent];", answer=self.TRIAL_OVER, live=True, missing=["POST BASE/api/companion/fans/f1/orders"])
        self.assertTrue(result[0])
        self.assertTrue(result[1])

    def test_live_closing_the_window_never_claims_that_nothing_was_paid(self):
        html = self.page(self.BUY + "await act('cancel'); return el('packs').innerHTML;", answer=self.TRIAL_OVER, live=True)
        self.assertNotIn("没有扣款", html)
        self.assertIn("不用重复付", html)
        self.assertNotIn("模拟", html)

    def test_after_a_reload_a_payment_still_waiting_is_picked_up(self):
        order = {"id": "o1", "reference": "2026", "status": "pending", "replies": 100, "amount_cents": 990, "pay_url": "https://pay.example/submit.php?x=1"}
        self.assertIn("等待付款", self.page("await act('enter'); return sheet();", left=0, live=True, order=order))
        self.assertIn("100", self.page("await act('enter'); return el('left').textContent;", left=0, live=True, order=order, confirmed=True))

    def test_the_steps_a_visitor_takes_are_reported_once_each(self):
        look = {**LOOK, "box": {**LOOK["box"], "on": True}}
        self.assertEqual(self.page(self.BUY + "await act('cancel'); await b.click('pack', {pack: '0'}); return told();", look=look, answer=self.TRIAL_OVER), ["seen", "opened", "agreed", "viewed", "chose"])

    def test_closing_the_payment_says_nothing_was_taken(self):
        result = self.page("await agree(); await say('在吗'); await b.click('pack', {pack: '0'}); await act('cancel'); return el('packs').innerHTML;", answer=self.TRIAL_OVER)
        self.assertIn("也没有扣款", result)

    def test_without_packs_nothing_is_offered(self):
        result = self.page("await agree(); return el('packs').innerHTML;", left=0, packs=[])
        self.assertIn("用完", result)
        self.assertNotIn("购买", result)

    # ---- the menu
    WORDS = {"pack_fine": "单<次>付款", "pay_scope": "仅限{名字}", "pay_help": "七天内可退", "pay_once": "付一次", "keep_order": "请保存好", "underage": "不能使用", "label": "人工智能", "choose_label": "全部是 AI", "read_first": "先看<这些>", "notice_link": "AI 须知", "crisis_title": "你还好吗", "clear_warning": "清空就没了", "memory_note": "可以删除"}

    def words(self, script, **data):
        return self.page(script, terms={**ChatTerms().model_dump(), **self.WORDS}, **data)

    def test_the_lawyers_words_are_used_where_money_is_asked_for(self):
        out = self.words("await agree(); const packs = el('packs').innerHTML; await b.click('pack', {pack: '0'}); const pay = sheet(); await act('pay'); return {packs, pay, wait: sheet()};", left=0, live=True)
        self.assertIn("单&lt;次&gt;付款", out["packs"])
        for text in ("仅限小&lt;阿&gt;", "七天内可退", "付一次"):
            self.assertIn(text, out["pay"])
        self.assertIn("请保存好", out["wait"])

    def test_the_lawyers_words_are_used_for_age_safety_and_privacy(self):
        out = self.words("""await agree(); const label = el('label').textContent, crisis = el('crisisTitle').textContent;
          await act('ask-clear'); const clear = sheet(); await act('memories'); const memory = sheet(); await say('我15岁'); return {label, crisis, clear, memory, closed: el('closed').innerHTML};""",
                         answer={"reply": "旧的话", "guard": "minor", "id": None, "left": 0, "paid": 0})
        self.assertEqual((out["label"], out["crisis"]), ("人工智能", "你还好吗"))
        age = self.words("await act('enter'); return el('age').innerHTML;", newcomer=True)
        for text in ("先看&lt;这些&gt;", "《AI 须知》"):
            self.assertIn(text, age)
        self.assertIn("清空就没了", out["clear"])
        self.assertIn("可以删除", out["memory"])
        self.assertIn("不能使用", out["closed"])
        self.assertIn("全部是 AI", self.words("await act('enter'); return el('choose').innerHTML;", many=True))

    def test_the_menu_shows_and_forgets_what_the_ai_remembers(self):
        result = self.page("""
          await agree(); await act('menu'); const menu = sheet();
          await act('memories'); const list = sheet();
          await act('forget', {id: '5'});
          return {menu, list, sent: b.calls.at(-1).key.replace(base, ''), after: sheet()};
        """)
        for text in ("AI 记得的事", "主动问候", "复制聊天", "清空聊天", "关于 AI 分身", "联系客服"):
            self.assertIn(text, result["menu"])
        self.assertIn("养了&lt;猫&gt;", result["list"])
        self.assertEqual(result["sent"], "DELETE /api/companion/memories/5")
        self.assertNotIn("养了", result["after"])

    def test_what_was_learnt_during_this_chat_is_in_the_list(self):
        html = self.page("await agree(); after.memories = [{id: 9, kind: 'fact', text: '会开冰箱'}]; b.serve(replies); await act('memories'); return sheet();")
        self.assertIn("会开冰箱", html)

    def test_the_admins_words_about_the_ai_are_shown_with_her_name(self):
        look = {**LOOK, "texts": {**LOOK["texts"], "about": "她是 AI，不是{名字}本人<br>"}}
        html = self.page("await agree(); await act('about'); return sheet();", look=look)
        self.assertIn("不是小&lt;阿&gt;本人&lt;br&gt;", html)
        for text in ("备案", "待填写", "cn-model"):
            self.assertNotIn(text, html)

    def test_customer_service_is_never_an_empty_window(self):
        result = self.page("await agree(); await act('support'); const none = sheet(); return none;")
        self.assertIn("提供订单号", result)
        self.assertIn("二维码还没有设置", result)
        shown = self.page("await agree(); await act('support'); return sheet();", qr="/q.png")
        self.assertIn('src="/q.png"', shown)
        self.assertNotIn("还没有设置", shown)

    def test_when_the_chat_cannot_open_no_reason_is_leaked(self):
        html = self.page("await agree(); return el('closed').innerHTML;", missing=["POST BASE/api/companion/fans/f1/open"])
        self.assertIn("在休息", html)
        self.assertNotIn("操作失败", html)

    def test_clearing_asks_first(self):
        result = self.page("""
          await agree(); await act('menu'); await act('ask-clear'); const question = sheet(), before = asked().length;
          await act('clear'); return {question, untouched: before, sent: asked().slice(before)};
        """)
        self.assertIn("不能恢复", result["question"])
        self.assertIn("DELETE /api/companion/fans/f1/messages", result["sent"])

    def test_greetings_can_be_switched_off(self):
        result = self.page("await agree(); await act('menu'); await act('greetings'); return b.calls.at(-1);")
        self.assertEqual(result["body"], {"on": False})


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class LookScriptTests(unittest.TestCase):
    """companion_look.js draws the background and the small box for both the phone page and the portal."""

    def look(self, script, **data):
        return run("await b.load(data.files.render, data.assets + '/companion_look.js'); const L = window.PDLook;" + script, dir=str(ADMIN_JS), assets=str(ROOT / "app/static"), gradients=gradients(), look=LOOK, **data)

    def test_the_picture_used_is_the_upload_the_cover_or_her_avatar(self):
        script = """
          const from = (source, has) => L.picture({source, media: 'm1'}, {cover: null, avatar: null, ...has});
          return [from('upload', {}), from('cover', {cover: 'c1', avatar: 'a1'}), from('cover', {avatar: 'a1'}), from('cover', {}), from('gradient', {cover: 'c1'})];
        """
        self.assertEqual(self.look(script), [{"id": "m1", "soft": False}, {"id": "c1", "soft": False}, {"id": "a1", "soft": True}, None, None])

    def test_the_box_shows_its_words_as_text_with_the_number_of_free_replies(self):
        html = self.look("return L.box({...data.look.box, title: '<b>来</b>', text: '先免费聊 {免费条数} 条'}, {name: '小阿', avatar: null, free: 7, media: id => id});")
        self.assertIn("&lt;b&gt;来&lt;/b&gt;", html)
        self.assertIn("先免费聊 7 条", html)
        self.assertIn(">AI<", html)

    def test_the_line_is_left_out_when_the_box_is_narrow(self):
        html = self.look("return L.box({...data.look.box, w: 124}, {name: '小阿', avatar: null, free: 7, media: id => id});")
        self.assertNotIn("聊聊天", html)
