"""Customer accounts: register, log in and out, and what belongs to an account, through the public site."""
import re
import sqlite3
import unittest

from test_page_admin import ADMIN
from test_companion_public import PublicHarness
from test_tiers import TierHarness

PASSWORD = "correct horse"


class Phone:
    """One browser, as the account page uses it."""
    def __init__(self, test, web=None):
        self.test, self.web = test, web or test.other_client()

    def state(self):
        answer = self.web.get("/api/account")
        self.test.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def send(self, method, path, body=None):
        return self.web.request(method, "/api/account" + path, json=body,
                                headers={"X-CSRF-Token": self.state()["csrf_token"], "Origin": self.test.settings.app_url})

    def register(self, username="小明", password=PASSWORD, **more):
        return self.send("POST", "/register", {"username": username, "password": password, "agreement": self.state()["agreement"]["id"], **more})

    def login(self, username="小明", password=PASSWORD):
        return self.send("POST", "/login", {"username": username, "password": password})

    def logout(self):
        return self.send("POST", "/logout")

    @property
    def me(self):
        return self.state()["me"]


class AccountHarness(TierHarness):
    def setUp(self):
        super().setUp()
        self.open_registration()

    def open_registration(self, on=True):
        answer = self.client.put(ADMIN + "/api/accounts/open", json={"on": on}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})
        self.assertEqual(answer.status_code, 200, answer.text)

    def ok(self, answer):
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def phone(self, web=None):
        return Phone(self, web)


