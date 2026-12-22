"""A/B test: the same entrance splits visitors between the current page (A) and a
plain price-button page (B); the admin edits B and compares the two.

Run with ``python -m unittest discover -s tests -v`` from the project root.
"""
from test_page_admin import ADMIN, ORIGIN, AdminHarness


class AssignmentTests(AdminHarness):
    """experiments.assign: which page a browser sees, and that it keeps seeing it."""

    def assign(self, session_id, collection_id="alpha", mode="demo"):
        from app import experiments
        with self.app.state.db.transaction() as con:
            return experiments.assign(con, mode, collection_id, session_id)

    def configure(self, status, b_percent, collection_id="alpha", mode="demo"):
        from app import experiments
        with self.app.state.db.transaction() as con:
            experiments.configure(con, mode, collection_id, status=status, b_percent=b_percent)

    def test_without_a_running_test_everyone_sees_a(self):
        self.assertEqual(self.assign("s1"), "a")
        self.configure("paused", 100)
        self.assertEqual(self.assign("s2"), "a")

    def test_a_browser_keeps_its_page_when_the_split_changes(self):
        self.configure("running", 100)
        self.assertEqual(self.assign("s1"), "b")
        self.configure("running", 0)
        self.assertEqual(self.assign("s1"), "b")
        self.assertEqual(self.assign("s2"), "a")

    def test_split_follows_the_configured_share(self):
        self.configure("running", 50)
        b = sum(self.assign(f"s{i}") == "b" for i in range(2000))
        self.assertTrue(900 < b < 1100, b)

    def test_pausing_sends_even_assigned_b_browsers_to_a(self):
        self.configure("running", 100)
        self.assign("s1")
        self.configure("paused", 100)
        self.assertEqual(self.assign("s1"), "a")

    def test_tests_are_per_page_and_per_mode(self):
        self.configure("running", 100)
        self.assertEqual(self.assign("s1", collection_id="beta"), "a")
        self.assertEqual(self.assign("s1", mode="live"), "a")


