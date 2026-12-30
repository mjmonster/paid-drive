"""Subscriptions and accounts where the admin looks: the orders, the statistics, the number on the page, the chat's funnel."""
import unittest

from test_daily_replies import BOTH, DailyHarness
from test_page_admin import ADMIN
from test_subscribing_pages import PageBTests, SwitchHarness

page_b, PLANS, OLD = PageBTests.page_b, PageBTests.PLANS, PageBTests.OLD
del PageBTests


class ReportHarness(SwitchHarness):
    def portal(self, method, path, body=None):
        return self.ok(self.client.request(method, ADMIN + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))

    def orders(self, **filters):
        return self.portal("POST", "/api/orders/search", filters)

    def subscribe(self, phone, plan, slug="alpha-collection"):
        return self.ask(phone, "POST", "", {"plan_id": plan, "slug": slug})

    def visit(self, phone, page="alpha"):
        self.post("/api/stats/event", {"collection_id": page, "kind": "view", "src": "douyin"}, phone.web)


class OrderListTests(ReportHarness):
    def test_a_subscription_is_an_order_like_the_others(self):
        phone = self.subscriber()
        paid = self.ok(self.subscribe(phone, self.plan(creator_id=None, name="全站会员")))
        found = self.orders()
        order, = found["orders"]
        self.assertEqual((order["reference"], order["feature"], order["plan"], order["creator"]["id"], order["username"], order["status"]),
                         (paid["reference"], "subscription", "全站会员", "alpha", "小明", "paid"))
        self.assertEqual((found["total"], found["paid_cents"]), (1, 1990))
        detail = self.portal("GET", "/api/orders/" + paid["reference"])
        self.assertEqual((detail["term"]["for_all"], detail["term"]["expires_at"] - detail["term"]["starts_at"]), (True, 30 * 86400))
        self.assertIsNotNone(detail["customer"]["ip"])

    def test_it_is_found_by_its_kind_the_page_and_the_name_of_the_account(self):
        phone = self.subscriber(name="Xiaoming")
        self.ok(self.subscribe(phone, self.plan()))
        self.ok(self.order("wechat", client=self.subscriber(name="other").web))
        for filters, found in (({"feature": "subscription"}, 1), ({"feature": "wechat"}, 1), ({"q": "xiaom"}, 1), ({"creator_id": "alpha"}, 2), ({"creator_id": "beta"}, 0)):
            with self.subTest(filters):
                self.assertEqual(self.orders(**filters)["total"], found)

    def test_the_orders_of_one_account_belong_together_on_every_phone(self):
        phone, other = self.subscriber(), self.phone()
        first = self.ok(self.subscribe(phone, self.plan()))
        self.ok(other.login())
        second = self.ok(self.order("wechat", client=other.web))
        self.assertEqual([o["reference"] for o in self.portal("GET", "/api/orders/" + first["reference"])["others"]], [second["reference"]])

    def test_a_purchase_from_before_the_account_shows_whose_it_is_now(self):
        self.open_registration(False)
        phone = self.phone()
        self.ok(self.order("wechat", client=phone.web))
        self.assertIsNone(self.orders()["orders"][0]["username"])
        self.open_registration()
        self.ok(phone.register())
        self.assertEqual(self.orders()["orders"][0]["username"], "小明")

    def test_an_ended_subscription_says_so(self):
        phone = self.subscriber()
        order = self.ok(self.subscribe(phone, self.plan()))
        self.ok(self.admin("PUT", f"/orders/{order['id']}/revoked", {"on": True}))
        self.assertTrue(self.orders()["orders"][0]["revoked"])


