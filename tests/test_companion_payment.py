"""Message packs paid through ZPay. The gateway is stubbed at the network edge; nothing here moves money.

A pack order is its own kind of order: it adds replies and nothing else, whatever ZPay sends and however often.
"""
from urllib.parse import parse_qsl, urlsplit

import httpx

from app.payments import sign_params
from test_companion import ChatHarness
from test_creators import LIVE
from test_page_admin import ADMIN

PACK = {"replies": 100, "price_cents": 1000}


class LivePacks(ChatHarness):
    def setUp(self):
        super().setUp()
        model = self.app.state.companion_model.transport
        self.go_live()
        self.app.state.companion_model.transport = model
        self.status = {"status": 0}
        self.app.state.gateway.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"code": 1, "pid": LIVE["zpay_pid"], **self.status}))
        self.finish_setup()
        self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": "preview"})
        self.visitor = self.shown()["fan"]["id"]
        if self.UNLOCKED:
            self.tune_packs([PACK], trial_rounds=20)
            self.open_her()

    UNLOCKED = True

    def open_her(self):
        self.execute("UPDATE companion_fans SET unlocked=1 WHERE id=?", (self.visitor,))

    def tune_packs(self, packs, **changes):
        response = self.call("PUT", "/api/companion/tuning?slug=alpha-collection", {**self.companion()["tuning"], "packs": packs, **changes})
        self.assertEqual(response.status_code, 200, response.text)

    def login(self, *args):
        if self.settings.app_mode != "live":
            return super().login(*args)
        return self.client.post(ADMIN + "/api/login", json={"username": "owner", "password": self.password}, headers={"Origin": self.settings.app_url}).json()["csrf_token"]

    def shown(self):
        return self.call("POST", "/api/companion/enter?slug=alpha-collection").json()

    def order(self, order_id="a" * 32, pack=PACK, fan=None, **options):
        return self.call("POST", f"/api/companion/fans/{fan or self.visitor}/orders", {"id": order_id, **pack}, **options)

    def placed(self, *args, **options):
        response = self.order(*args, **options)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["order"]

    def notify(self, order, trade="T1", money="10.00", **changes):
        values = {"pid": LIVE["zpay_pid"], "out_trade_no": order["reference"], "trade_no": trade, "money": money, "type": "alipay", "trade_status": "TRADE_SUCCESS", **changes}
        values["sign"] = sign_params(values, LIVE["zpay_key"])
        return self.client.get("/api/payments/zpay/notify", params={**values, "sign_type": "MD5"})

    def paid(self):
        return self.state(self.visitor)["paid"]