class BPageModelTests(AdminHarness):
    """bpage.validate: what the admin may save for page B."""

    def valid(self, **changes):
        content = {
            "background": None,
            "texts": [{"id": "t1", "html": "欢迎<b>光临</b>", "x": 10, "y": 5, "w": 80, "size": 20, "color": "#333333", "align": "center"}],
            "buttons": {"x": 10, "y": 40, "w": 80},
            "offers": [{"id": "o1", "label": "全套", "amount_cents": 1990, "unlock": "alpha"},
                       {"id": "o2", "label": "另一套", "amount_cents": 990, "unlock": "beta"}],
            "support_label": "付款遇到问题？联系客服",
        }
        content.update(changes)
        return content

    def validate(self, content, media_kinds=None):
        from app import bpage
        return bpage.validate(content, {"alpha", "beta"}, media_kinds or {})

    def test_valid_page_round_trips(self):
        clean = self.validate(self.valid())
        self.assertEqual(clean["offers"][0], {"id": "o1", "label": "全套", "amount_cents": 1990, "unlock": "alpha", "tier": "wechat"})
        self.assertEqual(clean["texts"][0]["html"], "欢迎<b>光临</b>")
        self.assertEqual(clean["support_label"], "付款遇到问题？联系客服")

    def test_text_is_sanitised_and_positions_are_clamped_to_the_frame(self):
        text = {"id": "t1", "html": "<script>x()</script>hi", "x": -20, "y": 140, "w": 500, "size": 999, "color": "red;x", "align": "middle"}
        clean = self.validate(self.valid(texts=[text], buttons={"x": 120, "y": -5, "w": 1}))["texts"][0]
        self.assertEqual(clean["html"], "x()hi")
        self.assertEqual((clean["x"], clean["y"], clean["w"], clean["size"]), (0, 100, 100, 64))
        self.assertEqual((clean["color"], clean["align"]), ("#000000", "center"))
        buttons = self.validate(self.valid(buttons={"x": 120, "y": -5, "w": 1}))["buttons"]
        self.assertEqual(buttons, {"x": 100, "y": 0, "w": 10})

    def test_offers_need_a_positive_amount_and_an_existing_collection(self):
        for offer, message in (({"label": "x", "amount_cents": 0, "unlock": "alpha"}, "金额"),
                               ({"label": "x", "amount_cents": "9.9", "unlock": "alpha"}, "金额"),
                               ({"label": "x", "amount_cents": 990, "unlock": "nope"}, "合集"),
                               ({"label": "", "amount_cents": 990, "unlock": "alpha"}, "按钮文字")):
            with self.subTest(offer=offer), self.assertRaisesRegex(ValueError, message):
                self.validate(self.valid(offers=[offer]))

    def test_new_offers_get_an_id_and_ids_stay_unique(self):
        clean = self.validate(self.valid(offers=[{"label": "a", "amount_cents": 1, "unlock": "alpha"},
                                                 {"id": "o1", "label": "b", "amount_cents": 2, "unlock": "alpha"},
                                                 {"id": "o1", "label": "c", "amount_cents": 3, "unlock": "alpha"}]))
        ids = [offer["id"] for offer in clean["offers"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(ids[1], "o1")

    def test_background_must_be_a_public_upload_of_this_page(self):
        self.assertEqual(self.validate(self.valid(background="bg"), {"bg": "public"})["background"], "bg")
        for kinds in ({}, {"bg": "private"}):
            with self.subTest(kinds=kinds), self.assertRaises(ValueError):
                self.validate(self.valid(background="bg"), kinds)


class AbHarness(AdminHarness):
    def ab(self, client=None):
        response = (client or self.client).get(ADMIN + "/api/ab", params={"slug": "alpha-collection"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def save_ab(self, csrf, experiment=None, content=None, client=None):
        current = self.ab(client)
        body = {"experiment": experiment or current["experiment"], "content": content or current["content"]}
        return (client or self.client).put(ADMIN + "/api/ab", params={"slug": "alpha-collection"}, json=body,
                                           headers={"X-CSRF-Token": csrf, **ORIGIN})

    def start_test(self, b_percent=100, offers=None):
        csrf = self.login()
        content = self.ab()["content"]
        if offers is not None:
            content["offers"] = offers
        response = self.save_ab(csrf, {"status": "running", "b_percent": b_percent}, content)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class AbAdminAndEntranceTests(AbHarness):
    def test_new_page_b_starts_with_one_button_for_this_page_at_its_price(self):
        self.login()
        data = self.ab()
        self.assertEqual(data["experiment"], {"status": "off", "b_percent": 50})
        self.assertEqual([(o["amount_cents"], o["unlock"]) for o in data["content"]["offers"]], [(1200, "alpha")])
        self.assertIn({"id": "beta", "slug": "beta-collection", "title": "Collection beta", "name": "PaidDrive 创作组"}, data["collections"])

    def test_with_the_test_running_the_same_entrance_shows_page_b_and_keeps_it(self):
        visitor = self.other_client()
        self.assertEqual(self.bootstrap(visitor)["variant"], "a")
        self.start_test(offers=[{"id": "o1", "label": "全套", "amount_cents": 1990, "unlock": "alpha"}])
        first = self.bootstrap(visitor)
        self.assertEqual(first["variant"], "b")
        self.assertEqual(first["bpage"]["offers"], [{"id": "o1", "label": "全套", "amount_cents": 1990, "unlock": "alpha", "tier": "wechat"}])
        self.assertEqual(self.bootstrap(visitor)["variant"], "b")

    def test_page_a_visitors_get_no_page_b_payload(self):
        self.start_test(b_percent=0)
        data = self.bootstrap(self.other_client())
        self.assertEqual(data["variant"], "a")
        self.assertIsNone(data["bpage"])

    def test_saving_needs_an_admin_and_csrf_and_valid_content(self):
        self.assertEqual(self.client.get(ADMIN + "/api/ab", params={"slug": "alpha-collection"}).status_code, 401)
        csrf = self.login()
        self.assertEqual(self.save_ab("wrong").status_code, 403)
        bad_offer = dict(self.ab()["content"], offers=[{"label": "x", "amount_cents": 0, "unlock": "alpha"}])
        self.assertEqual(self.save_ab(csrf, content=bad_offer).status_code, 422)
        self.assertEqual(self.save_ab(csrf, {"status": "running", "b_percent": 101}).status_code, 422)


class AbCheckoutTests(AbHarness):
    OFFERS = [{"id": "cheap", "label": "小份", "amount_cents": 990, "unlock": "alpha"},
              {"id": "other", "label": "另一套", "amount_cents": 4990, "unlock": "beta"}]

    def order(self, client, body):
        return self.post("/api/orders", {"collection_id": "alpha", **body}, client)

    def test_a_button_charges_its_own_amount_and_unlocks_its_collection(self):
        self.start_test(offers=self.OFFERS)
        buyer = self.other_client()
        self.assertEqual(self.bootstrap(buyer)["variant"], "b")
        order = self.order(buyer, {"offer_id": "other"})
        self.assertEqual(order.status_code, 200, order.text)
        self.assertEqual((order.json()["status"], order.json()["amount_cents"]), ("paid", 4990))
        self.assertTrue(self.bootstrap(buyer, collection_id="beta")["access"]["unlocked"])
        self.assertFalse(self.bootstrap(buyer)["access"]["unlocked"])   # alpha was not bought

    def test_after_paying_on_page_b_the_buyer_sees_the_unlocked_page_a(self):
        self.start_test(offers=self.OFFERS)
        buyer = self.other_client()
        self.bootstrap(buyer)
        self.assertEqual(self.order(buyer, {"offer_id": "cheap"}).json()["amount_cents"], 990)
        data = self.bootstrap(buyer)
        self.assertEqual((data["variant"], data["access"]["unlocked"], data["bpage"]), ("a", True, None))

    def test_a_content_only_button_unlocks_the_posts_but_not_the_wechat_card(self):
        self.start_test(offers=[{"id": "posts", "label": "只看内容", "amount_cents": 500, "unlock": "alpha", "tier": "content"},
                                {"id": "all", "label": "加微信", "amount_cents": 990, "unlock": "alpha"}])
        self.assertEqual([o["tier"] for o in self.ab()["content"]["offers"]], ["content", "wechat"])
        buyer = self.other_client()
        self.bootstrap(buyer)
        self.order(buyer, {"offer_id": "posts"})
        self.assertEqual(self.bootstrap(buyer)["access"]["level"], "content")

    def test_unknown_offers_and_browser_sent_prices_are_refused(self):
        self.start_test(offers=self.OFFERS)
        buyer = self.other_client()
        self.assertEqual(self.order(buyer, {"offer_id": "nope"}).status_code, 404)
        self.assertEqual(self.order(buyer, {"offer_id": "cheap", "amount_cents": 1}).status_code, 422)
        self.assertEqual(self.post("/api/orders", {"collection_id": "beta", "offer_id": "cheap"}, buyer).status_code, 404)

    def test_a_database_from_before_the_ab_test_is_upgraded_on_start(self):
        for column in ("ab_page", "variant", "offer_id"):
            self.execute(f"ALTER TABLE orders DROP COLUMN {column}")
        self.start_app(self.settings)
        self.start_test(offers=self.OFFERS)
        buyer = self.other_client()
        self.bootstrap(buyer)
        self.assertEqual(self.order(buyer, {"offer_id": "cheap"}).status_code, 200)


class AbReportTests(AbHarness):
    OFFERS = AbCheckoutTests.OFFERS

    def report(self):
        response = self.client.get(ADMIN + "/api/ab/stats", params={"slug": "alpha-collection", "days": 7})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_report_compares_both_pages_and_each_button(self):
        self.start_test(offers=self.OFFERS)
        csrf = self.login()
        b1, b2 = self.other_client(), self.other_client()
        for visitor in (b1, b2):
            self.assertEqual(self.bootstrap(visitor)["variant"], "b")
        self.save_ab(csrf, {"status": "running", "b_percent": 0})
        a1, a2 = self.other_client(), self.other_client()
        for visitor in (a1, a2):
            self.assertEqual(self.bootstrap(visitor)["variant"], "a")

        self.post("/api/stats/event", {"collection_id": "alpha", "kind": "pay_tap"}, a1)
        self.buy_demo(client=a1)                                                        # A: 12.00
        self.post("/api/orders", {"collection_id": "alpha", "offer_id": "cheap"}, b1)   # B: 9.90
        self.post("/api/orders", {"collection_id": "alpha", "offer_id": "other"}, b1)   # same B buyer: 49.90

        report = self.report()
        a, b = report["variants"]["a"], report["variants"]["b"]
        self.assertEqual((a["visitors"], a["tapped"], a["orders"], a["buyers"], a["revenue_cents"]), (2, 1, 1, 1, 1200))
        self.assertEqual((b["visitors"], b["tapped"], b["orders"], b["buyers"], b["revenue_cents"]), (2, 0, 2, 1, 5980))
        self.assertEqual((a["conversion"], b["conversion"]), (0.5, 0.5))
        self.assertEqual(b["revenue_per_visitor_cents"], 2990)
        self.assertEqual([(o["id"], o["label"], o["paid"], o["revenue_cents"]) for o in report["offers"]],
                         [("cheap", "小份", 1, 990), ("other", "另一套", 1, 4990)])
        self.assertFalse(report["verdict"]["enough_data"])
        self.assertEqual(report["days"][-1]["b"]["revenue_cents"], 5980)

    def test_orders_outside_the_test_are_not_counted(self):
        self.buy_demo(client=self.other_client())    # bought before any test existed
        self.start_test()
        report = self.report()
        self.assertEqual(report["variants"]["a"]["orders"] + report["variants"]["b"]["orders"], 0)

    def test_report_needs_an_admin(self):
        self.assertEqual(self.client.get(ADMIN + "/api/ab/stats", params={"slug": "alpha-collection"}).status_code, 401)

    def test_two_proportion_test_matches_a_worked_example(self):
        from app import stats
        # 10/200 vs 30/200: pooled 0.1, se 0.03, z 3.333 → two-sided p ≈ 0.00086
        self.assertAlmostEqual(stats.two_proportion_p(10, 200, 30, 200), 0.00086, places=5)
        self.assertIsNone(stats.two_proportion_p(0, 0, 0, 10))


from dataclasses import replace
from urllib.parse import parse_qsl, urlsplit

import httpx

import test_app


class AbLivePaymentTests(test_app.IsolatedProject):
    """Page B in live mode: the ZPay cashier link, notify and return use the button's amount and collection."""
    notification, notify = test_app.LivePaymentTests.notification, test_app.LivePaymentTests.notify

    def setUp(self):
        super().setUp()
        self.start_app(replace(self.settings, app_mode="live", app_url="https://testserver", mail_mode="disabled",
                               zpay_base_url="https://gateway.example", zpay_pid="merchant-123", zpay_key="local-test-secret"))
        # ZPay's status query answers "unpaid"; no network is used.
        self.app.state.gateway.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"code": 1, "status": 0}))
        from app import bpage, experiments
        with self.app.state.db.transaction() as con:
            experiments.configure(con, "live", "alpha", status="running", b_percent=100)
            bpage.store(con, "alpha", bpage.validate({
                "offers": [{"id": "small", "label": "小份", "amount_cents": 990, "unlock": "alpha"},
                           {"id": "other", "label": "另一套", "amount_cents": 4990, "unlock": "beta"},
                           {"id": "twin", "label": "同价", "amount_cents": 990, "unlock": "alpha"},
                           {"id": "a-price", "label": "原价", "amount_cents": 1200, "unlock": "alpha"}]}, {"alpha", "beta"}, {}))
        self.assertEqual(self.bootstrap()["variant"], "b")

    def buy(self, offer_id):
        response = self.post("/api/orders", {"collection_id": "alpha", "offer_id": offer_id})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_cashier_link_charges_the_button_amount_and_notify_unlocks_its_collection(self):
        order = self.buy("other")
        self.assertEqual(order["status"], "pending")
        query = dict(parse_qsl(urlsplit(order["pay_url"]).query))
        self.assertEqual(query["money"], "49.90")
        self.assertEqual(self.notify(self.notification(order)).text, "success")
        returned = self.client.get("/api/bootstrap", params={"order_reference": order["reference"]}).json()
        self.assertEqual((returned["collection"]["id"], returned["access"]["unlocked"]), ("beta", True))
        self.assertFalse(self.bootstrap()["access"]["unlocked"])   # alpha itself was not bought

    def test_tapping_the_same_button_reuses_the_open_order_and_another_button_does_not(self):
        first = self.buy("small")
        self.assertEqual(self.buy("small")["id"], first["id"])
        # Each button keeps its own order even at the same amount and collection,
        # so the report credits the button actually tapped.
        twin = self.buy("twin")
        self.assertNotEqual(twin["id"], first["id"])
        a_price = self.buy("a-price")
        a_page = self.post("/api/orders", {"collection_id": "alpha"}).json()   # page A at the same 12.00
        self.assertNotEqual(a_page["id"], a_price["id"])

    def test_notify_for_page_a_price_on_a_button_order_is_rejected(self):
        order = self.buy("small")
        self.assertEqual(self.notify(self.notification(order, money="12.00")).status_code, 400)
        self.assertFalse(self.bootstrap()["access"]["unlocked"])
