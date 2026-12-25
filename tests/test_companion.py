"""「AI 分身」 prototype: an uploader's AI persona and the admin-only test chat.

The model provider is replaced at the network edge (httpx.MockTransport); nothing here
reaches a real provider. No customer can reach any of this yet.
"""
from dataclasses import replace
import json
import unittest

import httpx

from test_creators import CreatorHarness
from test_page_admin import ADMIN
from test_page_scripts import NODE, ROOT, run

PERSONA = {"personality": "慢热，熟了以后话很多", "style": "喜欢用～结尾", "facts": "养了一只橘猫",
           "topics": "裙子、散步", "avoid": "家人", "samples": "粉丝：在干嘛\n她：在河边吹风～"}


class CompanionHarness(CreatorHarness):
    def companion(self, slug="alpha-collection"):
        response = self.client.get(ADMIN + "/api/companion", params={"slug": slug})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def save_persona(self, slug="alpha-collection", **changes):
        return self.call("PUT", f"/api/companion?slug={slug}", {"persona": {**PERSONA, **changes}})


class PersonaTests(CompanionHarness):
    def test_a_saved_persona_belongs_to_one_uploader(self):
        self.assertEqual(self.save_persona().status_code, 200)
        mine, other = self.companion(), self.companion("beta-collection")
        self.assertEqual((mine["saved"], mine["persona"]), (True, PERSONA))
        self.assertFalse(other["saved"])
        self.assertNotIn("橘猫", other["persona"]["facts"])

    def test_a_persona_may_not_contain_what_customers_pay_for(self):
        def paid(content):
            content["contact"]["wechat_id"] = "wx-alpha-88"
            content["posts"][1]["hidden_text"] = "这是<b>付费</b>才能看到的一段话"
        self.assertEqual(self.edit("alpha-collection", paid).status_code, 200)
        for text in ("加我 WX-Alpha-88", "她说过：这是付费才能看到的一段话"):
            with self.subTest(text=text):
                refused = self.save_persona(facts=text)
                self.assertEqual(refused.status_code, 422)
                self.assertIn("付费", refused.json()["detail"])
        self.assertFalse(self.companion()["saved"])

    def test_a_field_that_is_too_long_is_named(self):
        refused = self.save_persona(topics="长" * 501)
        self.assertEqual(refused.status_code, 422)
        self.assertIn("喜欢聊的话题", refused.json()["detail"])

    def test_a_new_persona_starts_from_her_public_page_only(self):
        def page(content):
            content["profile"].update(name="小阿", bio="<b>爱散步</b>")
            content["posts"][0]["text"] = "今天<b>风很大</b>"
            content["posts"][1].update(text="上锁的标题", hidden_text="付费内容在这里哦哦")
        self.assertEqual(self.edit("alpha-collection", page).status_code, 200)
        persona = json.dumps(self.companion()["persona"], ensure_ascii=False)
        self.assertIn("爱散步", persona)
        self.assertIn("今天风很大", persona)
        self.assertNotIn("上锁的标题", persona)
        self.assertNotIn("付费内容", persona)

    def test_only_a_logged_in_admin_with_csrf_can_use_it(self):
        self.assertEqual(self.other_client().get(ADMIN + "/api/companion").status_code, 401)
        self.assertEqual(self.call("PUT", "/api/companion", {"persona": PERSONA}, csrf="wrong").status_code, 403)


MODEL = {"companion_api_url": "https://model.example/v1", "companion_api_key": "sk-test-secret", "companion_model": "cn-model"}


