"""What everyone meets before the AI chat, the same for every uploader: the 18+ notice, the service agreement and the
privacy policy. They belong to the chat; the website itself has no such notice."""
import re

from app import chat_terms
from test_companion_look import LookHarness
from test_page_admin import ADMIN


class ChatTermsTests(LookHarness):
    def terms(self):
        response = self.client.get(ADMIN + "/api/companion/terms")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def save(self, **changes):
        return self.call("PUT", "/api/companion/terms", {**self.terms(), **changes})

    def test_the_admin_starts_from_a_full_template_and_never_from_a_blank_page(self):
        terms = self.terms()
        self.assertTrue(all(text.strip() for text in terms.values()))
        self.assertIn("聊天", terms["title"])
        self.assertIn("18", terms["title"])
        self.assertIn("违法", terms["text"])
        for name, words in (("agreement", ("AI", "18", "违法", "客服")), ("privacy", ("保存", "模型服务商", "删除", "邮箱"))):
            for word in words:
                self.assertIn(word, terms[name])
        self.assertEqual(self.call("PUT", "/api/companion/terms", terms).status_code, 200)   # usable as it stands
        self.assertEqual(self.save(agreement=" ").status_code, 422)

    def test_the_website_itself_asks_nobody_their_age(self):
        self.save()
        visitor = self.other_client()
        self.assertNotIn("18", str({k: v for k, v in visitor.get("/api/bootstrap", params={"slug": "alpha-collection"}).json().items() if k not in ("page", "collection", "csrf_token")}))
        self.assertNotIn("age", visitor.get("/").text.lower().replace("page", "").replace("image", "").replace("language", ""))

    def test_the_chat_page_gets_the_words_the_admin_saved(self):
        self.save(title="未满 18 岁请勿进入聊天")
        self.finish_setup()
        self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": "preview"})
        shown = self.call("POST", "/api/companion/enter?slug=alpha-collection").json()
        self.assertEqual(shown["terms"], self.terms())
        self.assertEqual(shown["terms"]["title"], "未满 18 岁请勿进入聊天")

    def test_the_title_and_both_buttons_say_18(self):
        for field in ("title", "enter", "leave"):
            with self.subTest(field=field):
                refused = self.save(**{field: "欢迎"})
                self.assertEqual(refused.status_code, 422)
                self.assertIn("18", refused.json()["detail"])

    # ---- wording a lawyer may correct
    def test_every_word_about_paying_age_and_safety_can_be_changed_and_reaches_the_chat(self):
        words = {"pack_fine": "单次付款", "pay_scope": "仅限{名字}", "pay_once": "付一次", "pay_help": "七天内可申请退款", "pay_after": "去支付宝付款", "keep_order": "请保存订单号",
                 "none_left": "没有了", "clear_warning": "清空就没了", "underage": "未成年人不能使用", "rest": "休息一下", "crisis_title": "你还好吗", "crisis_text": "请联系家人", "crisis_fine": "随时可以拨打",
                 "label": "人工智能，不是本人", "choose_label": "全部是 AI", "memory_note": "可以删除", "read_first": "先看看", "notice_link": "AI 须知"}
        self.assertEqual(self.save(**words).status_code, 200)
        self.finish_setup()
        self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": "preview"})
        shown = self.call("POST", "/api/companion/enter?slug=alpha-collection").json()["terms"]
        self.assertEqual({name: shown[name] for name in words}, words)

    def test_whatever_is_written_she_is_still_called_an_ai(self):
        for name in ("label", "choose_label"):
            with self.subTest(name=name):
                refused = self.save(**{name: "本人在线"})
                self.assertEqual(refused.status_code, 422)
                self.assertIn("AI", refused.json()["detail"])

    def test_the_button_says_that_it_agrees_and_the_link_to_the_notice_says_ai(self):
        for name, text, needed in (("enter", "我已满 18 周岁，进入聊天", "同意"), ("notice_link", "更多说明", "AI")):
            with self.subTest(name=name):
                refused = self.save(**{name: text})
                self.assertEqual(refused.status_code, 422)
                self.assertIn(needed, refused.json()["detail"])

    def version(self):
        return self.rows("SELECT updated_at FROM chat_terms")[0]["updated_at"]

    def test_only_a_change_to_what_was_agreed_asks_everyone_again(self):
        self.save()
        first = self.version()
        self.save()
        self.save(pack_fine="付一次 · 七天内可退")
        self.assertEqual(self.version(), first)
        self.save(privacy=self.terms()["privacy"] + "\n新的一条")
        self.assertGreater(self.version(), first)

    def test_every_version_that_was_agreed_to_can_be_read_later(self):
        self.save(agreement="第一版协议")
        self.save(agreement="第二版协议")
        kept = [(r["version"], r["content_json"]) for r in self.rows("SELECT version,content_json FROM chat_terms_versions ORDER BY version")]
        self.assertEqual((len(kept), len({v for v, _ in kept}), kept[-1][0]), (2, 2, self.version()))
        self.assertIn("第一版协议", kept[0][1])

    def test_terms_agreed_to_before_versions_were_kept_are_not_lost_either(self):
        self.save(agreement="很早的协议")
        first = self.version()
        self.execute("DELETE FROM chat_terms_versions")
        self.save(agreement="新的协议")
        kept = {r["version"]: r["content_json"] for r in self.rows("SELECT version,content_json FROM chat_terms_versions")}
        self.assertEqual(len(kept), 2)
        self.assertIn("很早的协议", kept[first])

    NEVER = re.compile("不退|退款|一直有效")

    def test_nothing_the_site_says_by_itself_refuses_refunds_or_promises_access_for_ever(self):
        """Decided by the owner on 2026-12-27: someone with a problem is led to customer service."""
        self.assertNotRegex(str(self.terms()) + str(self.look()) + str(self.companion()["intro"]), self.NEVER)
        for name in ("pay_help", "pack_fine", "agreement"):
            self.assertIn("客服", self.terms()[name])
        for script in ("companion_chat.js", "companion_look.js", "companion_chat.html"):
            self.assertNotRegex(self.other_client().get("/assets/" + script).text, self.NEVER)

    def test_a_saved_agreement_that_still_says_so_is_pointed_out_and_corrected_with_one_save(self):
        self.finish_setup()
        old = chat_terms.AGREEMENT.replace(chat_terms.PAYING, chat_terms.NO_REFUND_PAYING)
        self.execute("UPDATE chat_terms SET content_json=json_set(content_json,'$.agreement',?)", (old,))
        advice = lambda: " ".join(self.companion()["advice"])
        self.assertIn("不退款", advice())
        self.assertEqual([i["id"] for i in self.companion()["ready"] if not i["done"]], [])   # nobody is closed because of it
        self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": "preview"})
        shown = lambda: self.call("POST", "/api/companion/enter?slug=alpha-collection").json()["terms"]["agreement"]
        self.assertEqual(shown(), old)            # what fans agreed to does not change behind their backs
        offered = self.terms()
        self.assertNotRegex(offered["agreement"], self.NEVER)
        self.call("PUT", "/api/companion/terms", offered)
        self.assertNotRegex(shown() + advice(), self.NEVER)

    def test_a_saved_privacy_policy_that_leaves_out_the_address_is_pointed_out_and_corrected_with_one_save(self):
        self.finish_setup()
        old = chat_terms.PRIVACY.replace(chat_terms.KEPT, chat_terms.OLD_KEPT)
        self.assertNotIn("IP", old)
        self.execute("UPDATE chat_terms SET content_json=json_set(content_json,'$.privacy',?)", (old,))
        advice = lambda: " ".join(self.companion()["advice"])
        self.assertIn("隐私政策", advice())
        self.assertEqual([i["id"] for i in self.companion()["ready"] if not i["done"]], [])   # nobody is closed because of it
        offered = self.terms()
        self.assertIn("IP", offered["privacy"])
        self.call("PUT", "/api/companion/terms", offered)
        self.assertNotIn("隐私政策", advice())

    def test_a_new_release_puts_the_address_into_the_saved_privacy_policy_and_fans_agree_again(self):
        self.finish_setup()
        old = "我自己的开头。\n" + chat_terms.PRIVACY.replace(chat_terms.KEPT, chat_terms.OLD_KEPT)
        self.execute("UPDATE chat_terms SET content_json=json_set(content_json,'$.privacy',?)", (old,))
        version = lambda: self.call("POST", "/api/companion/enter?slug=alpha-collection").json()["terms_version"]
        self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": "preview"})
        before = version()
        self.start_app(self.settings)
        self.csrf = self.login()
        after = version()
        self.assertGreater(after, before)
        self.assertEqual(self.terms()["privacy"], old.replace(chat_terms.OLD_KEPT, chat_terms.KEPT))   # her own words stay
        self.start_app(self.settings)
        self.csrf = self.login()
        self.assertEqual(version(), after)   # once, not at every start

    def test_a_new_release_makes_a_saved_button_that_only_said_18_say_that_it_agrees(self):
        self.finish_setup()
        self.save(leave="我不到 18 岁")
        self.execute("UPDATE chat_terms SET content_json=json_set(content_json,'$.enter','我已满 18 周岁，进入聊天','$.consent','点按钮表示同意')")
        before = self.version()
        for _ in range(2):   # once, not at every start
            self.start_app(self.settings)
            self.csrf = self.login()
            terms = self.terms()
            self.assertEqual((terms["enter"], terms["leave"]), ("同意协议且年满 18 周岁", "我不到 18 岁"))
            self.assertNotIn("consent", terms)
        self.assertGreater(self.version(), before)   # fans agree to what the button now says
        kept = self.rows("SELECT content_json FROM chat_terms_versions ORDER BY version DESC")
        self.assertIn("同意协议且年满 18 周岁", kept[0]["content_json"])
        self.assertEqual(self.save().status_code, 200)

    def test_a_new_release_confirms_nothing_the_admin_never_confirmed(self):
        self.start_app(self.settings)
        self.csrf = self.login()
        self.save_persona()
        self.assertIn("terms", [i["id"] for i in self.companion()["ready"] if not i["done"]])

    def before_subscriptions(self):
        """What the live site has saved: the agreement and policy of 2026-12-27, with a line of the owner's own."""
        self.finish_setup()
        agreement = "我自己的开头。\n" + chat_terms.AGREEMENT.replace(chat_terms.PAYING, chat_terms.FEE_PAYING).replace(chat_terms.ACCOUNTS, chat_terms.NO_ACCOUNTS)
        privacy = chat_terms.PRIVACY.replace(chat_terms.ACCOUNT_KEPT, "")
        self.execute("UPDATE chat_terms SET content_json=json_set(content_json,'$.agreement',?,'$.privacy',?,'$.keep_order',?)", (agreement, privacy, chat_terms.OLD_KEEP_ORDER))
        return agreement, privacy

    def test_the_new_words_wait_in_the_form_and_change_nothing_before_they_are_saved(self):
        agreement, privacy = self.before_subscriptions()
        version = self.version()
        self.start_app(self.settings)
        self.csrf = self.login()
        self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": "preview"})
        shown = lambda: self.call("POST", "/api/companion/enter?slug=alpha-collection").json()["terms"]
        self.assertEqual((shown()["agreement"], shown()["privacy"], self.version()), (agreement, privacy, version))
        offered = self.terms()
        self.assertTrue(offered["agreement"].startswith("我自己的开头。"))
        self.assertIn("不会自动续费，到期后停止", offered["agreement"])
        self.assertNotIn("没有账号。", offered["agreement"])
        self.assertIn("和账号关联", offered["privacy"])
        self.assertIn("订阅", " ".join(self.companion()["advice"]))
        self.assertEqual(self.call("PUT", "/api/companion/terms", offered).status_code, 200)
        self.assertGreater(self.version(), version)          # fans agree to the new one
        self.assertNotIn("开放账号或改为订阅之前", " ".join(self.companion()["advice"]))

    def test_a_reminder_that_nobody_agrees_to_is_put_right_by_itself(self):
        self.before_subscriptions()
        version = self.version()
        self.assertNotIn("本站没有账号", self.terms()["keep_order"])
        self.assertEqual(self.version(), version)
        self.save(keep_order="我自己写的提醒，本站没有账号")
        self.assertIn("我自己写的提醒", self.terms()["keep_order"])
        self.assertIn("提醒保存订单号", " ".join(self.companion()["advice"]))

    def test_an_agreement_in_the_owners_own_words_is_only_pointed_out(self):
        self.finish_setup()
        self.save(agreement="自己写的协议，本站没有账号")
        self.assertEqual(self.terms()["agreement"], "自己写的协议，本站没有账号")
        advice = " ".join(self.companion()["advice"])
        for words in ("没有账号", "订阅"):
            self.assertIn(words, advice)

    def test_a_phrase_is_found_wherever_a_fan_can_read_it(self):
        self.save_persona("beta-collection")
        self.save()
        self.call("PUT", "/api/companion/intro?slug=beta-collection", {**self.companion("beta-collection")["intro"], "note": "有事请联系客服哦"})
        found = self.call("POST", "/api/companion/terms/find", {"q": "联系客服"}).json()["places"]
        labels = [(p["who"], p["where"]) for p in found]
        for place in ((None, "协议：服务协议"), (None, "回复用完：套餐下面的小字"), (None, "付款窗口：价格下面")):
            self.assertIn(place, labels)
        self.assertTrue(any(who and "第四条" in where for who, where in labels))
        self.assertTrue(any(who and "详情页" in where for who, where in labels))
        self.assertTrue(all("联系客服" in p["text"] for p in found))
        self.assertEqual(self.call("POST", "/api/companion/terms/find", {"q": "没有这个词"}).json()["places"], [])

    def test_only_an_admin_with_csrf_can_change_it(self):
        self.assertEqual(self.other_client().get(ADMIN + "/api/companion/terms").status_code, 401)
        self.assertEqual(self.call("PUT", "/api/companion/terms", self.terms(), csrf="wrong").status_code, 403)


class PersonaTemplateTests(LookHarness):
    def test_a_new_persona_is_a_template_to_change_not_an_empty_form(self):
        about = self.companion("beta-collection")
        self.assertFalse(about["saved"])
        self.assertEqual([f["label"] for f in about["fields"] if not about["persona"][f["name"]].strip() and f["name"] not in ("opening", "life")], [])
        self.assertEqual(self.call("PUT", "/api/companion?slug=beta-collection", {"persona": about["persona"]}).status_code, 200)
