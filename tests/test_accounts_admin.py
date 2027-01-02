"""The portal's 「用户」 tab: uploader invitations, looking after accounts, and the words of the account pages."""
import re
import unittest

from test_accounts import PASSWORD, AccountHarness
from test_page_admin import ADMIN


class AdminHarness(AccountHarness):
    def call(self, method, path="", body=None):
        return self.client.request(method, ADMIN + "/api/accounts" + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def invite(self, creator_id="alpha"):
        return re.fullmatch(r"http://testserver/account#invite=(.+)", self.ok(self.call("POST", "/invites", {"creator_id": creator_id}))["url"])[1]

    def user(self, name="小明"):
        return next(u for u in self.ok(self.call("POST", "/search", {"q": name}))["users"] if u["username"] == name)


class UploaderTests(AdminHarness):
    def test_an_invited_uploader_registers_even_while_registration_is_closed(self):
        self.open_registration(False)
        phone, link = self.phone(), self.invite()
        self.assertEqual(self.ok(phone.send("POST", "/invite", {"invite": link}))["slug"], "alpha-collection")
        self.ok(phone.register("uploader", invite=link))
        self.assertEqual([p["slug"] for p in phone.me["pages"]], ["alpha-collection"])
        self.assertEqual([(u["username"], u["creator_id"]) for u in self.ok(self.call("GET"))["uploaders"]], [("uploader", "alpha")])

    def test_an_invitation_works_once_and_leaves_no_account_behind_when_it_fails(self):
        link = self.invite()
        self.ok(self.phone().register("first", invite=link))
        self.assertEqual(self.phone().register("second", invite=link).status_code, 400)
        self.assertEqual(self.phone().send("POST", "/invite", {"invite": link}).status_code, 400)
        self.ok(self.phone().register("second"))   # the name is still free

    def test_an_old_or_cancelled_invitation_is_refused(self):
        old, cancelled = self.invite(), self.invite("beta")
        self.ok(self.call("DELETE", "/invites/" + next(i["id"] for i in self.ok(self.call("GET"))["invites"] if i["creator_id"] == "beta")))
        self.execute("UPDATE uploader_invites SET expires_at=1 WHERE creator_id='alpha'")
        for link in (old, cancelled):
            self.assertEqual(self.phone().register("late", invite=link).status_code, 400)
        self.assertEqual(self.ok(self.call("GET"))["invites"], [])

    def test_someone_with_an_account_accepts_and_may_look_after_several_pages(self):
        phone = self.phone()
        self.assertEqual(phone.send("POST", "/invite/accept", {"invite": self.invite()}).status_code, 401)
        self.ok(phone.register())
        for creator_id in ("alpha", "beta"):
            self.ok(phone.send("POST", "/invite/accept", {"invite": self.invite(creator_id)}))
        self.assertEqual([p["slug"] for p in phone.me["pages"]], ["alpha-collection", "beta-collection"])

    def test_the_admin_takes_a_page_away_and_the_account_stays(self):
        phone = self.phone()
        self.ok(phone.register("uploader", invite=self.invite()))
        self.ok(self.call("DELETE", f"/uploaders/{self.user('uploader')['id']}/alpha"))
        self.assertEqual((phone.me["username"], phone.me["pages"]), ("uploader", []))

    def test_an_uploaders_login_opens_nothing_in_the_admin_portal(self):
        phone = self.phone()
        self.ok(phone.register("uploader", invite=self.invite()))
        for path in ("/api/me", "/api/page?slug=alpha-collection", "/api/accounts", "/api/orders/x"):
            self.assertEqual(phone.web.get(ADMIN + path).status_code, 401)

    def test_an_ordinary_account_is_never_an_uploader(self):
        phone = self.phone()
        self.ok(phone.register())
        self.assertEqual(phone.me["pages"], [])

    def test_only_an_existing_uploader_can_be_invited(self):
        self.assertEqual(self.call("POST", "/invites", {"creator_id": "nobody"}).status_code, 404)


class LookingAfterAccountsTests(AdminHarness):
    def test_search_finds_a_name_or_an_email(self):
        phone = self.phone()
        self.ok(phone.register("Xiaoming"))
        self.ok(self.phone().register("another"))
        self.ok(phone.send("PUT", "/email", {"email": "buyer@example.com"}))
        for q, names in (("", ["another", "Xiaoming"]), ("xiaom", ["Xiaoming"]), ("BUYER@", ["Xiaoming"]), ("nobody", [])):
            with self.subTest(q=q):
                found = self.ok(self.call("POST", "/search", {"q": q}))
                self.assertEqual(([u["username"] for u in found["users"]], found["total"]), (names, len(names)))
        self.assertNotIn("scrypt", self.call("POST", "/search", {}).text)

    def test_a_reset_password_works_and_signs_out_every_phone(self):
        phone = self.phone()
        self.ok(phone.register())
        given = self.ok(self.call("POST", f"/users/{self.user()['id']}/password"))
        self.assertIsNone(phone.me)
        self.assertEqual(phone.login(password=PASSWORD).status_code, 401)
        self.ok(phone.login(password=given["password"]))

    def test_an_email_is_freed_for_its_real_owner(self):
        taker, owner = self.phone(), self.phone()
        self.ok(taker.register("taker"))
        self.ok(taker.send("PUT", "/email", {"email": "owner@example.com"}))
        self.ok(owner.register("owner"))
        self.ok(self.call("DELETE", f"/users/{self.user('taker')['id']}/email"))
        self.assertIsNone(taker.me["email"])        # still logged in, only without it
        self.ok(owner.send("PUT", "/email", {"email": "owner@example.com"}))

    def test_a_disabled_account_is_signed_out_and_comes_back_with_everything(self):
        phone = self.phone()
        self.ok(phone.register())
        self.ok(self.order("content", client=phone.web))
        user = self.user()
        self.ok(self.call("PUT", f"/users/{user['id']}/active", {"on": False}))
        self.assertIsNone(phone.me)
        self.assertIsNone(self.view(phone.web)["access"]["level"])
        self.assertEqual(phone.login().status_code, 403)
        self.assertTrue(self.user()["disabled"])
        self.ok(self.call("PUT", f"/users/{user['id']}/active", {"on": True}))
        self.ok(phone.login())
        self.assertEqual(self.view(phone.web)["access"]["level"], "content")

    def test_unknown_accounts_say_so(self):
        for method, path, body in (("POST", "/users/x/password", None), ("DELETE", "/users/x/email", None), ("PUT", "/users/x/active", {"on": False}), ("DELETE", "/invites/x", None), ("DELETE", "/uploaders/x/alpha", None)):
            with self.subTest(path=path):
                self.assertEqual(self.call(method, path, body).status_code, 404)


class WordsTests(AdminHarness):
    def test_every_word_of_the_account_pages_is_the_admins(self):
        found = self.ok(self.call("GET"))
        self.assertEqual({f["name"] for f in found["fields"]}, set(found["words"]))
        words = {name: f"新{n}同意" for n, name in enumerate(found["words"])}
        self.ok(self.call("PUT", "/words", words))
        self.assertEqual(self.phone().state()["words"], words)
        self.assertEqual(self.view()["account"]["entry"], words["entry"])
        self.assertTrue(self.phone().state()["open"])   # saving words leaves the switch alone

    def test_an_empty_button_is_refused(self):
        words = {**self.ok(self.call("GET"))["words"], "login_button": " "}
        self.assertEqual(self.call("PUT", "/words", words).status_code, 422)

    def test_the_buttons_that_register_have_to_say_that_they_agree(self):
        words = self.ok(self.call("GET"))["words"]
        for button in ("register_button", "quick_button"):
            with self.subTest(button=button):
                self.assertEqual(self.call("PUT", "/words", {**words, button: "注册"}).status_code, 422)

    def test_what_someone_agreed_to_can_be_read_after_it_changed(self):
        self.ok(self.phone().register())
        before = self.ok(self.call("GET"))["words"]
        self.ok(self.call("PUT", "/words", {**before, "agreement": "新的协议"}))
        kept = self.rows("SELECT a.text FROM users u JOIN account_agreements a ON a.id=u.agreed_to")
        self.assertEqual(kept, [{"text": before["agreement"]}])

    def test_accounts_start_closed(self):
        self.execute("DELETE FROM account_settings")
        self.assertFalse(self.ok(self.call("GET"))["open"])

    def test_chat_texts_that_say_there_are_no_accounts_are_pointed_out(self):
        self.assertEqual(self.ok(self.call("GET"))["outdated"], [])    # as they start today
        from app import chat_terms
        with self.app.state.db.transaction() as con:
            chat_terms.store(con, chat_terms.ChatTerms(agreement=chat_terms.AGREEMENT.replace(chat_terms.ACCOUNTS, chat_terms.NO_ACCOUNTS)))
        self.assertEqual(len(self.ok(self.call("GET"))["outdated"]), 1)

    def test_an_agreement_that_does_not_say_that_visits_are_kept_is_pointed_out(self):
        overview = self.ok(self.call("GET"))
        self.assertFalse(overview["agreement_behind"])
        self.assertIn("使用本站的日期", overview["words"]["agreement"])
        overview = self.ok(self.call("PUT", "/words", {**overview["words"], "agreement": "自己写的协议"}))
        self.assertTrue(overview["agreement_behind"])
        self.assertIn("使用本站的日期", overview["agreement_sentence"])

    def test_the_account_agreement_says_how_the_site_sells_and_what_it_keeps(self):
        text = self.phone().state()["agreement"]["text"]
        for words in ("不会自动续费", "到期后停止", "不折算差价", "以付款页面写明的为准", "IP 地址", "Cookie", "联系客服"):
            self.assertIn(words, text)

    def test_pages_that_promise_no_registration_are_pointed_out(self):
        self.assertEqual(self.ok(self.call("GET"))["promises"], [])    # new pages do not say it any more
        content = self.admin_page()["content"]
        content["offer"]["desc"] = "付款后可反复查看和下载，无需注册。"
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        self.assertEqual(len(self.ok(self.call("GET"))["promises"]), 1)


if __name__ == "__main__":
    unittest.main()