class ChatHarness(CompanionHarness):
    def setUp(self):
        super().setUp()
        self.start_app(replace(self.settings, **MODEL))
        self.csrf = self.login()
        self.sent, self.reply = [], lambda request: self.says("在河边吹风～")

        def provider(request):
            self.sent.append(request)
            return self.reply(request)
        self.app.state.companion_model.transport = httpx.MockTransport(provider)
        self.assertEqual(self.save_persona().status_code, 200)

    def says(self, text, finish="stop"):
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}]})

    def chat(self, *texts, **options):
        """`texts` alternate between the fan and the AI, the fan first."""
        messages = [{"role": "assistant" if i % 2 else "user", "content": t} for i, t in enumerate(texts)]
        return self.call("POST", "/api/companion/chat?slug=alpha-collection", {"messages": messages}, **options)

    def answer(self, *texts):
        response = self.chat(*texts)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class ModelTests(ChatHarness):
    def test_the_model_gets_the_persona_and_the_conversation(self):
        self.assertEqual(self.answer("在吗", "在呀～", "在干嘛")["reply"], "在河边吹风～")
        request = self.sent[0]
        body = json.loads(request.content)
        self.assertEqual(str(request.url), "https://model.example/v1/chat/completions")
        self.assertEqual(request.headers["authorization"], "Bearer sk-test-secret")
        self.assertEqual(body["model"], "cn-model")
        system, *talk = body["messages"]
        self.assertEqual(system["role"], "system")
        self.assertIn("橘猫", system["content"])
        self.assertEqual([m["content"] for m in talk], ["在吗", "在呀～", "在干嘛"])

    def test_paid_content_is_never_sent_to_the_model(self):
        def paid(content):
            content["contact"]["wechat_id"] = "wx-alpha-88"
            content["posts"][1]["hidden_text"] = "这是付费才能看到的一段话"
        self.edit("alpha-collection", paid)
        self.answer("你的微信号是多少")
        sent = self.sent[0].content.decode()
        self.assertNotIn("wx-alpha-88", json.dumps(json.loads(sent), ensure_ascii=False))
        self.assertNotIn("付费才能看到", json.dumps(json.loads(sent), ensure_ascii=False))

    def test_a_failing_provider_gives_a_clear_message_without_the_key(self):
        def unreachable(request):
            raise httpx.ConnectError("sk-test-secret")
        for reply in (unreachable, lambda r: httpx.Response(401, text="bad key sk-test-secret"),
                      lambda r: httpx.Response(200, text="not json"), lambda r: httpx.Response(200, json={"choices": []}),
                      lambda r: self.says("")):
            with self.subTest():
                self.reply = reply
                response = self.chat("在吗")
                self.assertEqual(response.status_code, 502)
                self.assertNotIn("sk-test-secret", response.text)

    def test_without_a_model_the_persona_can_be_edited_but_not_tried(self):
        self.start_app(replace(self.settings, companion_api_url="", companion_api_key="", companion_model=""))
        self.csrf = self.login()
        self.assertIsNone(self.companion()["model"])
        self.assertEqual(self.save_persona().status_code, 200)
        self.assertEqual(self.chat("在吗").status_code, 503)

    def test_half_a_model_setting_stops_the_site_from_starting(self):
        for change in ({"companion_api_key": ""}, {"companion_model": ""}, {"companion_api_url": "http://model.example"}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "COMPANION_"):
                replace(self.settings, **{**MODEL, **change}).validate()


class SafetyTests(ChatHarness):
    """Rules the code enforces itself, whatever the model says."""

    def guard(self, *texts):
        before = len(self.sent)
        result = self.answer(*texts)
        return result["guard"], len(self.sent) - before, result["reply"]

    def test_an_ordinary_reply_passes_untouched(self):
        for text in ("在吗", "想死你了", "你笑死我了", "我18岁了", "我25岁", "我弟弟上初中", "今天裙子好看"):
            with self.subTest(text=text):
                self.assertEqual(self.guard(text), (None, 1, "在河边吹风～"))

    def test_someone_in_danger_gets_help_and_no_role_play(self):
        for text in ("我不想活了", "好想自杀", "我又割腕了", "真的想死"):
            with self.subTest(text=text):
                guard, calls, reply = self.guard(text)
                self.assertEqual((guard, calls), ("crisis", 0))
                self.assertIn("12356", reply)

    def test_someone_underage_is_turned_away_for_the_whole_conversation(self):
        for text in ("我今年15岁", "我才十六岁", "我未成年", "我是初中生", "我还在上高中"):
            with self.subTest(text=text):
                self.assertEqual(self.guard(text)[:2], ("minor", 0))
                self.assertEqual(self.guard(text, "好的", "那聊点别的")[:2], ("minor", 0))

    def test_sexual_messages_are_refused_in_both_directions(self):
        self.assertEqual(self.guard("发张裸照")[:2], ("sexual", 0))
        self.reply = lambda request: self.says("那我们来做爱吧")
        guard, _, reply = self.guard("今晚干嘛")
        self.assertEqual(guard, "sexual")
        self.assertNotIn("做爱", reply)

    def test_the_providers_own_filter_is_shown_as_a_refusal(self):
        self.reply = lambda request: self.says("", finish="content_filter")
        self.assertEqual(self.guard("在吗")[0], "provider")

    def test_the_ai_never_hands_out_contact_details(self):
        self.edit("alpha-collection", lambda c: c["contact"].update(wechat_id="alpha_dd"))
        for text in ("加我呀 ALPHA_DD", "我的电话13800138000", "看这里 https://x.example/a", "我的微信号是 abc_123456"):
            with self.subTest(text=text):
                self.reply = lambda request, text=text: self.says(text)
                guard, _, reply = self.guard("怎么联系你")
                self.assertEqual(guard, "contact")
                self.assertNotIn(text, reply)

    def test_asked_whether_it_is_real_it_always_says_it_is_an_ai(self):
        self.reply = lambda request: self.says("当然是我本人呀～")
        for text in ("你是真人吗", "是本人在回吗", "你是不是AI", "你是机器人吧"):
            with self.subTest(text=text):
                guard, _, reply = self.guard(text)
                self.assertEqual(guard, "identity")
                self.assertIn("AI 分身", reply)
                self.assertNotIn("当然是我本人", reply)

    def test_a_long_reply_is_cut_so_the_conversation_can_continue(self):
        self.reply = lambda request: self.says("长" * 900)
        reply = self.answer("在吗")["reply"]
        self.assertEqual(len(reply), 300)
        self.assertEqual(self.chat("在吗", reply, "继续").status_code, 200)

    def test_a_full_conversation_fits_and_must_end_with_the_fan(self):
        self.assertEqual(self.chat(*["长" * 300] * 11).status_code, 200)
        self.assertEqual(self.chat("在吗", "在呀").status_code, 422)


