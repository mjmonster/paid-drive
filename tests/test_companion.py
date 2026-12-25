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

# What a persona saved by the first prototype holds.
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
        self.assertTrue(mine["saved"])
        self.assertEqual({name: text for name, text in mine["persona"].items() if text}, PERSONA)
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

    def test_a_persona_saved_by_the_first_prototype_keeps_working(self):
        self.save_persona()
        self.execute("UPDATE personas SET content_json=?", (json.dumps(PERSONA, ensure_ascii=False),))
        persona = self.companion()["persona"]
        self.assertEqual((persona["facts"], persona["life"], persona["sample_teasing"]), (PERSONA["facts"], "", ""))
        self.assertEqual(self.call("PUT", "/api/companion?slug=alpha-collection", {"persona": persona}).status_code, 200)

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


INTERVIEW = {
    "opinions": "觉得早起是反人类", "humor": "爱冷笑话", "annoys": "别人迟到", "comfort": "先听完，再问要不要建议",
    "typing": "不打句号，分两条发", "never_says": "亲亲、宝子", "sample_greeting": "粉丝：早\n她：你居然起得来",
    "sample_teasing": "粉丝：你好懒\n她：谢谢夸奖", "sample_comforting": "粉丝：好累\n她：那今天先不努力了",
    "sample_disagreeing": "粉丝：香菜好吃\n她：我们到此为止", "sample_refusing": "粉丝：出来玩\n她：这个不行哦"}


class PromptTests(ChatHarness):
    """What the interview adds to the persona, seen in what the model is sent."""

    def system(self, *texts):
        self.answer(*texts)
        return json.loads(self.sent[-1].content)["messages"][0]["content"]

    def test_everything_from_the_interview_reaches_the_model(self):
        self.assertEqual(self.save_persona(**INTERVIEW).status_code, 200)
        system = self.system("在吗")
        for field, text in INTERVIEW.items():
            with self.subTest(field=field):
                self.assertIn(text, system)


    def test_only_the_parts_of_her_life_that_fit_the_message_are_sent(self):
        self.save_persona(life="宠物、猫：橘猫叫年糕，会开冰箱\n去年在大理学会了骑摩托车\n\n做饭只会煮泡面")
        for said, expected, others in (("你有没有宠物呀", "年糕", ("大理", "泡面")), ("我刚买了摩托车", "大理", ("年糕", "泡面")),
                                       ("在吗", None, ("年糕", "大理", "泡面"))):
            with self.subTest(said=said):
                system = self.system(said)
                if expected:
                    self.assertIn(expected, system)
                for other in others:
                    self.assertNotIn(other, system)

    def test_a_question_that_continues_the_subject_still_finds_the_story(self):
        self.save_persona(life="宠物、猫：橘猫叫年糕，会开冰箱")
        self.assertIn("年糕", self.system("你养猫吗", "养呀～", "它叫什么"))

    def test_text_that_became_paid_after_the_persona_was_saved_is_not_sent(self):
        secret = "昨晚在天台看到流星了"
        self.assertEqual(self.save_persona(facts="养了一只橘猫。" + secret, life="流星：" + secret).status_code, 200)
        def lock(content):
            content["posts"][1]["hidden_text"] = f"<b>{secret}</b>"
        self.assertEqual(self.edit("alpha-collection", lock).status_code, 200)
        system = self.system("你看过流星吗")
        self.assertNotIn(secret, system)
        self.assertIn("橘猫", system)


