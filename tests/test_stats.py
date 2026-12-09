"""Our own page statistics: a daily funnel per account page, seen only in the admin portal.

Run with ``python -m unittest discover -s tests -v`` from the project root.
"""
from test_page_admin import ADMIN, AdminHarness


class PageStatsTests(AdminHarness):
    def event(self, kind, collection_id="alpha", client=None):
        response = self.post("/api/stats/event", {"collection_id": collection_id, "kind": kind}, client)
        self.assertEqual(response.status_code, 204, response.text)

    def report(self, days=7):
        response = self.client.get(ADMIN + "/api/stats", params={"days": days})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_funnel_counts_views_unique_visitors_pay_taps_and_real_orders_per_page(self):
        visitor_a, visitor_b = self.other_client(), self.other_client()
        for _ in range(3):
            self.event("view", client=visitor_a)          # one browser reloading: 3 views, 1 visitor
        self.event("pay_tap", client=visitor_a)
        self.event("pay_tap", client=visitor_a)            # tapping twice is still one visitor who tapped
        self.event("view", client=visitor_b)
        self.event("view", collection_id="beta", client=visitor_b)
        self.buy_demo(client=visitor_a)                    # 12.00 on alpha

        self.login()
        stats = self.report()
        by_page = {page["collection_id"]: page for page in stats["pages"]}
        alpha, beta = by_page["alpha"]["totals"], by_page["beta"]["totals"]
        self.assertEqual((alpha["views"], alpha["visitors"], alpha["tapped"]), (4, 2, 1))
        self.assertEqual((alpha["orders"], alpha["paid"], alpha["revenue_cents"]), (1, 1, 1200))
        self.assertEqual((beta["views"], beta["visitors"], beta["paid"]), (1, 1, 0))
        self.assertEqual(stats["total"]["views"], 5)
        self.assertEqual(stats["total"]["visitors"], 3)    # per page: the same browser on two pages counts on each
        self.assertEqual(stats["total"]["revenue_cents"], 1200)
        self.assertEqual(len(by_page["alpha"]["days"]), 7)
        self.assertEqual(by_page["alpha"]["days"][-1]["views"], 4)   # today is last

    def test_report_needs_an_admin_and_events_need_the_page_session(self):
        self.assertEqual(self.client.get(ADMIN + "/api/stats").status_code, 401)
        no_csrf = self.client.post("/api/stats/event", json={"collection_id": "alpha", "kind": "view"},
                                   headers={"Origin": self.settings.app_url})
        self.assertEqual(no_csrf.status_code, 403)
        for body in ({"collection_id": "nope", "kind": "view"}, {"collection_id": "alpha", "kind": "hack"}):
            with self.subTest(body=body):
                self.assertEqual(self.post("/api/stats/event", body).status_code, 422)


class StatsDayTests(AdminHarness):
    """Days follow China time, and demo traffic never mixes with live."""

    def test_midnight_in_china_splits_days_and_modes_stay_apart(self):
        from app import stats
        midnight = 1765209600          # 2025-12-09 00:00 in China (UTC+8)
        alpha = [c for c in self.app.state.catalog.all_current() if c["id"] == "alpha"]
        with self.app.state.db.transaction() as con:
            stats.record(con, "live", "alpha", "s1", "view", midnight - 1)
            stats.record(con, "live", "alpha", "s1", "view", midnight)
            stats.record(con, "demo", "alpha", "s1", "view", midnight)
        with self.app.state.db.connection() as con:
            live = stats.report(con, "live", alpha, days=2, timestamp=midnight + 3600)
            demo = stats.report(con, "demo", alpha, days=2, timestamp=midnight + 3600)
        self.assertEqual(live["days"], ["2025-12-08", "2025-12-09"])
        self.assertEqual([d["views"] for d in live["pages"][0]["days"]], [1, 1])
        self.assertEqual(live["total"]["visitors"], 2)   # the same browser on two days counts on each day
        self.assertEqual(demo["total"]["views"], 1)
