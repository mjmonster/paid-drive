"""Our own page statistics: a daily funnel per account page, seen only in the admin portal.

Run with ``python -m unittest discover -s tests -v`` from the project root.
"""
from test_page_admin import ADMIN, AdminHarness


class StatsHarness(AdminHarness):
    def event(self, kind, collection_id="alpha", client=None):
        response = self.post("/api/stats/event", {"collection_id": collection_id, "kind": kind}, client)
        self.assertEqual(response.status_code, 204, response.text)

    def report(self, days=7, **params):
        if ADMIN not in str(self.client.cookies.jar):
            self.login()
        response = self.client.get(ADMIN + "/api/stats", params={"days": days, **params})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class PageStatsTests(StatsHarness):
    def test_funnel_counts_views_unique_visitors_pay_taps_and_real_orders_per_page(self):
        visitor_a, visitor_b = self.other_client(), self.other_client()
        for _ in range(3):
            self.event("view", client=visitor_a)          # one browser reloading: 3 views, 1 visitor
        self.event("pay_tap", client=visitor_a)
        self.event("pay_tap", client=visitor_a)            # tapping twice is still one visitor who tapped
        self.event("view", client=visitor_b)
        self.event("view", collection_id="beta", client=visitor_b)
        self.buy_demo(client=visitor_a)                    # 12.00 on alpha

        alpha, beta, everyone = (self.report(**p)["totals"] for p in ({"page": "alpha"}, {"page": "beta"}, {}))
        self.assertEqual((alpha["views"], alpha["visitors"], alpha["tapped"]), (4, 2, 1))
        self.assertEqual((alpha["orders"], alpha["paid"], alpha["buyers"], alpha["revenue_cents"]), (1, 1, 1, 1200))
        self.assertEqual((beta["views"], beta["visitors"], beta["paid"]), (1, 1, 0))
        self.assertEqual((everyone["views"], everyone["revenue_cents"]), (5, 1200))
        self.assertEqual(everyone["visitors"], 2)          # one browser on two pages is one visitor
        days = self.report(page="alpha")["days"]
        self.assertEqual((len(days), days[-1]["views"]), (7, 4))   # today is last

    def test_conversion_is_the_share_of_visitors_who_bought(self):
        fan, looker, unseen = (self.other_client() for _ in range(3))
        for client in (fan, looker):
            self.event("view", client=client)
            self.event("view", collection_id="beta", client=client)
        self.buy_demo("alpha", client=fan)
        self.buy_demo("beta", client=fan)                  # two orders, one buyer
        self.buy_demo("alpha", client=unseen)              # its visit was never reported (blocked script)
        totals = self.report()["totals"]
        self.assertEqual((totals["visitors"], totals["paid"], totals["buyers"]), (2, 3, 2))
        self.assertEqual(totals["conversion"], 0.5)

    def test_without_visitors_there_is_no_conversion(self):
        self.assertIsNone(self.report()["totals"]["conversion"])

    def test_the_report_names_the_pages_and_refuses_an_unknown_one(self):
        self.assertEqual([p["id"] for p in self.report()["pages"]], ["alpha", "beta"])
        self.assertEqual(self.client.get(ADMIN + "/api/stats", params={"page": "nope"}).status_code, 404)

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
        with self.app.state.db.transaction() as con:
            stats.record(con, "live", "alpha", "s1", "view", midnight - 1)
            stats.record(con, "live", "alpha", "s1", "view", midnight)
            stats.record(con, "demo", "alpha", "s1", "view", midnight)
        with self.app.state.db.connection() as con:
            live = stats.report(con, "live", days=2, timestamp=midnight + 3600)
            demo = stats.report(con, "demo", days=2, timestamp=midnight + 3600)
        self.assertEqual([d["day"] for d in live["days"]], ["2025-12-08", "2025-12-09"])
        self.assertEqual([d["views"] for d in live["days"]], [1, 1])
        self.assertEqual([d["visitors"] for d in live["days"]], [1, 1])
        self.assertEqual(live["totals"]["visitors"], 1)  # back on a second day: still one visitor
        self.assertEqual(demo["totals"]["views"], 1)

    def test_a_visitor_is_new_only_on_the_first_day_ever(self):
        from app import stats
        noon, day = 1765252800, 86400
        with self.app.state.db.transaction() as con:
            stats.record(con, "live", "alpha", "old", "view", noon - 30 * day)
            for when in (noon - day, noon):
                stats.record(con, "live", "alpha", "old", "view", when)
                stats.record(con, "live", "alpha", "recent", "view", when)
            stats.record(con, "live", "beta", "recent", "view", noon)
        with self.app.state.db.connection() as con:
            everyone = stats.report(con, "live", days=2, timestamp=noon)
            beta = stats.report(con, "live", days=2, collection_id="beta", timestamp=noon)
        self.assertEqual((everyone["totals"]["visitors"], everyone["totals"]["new_visitors"]), (2, 1))
        self.assertEqual([d["new_visitors"] for d in everyone["days"]], [1, 0])
        self.assertEqual(beta["totals"]["new_visitors"], 1)   # new to that page