class StatisticsTests(ReportHarness):
    def stats(self, page=None):
        return self.portal("GET", "/api/stats?days=7" + (f"&page={page}" if page else ""))

    def test_a_subscription_counts_as_a_sale_on_the_page_where_it_was_bought(self):
        phone = self.phone()
        self.visit(phone)
        self.ok(phone.register())
        self.ok(self.subscribe(phone, self.plan(creator_id=None)))
        for page, sold in (("alpha", 1), ("beta", 0), (None, 1)):
            with self.subTest(page=page):
                totals = self.stats(page)["totals"]
                self.assertEqual((totals["paid"], totals["buyers"], totals["converted"], totals["revenue_cents"], totals["subscription_cents"]), (sold, sold, sold, 1990 * sold, 1990 * sold))
        source, = [s for s in self.stats("alpha")["sources"] if s["source"] == "douyin"]
        self.assertEqual((source["buyers"], source["revenue_cents"]), (1, 1990))

    def test_someone_who_buys_both_is_one_buyer(self):
        phone = self.subscriber()
        self.ok(self.subscribe(phone, self.plan()))
        self.ok(self.order("wechat", client=phone.web))
        totals = self.stats()["totals"]
        self.assertEqual((totals["buyers"], totals["paid"], totals["revenue_cents"], totals["subscription_cents"]), (1, 2, 3190, 1990))

    def test_an_order_not_paid_is_only_an_order(self):
        phone = self.subscriber()
        self.ok(self.subscribe(phone, self.plan()))
        self.execute("UPDATE subscriptions SET status='pending',paid_at=NULL")
        totals = self.stats()["totals"]
        self.assertEqual((totals["orders"], totals["paid"], totals["revenue_cents"]), (1, 0, 0))

    def test_the_test_of_page_b_counts_subscriptions(self):
        plan = self.subscribing()
        page_b(self, PLANS, OLD)
        phone = self.phone()
        self.view(phone.web)
        self.visit(phone)
        self.ok(phone.register())
        self.ok(self.subscribe(phone, plan))
        report = self.portal("GET", "/api/ab/stats?slug=alpha-collection&days=7")
        self.assertEqual((report["variants"]["b"]["buyers"], report["variants"]["b"]["revenue_cents"], report["variants"]["a"]["buyers"]), (1, 1990, 0))

    def test_subscribers_are_among_those_who_unlocked(self):
        count = lambda page="alpha": self.bootstrap(self.other_client(), page)["page"]["payer_count"]
        both = self.subscriber()
        self.ok(self.subscribe(both, self.plan()))
        self.ok(self.order("wechat", client=both.web))
        self.assertEqual((count(), count("beta")), (1, 0))
        self.ok(self.subscribe(self.subscriber(name="all"), self.plan(creator_id=None)))
        self.assertEqual((count(), count("beta")), (2, 1))
        self.ok(self.subscribe(self.subscriber(name="chat"), self.plan(features=["companion"], daily_replies=5)))
        self.assertEqual(count(), 2)      # that one opens no posts


class FunnelTests(DailyHarness):
    def test_subscribing_is_the_step_that_unlocking_was(self):
        customer = self.subscriber()
        fan = customer.enter()["fan"]["id"]
        plan = self.plan(**BOTH)
        self.assertEqual(customer.ask("POST", f"/fans/{fan}/events", {"kind": "wanted"}).status_code, 204)
        self.ok(self.ask(customer.account, "POST", "", {"plan_id": plan, "slug": "alpha-collection"}))
        report = self.call("GET", "/api/companion/stats?audience=customer&days=7&slug=alpha-collection").json()
        steps = {s["id"]: s["people"] for s in report["steps"]}
        self.assertEqual((steps["wanted"], steps["unlocked"]), (1, 1))

    def test_a_plan_without_the_chat_is_no_step_of_the_chat(self):
        customer = self.subscriber()
        customer.enter()
        self.ok(self.ask(customer.account, "POST", "", {"plan_id": self.plan(), "slug": "alpha-collection"}))
        report = self.call("GET", "/api/companion/stats?audience=customer&days=7&slug=alpha-collection").json()
        self.assertEqual({s["id"]: s["people"] for s in report["steps"]}["unlocked"], 0)


del SwitchHarness, DailyHarness

if __name__ == "__main__":
    unittest.main()
