"""Customer service puts a payment right: asking ZPay about an order again, and opening a plan without a payment.
ZPay is a stand-in; nothing moves money."""
from dataclasses import replace
import unittest
import uuid

import httpx

from test_accounts import Phone
from test_page_admin import ADMIN, AdminHarness
from test_subscriptions import DAY, PLAN, LiveHarness, PlanHarness


class CheckPaymentTests(LiveHarness):
    """「核实支付」: someone paid, the news never came, and they no longer have the page open."""

    def setUp(self):
        super().setUp()
        self.start_app(replace(self.settings, admin_path=ADMIN))
        self.app.state.gateway.transport = httpx.MockTransport(self.zpay)
        from app.auth import create_admin
        create_admin(self.app.state.db, "owner", AdminHarness.password)
        self.portal = self.other_client()
        self.csrf = self.portal.post(ADMIN + "/api/login", json={"username": "owner", "password": AdminHarness.password}, headers={"Origin": self.settings.app_url}).json()["csrf_token"]
        self.phone = Phone(self, self.client)   # the restart gave them a new browser
        self.assertEqual(self.phone.login().status_code, 200)

    def zpay(self, request):
        return httpx.Response(200, json=self.answer)

    def check(self, reference):
        return self.portal.post(f"{ADMIN}/api/orders/{reference}/check", headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def says_paid(self, order, **changes):
        self.answer = {"code": 1, "pid": "merchant-123", "status": 1, "money": "19.90", "trade_no": "T9", "out_trade_no": order["reference"], **changes}

    def test_a_payment_zpay_knows_of_opens_the_subscription(self):
        order = self.place()
        self.says_paid(order)
        answer = self.check(order["reference"]).json()
        self.assertEqual((answer["outcome"], answer["order"]["status"], answer["order"]["trade_no"]), ("accepted", "paid", "T9"))
        self.assertEqual(self.level(), "content")

    def test_nothing_opens_without_zpays_yes_and_the_reason_is_told(self):
        order = self.place()
        for changes, told in (({"status": 0}, ["pending", "unpaid"]), ({"money": "0.01"}, ["rejected", "amount_mismatch"]), ({"pid": "other"}, ["rejected", "other_merchant"]),
                              ({"out_trade_no": "1"}, ["rejected", "reference_mismatch"]), ({"code": 0}, ["failed", "gateway_error"])):
            with self.subTest(told=told):
                self.says_paid(order, **changes)
                answer = self.check(order["reference"]).json()
                self.assertEqual([answer["outcome"], answer["reason"], answer["order"]["status"]], [*told, "pending"])
                self.assertIsNone(self.level())

    def test_a_payment_already_used_for_another_order_opens_nothing(self):
        first = self.place()
        self.says_paid(first)
        self.check(first["reference"])
        self.execute("UPDATE plans SET price_cents=1991")
        second = self.place()
        self.says_paid(second, money="19.91")
        answer = self.check(second["reference"]).json()
        self.assertEqual([answer["outcome"], answer["reason"], answer["order"]["status"]], ["rejected", "trade_conflict", "pending"])

    def test_checking_a_paid_order_again_adds_no_time(self):
        order = self.place()
        self.says_paid(order)
        first, again = (self.check(order["reference"]).json() for _ in range(2))
        self.assertEqual((again["outcome"], again["reason"]), ("accepted", "already_paid"))
        self.assertEqual(again["order"]["term"], first["order"]["term"])

    def test_an_order_for_good_is_checked_the_same_way(self):
        self.execute("UPDATE creators SET subscribing=0")
        placed = self.client.post("/api/orders", json={"collection_id": "alpha"}, headers={"X-CSRF-Token": self.phone.state()["csrf_token"], "Origin": self.settings.app_url})
        self.assertEqual(placed.status_code, 200, placed.text)
        self.says_paid(placed.json(), money="12.00")
        self.assertEqual(self.check(placed.json()["reference"]).json()["order"]["status"], "paid")
        self.assertEqual(self.level(), "wechat")

    def test_an_unknown_order_is_not_found(self):
        self.assertEqual(self.check("20270101").status_code, 404)


class GivenPlanTests(PlanHarness):
    """「开通套餐」: a plan without a payment, as customer service decides."""

    def give(self, plan, name="小明", reason="付款了但没有开通", key=None):
        user = next(u for u in self.ok(self.client.post(ADMIN + "/api/accounts/search", json={"q": name}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))["users"] if u["username"] == name)
        return self.admin("POST", "/given", {"id": key or uuid.uuid4().hex, "user_id": user["id"], "plan_id": plan, "reason": reason})

    def given(self, q=""):
        return self.ok(self.admin("POST", "/search", {"q": q}))["given"]

    def test_it_opens_what_the_plan_opens_for_as_long_as_the_plan_lasts(self):
        plan, phone = self.plan(), self.subscriber()
        self.assertIsNone(self.level(phone))
        self.ok(self.give(plan))
        for self.days, level in ((0, "content"), (29, "content"), (31, None)):
            with self.subTest(day=self.days):
                self.assertEqual(self.level(phone), level)

    def test_sending_it_twice_opens_it_once(self):
        plan, phone, key = self.plan(), self.subscriber(), uuid.uuid4().hex
        for _ in range(2):
            self.ok(self.give(plan, key=key))
        self.assertEqual(len(phone.me["subscriptions"]), 1)

    def test_it_adds_to_a_paid_one_and_a_paid_one_adds_to_it(self):
        plan = self.plan()
        phone = self.subscriber(plan)
        self.ok(self.give(plan))
        self.ok(self.subscribe(phone, plan))
        starts = [s["starts_at"] for s in phone.me["subscriptions"]]
        self.assertEqual([(later - starts[0]) // DAY for later in starts], [0, 30, 60])

    def test_it_is_listed_with_who_opened_it_and_why_and_found_by_the_name(self):
        self.subscriber()
        self.ok(self.give(self.plan(), reason="  活动赠送 "))
        only, = self.given("小明")
        self.assertEqual([only[key] for key in ("username", "name", "days", "reason", "given_by", "revoked")], ["小明", "内容会员", 30, "活动赠送", "owner", False])
        self.assertEqual(self.given("someone else"), [])

    def test_it_can_be_ended_and_brought_back(self):
        phone = self.subscriber()
        self.ok(self.give(self.plan()))
        key = self.given()[0]["id"]
        for ended, level in ((True, None), (False, "content")):
            self.ok(self.admin("PUT", f"/given/{key}/revoked", {"on": ended}))
            self.assertEqual((self.level(phone), self.given()[0]["revoked"]), (level, ended))

    def test_it_is_no_order_and_no_income(self):
        self.subscriber()
        self.ok(self.give(self.plan()))
        found = self.ok(self.admin("POST", "/search", {}))
        self.assertEqual((found["total"], found["paid_cents"], found["active"]), (0, 0, 1))
        orders = self.client.post(ADMIN + "/api/orders/search", json={}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}).json()
        self.assertEqual((orders["total"], orders["paid_cents"]), (0, 0))

    def test_changing_the_plan_later_changes_nothing_and_it_cannot_be_deleted(self):
        plan, phone = self.plan(), self.subscriber()
        self.ok(self.give(plan))
        self.ok(self.admin("PUT", f"/plans/{plan}", {**PLAN, "name": "新名字", "days": 1}))
        self.assertEqual(phone.me["subscriptions"][0]["name"], "内容会员")
        self.assertEqual(self.admin("DELETE", f"/plans/{plan}").status_code, 409)
        self.assertTrue(self.ok(self.admin("GET"))["plans"][0]["ordered"])

    def test_a_plan_off_sale_can_be_opened_but_never_without_a_reason(self):
        plan = self.plan(on=False)
        phone = self.subscriber()
        self.assertEqual(self.give(plan, reason="  ").status_code, 422)
        self.assertEqual(self.level(phone), None)
        self.ok(self.give(plan))
        self.assertEqual(self.level(phone), "content")

    def test_the_ai_chat_is_not_opened_for_someone_under_age(self):
        plan = self.plan(features=["companion"], daily_replies=5)
        self.subscriber()
        self.execute("INSERT INTO companion_visitors(id,underage,created_at,user_id) SELECT 'v',1,0,id FROM users WHERE NOT EXISTS (SELECT 1 FROM companion_visitors WHERE user_id=users.id)")
        self.execute("UPDATE companion_visitors SET underage=1")
        self.assertEqual(self.give(plan).status_code, 409)


if __name__ == "__main__":
    unittest.main()