class TrafficSourceTests(StatsHarness):
    """Where a browser came from the first time: a tagged link (?src=), the site that linked here, or the app it opened in."""
    WECHAT = "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 MicroMessenger/8.0.50"

    def arrive(self, client=None, agent="Mozilla/5.0 Safari/605", kind="view", collection_id="alpha", **came_from):
        client = client or self.other_client()
        client.headers["User-Agent"] = agent
        response = self.post("/api/stats/event", {"collection_id": collection_id, "kind": kind, **came_from}, client)
        self.assertEqual(response.status_code, 204, response.text)
        return client

    def sources(self, **params):
        return {s["source"]: s for s in self.report(**params)["sources"]}

    def test_each_visitor_belongs_to_one_channel(self):
        self.arrive(src="douyin")
        self.arrive(src="DouYin", referrer="www.baidu.com", agent=self.WECHAT)   # the link's own tag wins
        self.arrive(referrer="www.douyin.com")
        self.arrive(referrer="m.baidu.com", agent=self.WECHAT)                     # then the linking site
        self.arrive(agent=self.WECHAT)                                             # then the app it opened in
        self.arrive(referrer="blog.example.org")
        self.arrive(src="群公告-1")
        self.arrive()
        found = {name: s["visitors"] for name, s in self.sources().items()}
        self.assertEqual(found, {"douyin": 3, "baidu": 1, "wechat": 1, "blog.example.org": 1, "群公告-1": 1, "direct": 1})
        self.assertEqual(self.sources()["douyin"]["label"], "抖音")
        self.assertEqual(next(iter(self.sources())), "douyin")   # most visitors first

    def test_the_first_source_is_kept_when_the_visitor_comes_back(self):
        visitor = self.arrive(src="douyin")
        self.arrive(visitor, src="weibo")
        self.arrive(visitor, collection_id="beta")
        self.assertEqual(set(self.sources()), {"douyin"})
        self.assertEqual(set(self.sources(page="beta")), {"douyin"})   # brought to the site by Douyin, then went on to beta

    def test_sources_say_who_tapped_bought_and_spent(self):
        buyer = self.arrive(src="douyin")
        self.arrive(buyer, kind="pay_tap")
        self.arrive(src="douyin")
        self.arrive(src="weibo")
        self.buy_demo(client=buyer)
        douyin, weibo = self.sources()["douyin"], self.sources()["weibo"]
        self.assertEqual((douyin["visitors"], douyin["new_visitors"], douyin["tapped"], douyin["buyers"], douyin["revenue_cents"], douyin["conversion"]),
                         (2, 2, 1, 1, 1200, 0.5))
        self.assertEqual((weibo["visitors"], weibo["buyers"], weibo["conversion"]), (1, 0, 0))

    def test_sources_add_up_to_the_totals(self):
        for client in (self.arrive(src="douyin"), self.arrive(), self.other_client()):
            self.buy_demo(client=client)   # the last one's visit was never reported
        report = self.report()
        for key in ("visitors", "new_visitors", "tapped", "buyers", "revenue_cents"):
            with self.subTest(key):
                self.assertEqual(sum(s[key] for s in report["sources"]), report["totals"][key])

    def test_visitors_from_before_sources_were_recorded_are_not_credited_to_a_channel(self):
        from app import stats
        with self.app.state.db.transaction() as con:
            stats.record(con, "demo", "alpha", "old", "view", 1765252800)
            stats.record(con, "demo", "alpha", "old", "view", source="douyin")
        self.assertEqual(set(self.sources()), {"unrecorded"})

    def test_junk_in_the_address_is_ignored_and_never_blocks_the_visit(self):
        for junk in ("<script>", "a b", "x" * 200, "", "direct", "unrecorded"):
            self.arrive(src=junk)
        for host in ("not a host", "javascript:alert(1)", "h" * 400):
            self.arrive(referrer=host)
        self.assertEqual({k: s["visitors"] for k, s in self.sources().items()}, {"direct": 9})
