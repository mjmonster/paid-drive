"""Two price levels on page A: "content" unlocks the paid posts; "wechat" unlocks the
posts and the WeChat contact card (what one purchase used to give).

Run with ``python -m unittest discover -s tests -v`` from the project root.
"""
from test_page_admin import AdminHarness


class TierHarness(AdminHarness):
    CONTENT_PRICE = 900   # level 1; level 2 is the page price, 12.00 for "alpha"

    def setUp(self):
        super().setUp()
        self.csrf = self.login()
        content = self.admin_page()["content"]
        self.qr = self.upload(self.csrf, kind="private").json()["id"]
        content["contact"].update(wechat_id="wx-secret", qr=self.qr)
        content["content_price_cents"] = self.CONTENT_PRICE
        saved = self.save(content, self.csrf)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.buyer = self.other_client()

    def order(self, tier=None, client=None):
        body = {"collection_id": "alpha"}
        if tier:
            body["tier"] = tier
        return self.post("/api/orders", body, client or self.buyer)

    def view(self, client=None):
        return self.bootstrap(client or self.buyer)


class TierTests(TierHarness):
    def test_content_level_unlocks_posts_but_not_the_wechat_card(self):
        order = self.order("content")
        self.assertEqual(order.status_code, 200, order.text)
        self.assertEqual(order.json()["amount_cents"], 900)
        data = self.view()
        self.assertEqual((data["access"]["unlocked"], data["access"]["level"]), (True, "content"))
        self.assertIsNone(data["page"]["contact"])
        self.assertIn("hidden_text", data["page"]["posts"][1])
        self.assertEqual(self.buyer.get(f"/page-media/{self.qr}").status_code, 403)

    def test_wechat_level_unlocks_posts_and_the_card(self):
        self.assertEqual(self.order("wechat").json()["amount_cents"], 1200)
        data = self.view()
        self.assertEqual(data["access"]["level"], "wechat")
        self.assertEqual(data["page"]["contact"]["wechat_id"], "wx-secret")
        self.assertEqual(self.buyer.get(f"/page-media/{self.qr}").status_code, 200)

    def test_orders_without_a_level_are_the_wechat_level(self):
        self.assertEqual(self.order().json()["amount_cents"], 1200)
        self.assertEqual(self.view()["access"]["level"], "wechat")

    def test_visitors_see_both_prices_and_no_level(self):
        data = self.view()
        self.assertEqual((data["page"]["price_cents"], data["page"]["content_price_cents"]), (1200, 900))
        self.assertIsNone(data["access"]["level"])


class TierSettingsTests(TierHarness):
    def test_level_one_can_be_switched_off_and_then_cannot_be_bought(self):
        content = self.admin_page()["content"]
        content["content_price_cents"] = None
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        self.assertEqual(self.order("content").status_code, 422)
        self.assertEqual(self.order("wechat").status_code, 200)

    def test_level_one_must_cost_less_than_level_two(self):
        content = self.admin_page()["content"]
        for bad in (1200, 5000, 0, "9"):
            with self.subTest(price=bad):
                content["content_price_cents"] = bad
                self.assertEqual(self.save(content, self.csrf).status_code, 422)


class UpgradeAndHistoryTests(TierHarness):
    def test_a_content_buyer_upgrades_to_wechat_at_the_full_price(self):
        self.order("content")
        upgrade = self.order("wechat")
        self.assertEqual(upgrade.status_code, 200, upgrade.text)
        self.assertEqual(upgrade.json()["amount_cents"], 1200)
        self.assertEqual(self.view()["page"]["contact"]["wechat_id"], "wx-secret")

    def test_buying_a_level_already_owned_is_refused(self):
        self.order("content")
        self.assertEqual(self.order("content").status_code, 409)
        self.order("wechat")
        for tier in ("content", "wechat"):
            with self.subTest(tier=tier):
                self.assertEqual(self.order(tier).status_code, 409)

    def test_purchases_from_before_levels_keep_the_wechat_card(self):
        self.order("content")
        self.execute("UPDATE orders SET tier=NULL")
        self.assertEqual(self.view()["access"]["level"], "wechat")
        self.assertEqual(self.buyer.get(f"/page-media/{self.qr}").status_code, 200)

    def test_the_unlocked_count_counts_a_buyer_who_upgraded_once(self):
        self.order("content")
        self.order("wechat")
        self.order("content", client=self.other_client())
        self.assertEqual(self.admin_page()["payer_count"], 2)


from dataclasses import replace
from urllib.parse import parse_qsl, urlsplit

import httpx

import test_app


class LiveTierTests(test_app.IsolatedProject):
    """Live mode: the ZPay cashier link and notify follow the level's price."""
    notification, notify = test_app.LivePaymentTests.notification, test_app.LivePaymentTests.notify

    def setUp(self):
        super().setUp()
        self.start_app(replace(self.settings, app_mode="live", app_url="https://testserver", mail_mode="disabled",
                               zpay_base_url="https://gateway.example", zpay_pid="merchant-123", zpay_key="local-test-secret"))
        self.app.state.gateway.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"code": 1, "status": 0}))
        from app import page as pages
        collection = self.app.state.catalog.get("alpha")
        with self.app.state.db.transaction() as con:
            content = pages.load(con, collection)
            content["content_price_cents"] = 900
            pages.store(con, "alpha", content)

    def test_content_level_is_charged_at_its_price_and_unlocks_content_only(self):
        order = self.post("/api/orders", {"collection_id": "alpha", "tier": "content"}).json()
        self.assertEqual(dict(parse_qsl(urlsplit(order["pay_url"]).query))["money"], "9.00")
        self.assertEqual(self.notify(self.notification(order)).text, "success")
        self.assertEqual(self.bootstrap()["access"]["level"], "content")

    def test_a_pending_content_order_is_not_reused_for_wechat(self):
        content = self.post("/api/orders", {"collection_id": "alpha", "tier": "content"}).json()
        wechat = self.post("/api/orders", {"collection_id": "alpha", "tier": "wechat"}).json()
        self.assertNotEqual(content["id"], wechat["id"])
        self.assertEqual(dict(parse_qsl(urlsplit(wechat["pay_url"]).query))["money"], "12.00")