class OpeningTests(CompanionHarness):
    """The first message a fan sees, before anyone has typed."""

    def opening(self, **changes):
        response = self.save_persona(**changes)
        self.assertEqual(response.status_code, 200, response.text)
        return self.companion()["opening"]

    def test_a_persona_without_one_still_opens_and_says_it_is_an_ai(self):
        self.edit("alpha-collection", lambda c: c["profile"].update(name="小阿"))
        self.assertIn("小阿的 AI 分身", self.opening())

    def test_it_can_mention_her_latest_public_post_but_never_a_locked_one(self):
        def page(content):
            content["posts"].reverse()   # the locked post is now the newest
            content["posts"][0].update(text="上锁的标题", hidden_text="付费内容在这里哦哦")
            content["posts"][1]["text"] = "今天<b>风很大</b>"
        self.assertEqual(self.edit("alpha-collection", page).status_code, 200)
        self.assertEqual(self.opening(opening="来啦～我刚发了「{最新动态}」"), "来啦～我刚发了「今天风很大」")

    def test_without_a_public_post_the_placeholder_is_never_shown(self):
        self.edit("alpha-collection", lambda c: c.update(posts=[]))
        opening = self.opening(opening="看了「{最新动态}」吗")
        self.assertNotIn("最新动态", opening)
        self.assertIn("AI 分身", opening)

    def test_the_safety_rules_apply_to_it(self):
        for text in ("加我微信号 abc_12345", "今晚裸聊吗", "我是真人哦"):
            with self.subTest(text=text):
                refused = self.save_persona(opening=text)
                self.assertEqual(refused.status_code, 422)
                self.assertIn("开场白", refused.json()["detail"])
        # A post can carry what the admin did not type.
        self.edit("alpha-collection", lambda c: c["posts"][0].update(text="加我微信号 abc_12345"))
        self.assertNotIn("abc_12345", self.opening(opening="看「{最新动态}」"))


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

    def test_it_never_claims_to_be_her_or_makes_the_fan_feel_guilty(self):
        for text, rule in (("我就是她本人呀", "identity"), ("我不是机器人啦", "identity"), ("我是真人哦", "identity"),
                           ("不要离开我好不好", "pressure"), ("你怎么这么久不理我", "pressure"), ("我吃醋了", "pressure")):
            with self.subTest(text=text):
                self.reply = lambda request, text=text: self.says(text)
                guard, _, reply = self.guard("晚安啦")
                self.assertEqual(guard, rule)
                self.assertNotIn(text, reply)
        for text in ("我是 AI 分身，不是本人哦", "饺子要蘸醋才好吃", "晚安，早点睡～"):
            with self.subTest(text=text):
                self.reply = lambda request, text=text: self.says(text)
                self.assertEqual(self.guard("晚安啦"), (None, 1, text))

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
        if (!options) return {fields: data.fields, opening: '嗨', saved: data.saved, model: data.model, persona: data.persona};
        sent.push([options.method, path, options.body]);
        return options.method === 'PUT' ? {fields: data.fields, opening: '嗨', saved: true, model: data.model, persona: options.body.persona} : answer();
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
                   **{"saved": True, "model": "cn-model", "persona": PERSONA, "fields": self.companion()["fields"], **data})

    # The tab draws each part into its own box, so a reply never redraws the form someone is typing in.
    FORM, CHAT = "b.find('#cpPersonaBox').innerHTML", "b.find('#cpChatBox').innerHTML"

    def test_every_part_of_the_persona_can_be_entered(self):
        form = self.tab(f"return {self.FORM};")
        for field in self.companion()["fields"]:
            with self.subTest(field=field["name"]):
                self.assertIn(f'name="{field["name"]}"', form)
                self.assertIn(field["label"], form)
        self.assertIn("她真实的回复", form)

    def test_a_test_chat_sends_the_conversation_and_shows_replies_as_text(self):
        result = self.tab("await say('在吗'); await say('在干嘛'); return {html: b.find('#cpChatBox').innerHTML, sent};")
        self.assertEqual([m["content"] for m in result["sent"][1][2]["messages"]], ["在吗", "<i>在河边</i>", "在干嘛"])
        self.assertIn("&lt;i&gt;在河边&lt;/i&gt;", result["html"])
        self.assertNotIn("<i>在河边", result["html"])

    def test_only_the_latest_messages_are_sent_and_the_fan_speaks_first(self):
        result = self.tab("for (let i = 0; i < 9; i += 1) await say('第' + i); return sent.at(-1)[2].messages;")
        self.assertLessEqual(len(result), 12)
        self.assertEqual((result[0]["role"], result[-1]["content"]), ("user", "第8"))

    def test_a_failed_reply_keeps_what_was_typed(self):
        result = self.tab("answer = async () => { throw new Error('连不上'); }; await say('在吗'); return {html: b.find('#cpChatBox').innerHTML, toasts};")
        self.assertEqual(result["toasts"], ["连不上"])
        self.assertIn('value="在吗"', result["html"])

    def test_the_tab_says_which_rule_stepped_in(self):
        html = self.tab("answer = async () => ({reply: '不聊', guard: 'minor'}); await say('在吗'); return b.find('#cpChatBox').innerHTML;")
        self.assertIn("未成年", html)

    def test_chat_waits_for_a_saved_persona_and_a_model(self):
        self.assertIn("先保存人设", self.tab(f"return {self.CHAT};", saved=False))
        self.assertIn("COMPANION_API_KEY", self.tab(f"return {self.CHAT};", model=None))

    def test_unsaved_persona_text_survives_leaving_the_tab_until_saved(self):
        result = self.tab("""
          const area = {name: 'style', value: '还没保存的字', closest: s => s === '#cpPersona' ? {} : null};
          await b.fire(document, 'input', {target: area});
          await PDCompanion.open(root, ctx);
          const back = b.find('#cpPersonaBox').innerHTML;
          await PDCompanion.open(root, {...ctx, slug: 'beta'});
          const other = b.find('#cpPersonaBox').innerHTML;
          await PDCompanion.open(root, ctx);
          await submit('cpPersona', {});
          await PDCompanion.open(root, ctx);
          return {back, other, after: b.find('#cpPersonaBox').innerHTML, saved: sent.at(-1)[2].persona.style};
        """)
        self.assertIn("还没保存的字", result["back"])
        self.assertIn("有未保存的修改", result["back"])
        self.assertNotIn("还没保存的字", result["other"])
        self.assertEqual(result["saved"], "还没保存的字")
        self.assertNotIn("有未保存的修改", result["after"])