class PackOrderTests(LivePacks):
    def test_the_cashier_asks_for_the_packs_price_and_nothing_is_added_yet(self):
        order = self.placed()
        query = dict(parse_qsl(urlsplit(order["pay_url"]).query))
        self.assertEqual((order["status"], query["money"], query["out_trade_no"], query["type"]), ("pending", "10.00", order["reference"], "alipay"))
        self.assertEqual(self.paid(), 0)

    def test_the_replies_arrive_once_zpay_confirms_however_often_it_says_so(self):
        order = self.placed()
        self.assertEqual([self.notify(order).text for _ in range(3)], ["success"] * 3)
        self.assertEqual(self.paid(), 100)

    def test_asking_zpay_also_settles_it_and_the_notify_after_that_adds_nothing(self):
        order = self.placed()
        refresh = lambda: self.call("POST", f"/api/companion/orders/{order['id']}/refresh").json()
        self.assertEqual((refresh()["order"]["status"], refresh()["paid"]), ("pending", 0))
        self.status = {"status": 1, "money": "10.00", "out_trade_no": order["reference"], "trade_no": "T1"}
        settled = refresh()
        self.assertEqual((settled["order"]["status"], settled["paid"], settled["order"]["pay_url"]), ("paid", 100, None))
        self.notify(order)
        self.assertEqual(self.paid(), 100)

    def test_a_forged_short_or_foreign_payment_adds_nothing(self):
        order = self.placed()
        bad = self.client.get("/api/payments/zpay/notify", params={"out_trade_no": order["reference"], "money": "10.00", "trade_no": "T1", "trade_status": "TRADE_SUCCESS", "sign": "0" * 32})
        self.assertEqual((bad.text, self.notify(order, money="0.01").text, self.notify(order, trade_status="WAIT").text), ("fail", "fail", "success"))
        self.assertEqual(self.paid(), 0)

    def test_one_payment_cannot_pay_twice_not_even_across_packs_and_unlocks(self):
        first, second = self.placed("a" * 32), None
        self.notify(first, trade="T1")
        second = self.placed("b" * 32)
        self.assertEqual(self.notify(second, trade="T1").text, "fail")
        self.assertEqual(self.paid(), 100)
        visitor = self.other_client()
        token = visitor.get("/api/bootstrap", params={"slug": "alpha-collection"}).json()["csrf_token"]
        unlock = visitor.post("/api/orders", json={"collection_id": "alpha"}, headers={"X-CSRF-Token": token, "Origin": self.settings.app_url}).json()
        self.assertEqual(self.notify(unlock, trade="T1", money="12.00").text, "fail")

    def test_a_pack_unlocks_nothing_and_counts_as_no_sale_of_hers(self):
        before = self.client.get(ADMIN + "/api/earnings").json()
        page = self.other_client().get("/api/bootstrap", params={"slug": "alpha-collection"}).json()
        self.notify(self.placed())
        self.assertEqual((self.rows("SELECT * FROM orders"), self.rows("SELECT * FROM purchases")), ([], []))
        self.assertEqual(self.client.get(ADMIN + "/api/earnings").json(), before)
        self.assertEqual(self.other_client().get("/api/bootstrap", params={"slug": "alpha-collection"}).json()["page"], page["page"])

    def test_a_second_try_for_the_same_pack_does_not_bill_twice(self):
        first = self.placed("a" * 32)
        self.assertEqual(self.placed("a" * 32)["reference"], first["reference"])
        self.assertEqual(self.placed("b" * 32)["reference"], first["reference"])   # the page was reloaded: a new id, the same wish
        self.status = {"status": 1, "money": "10.00", "out_trade_no": first["reference"], "trade_no": "T1"}
        self.assertEqual(self.placed("c" * 32)["status"], "paid")   # it had been paid all along
        self.assertEqual(self.paid(), 100)

    def test_the_price_comes_from_the_server_and_only_a_visitor_of_age_can_buy(self):
        self.assertEqual(self.order(pack={"replies": 100, "price_cents": 1}).status_code, 409)
        self.assertEqual(self.order(fan=self.fan()).status_code, 409)
        self.answer(self.visitor, "我今年15岁")
        self.assertEqual(self.order().status_code, 409)

    def test_a_changed_price_does_not_change_an_order_already_placed(self):
        order = self.placed()
        self.tune_packs([{"replies": 5, "price_cents": 100}], trial_rounds=0)
        self.assertEqual(self.notify(order).text, "success")
        self.assertEqual(self.paid(), 100)

    def test_a_payment_waiting_to_be_confirmed_is_there_after_a_reload(self):
        self.assertIsNone(self.shown()["order"])
        order = self.placed()
        self.assertEqual(self.shown()["order"]["id"], order["id"])
        self.notify(order)
        self.assertIsNone(self.shown()["order"])

    def test_money_for_a_fan_who_was_erased_is_still_on_record(self):
        order = self.placed()
        self.call("DELETE", f"/api/companion/fans/{self.visitor}")
        self.assertEqual(self.notify(order).text, "success")
        listed = self.client.get(ADMIN + "/api/companion/stats", params={"audience": "test"}).json()["orders"]
        self.assertEqual([(o["reference"], o["status"], o["amount_cents"]) for o in listed], [(order["reference"], "paid", 1000)])

    def test_the_payment_trail_names_the_order(self):
        order = self.placed()
        self.notify(order, money="0.01")
        self.notify(order)
        trail = " ".join(r["line"] for r in self.rows("SELECT line FROM payment_events WHERE reference=?", (order["reference"],)))
        self.assertIn("amount_mismatch", trail)
        self.assertIn("accepted", trail)

    def test_only_an_admin_can_order_and_the_page_alipay_returns_to_says_nothing_about_ai(self):
        self.assertEqual(self.order(client=self.other_client()).status_code, 401)
        self.assertEqual(self.order(csrf="wrong").status_code, 403)
        back = dict(parse_qsl(urlsplit(self.placed()["pay_url"]).query))["return_url"]
        page = self.other_client().get(urlsplit(back).path)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("AI", page.text)
        self.assertNotIn(ADMIN, page.text)


