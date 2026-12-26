"""What everyone meets before the AI chat, the same for every uploader: the 18+ notice, the service agreement and the
privacy policy. They belong to the chat; the website itself has no such notice."""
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
        for name, words in (("agreement", ("AI", "18", "不退款", "违法", "客服")), ("privacy", ("保存", "模型服务商", "删除", "邮箱"))):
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
        shown = self.call("POST", "/api/companion/preview?slug=alpha-collection").json()
        self.assertEqual(shown["terms"], self.terms())
        self.assertEqual(shown["terms"]["title"], "未满 18 岁请勿进入聊天")

    def test_the_title_and_both_buttons_say_18(self):
        for field in ("title", "enter", "leave"):
            with self.subTest(field=field):
                refused = self.save(**{field: "欢迎"})
                self.assertEqual(refused.status_code, 422)
                self.assertIn("18", refused.json()["detail"])

    def test_only_an_admin_with_csrf_can_change_it(self):
        self.assertEqual(self.other_client().get(ADMIN + "/api/companion/terms").status_code, 401)
        self.assertEqual(self.call("PUT", "/api/companion/terms", self.terms(), csrf="wrong").status_code, 403)


class PersonaTemplateTests(LookHarness):
    def test_a_new_persona_is_a_template_to_change_not_an_empty_form(self):
        about = self.companion("beta-collection")
        self.assertFalse(about["saved"])
        self.assertEqual([f["label"] for f in about["fields"] if not about["persona"][f["name"]].strip() and f["name"] not in ("opening", "life")], [])
        self.assertEqual(self.call("PUT", "/api/companion?slug=beta-collection", {"persona": about["persona"]}).status_code, 200)
