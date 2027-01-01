"""The chat with a person: who may open it, that a message is saved once and seen by nobody else, and its window."""
from pathlib import Path
import unittest
import uuid

from test_page_admin import ADMIN
from test_page_scripts import NODE, run
from test_social_scripts import HER, WORDS, run as view
from test_social_uploaders import UploaderHarness


class ChatHarness(UploaderHarness):
    def setUp(self):
        super().setUp()
        self.stage("on")

    def desk(self, method, path="", body=None):
        """The portal's 「真人聊天」 tab."""
        return self.client.request(method, ADMIN + "/api/direct" + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def tester(self, name="小糖"):
        phone = self.phone()
        self.ok(phone.register(name))
        self.ok(self.desk("POST", "/testers", {"username": name}))
        return phone

    def testing(self):
        self.ok(self.desk("PUT", "/stage", {"stage": "test"}))

    def window(self, phone, slug="alpha-collection", **params):
        return phone.web.get("/api/direct/to/" + slug, params=params)

    def write(self, phone, text="在吗", key=None, slug="alpha-collection"):
        return phone.web.post("/api/direct/to/" + slug, json={"client_id": key or uuid.uuid4().hex, "text": text},
                              headers={"X-CSRF-Token": phone.state()["csrf_token"], "Origin": self.settings.app_url})


class WhoMayChatTests(ChatHarness):
    def test_it_is_closed_until_the_admin_starts_a_test_and_closes_again(self):
        phone = self.tester()
        self.assertEqual(self.window(phone).status_code, 403)
        self.testing()
        self.assertEqual(self.window(phone).status_code, 200)
        self.ok(self.desk("PUT", "/stage", {"stage": "off"}))
        self.assertEqual((self.window(phone).status_code, self.write(phone).status_code), (403, 403))

    def test_only_named_test_accounts_get_in(self):
        self.testing()
        phone, other = self.tester(), self.phone()
        self.ok(other.register("路人"))
        self.assertEqual([self.window(p).status_code for p in (phone, other, self.phone())], [200, 403, 401])
        self.assertEqual([self.write(p).status_code for p in (other, self.phone())], [403, 401])
        listed, = self.ok(self.desk("GET"))["testers"]
        self.assertEqual(listed["username"], "小糖")
        self.ok(self.desk("DELETE", "/testers/" + listed["user_id"]))
        self.assertEqual(self.window(phone).status_code, 403)

    def test_it_cannot_be_opened_for_everyone_yet(self):
        self.assertEqual(self.desk("PUT", "/stage", {"stage": "on"}).status_code, 422)

    def test_a_name_without_an_account_is_refused(self):
        self.assertEqual(self.desk("POST", "/testers", {"username": "没有这个人"}).status_code, 404)

    def test_nobody_chats_as_a_fan_with_a_page_they_look_after(self):
        self.testing()
        her = self.invited("alpha", "taotao")
        self.ok(self.desk("POST", "/testers", {"username": "taotao"}))
        self.assertEqual((self.window(her).status_code, self.window(her, "beta-collection").status_code), (403, 200))

    def test_an_uploader_who_is_not_shown_is_not_found(self):
        self.testing()
        self.assertEqual(self.window(self.tester(), "nobody").status_code, 404)


class MessageTests(ChatHarness):
    def setUp(self):
        super().setUp()
        self.testing()

    def texts(self, phone, **where):
        return [m["text"] for m in self.ok(self.window(phone, **where))["messages"]]

    def test_what_someone_wrote_is_there_again_on_another_phone(self):
        phone = self.tester()
        self.assertEqual(self.texts(phone), [])
        sent = self.ok(self.write(phone, "  在吗？\n今天忙不忙  "))
        self.assertEqual((sent["text"], sent["mine"]), ("在吗？\n今天忙不忙", True))
        other = self.phone()
        self.ok(other.login("小糖"))
        self.assertEqual(self.ok(self.window(other))["messages"], [sent])

    def test_the_same_message_sent_twice_is_saved_once(self):
        phone, key = self.tester(), uuid.uuid4().hex
        first, again = (self.ok(self.write(phone, key=key)) for _ in range(2))
        self.assertEqual(first, again)
        self.assertEqual(len(self.texts(phone)), 1)
        self.ok(self.write(phone))   # the same words on purpose are another message
        self.assertEqual(len(self.texts(phone)), 2)

    def test_nobody_sees_or_touches_someone_elses_conversation(self):
        one, two, key = self.tester("one"), self.tester("two"), uuid.uuid4().hex
        first = self.ok(self.write(one, "只给你看", key=key))
        self.assertEqual(self.texts(two), [])
        second = self.ok(self.write(two, "我的", key=key))   # even with the same id from the phone
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual((self.texts(one), self.texts(two)), (["只给你看"], ["我的"]))

    def test_each_uploader_has_a_conversation_of_her_own(self):
        phone = self.tester()
        self.ok(self.write(phone, "给甲"))
        self.ok(self.write(phone, "给乙", slug="beta-collection"))
        self.assertEqual((self.texts(phone), self.texts(phone, slug="beta-collection")), (["给甲"], ["给乙"]))

    def test_opening_the_window_writes_nothing(self):
        phone = self.tester()
        self.ok(self.window(phone))
        self.assertEqual(self.rows("SELECT * FROM direct_conversations"), [])

    def test_empty_and_too_long_messages_are_refused(self):
        phone = self.tester()
        self.assertEqual([self.write(phone, text).status_code for text in ("", " \n ", "字" * 501, "字" * 500)], [422, 422, 422, 200])

    def test_what_was_typed_stays_as_it_was_but_invisible_signs_do_not(self):
        phone = self.tester()
        for typed, kept in (("你好\u3000呀 👨\u200d👩\u200d👧 ❤\ufe0f", None), ("<b>粗</b> & 'x'", None), ("a\r\nb", "a\nb"), ("a\x00b\u202ec", "abc")):
            with self.subTest(typed=typed):
                self.assertEqual(self.ok(self.write(phone, typed))["text"], kept or typed)
        self.assertEqual(self.write(phone, "\u200b\u200b").status_code, 422)

    def test_an_id_that_is_not_one_is_refused(self):
        phone = self.tester()
        self.assertEqual(self.write(phone, key="1").status_code, 422)

    def test_the_latest_messages_come_first_and_older_ones_when_asked(self):
        phone = self.tester()
        self.ok(self.desk("PUT", "/limits", {"longest": 500, "a_minute": 60, "a_day": 1000}))
        for n in range(53):
            self.ok(self.write(phone, str(n)))
        latest = self.ok(self.window(phone))
        self.assertEqual(([m["text"] for m in latest["messages"]], latest["more"]), ([str(n) for n in range(3, 53)], True))
        older = self.ok(self.window(phone, before=latest["messages"][0]["id"]))
        self.assertEqual(([m["text"] for m in older["messages"]], older["more"]), (["0", "1", "2"], False))

    def test_the_window_says_who_she_is_and_who_they_are_but_no_numbers_of_the_site(self):
        phone = self.tester()
        shown = self.ok(self.window(phone))
        self.assertEqual((shown["her"]["slug"], shown["me"]["username"], shown["longest"]), ("alpha-collection", "小糖", 500))
        self.assertEqual(set(shown), {"her", "me", "longest", "messages", "more"})


class LimitTests(ChatHarness):
    def setUp(self):
        super().setUp()
        self.testing()

    def limits(self, **changes):
        return self.desk("PUT", "/limits", {"longest": 500, "a_minute": 10, "a_day": 30, **changes})

    def test_so_many_a_day_to_each_uploader_and_a_retry_counts_once(self):
        self.ok(self.limits(a_day=2))
        phone, key = self.tester(), uuid.uuid4().hex
        self.ok(self.write(phone, key=key))
        self.ok(self.write(phone, key=key))
        last = uuid.uuid4().hex
        self.ok(self.write(phone, key=last))
        self.assertEqual(self.write(phone).status_code, 429)
        self.ok(self.write(phone, key=last))   # it was saved: asking again is no new message
        self.ok(self.write(phone, slug="beta-collection"))
        self.days = 1
        self.ok(self.write(phone))

    def test_so_many_a_minute_to_all_together(self):
        self.ok(self.limits(a_minute=2))
        phone = self.tester()
        self.ok(self.write(phone))
        self.ok(self.write(phone, slug="beta-collection"))
        self.assertEqual(self.write(phone).status_code, 429)
        self.days = 61 / 86400
        self.ok(self.write(phone))

    def test_limits_that_make_no_sense_are_refused_and_the_switch_stays(self):
        self.assertEqual(self.limits(a_day=0).status_code, 422)
        self.ok(self.limits(longest=5))
        shown = self.ok(self.desk("GET"))
        self.assertEqual((shown["stage"], shown["limits"]["longest"]), ("test", 5))
        self.assertEqual(self.write(self.tester(), "六个字六个字").status_code, 422)


class WayInTests(ChatHarness):
    def test_her_button_leads_to_the_person_only_for_who_may_chat(self):
        self.testing()
        phone, other = self.tester(), self.phone()
        self.ok(other.register("路人"))
        self.assertEqual([self.uploader(web=p.web)["talk"] for p in (phone, other, self.phone())], ["/chat/alpha-collection", None, None])
        self.ok(self.subscribe(phone, self.plan()))
        listed, = self.ok(phone.web.get("/api/social/uploaders"))["subscribed"]
        self.assertEqual(listed["talk"], "/chat/alpha-collection")

    def test_the_window_has_an_address_of_the_app_and_login_leads_back_to_it(self):
        home = self.other_client().get("/").text
        self.assertEqual(self.other_client().get("/chat/alpha-collection").text, home)
        self.assertIn(r"chat(?:\/[A-Za-z0-9_-]+)?", (STATIC / "account.js").read_text("utf-8"))

    def test_opening_it_is_a_step_in_the_statistics(self):
        phone = self.phone()
        self.assertEqual(self.post("/api/social/seen", {"step": "talk", "slug": "alpha-collection"}, phone.web).status_code, 204)
        shown = self.ok(self.client.get(ADMIN + "/api/stats"))["app"]["steps"]
        self.assertEqual(next(s["visitors"] for s in shown if s["step"] == "talk"), 1)
        self.assertRegex((STATIC.parent / "admin_static/stats.js").read_text("utf-8"), r"talk: \['")


STATIC = Path(__file__).resolve().parents[1] / "app/static"
TAO = {"name": "桃桃<b>", "slug": "peach", "avatar": None}


def said(n, text="在吗", mine=True, at=1798200000):
    return {"id": n, "mine": mine, "text": text, "at": at}


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class WindowTests(unittest.TestCase):
    """The window itself. ``answers``: what the server does with each message sent, in turn: "save", "lose" (saved, but the
    answer never arrives) or [status, words]."""
    OPEN = """
      globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} }; globalThis.matchMedia = () => ({matches: true});
      b.find('#sTrack').parentElement = {clientWidth: 366}; b.find('#tabs').children = [];
      const went = []; location.assign = path => went.push(path); history.replaceState = (a, c, path) => { went.push(path); location.pathname = path; };
      location.pathname = '/chat/peach';
      b.serve({'GET /api/social': {csrf_token: 'c', words: data.words, demo: true}, 'POST /api/social/seen': {}, 'POST /api/social/stay': {}, 'GET /api/social/uploaders/peach': data.page});
      const usual = globalThis.fetch, sent = [], saved = new Map();
      globalThis.fetch = async (path, options = {}) => {
        if (!path.includes('/direct/to/')) return usual(path, options);
        const reply = (status, body) => ({ok: status === 200, status, json: async () => structuredClone(body)});
        if (data.closed) return reply(data.closed, {detail: 'x'});
        if (options.method !== 'POST') return path.includes('before=') ? reply(200, {...data.talk, messages: data.older, more: false}) : reply(200, data.talk);
        const body = JSON.parse(options.body), answer = data.answers.shift() ?? 'save';
        sent.push(body);
        if (Array.isArray(answer)) return reply(answer[0], {detail: answer[1]});
        if (!saved.has(body.client_id)) saved.set(body.client_id, {id: 100 + saved.size, mine: true, text: body.text, at: 1798200000});
        if (answer === 'lose') throw new TypeError('network');
        return reply(200, saved.get(body.client_id));
      };
      await b.load(...['render', 'subscribe', 'visits', 'social_view', 'social_talk', 'social'].map(name => `${data.dir}/${name}.js`));
      const shown = () => b.find('#sSaid').innerHTML;
      const write = async text => { b.find('#sWrite').value = text; await b.fire(document, 'submit', {target: {dataset: {form: 'talk'}, elements: {text: b.find('#sWrite')}}}); };
    """

    def open(self, script, messages=(), more=False, older=(), answers=(), closed=None):
        page = {**HER, "signature": "", "background": None, "chat": None, "talk": None, "tags": [], "pictures": [], "locked": 0, "plan": None, "bought": False, "wechat": None, "mine": False}
        return run(self.OPEN + script, words=WORDS, dir=str(STATIC), closed=closed, page=page, older=list(older), answers=list(answers),
                   talk={"her": TAO, "me": {"username": "fan", "nickname": "糖糖"}, "longest": 500, "messages": list(messages), "more": more})

    def test_both_faces_stand_beside_what_was_said(self):
        shown = self.open("return shown();", [said(1, "在吗"), said(2, "在的<i>", mine=False)])
        self.assertLess(shown.index("在吗"), shown.index("在的&lt;i&gt;"))
        self.assertEqual((shown.count('class="s-say is-mine"'), shown.count('class="s-say"')), (1, 1))
        self.assertIn(">糖<", shown)
        self.assertIn(">桃<", shown)

    def test_an_empty_conversation_says_what_to_expect(self):
        self.assertIn(WORDS["talk_empty"], self.open("return shown();"))

    def test_a_message_appears_at_once_and_stays_once_it_is_saved(self):
        got = self.open("await write(' 晚安 '); return [shown(), sent, b.find('#sWrite').value];")
        self.assertEqual(got[0].count("晚安"), 1)
        self.assertNotIn("is-waiting", got[0])
        self.assertEqual([m["text"] for m in got[1]], ["晚安"])
        self.assertRegex(got[1][0]["client_id"], "^[0-9a-f]{32}$")
        self.assertEqual(got[2], "")

    def test_a_lost_answer_keeps_the_words_and_trying_again_does_not_double_them(self):
        got = self.open("await write('晚安'); const lost = shown(); await b.click('do', {do: 'talk-again', id: sent[0].client_id}); return [lost, shown(), sent, saved.size];", answers=["lose", "save"])
        self.assertIn(WORDS["talk_failed"], got[0])
        self.assertNotIn(WORDS["talk_failed"], got[1])
        self.assertEqual(got[1].count("晚安"), 1)
        self.assertEqual(got[2][0], got[2][1])
        self.assertEqual(got[3], 1)

    def test_a_refused_message_says_why_and_is_not_offered_again(self):
        shown = self.open("await write('电话'); return shown();", answers=[[422, "这条<不行>"]])
        self.assertIn("这条&lt;不行&gt;", shown)
        self.assertNotIn("talk-again", shown)

    def test_too_many_says_so_and_can_be_sent_later(self):
        shown = self.open("await write('一'); return shown();", answers=[[429, "请稍等一分钟。"]])
        self.assertIn("请稍等一分钟。", shown)
        self.assertIn("talk-again", shown)

    def test_trouble_of_the_server_is_told_like_a_lost_connection(self):
        shown = self.open("await write('一'); return shown();", answers=[[502, "Bad gateway"]])
        self.assertIn(WORDS["talk_failed"], shown)
        self.assertNotIn('role="alert"', shown)

    def test_messages_are_sent_one_after_the_other(self):
        self.assertEqual(self.open("write('一'); write('二'); await write('三'); return sent.map(m => m.text);"), ["一", "二", "三"])

    def test_nothing_is_sent_when_nothing_was_typed(self):
        self.assertEqual(self.open("await write('  \\n '); return sent;"), [])

    def test_older_messages_are_put_before_the_others(self):
        shown = self.open("const before = shown(); await b.click('do', {do: 'talk-older'}); return [before, shown()];", [said(51, "新的")], more=True, older=[said(1, "旧的")])
        self.assertIn(WORDS["talk_older"], shown[0])
        self.assertLess(shown[1].index("旧的"), shown[1].index("新的"))
        self.assertNotIn(WORDS["talk_older"], shown[1])

    def test_who_is_not_logged_in_logs_in_and_who_may_not_chat_sees_her_page(self):
        self.assertEqual(self.open("return went;", closed=401), ["/account?next=%2Fchat%2Fpeach"])
        self.assertEqual(self.open("return went;", closed=403), ["/u/peach"])

    def test_her_page_offers_the_person_and_the_ai_apart(self):
        her = {**HER, "signature": "", "background": None, "chat": "/c/peach/chat", "talk": "/chat/peach", "tags": [], "pictures": [], "locked": 0, "plan": None, "bought": False, "wechat": None, "mine": False}
        both, ai = view("return [V.uploader(data.her), V.uploader({...data.her, talk: null})];", her=her)
        self.assertIn('href="/chat/peach"', both)
        self.assertIn(WORDS["her_ai_chat"], both)
        self.assertNotIn(WORDS["her_ai_chat"], ai)   # without the chat with a person everything stays as it was
        self.assertIn('href="/c/peach/chat"', ai)
        row = view("return V.uploaders({subscribed: [data.her], more: []});", her=her)
        self.assertIn('href="/chat/peach"', row)
        self.assertNotIn("/c/peach/chat", row)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PortalTabTests(ChatHarness):
    def tab(self, script):
        return run("""b.serve({}); await b.load(data.files.render, data.direct); const calls = [], said = [];
          const api = async (path, options = {}) => { calls.push([options.method || 'GET', path, options.body ?? null]); return structuredClone(data.overview); };
          await PDDirect.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); await b.settle(); const html = () => b.find('#app').innerHTML;
          const submit = (id, values) => b.fire(document, 'submit', {target: {id, elements: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, {value: v}]))}});""" + script,
                   overview=self.ok(self.desk("GET")), direct=str(STATIC.parent / "admin_static/direct.js"))

    def test_it_shows_the_switch_and_who_tests(self):
        self.tester("小糖")
        shown = self.tab("return html();")
        for words in ("未开放", "小糖", 'data-di="test"', 'value="500"', 'value="30"'):
            self.assertIn(words, shown)
        self.testing()
        self.assertIn('data-di="off"', self.tab("return html();"))

    def test_the_switch_the_names_and_the_limits_are_sent(self):
        self.tester("小糖")
        sent = self.tab("await b.click('di', {di: 'test'}); await submit('diTester', {username: ' 小明 '}); await b.click('di', {di: 'remove', id: 'u1'}); await submit('diLimits', {longest: '300', a_minute: '5', a_day: '20'}); return calls.slice(1);")
        self.assertEqual(sent, [["PUT", "/api/direct/stage", {"stage": "test"}], ["POST", "/api/direct/testers", {"username": "小明"}],
                                ["DELETE", "/api/direct/testers/u1", None], ["PUT", "/api/direct/limits", {"longest": 300, "a_minute": 5, "a_day": 20}]])

    def test_the_portal_has_the_tab(self):
        self.assertIn('data-view="direct"', self.client.get(ADMIN).text)
        self.assertIn("PDDirect", self.client.get(ADMIN + "/direct.js").text)


if __name__ == "__main__":
    unittest.main()
