"""Subscriptions: plans the admin makes, paying for one, and what it opens for how long. ZPay is a stand-in; nothing moves money."""
from dataclasses import replace
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import httpx

from app.payments import money_text, sign_params
import test_app
from test_accounts import AccountHarness, Phone
from test_page_admin import ADMIN

DAY = 86400
PLAN = {"name": "内容会员", "creator_id": "alpha", "days": 30, "price_cents": 1990, "original_cents": None, "features": ["posts"], "daily_replies": 0,
        "badge": "", "note": "", "button": "订阅"}


class PlanHarness(AccountHarness):
    def setUp(self):
        super().setUp()
        self.real_time, self.days = time.time, 0
        self.stack.enter_context(patch("time.time", lambda: self.real_time() + self.days * DAY))

    def admin(self, method, path="", body=None):
        return self.client.request(method, ADMIN + "/api/subscriptions" + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def plan(self, on=True, **changes) -> str:
        """A plan on sale. Its id."""
        made = self.ok(self.admin("POST", "/plans", {**PLAN, **changes}))["plans"][-1]["id"]
        if on:
            self.ok(self.admin("PUT", f"/plans/{made}/sale", {"on": True}))
        return made

    def subscriber(self, *plans, name="小明"):
        phone = self.phone()
        self.ok(phone.register(name))
        for plan in plans:
            self.ok(self.subscribe(phone, plan))
        return phone

    def ask(self, phone, method, path, body=None):
        return phone.web.request(method, "/api/subscriptions" + path, json=body, headers={"X-CSRF-Token": phone.state()["csrf_token"], "Origin": self.settings.app_url})

    def subscribe(self, phone, plan):
        return self.ask(phone, "POST", "", {"plan_id": plan})

    def offers(self, phone=None, slug="alpha-collection"):
        return self.ok((phone or self.phone()).web.get("/api/subscriptions", params={"slug": slug}))

    def level(self, phone, slug="alpha"):
        return self.bootstrap(phone.web, slug)["access"]["level"]


class PlanTests(PlanHarness):
    def test_a_page_offers_its_own_plans_and_those_for_all_uploaders(self):
        own, everyone, other = self.plan(), self.plan(name="全站会员", creator_id=None), self.plan(creator_id="beta")
        self.assertEqual([p["id"] for p in self.offers()["plans"]], [own, everyone])
        self.assertEqual([p["id"] for p in self.offers(slug="beta-collection")["plans"]], [everyone, other])

    def test_without_an_uploader_the_plans_for_all_are_offered(self):
        """「我的」 renews a plan for all uploaders, which is no uploader's."""
        self.plan(creator_id="alpha", name="只有她")
        self.plan(creator_id=None, name="全部")
        offers = lambda: [plan["name"] for plan in self.ok(self.phone().web.get("/api/subscriptions"))["plans"]]
        self.assertEqual(offers(), ["全部"])
        self.execute("UPDATE creators SET status='removed' WHERE id='alpha'")
        self.assertEqual(offers(), ["全部"])

    def test_a_new_plan_is_not_on_sale_until_the_admin_says_so(self):
        plan = self.plan(on=False)
        self.assertEqual(self.offers()["plans"], [])
        self.assertEqual(self.subscribe(self.subscriber(), plan).status_code, 409)

    def test_every_part_of_a_plan_can_be_changed(self):
        plan = self.plan()
        changed = {"name": "内容 + AI", "creator_id": None, "days": 7, "price_cents": 990, "original_cents": 1990, "features": ["posts", "companion"], "daily_replies": 50,
                   "badge": "最受欢迎", "note": "每天 50 条", "button": "马上订阅"}
        self.ok(self.admin("PUT", f"/plans/{plan}", changed))
        shown = self.offers()["plans"][0]
        self.assertEqual({key: shown[key] for key in changed}, changed)

    def test_plans_that_make_no_sense_are_refused(self):
        for wrong in ({"name": " "}, {"button": ""}, {"days": 0}, {"price_cents": 0}, {"features": []}, {"features": ["group chat"]}, {"creator_id": "nobody"},
                      {"original_cents": 1990}, {"features": ["companion"], "daily_replies": 0}, {"features": ["posts"], "daily_replies": 5}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.admin("POST", "/plans", {**PLAN, **wrong}).status_code, 422)

    def test_the_order_of_plans_is_the_admins(self):
        first, second = self.plan(), self.plan(name="另一个")
        self.ok(self.admin("PUT", "/plans/order", {"ids": [second, first]}))
        self.assertEqual([p["id"] for p in self.offers()["plans"]], [second, first])
        self.assertEqual(self.admin("PUT", "/plans/order", {"ids": [second]}).status_code, 409)

    def test_only_a_plan_nobody_ordered_can_be_deleted(self):
        used, unused = self.plan(), self.plan()
        self.subscriber(used)
        self.ok(self.admin("DELETE", f"/plans/{unused}"))
        self.assertEqual(self.admin("DELETE", f"/plans/{used}").status_code, 409)

    def test_nothing_is_offered_while_accounts_are_closed(self):
        plan, phone = self.plan(), self.subscriber()
        self.open_registration(False)
        self.assertEqual(self.offers()["plans"], [])
        self.assertEqual(self.subscribe(phone, plan).status_code, 409)


class AccessTests(PlanHarness):
    def test_a_subscription_opens_the_posts_until_it_ends_and_never_wechat(self):
        phone = self.subscriber(self.plan())
        for self.days, level in ((0, "content"), (29, "content"), (31, None)):
            with self.subTest(day=self.days):
                view = self.view(phone.web)
                self.assertEqual((view["access"]["level"], view["access"]["unlocked"]), (level, level is not None))
                self.assertIsNone(view["page"]["contact"])
                self.assertEqual("hidden_text" in view["page"]["posts"][1], level is not None)
                for path in ("/media/alpha/v1/image-5", "/files/alpha/v1/download"):
                    self.assertEqual(phone.web.get(path).status_code, 200 if level else 403)

    def test_one_uploaders_plan_opens_only_hers_and_the_other_kind_opens_all(self):
        one, all_ = self.subscriber(self.plan(), name="one"), self.subscriber(self.plan(creator_id=None), name="all")
        self.assertEqual([(self.level(p), self.level(p, "beta")) for p in (one, all_)], [("content", None), ("content", "content")])

    def test_a_plan_without_posts_opens_none(self):
        self.assertIsNone(self.level(self.subscriber(self.plan(features=["companion"], daily_replies=50))))

    def test_it_belongs_to_the_account_on_every_phone_and_to_nobody_else(self):
        phone = self.subscriber(self.plan())
        other, stranger = self.phone(), self.phone()
        self.ok(other.login())
        self.assertEqual([self.level(p) for p in (other, stranger)], ["content", None])
        self.ok(phone.logout())
        self.assertIsNone(self.level(phone))

    def test_renewing_adds_to_the_time_that_is_left(self):
        plan = self.plan()
        phone = self.subscriber(plan)
        self.days = 20
        self.ok(self.subscribe(phone, plan))
        for self.days, level in ((45, "content"), (59, "content"), (61, None)):
            with self.subTest(day=self.days):
                self.assertEqual(self.level(phone), level)

    def test_another_level_starts_at_once(self):
        phone = self.subscriber(self.plan(), self.plan(features=["posts", "companion"], daily_replies=50, days=7))
        ends = [s["expires_at"] for s in self.offers(phone)["mine"]]
        self.assertEqual([round((end - time.time()) / DAY) for end in ends], [30, 7])

    def test_changing_a_plan_changes_nothing_for_those_who_have_it(self):
        plan = self.plan()
        phone = self.subscriber(plan)
        self.ok(self.admin("PUT", f"/plans/{plan}", {**PLAN, "days": 1, "features": ["companion"], "daily_replies": 5}))
        self.ok(self.admin("PUT", f"/plans/{plan}/sale", {"on": False}))
        self.days = 20
        self.assertEqual(self.level(phone), "content")

    def test_what_was_bought_for_good_stays_when_a_subscription_ends(self):
        phone = self.subscriber()
        self.ok(self.order("wechat", client=phone.web))
        self.ok(self.subscribe(phone, self.plan()))
        self.days = 31
        self.assertEqual(self.level(phone), "wechat")

    def test_the_admin_can_end_a_subscription(self):
        phone = self.subscriber(self.plan())
        found = self.ok(self.admin("POST", "/search", {"q": "小明"}))["subscriptions"][0]
        self.ok(self.admin("PUT", f"/orders/{found['id']}/revoked", {"on": True}))
        self.assertIsNone(self.level(phone))
        self.ok(self.admin("PUT", f"/orders/{found['id']}/revoked", {"on": False}))
        self.assertEqual(self.level(phone), "content")

    def test_a_subscriber_sees_the_files_on_sale_now(self):
        """A purchase is bound to its version; a subscription follows the uploader."""
        phone = self.subscriber(self.plan())
        self.collections[0]["version"] = "v2"
        self.write_catalog()
        self.start_app()
        returning = self.phone()
        returning.web.cookies.update(phone.web.cookies)
        self.assertEqual(self.view(returning.web)["collection"]["version"], "v2")
        self.assertEqual([returning.web.get(f"/media/alpha/{v}/image-5").status_code for v in ("v1", "v2")], [403, 200])

    def test_buying_needs_a_login(self):
        self.assertEqual(self.subscribe(self.phone(), self.plan()).status_code, 401)

    def test_the_account_page_lists_it_with_its_last_day(self):
        phone = self.subscriber(self.plan(creator_id=None, name="全站会员"))
        self.assertEqual([(s["name"], s["creator"]) for s in phone.me["subscriptions"]], [("全站会员", None)])


class LiveHarness(test_app.IsolatedProject):
    """The real site, with a plan on sale and someone logged in. ``answer``: what ZPay says when asked."""
    notify = test_app.LivePaymentTests.notify

    def notification(self, order, trade="provider-payment-1"):
        values = {"pid": "merchant-123", "out_trade_no": order["reference"], "trade_no": trade, "money": money_text(order["amount_cents"]),
                  "type": "alipay", "trade_status": "TRADE_SUCCESS", "sign_type": "MD5"}
        return {**values, "sign": sign_params(values, "local-test-secret")}

    def setUp(self):
        super().setUp()
        self.start_app(replace(self.settings, app_mode="live", app_url="https://testserver", mail_mode="disabled",
                               zpay_base_url="https://gateway.example", zpay_pid="merchant-123", zpay_key="local-test-secret"))
        self.answer = {"code": 1, "status": 0}
        self.app.state.gateway.transport = httpx.MockTransport(lambda request: httpx.Response(200, json=self.answer))
        from app import account_words, subscriptions
        with self.app.state.db.transaction() as con:
            account_words.switch(con, True)
            self.plan = subscriptions.add(con, subscriptions.Plan(**PLAN))
            subscriptions.sell(con, self.plan, True)
        self.phone = Phone(self, self.client)
        self.assertEqual(self.phone.register().status_code, 200)

    def ask(self, path="", body=None):
        return self.client.post("/api/subscriptions" + path, json=body or {}, headers={"X-CSRF-Token": self.phone.state()["csrf_token"], "Origin": self.settings.app_url})

    def place(self):
        answer = self.ask(body={"plan_id": self.plan})
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def level(self):
        return self.bootstrap()["access"]["level"]

    def terms(self):
        return self.rows("SELECT status,starts_at,expires_at FROM subscriptions ORDER BY rowid")


class LiveSubscriptionTests(LiveHarness):
    """Nothing opens before ZPay confirms, and one payment counts once."""

    def test_it_is_charged_at_its_price_and_opens_when_zpay_confirms(self):
        order = self.place()
        self.assertEqual(dict(parse_qsl(urlsplit(order["pay_url"]).query))["money"], "19.90")
        self.assertIsNone(self.level())
        self.assertEqual([self.notify(self.notification(order)).text for _ in range(3)], ["success"] * 3)
        self.assertEqual(self.level(), "content")
        only, = self.terms()
        self.assertEqual(only["expires_at"] - only["starts_at"], 30 * DAY)

    def test_asking_again_finds_a_payment_whose_news_never_came(self):
        order = self.place()
        self.answer = {"code": 1, "pid": "merchant-123", "status": 1, "money": "19.90", "trade_no": "T9", "out_trade_no": order["reference"]}
        self.assertEqual(self.ask(f"/{order['id']}/refresh").json()["status"], "paid")
        self.assertEqual(self.level(), "content")

    def test_an_order_still_open_is_used_again_until_the_plan_changes(self):
        first = self.place()
        self.assertEqual(self.place()["id"], first["id"])
        self.execute("UPDATE plans SET price_cents=2990")
        second = self.place()
        self.assertNotEqual(second["id"], first["id"])
        self.assertEqual(second["amount_cents"], 2990)

    def test_a_wrong_amount_or_a_used_payment_opens_nothing(self):
        order = self.place()
        wrong = self.notification(order)
        self.execute("UPDATE subscriptions SET amount_cents=1")
        self.assertEqual(self.notify(wrong).text, "fail")
        self.execute("UPDATE subscriptions SET amount_cents=1990")
        self.assertEqual(self.notify(self.notification(order)).text, "success")
        self.execute("UPDATE plans SET price_cents=1991")     # a second order, paid with the same trade number
        again = self.place()
        self.assertEqual(self.notify(self.notification(again)).text, "fail")
        self.assertEqual([t["status"] for t in self.terms()], ["paid", "pending"])

    def test_nobody_reaches_someone_elses_order(self):
        order, stranger = self.place(), Phone(self, self.other_client())
        stranger.register("stranger")
        answer = stranger.web.post(f"/api/subscriptions/{order['id']}/refresh", json={}, headers={"X-CSRF-Token": stranger.state()["csrf_token"], "Origin": self.settings.app_url})
        self.assertEqual(answer.status_code, 404)

    def test_the_payment_trail_and_who_ordered_are_kept(self):
        order = self.place()
        self.notify(self.notification(order))
        self.assertIn("accepted", self.rows("SELECT line FROM payment_events WHERE reference=?", (order["reference"],))[0]["line"])
        self.assertEqual(len(self.rows("SELECT 1 FROM order_clients WHERE reference=?", (order["reference"],))), 1)

    def test_a_subscription_of_the_demo_opens_nothing_on_the_real_site(self):
        self.notify(self.notification(self.place()))
        self.execute("UPDATE subscriptions SET mode='demo'")
        self.assertIsNone(self.level())

    def test_it_never_counts_as_an_uploaders_sale(self):
        self.notify(self.notification(self.place()))
        self.assertEqual((self.rows("SELECT * FROM orders"), self.rows("SELECT * FROM purchases")), ([], []))


if __name__ == "__main__":
    unittest.main()
