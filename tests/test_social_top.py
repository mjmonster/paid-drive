"""动态: the uploaders the admin put on top, their latest posts before everyone else's."""
from app.access import now
from test_page_admin import ADMIN
from test_social_feed import FeedHarness

A, B = "alpha-collection", "beta-collection"


class TopTests(FeedHarness):
    def setUp(self):
        super().setUp()
        self.start = now()   # one clock for all posts, or two could land in the wrong second
        self.photo_of = {slug: self.picture(slug=slug) for slug in (A, B)}

    def post(self, slug, post_id, ago, **more):
        self.add(slug, **{"id": post_id, "publish_at": self.start - ago, "items": [{"media": self.photo_of[slug]}], **more})

    def top(self, *ids, posts=3):
        return self.portal("PUT", "/top", {"creators": list(ids), "posts": posts})

    def test_nobody_is_on_top_until_the_admin_says_so(self):
        answer = self.ok(self.portal("GET"))
        self.assertEqual(answer["top"], {"creators": [], "posts": 3})
        self.assertLessEqual({"alpha", "beta"}, {her["id"] for her in answer["uploaders"]})

    def test_the_latest_posts_of_the_chosen_come_first_and_the_rest_keep_their_order(self):
        for slug, post_id, ago in ((B, "b1", 400), (B, "b2", 300), (B, "b3", 200), (A, "a1", 100)):
            self.post(slug, post_id, ago)
        self.assertEqual(self.ok(self.top("beta", posts=2))["top"], {"creators": ["beta"], "posts": 2})
        self.assertEqual(self.ids()[:4], [(B, "b3"), (B, "b2"), (A, "a1"), (B, "b1")])
        self.ok(self.top())
        self.assertEqual(self.ids()[:2], [(A, "a1"), (B, "b3")])

    def test_several_chosen_are_mixed_newest_first(self):
        for slug, post_id, ago in ((B, "b1", 400), (A, "a1", 300), (B, "b2", 200)):
            self.post(slug, post_id, ago)
        self.ok(self.top("alpha", "beta", posts=1))
        self.assertEqual(self.ids()[:3], [(B, "b2"), (A, "a1"), (B, "b1")])

    def test_a_post_with_nothing_to_see_does_not_take_a_place_on_top(self):
        self.post(B, "seen", 300)
        self.post(B, "all-locked", 200, locked=True, items=[{"media": self.picture("private", slug=B)}])
        self.post(A, "a1", 100)
        self.ok(self.top("beta", posts=1))
        self.assertEqual(self.ids()[:2], [(B, "seen"), (A, "a1")])

    def test_page_by_page_everything_comes_once(self):
        for number in range(15):
            self.post(B, f"b{number}", 5000 + number)
            self.post(A, f"a{number}", 1000 + number)
        self.ok(self.top("beta", posts=10))
        first = self.feed()
        seen = [(p["creator"]["slug"], p["id"]) for p in first["posts"]] + self.ids(after=first["next"])
        self.assertEqual(seen[:11], [(B, f"b{n}") for n in range(10)] + [(A, "a0")])
        self.assertEqual(len(seen), len(set(seen)))
        self.assertTrue({(A, f"a{n}") for n in range(15)} | {(B, f"b{n}") for n in range(15)} <= set(seen))

    def test_nothing_is_lost_when_the_last_post_seen_is_deleted(self):
        for number in range(25):
            self.post(A, f"a{number}", 1000 + number)
        self.post(B, "old", 9000)
        self.ok(self.top("beta", posts=1))
        first = self.feed()
        last = first["posts"][-1]["id"]
        self.edit(A, lambda content: content.update(posts=[p for p in content["posts"] if p["id"] != last]))
        rest = self.ids(after=first["next"])
        self.assertEqual(rest[0], (A, "a19"))
        self.assertNotIn((B, "old"), rest)

    def test_a_removed_uploader_is_not_on_top_any_more(self):
        self.post(B, "b1", 200)
        self.ok(self.top("beta"))
        self.ok(self.client.patch(ADMIN + "/api/creators/beta", json={"status": "removed"}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))
        self.assertNotIn(B, [slug for slug, _ in self.ids()])
        self.assertEqual(self.ok(self.portal("GET"))["top"]["creators"], [])

    def test_what_cannot_be_is_refused(self):
        self.assertEqual(self.top("nobody").status_code, 422)
        self.assertEqual(self.top("beta", posts=0).status_code, 422)
        self.assertEqual(self.top("beta", posts=11).status_code, 422)
        self.assertEqual(self.other_client().put(ADMIN + "/api/social/top", json={"creators": [], "posts": 3}).status_code, 401)
