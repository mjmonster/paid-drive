"""The new app in the statistics: its pages count as visits like any other, and its own steps show where people stop."""
from app import social_stats, stats
from app.access import now
from test_page_admin import ADMIN
from test_social_feed import FeedHarness, FeedTests  # noqa: F401

del FeedTests


class UsageHarness(FeedHarness):
    def seen(self, step, web, status=204, **where):
        answer = self.post("/api/social/seen", {"step": step, **where}, web)
        self.assertEqual(answer.status_code, status, answer.text)

    def stats(self, **params):
        return self.ok(self.client.get(ADMIN + "/api/stats", params=params))

    def steps(self, **params):
        return {s["step"]: (s["visitors"], s["times"]) for s in self.stats(**params)["app"]["steps"]}


class VisitTests(UsageHarness):
    def test_the_apps_pages_count_as_visits_to_the_site_and_hers_as_visits_to_her(self):
        phone = self.other_client()
        for step, where in (("posts", {}), ("chat", {}), ("uploader", {"slug": "alpha-collection"})):
            self.seen(step, phone, **where)
        everyone, hers, other = (self.stats(**p)["totals"] for p in ({}, {"page": "alpha"}, {"page": "beta"}))
        self.assertEqual((everyone["visitors"], everyone["views"]), (1, 3))
        self.assertEqual((hers["visitors"], hers["views"]), (1, 1))
        self.assertEqual(other["visitors"], 0)

    def test_a_tap_on_pay_is_counted_but_looking_at_the_plans_is_no_visit(self):
        phone = self.other_client()
        self.seen("uploader", phone, slug="alpha-collection")
        self.seen("plans", phone, slug="alpha-collection")
        self.assertEqual(self.stats()["totals"]["tapped"], 0)
        self.seen("pay", phone, slug="alpha-collection")
        totals = self.stats(page="alpha")["totals"]
        self.assertEqual((totals["tapped"], totals["views"]), (1, 1))

    def test_the_channel_that_brought_someone_is_kept(self):
        self.seen("posts", self.other_client(), src="douyin")
        self.assertEqual([s["label"] for s in self.stats()["sources"]], ["抖音"])

    def test_time_in_use_counts_where_it_was_spent(self):
        phone = self.other_client()
        self.seen("posts", phone)
        self.seen("uploader", phone, slug="alpha-collection")
        for body in ({"seconds": 20}, {"seconds": 5, "slug": "alpha-collection"}):
            self.assertEqual(self.post("/api/social/stay", body, phone).status_code, 204)
        self.assertEqual(self.stats()["totals"]["stay_seconds"], 25)
        self.assertEqual(self.stats(page="alpha")["totals"]["stay_seconds"], 5)

    def test_logging_in_does_not_make_a_second_visitor(self):
        with self.app.state.db.transaction() as con:
            social_stats.record(con, "demo", "before", "posts")
            stats.moved(con, "before", "after")
            social_stats.record(con, "demo", "after", "me")
        self.assertEqual(self.stats()["app"]["visitors"], 1)


class StepTests(UsageHarness):
    def test_each_step_has_its_visitors_and_times(self):
        one, two = self.other_client(), self.other_client()
        for web in (one, one, two):
            self.seen("posts", web)
        self.seen("plans", one, slug="alpha-collection")
        self.assertEqual(self.steps(), {"posts": (2, 3), "post": (0, 0), "uploader": (0, 0), "chat": (0, 0), "talk_offer": (0, 0), "talk_phone": (0, 0), "talk": (0, 0), "me": (0, 0), "plans": (1, 1), "pay": (0, 0)})
        self.assertEqual(self.steps(page="alpha")["posts"], (0, 0))
        self.assertEqual(self.steps(page="alpha")["plans"], (1, 1))

    def test_the_posts_people_open_and_subscribe_from_come_first(self):
        for post_id in ("quiet", "loved"):
            self.add(id=post_id, text="说明 " + post_id, items=[{"media": self.picture()}])
        one, two = self.other_client(), self.other_client()
        self.seen("post", one, slug="alpha-collection", post="quiet")
        for web in (one, two):
            self.seen("post", web, slug="alpha-collection", post="loved")
        self.seen("plans", two, slug="alpha-collection", post="loved")
        self.seen("pay", two, slug="alpha-collection", post="loved")
        posts = self.stats()["app"]["posts"]
        self.assertEqual([(p["text"], p["visitors"], p["plans"], p["pay"]) for p in posts], [("说明 loved", 2, 1, 1), ("说明 quiet", 1, 0, 0)])
        self.assertTrue(posts[0]["by"])

    def test_a_post_of_the_site_and_one_removed_later_are_still_listed(self):
        picture = self.ok(self.client.post(ADMIN + "/api/social/pictures", content=self.png(), headers={"X-CSRF-Token": self.csrf, "Content-Type": "image/png", "Origin": self.settings.app_url}))["id"]
        kept = self.ok(self.client.post(ADMIN + "/api/social/gallery", json={"text": "街景", "pictures": [picture], "publish_at": now() - 5}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))["posts"][0]["id"]
        self.seen("post", self.other_client(), slug="-", post=kept)
        self.assertEqual([(p["by"], p["text"]) for p in self.stats()["app"]["posts"]], [(None, "街景")])
        self.client.delete(ADMIN + "/api/social/gallery/" + kept, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})
        self.assertEqual([(p["by"], p["text"]) for p in self.stats()["app"]["posts"]], [(None, None)])

    @staticmethod
    def png():
        from test_social_feed import photo
        return photo()


class RefusalTests(UsageHarness):
    def test_only_real_steps_uploaders_and_posts_are_counted(self):
        phone = self.other_client()
        for step, where in (("hack", {}), ("uploader", {"slug": "nobody"}), ("post", {"slug": "alpha-collection", "post": "made-up"}), ("post", {"slug": "-", "post": "made-up"}), ("post", {}), ("uploader", {})):
            with self.subTest(step=step, where=where):
                self.seen(step, phone, 422, **where)
        self.assertEqual(self.stats()["app"]["visitors"], 0)

    def test_nothing_is_counted_while_the_app_is_closed(self):
        self.stage("off")
        self.seen("posts", self.other_client(), 404)
        self.assertEqual(self.post("/api/social/stay", {"seconds": 5}, self.other_client()).status_code, 404)