class SwitchedOffTests(LivePacks):
    """The uploader's big switch: off means nobody talks and nobody buys, at once, even with the page already open."""

    def switch(self, stage):
        self.assertEqual(self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": stage}).status_code, 200)

    def test_off_stops_a_chat_that_is_already_open(self):
        self.answer(self.visitor, "在吗")
        self.switch("off")
        asked = len(self.sent)
        for refused in (self.chat(self.visitor, "还在吗"), self.call("POST", f"/api/companion/fans/{self.visitor}/open"),
                        self.call("POST", f"/api/companion/fans/{self.visitor}/retry"), self.order()):
            self.assertEqual(refused.status_code, 409)
            self.assertIn("关闭", refused.json()["detail"])
        self.assertEqual(len(self.sent), asked)
        self.switch("preview")
        self.assertEqual(self.chat(self.visitor, "回来啦").status_code, 200)
        self.assertEqual(len(self.state(self.visitor)["messages"]), 4)   # nothing was lost

    def test_money_already_on_its_way_still_arrives(self):
        order = self.placed()
        self.switch("off")
        self.assertEqual(self.notify(order).text, "success")
        self.assertEqual(self.call("POST", f"/api/companion/orders/{order['id']}/refresh").json()["paid"], 100)

    def test_the_admins_own_test_chat_goes_on(self):
        fan = self.fan()
        self.switch("off")
        self.assertEqual(self.chat(fan, "在吗").status_code, 200)


class WhatAVisitorReadsTests(LivePacks):
    """Trouble with the model or the settings is the admin's to know. A visitor only hears that she is resting."""
    INTERNAL = ("模型", "密钥", "余额", "设置", "后台", "API")

    def heard(self, response):
        self.assertGreaterEqual(response.status_code, 400)
        detail = response.json()["detail"]
        for word in self.INTERNAL:
            self.assertNotIn(word, detail)
        return detail

    def test_provider_trouble_is_never_explained_to_a_visitor(self):
        import httpx
        for status in (401, 402, 404, 429, 500):
            with self.subTest(status=status):
                self.reply = lambda request: httpx.Response(status)
                self.assertIn("再", self.heard(self.chat(self.visitor, "在吗")))
        self.assertIn("余额", self.with_status(402).json()["detail"])   # the admin's own test chat says what is wrong

    def with_status(self, status):
        import httpx
        self.reply = lambda request: httpx.Response(status)
        return self.chat(self.fan(), "在吗")

    def test_a_missing_key_is_not_a_visitors_business(self):
        self.call("DELETE", "/api/companion/settings")
        self.assertIn("休息", self.heard(self.chat(self.visitor, "在吗")))
        self.assertIn("模型", self.chat(self.fan(), "在吗").json()["detail"])


class FindingAnOrderAgainTests(LivePacks):
    """No login: an order number, or an email left with the order, is how customer service finds it."""

    def found(self, q):
        orders = self.call("POST", "/api/companion/orders/find", {"audience": "test", "q": q}).json()["orders"]   # not in the address: logs keep those
        return [(o["reference"], o["email"]) for o in orders]

    def test_an_email_is_optional_and_finds_the_order(self):
        plain = self.placed("a" * 32)
        self.assertEqual(self.found(plain["reference"]), [(plain["reference"], None)])
        self.assertEqual(self.placed("b" * 32, {**PACK, "email": " Fan@Example.com "})["reference"], plain["reference"])   # added on the second try
        for q in (plain["reference"], "fan@example.com", "FAN@"):
            self.assertEqual(self.found(q), [(plain["reference"], "fan@example.com")])
        self.assertEqual(self.found("someone@else.com"), [])

    def test_a_typing_mistake_in_the_email_is_caught_before_paying(self):
        refused = self.order(pack={**PACK, "email": "fan@"})
        self.assertEqual(refused.status_code, 422)
        self.assertIn("邮箱", refused.json()["detail"])
        self.assertEqual(self.rows("SELECT * FROM pack_orders"), [])

    def test_erasing_a_fan_erases_the_email(self):
        order = self.placed(pack={**PACK, "email": "fan@example.com"})
        self.call("DELETE", f"/api/companion/fans/{self.visitor}")
        self.assertEqual(self.found(order["reference"]), [(order["reference"], None)])


class StatsTests(LivePacks):
    def report(self, **params):
        return self.client.get(ADMIN + "/api/companion/stats", params={"audience": "test", **params}).json()

    def did(self, *kinds):
        for kind in kinds:
            self.assertEqual(self.call("POST", f"/api/companion/fans/{self.visitor}/events", {"kind": kind}).status_code, 204)

    def steps(self, **params):
        return {step["id"]: step["people"] for step in self.report(**params)["steps"]}

    def test_the_funnel_counts_people_at_every_step(self):
        self.tune_packs([PACK], trial_rounds=2)
        self.did("seen", "seen", "opened", "viewed", "agreed")
        self.assertEqual(self.steps(), {"seen": 1, "opened": 1, "viewed": 1, "agreed": 1, "wanted": 0, "unlocked": 0, "chatted": 0, "ended": 0, "chose": 0, "paid": 0})
        self.answer(self.visitor, "一")
        self.assertEqual((self.steps()["chatted"], self.steps()["ended"]), (1, 0))
        self.answer(self.visitor, "二")
        self.did("chose")
        self.notify(self.placed())
        self.assertEqual(self.steps(), {**dict.fromkeys(self.steps(), 1), "wanted": 0, "unlocked": 0})
        report = self.report()
        self.assertEqual((report["replies"], report["typical_replies"], report["revenue_cents"]), (2, 2, 1000))

    def test_coming_back_is_chatting_on_another_day(self):
        self.clock("2027-03-01 12:00")
        self.answer(self.visitor, "一")
        self.assertEqual(self.report()["returned"], 0)
        self.clock("2027-03-02 12:00")
        self.answer(self.visitor, "二")
        self.assertEqual(self.report()["returned"], 1)
        self.assertEqual(sum(day["chatted"] for day in self.report()["days"]), 2)

    def test_the_admins_own_tests_are_never_shown_as_customers(self):
        self.did("seen")
        self.answer(self.visitor, "一")
        self.assertEqual(set(self.steps(audience="customer").values()), {0})
        self.answer(self.fan(), "一")   # a pretend fan in the tab counts nowhere
        self.assertEqual(self.steps()["chatted"], 1)

    def test_it_can_be_read_per_uploader(self):
        self.did("seen")
        self.assertEqual((self.steps(slug="alpha-collection")["seen"], self.steps(slug="beta-collection")["seen"]), (1, 0))
        self.assertEqual([(u["id"], u["seen"]) for u in self.report()["uploaders"] if u["seen"]], [("alpha", 1)])

    def test_nothing_said_is_in_the_statistics_and_erasing_a_fan_cuts_the_link(self):
        self.answer(self.visitor, "我养了一只猫叫年糕")
        self.call("DELETE", f"/api/companion/fans/{self.visitor}")
        self.assertEqual(self.steps()["chatted"], 1)
        rows = str(self.rows("SELECT * FROM companion_activity"))
        self.assertNotIn("年糕", rows)
        self.assertNotIn(self.visitor, rows)

    def test_only_known_events_from_an_admin_are_counted(self):
        for kind in ("paid", "chatted", "x"):   # these are the server's to say
            self.assertEqual(self.call("POST", f"/api/companion/fans/{self.visitor}/events", {"kind": kind}).status_code, 422)
        self.assertEqual(self.other_client().get(ADMIN + "/api/companion/stats").status_code, 401)