class RegisterAndLoginTests(AccountHarness):
    def test_register_logs_in_and_the_same_account_works_on_another_phone(self):
        phone, other = self.phone(), self.phone()
        self.assertIsNone(phone.me)
        self.ok(phone.register())
        self.assertEqual(phone.me["username"], "小明")
        self.assertIsNone(other.me)
        self.ok(other.login())
        self.assertEqual(other.me["username"], "小明")
        self.ok(other.logout())
        self.assertIsNone(other.me)
        self.assertEqual(phone.me["username"], "小明")   # only this phone was logged out

    def test_names_that_are_refused(self):
        for name in ("a", "x" * 21, "has space", "13800138000", "<b>x</b>", ""):
            with self.subTest(name=name):
                self.assertEqual(self.phone().register(name).status_code, 422)

    def test_a_name_is_taken_whatever_its_capitals_and_logs_in_so_too(self):
        self.ok(self.phone().register("Xiaoming"))
        self.assertEqual(self.phone().register("xiaoming").status_code, 409)
        self.ok(self.phone().login("XIAOMING"))   # phones like to capitalise the first letter

    def test_a_short_password_is_refused(self):
        self.assertEqual(self.phone().register(password="1234567").status_code, 422)

    def test_a_wrong_password_and_an_unknown_name_sound_the_same(self):
        self.ok(self.phone().register())
        wrong, unknown = self.phone().login(password="not this one"), self.phone().login("没有这个人")
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertEqual(wrong.json(), unknown.json())

    def test_guessing_passwords_is_stopped(self):
        self.ok(self.phone().register())
        phone = self.phone()
        self.assertEqual([phone.login(password=f"guess-{n:04}").status_code for n in range(11)], [401] * 10 + [429])

    def test_registering_requires_the_agreement_that_was_shown(self):
        self.assertEqual(self.phone().register(agreement="an older one").status_code, 409)

    def test_registering_is_closed_until_the_admin_opens_it_but_logging_in_is_not(self):
        self.ok(self.phone().register())
        self.open_registration(False)
        self.assertEqual(self.phone().register("another").status_code, 403)
        self.ok(self.phone().login())

    def test_logging_in_gives_the_browser_a_new_session(self):
        """A session someone planted in this browser before the login must not become a logged-in one."""
        self.ok(self.phone().register())
        phone = self.phone()
        phone.state()
        planted = self.phone()
        planted.web.cookies.update(phone.web.cookies)
        self.ok(phone.login())
        self.assertIsNone(planted.me)

    def test_logging_in_again_ends_the_earlier_login_of_this_browser(self):
        phone, copied = self.phone(), self.phone()
        self.ok(phone.register())
        copied.web.cookies.update(phone.web.cookies)
        self.assertIsNotNone(copied.me)
        self.ok(phone.login())
        self.assertIsNone(copied.me)

    def test_changes_need_the_pages_own_token(self):
        phone = self.phone()
        for path in ("/register", "/login", "/reset", "/logout", "/merge", "/invite", "/invite/accept"):
            with self.subTest(path=path):
                self.assertIn(phone.web.post("/api/account" + path, json={}).status_code, (403, 422))
        self.assertEqual(phone.web.post("/api/account/login", json={"username": "a", "password": "b"}).status_code, 403)

    def test_the_password_is_nowhere_in_the_database(self):
        self.ok(self.phone().register())
        self.assertNotIn(PASSWORD.encode(), self.settings.database_path.read_bytes())

    def test_changing_the_password_signs_out_every_other_phone(self):
        phone, other = self.phone(), self.phone()
        self.ok(phone.register())
        self.ok(other.login())
        self.assertEqual(phone.send("PUT", "/password", {"old": "not this one", "new": "a better one"}).status_code, 403)
        self.ok(phone.send("PUT", "/password", {"old": PASSWORD, "new": "a better one"}))
        self.assertIsNotNone(phone.me)
        self.assertIsNone(other.me)
        self.assertEqual(self.phone().login().status_code, 401)
        self.ok(self.phone().login(password="a better one"))

    def reset(self, who, old=PASSWORD, new="a better one", phone=None):
        return (phone or self.phone()).send("POST", "/reset", {"who": who, "old": old, "new": new})

    def with_email(self, name, email, password=PASSWORD):
        phone = self.phone()
        self.ok(phone.register(name, password))
        self.ok(phone.send("PUT", "/email", {"email": email}))
        return phone

    def test_a_password_is_reset_by_name_or_email_with_the_old_one(self):
        self.with_email("小明", "buyer@example.com")
        self.ok(self.reset("小明", PASSWORD, "second password"))
        phone = self.phone()
        self.ok(self.reset(" Buyer@Example.com ", "second password", "third password", phone))
        self.assertEqual(phone.me["username"], "小明")    # logged in at once, and told the name they may have forgotten
        self.assertEqual(self.phone().login(password="second password").status_code, 401)
        self.ok(self.phone().login(password="third password"))

    def test_resetting_signs_out_every_other_phone(self):
        other, phone = self.with_email("小明", "buyer@example.com"), self.phone()
        self.ok(self.reset("小明", phone=phone))
        self.assertIsNone(other.me)
        self.assertIsNotNone(phone.me)

    def test_a_reset_without_the_right_password_never_says_whether_the_account_exists(self):
        self.with_email("小明", "buyer@example.com")
        answers = [self.reset(who, "not this one") for who in ("小明", "buyer@example.com", "没有这个人", "nobody@example.com")]
        self.assertEqual([a.status_code for a in answers], [401] * 4)
        self.assertEqual(len({a.text for a in answers}), 1)
        self.ok(self.phone().login())

    def test_a_reset_refuses_a_short_new_password(self):
        self.ok(self.phone().register())
        self.assertEqual(self.reset("小明", new="1234567").status_code, 422)

    def test_guessing_through_the_reset_counts_with_the_login(self):
        self.ok(self.phone().register())
        for n in range(10):
            self.phone().login(password=f"guess-{n:04}")
        self.assertEqual(self.reset("小明").status_code, 429)

    def test_an_email_belongs_to_one_account(self):
        first, second = self.with_email("first", "buyer@example.com"), self.phone()
        self.ok(second.register("second"))
        refused = second.send("PUT", "/email", {"email": "Buyer@Example.com"})
        self.assertEqual((refused.status_code, refused.json()["detail"]), (409, "这个邮箱已经被使用，请换一个。"))
        self.assertIsNone(second.me["email"])
        self.ok(first.send("PUT", "/email", {"email": "buyer@example.com"}))   # saving one's own again is fine
        self.ok(first.send("PUT", "/email", {"email": ""}))
        self.ok(second.send("PUT", "/email", {"email": "buyer@example.com"}))   # free again

    def test_any_number_of_accounts_may_have_no_email(self):
        for name in ("first", "second"):
            self.assertIsNone(self.with_email(name, "").me["email"])

    def test_the_database_itself_refuses_a_second_account_with_an_email(self):
        self.with_email("first", "buyer@example.com")
        self.ok(self.phone().register("second"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.execute("UPDATE users SET email='buyer@example.com' WHERE username='second'")

    def test_emails_shared_from_before_stop_nothing_and_are_kept_until_someone_sorts_them_out(self):
        from app.db import Database
        first, second = self.with_email("first", "buyer@example.com"), self.with_email("second", "other@example.com")
        self.execute("DROP INDEX idx_users_email")
        self.execute("UPDATE users SET email='buyer@example.com'")
        with self.assertLogs("paiddrive", "WARNING") as said:
            Database(self.settings.database_path)     # the site starts
        self.assertNotIn("buyer@example.com", "".join(said.output))
        self.assertEqual([p.me["email"] for p in (first, second)], ["buyer@example.com"] * 2)
        self.ok(second.send("PUT", "/email", {"email": ""}))
        Database(self.settings.database_path)
        with self.assertRaises(sqlite3.IntegrityError):
            self.execute("UPDATE users SET email='buyer@example.com'")

    def test_a_disabled_account_cannot_reset(self):
        self.ok(self.phone().register())
        self.execute("UPDATE users SET disabled_at=1")
        self.assertEqual(self.reset("小明").status_code, 403)

    def test_a_recovery_email_can_be_left_changed_and_removed(self):
        phone = self.phone()
        self.assertEqual(phone.send("PUT", "/email", {"email": "a@b.cn"}).status_code, 401)
        self.ok(phone.register())
        self.assertEqual(phone.send("PUT", "/email", {"email": "nonsense"}).status_code, 422)
        self.ok(phone.send("PUT", "/email", {"email": "Buyer@Example.com"}))
        self.assertEqual(phone.me["email"], "buyer@example.com")
        self.ok(phone.send("PUT", "/email", {"email": ""}))
        self.assertIsNone(phone.me["email"])


class WhatBelongsToAnAccountTests(AccountHarness):
    def level(self, phone):
        return self.view(phone.web)["access"]["level"]

    def buy(self, phone, tier="content"):
        self.open_registration(False)   # so that it can be done without an account too, as before there were any
        order = self.order(tier, client=phone.web)
        self.open_registration()
        return self.ok(order)

    def test_registering_keeps_what_this_browser_bought_and_shows_it_on_another_phone(self):
        phone, other = self.phone(), self.phone()
        order = self.buy(phone)
        self.ok(phone.register())
        self.assertEqual(self.level(phone), "content")
        self.ok(other.login())
        self.assertEqual(self.level(other), "content")
        self.assertEqual([(p["reference"], p["level"], p["slug"]) for p in other.me["purchases"]], [(order["reference"], "content", "alpha-collection")])

    def test_what_is_bought_while_logged_in_goes_with_the_account(self):
        phone, other = self.phone(), self.phone()
        self.ok(phone.register())
        self.ok(self.order("wechat", client=phone.web))
        self.ok(other.login())
        self.assertEqual(self.level(other), "wechat")
        self.ok(phone.logout())
        self.assertIsNone(self.level(phone))
        self.assertIsNone(self.view(phone.web)["latest_order"])
        self.assertEqual(self.level(other), "wechat")

    def test_logging_in_on_someone_elses_phone_takes_nothing_from_them(self):
        owner, visitor = self.phone(), self.phone()
        self.buy(owner)
        self.ok(visitor.register("visitor"))
        borrowed = self.phone(owner.web)
        self.ok(borrowed.login("visitor"))
        self.assertEqual((borrowed.me["purchases"], borrowed.me["loose"]["purchases"]), ([], 1))
        self.assertIsNone(self.level(visitor))
        self.ok(borrowed.logout())
        self.assertEqual(self.level(owner), "content")
        self.ok(owner.register("owner"))            # and it can still become the owner's
        self.assertEqual(len(owner.me["purchases"]), 1)

    def test_what_was_bought_before_logging_in_is_taken_only_when_asked(self):
        phone, other = self.phone(), self.phone()
        self.ok(other.register())
        self.buy(phone)
        self.ok(phone.login())
        self.assertIsNone(self.level(other))
        self.ok(phone.send("POST", "/merge"))
        self.assertEqual(phone.me["loose"], {"purchases": 0, "chats": 0})
        self.assertEqual(self.level(other), "content")

    def test_one_purchase_never_fills_two_accounts(self):
        phone, elsewhere = self.phone(), self.phone()
        self.buy(phone)
        self.ok(phone.register("first"))
        self.ok(phone.logout())
        self.assertEqual(self.level(phone), "content")   # bought without an account, so this browser keeps it
        self.ok(phone.register("second"))
        self.assertEqual(phone.me["purchases"], [])
        self.ok(elsewhere.login("second"))
        self.assertIsNone(self.level(elsewhere))

    def test_a_revoked_purchase_opens_nothing_in_the_account(self):
        phone = self.phone()
        self.ok(phone.register())
        order = self.ok(self.order("wechat", client=phone.web))
        self.execute("UPDATE purchases SET revoked_at=1 WHERE order_id=?", (order["id"],))
        self.assertIsNone(self.level(phone))
        self.assertEqual(phone.me["purchases"], [])

    def test_visitor_counts_do_not_grow_when_someone_logs_in(self):
        phone = self.phone()
        self.post("/api/stats/event", {"collection_id": "alpha", "kind": "view"}, phone.web)
        self.ok(phone.register())
        self.post("/api/stats/event", {"collection_id": "alpha", "kind": "view"}, phone.web)
        self.assertEqual(self.rows("SELECT COUNT(DISTINCT visitor) n FROM page_visits")[0]["n"], 1)


class LoginRequiredTests(AccountHarness):
    def test_buying_needs_an_account_once_accounts_are_open(self):
        phone = self.phone()
        self.assertEqual(self.order("content", client=phone.web).status_code, 401)
        self.assertTrue(self.view(phone.web)["account"]["required"])
        self.ok(phone.register())
        self.assertFalse(self.view(phone.web)["account"]["required"])
        self.ok(self.order("content", client=phone.web))

    def test_while_accounts_are_closed_buying_works_as_it_always_did(self):
        self.open_registration(False)
        phone = self.phone()
        self.assertFalse(self.view(phone.web)["account"]["required"])
        self.ok(self.order("content", client=phone.web))

    def test_earlier_buyers_open_what_they_bought_without_an_account(self):
        phone = self.phone()
        self.open_registration(False)
        self.ok(self.order("wechat", client=phone.web))
        self.open_registration()
        self.assertEqual(self.view(phone.web)["page"]["contact"]["wechat_id"], "wx-secret")
        self.assertEqual(phone.web.get("/files/alpha/v1/download").status_code, 200)


class ChatAccountTests(PublicHarness):
    """The AI chat has a cookie of its own: it has to follow the login."""
    ok, phone, open_registration = AccountHarness.ok, AccountHarness.phone, AccountHarness.open_registration

    def bought_before(self):
        """A customer who unlocked her before there were accounts, with the account page of the same phone."""
        customer = self.customer()
        self.ok(customer.unlock())
        self.open_registration()
        return customer, self.phone(customer.web)

    def fresh(self, customer):
        customer.csrf = customer.web.get("/api/companion/session").json()["csrf_token"]
        return customer

    def on_new_phone(self, name="小明"):
        customer = self.customer()
        self.ok(self.phone(customer.web).login(name))
        return self.fresh(customer)

    def test_the_chat_needs_an_account_once_accounts_are_open(self):
        customer, phone = self.bought_before()
        for method, path in (("POST", "/enter?slug=alpha-collection"), ("POST", "/choose?slug=alpha-collection")):
            with self.subTest(path=path):
                self.assertEqual(customer.ask(method, path).status_code, 401)
        self.ok(phone.register())
        self.assertTrue(self.fresh(customer).enter()["unlocked"])

    def test_an_unlocked_chat_and_its_replies_come_along_to_another_phone(self):
        customer, phone = self.bought_before()
        self.ok(phone.register())
        there = self.on_new_phone().enter()
        self.assertEqual((there["unlocked"], there["paid"]), (True, 20))
        self.assertEqual([(c["slug"], c["left"]) for c in phone.me["chats"]], [("alpha-collection", 20)])

    def test_logging_out_closes_the_chat_on_this_phone_only(self):
        customer, phone = self.bought_before()
        self.ok(phone.register())
        other = self.on_new_phone()
        self.ok(phone.logout())
        self.open_registration(False)
        self.assertFalse(self.fresh(customer).enter()["unlocked"])
        self.assertTrue(other.enter()["unlocked"])

    def test_a_guest_on_someone_elses_phone_never_sees_their_chat(self):
        owner, phone = self.bought_before()
        self.ok(self.phone().register("guest"))
        self.ok(phone.login("guest"))
        self.assertFalse(self.fresh(owner).enter()["unlocked"])
        self.assertEqual(phone.me["loose"]["chats"], 1)
        self.ok(phone.logout())
        self.open_registration(False)
        self.assertTrue(self.fresh(owner).enter()["unlocked"])   # the owner's is back

    def test_two_chats_of_one_person_become_one_when_asked(self):
        customer, phone = self.bought_before()
        first = self.customer()
        self.ok(self.phone(first.web).register())
        self.ok(self.fresh(first).unlock())
        self.ok(phone.login())
        self.ok(phone.send("POST", "/merge"))
        self.assertEqual(self.fresh(customer).enter()["paid"], 40)
        self.assertEqual(first.enter()["paid"], 40)
        self.assertEqual(phone.me["loose"]["chats"], 0)

    def test_the_chat_does_not_stay_open_when_only_the_login_ran_out(self):
        """The chat's cookie lives longer than the login's."""
        customer, phone = self.bought_before()
        self.ok(phone.register())
        customer.web.cookies.delete("paiddrive_demo")
        self.open_registration(False)
        self.assertFalse(self.fresh(customer).enter()["unlocked"])

    def test_saying_under_18_follows_the_account(self):
        customer, phone = self.bought_before()
        self.ok(phone.register())
        self.fresh(customer).say("我今年15岁")
        self.assertTrue(self.on_new_phone().enter()["fan"]["underage"])

    def test_a_new_password_closes_the_chat_on_other_phones(self):
        customer, phone = self.bought_before()
        self.ok(phone.register())
        other = self.on_new_phone()
        self.ok(phone.send("PUT", "/password", {"old": PASSWORD, "new": "a better one"}))
        self.assertEqual(self.fresh(other).ask("POST", "/enter?slug=alpha-collection").status_code, 401)
        self.assertTrue(self.fresh(customer).enter()["unlocked"])

    def test_customer_services_link_joins_the_account_and_never_opens_someone_elses(self):
        customer, phone = self.bought_before()
        self.ok(self.phone().register("mine"))
        link = lambda: re.search(r"#move=(.+)", self.call("POST", f"/api/companion/orders/{self.rows('SELECT reference FROM pack_orders')[0]['reference']}/move", {}).json()["url"])[1]
        there = self.on_new_phone("mine")
        self.ok(there.ask("POST", "/move", {"code": link()}))
        self.assertTrue(there.enter()["unlocked"])
        code, stranger = link(), self.customer()
        self.assertEqual(stranger.ask("POST", "/move", {"code": code}).status_code, 409)
        self.ok(there.ask("POST", "/move", {"code": code}))   # and it was not used up


if __name__ == "__main__":
    unittest.main()