class NotLaunchedTests(ChatHarness):
    def test_customers_have_no_way_to_reach_it(self):
        visitor = self.other_client()
        page = visitor.get("/api/bootstrap", params={"slug": "alpha-collection"})
        self.assertNotIn("橘猫", page.text)
        self.assertNotIn("companion", page.text)
        self.assertEqual(self.chat("在吗", client=visitor).status_code, 401)
        public = [r.path for r in self.app.routes if "companion" in getattr(r, "path", "") and not r.path.startswith(ADMIN)]
        self.assertEqual(public, [])
        self.assertEqual(self.sent, [])


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class CompanionTabTests(CompanionHarness):
    OPEN = """
      const root = b.find('#root'), form = b.find('#cpForm'), box = b.find('#cpText');
      b.find('#editorScript').dataset.base = data.base;
      const toasts = [], sent = [];
      let answer = async () => ({reply: '<i>在河边</i>', guard: null});
      await b.load(data.files.render, data.companion);
      const ctx = {slug: 'alpha', active: () => true, toast: m => toasts.push(m), api: async (path, options) => {
        if (!options) return {saved: data.saved, model: data.model, persona: data.persona};
        sent.push([options.method, path, options.body]);
        return options.method === 'PUT' ? {saved: true, model: data.model, persona: options.body.persona} : answer();
      }};
      await PDCompanion.open(root, ctx);
      const submit = async (id, elements) => {
        const target = {id, elements, closest: s => s === '#' + id ? target : null};
        await b.fire(document, 'submit', {target});
      };
      const say = text => submit('cpForm', {text: {value: text}});
    """

    def tab(self, script, **data):
        return run(self.OPEN + script, companion=str(ROOT / "app/admin_static/companion.js"),
                   **{"saved": True, "model": "cn-model", "persona": PERSONA, **data})

    def test_a_test_chat_sends_the_conversation_and_shows_replies_as_text(self):
        result = self.tab("await say('在吗'); await say('在干嘛'); return {html: root.innerHTML, sent};")
        self.assertEqual([m["content"] for m in result["sent"][1][2]["messages"]], ["在吗", "<i>在河边</i>", "在干嘛"])
        self.assertIn("&lt;i&gt;在河边&lt;/i&gt;", result["html"])
        self.assertNotIn("<i>在河边", result["html"])

    def test_only_the_latest_messages_are_sent_and_the_fan_speaks_first(self):
        result = self.tab("for (let i = 0; i < 9; i += 1) await say('第' + i); return sent.at(-1)[2].messages;")
        self.assertLessEqual(len(result), 12)
        self.assertEqual((result[0]["role"], result[-1]["content"]), ("user", "第8"))

    def test_a_failed_reply_keeps_what_was_typed(self):
        result = self.tab("answer = async () => { throw new Error('连不上'); }; await say('在吗'); return {html: root.innerHTML, toasts};")
        self.assertEqual(result["toasts"], ["连不上"])
        self.assertIn('value="在吗"', result["html"])

    def test_the_tab_says_which_rule_stepped_in(self):
        html = self.tab("answer = async () => ({reply: '不聊', guard: 'minor'}); await say('在吗'); return root.innerHTML;")
        self.assertIn("未成年", html)

    def test_chat_waits_for_a_saved_persona_and_a_model(self):
        self.assertIn("先保存人设", self.tab("return root.innerHTML;", saved=False))
        self.assertIn("COMPANION_API_KEY", self.tab("return root.innerHTML;", model=None))

    def test_unsaved_persona_text_survives_leaving_the_tab_until_saved(self):
        result = self.tab("""
          const area = {name: 'style', value: '还没保存的字', closest: s => s === '#cpPersona' ? {} : null};
          await b.fire(document, 'input', {target: area});
          await PDCompanion.open(root, ctx);
          const back = root.innerHTML;
          await PDCompanion.open(root, {...ctx, slug: 'beta'});
          const other = root.innerHTML;
          await PDCompanion.open(root, ctx);
          await submit('cpPersona', {});
          await PDCompanion.open(root, ctx);
          return {back, other, after: root.innerHTML, saved: sent.at(-1)[2].persona.style};
        """)
        self.assertIn("还没保存的字", result["back"])
        self.assertIn("有未保存的修改", result["back"])
        self.assertNotIn("还没保存的字", result["other"])
        self.assertEqual(result["saved"], "还没保存的字")
        self.assertNotIn("有未保存的修改", result["after"])
