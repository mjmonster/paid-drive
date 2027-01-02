"""The uploaders in 聊天, an uploader's own page, and the background she may change herself."""
from app.access import now
from test_page_admin import ADMIN
from test_social_feed import FeedHarness, FeedTests, photo  # noqa: F401
from test_social_words import SOCIAL

del FeedTests


class UploaderHarness(FeedHarness):
    def slugs(self, web=None):
        shown = self.ok((web or self.other_client()).get("/api/social/uploaders"))
        return {group: [u["slug"] for u in shown[group]] for group in ("subscribed", "more")}

    def uploader(self, slug="alpha-collection", web=None):
        return self.ok((web or self.other_client()).get("/api/social/uploaders/" + slug))

    def invited(self, creator_id="alpha", name="taotao"):
        """An account that looks after this page."""
        raw = self.ok(self.client.post(ADMIN + "/api/accounts/invites", json={"creator_id": creator_id}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))["url"].split("invite=")[1]
        phone = self.phone()
        self.ok(phone.register(name, invite=raw))
        return phone

    def send_background(self, phone, data=None, slug="alpha-collection"):
        return phone.web.post(f"/api/social/uploaders/{slug}/background", content=data or photo(900, 600),
                              headers={"X-CSRF-Token": phone.state()["csrf_token"], "Content-Type": "image/png", "Origin": self.settings.app_url})

    def decide(self, ok, creator_id="alpha"):
        return self.portal("PUT", f"/backgrounds/{creator_id}", {"ok": ok})


class RenamedTests(UploaderHarness):
    """Links that were shared before her address changed keep working, as /c/ links do."""
    def setUp(self):
        super().setUp()
        self.ok(self.edit_address("taotao"))

    def edit_address(self, slug):
        return self.client.patch(ADMIN + "/api/creators/alpha", json={"slug": slug},
                               headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def test_her_page_opens_under_the_old_address_and_says_the_new_one(self):
        self.assertEqual(self.uploader("alpha-collection")["slug"], "taotao")
        self.assertEqual(self.uploader("taotao")["slug"], "taotao")

    def test_a_shared_post_opens_too(self):
        post = self.ok(self.other_client().get("/api/social/posts/alpha-collection/p-free"))
        self.assertEqual((post["id"], post["creator"]["slug"]), ("p-free", "taotao"))

    def test_an_old_address_of_someone_who_is_not_shown_stays_closed(self):
        self.execute("UPDATE creators SET status='removed' WHERE id='alpha'")
        for path in ("/api/social/uploaders/alpha-collection", "/api/social/posts/alpha-collection/p-free"):
            self.assertEqual(self.other_client().get(path).status_code, 404)


class ListTests(UploaderHarness):
    def test_subscribed_uploaders_come_first_and_the_rest_is_more(self):
        self.assertEqual(self.slugs(), {"subscribed": [], "more": ["alpha-collection", "beta-collection"]})
        phone = self.subscriber(self.plan(creator_id="beta"))
        self.assertEqual(self.slugs(phone.web), {"subscribed": ["beta-collection"], "more": ["alpha-collection"]})

    def test_a_plan_for_everyone_counts_for_everyone(self):
        phone = self.subscriber(self.plan(creator_id=None))
        self.assertEqual(self.slugs(phone.web)["more"], [])

    def test_when_it_ends_she_is_in_more_again(self):
        phone = self.subscriber(self.plan(days=30))
        self.days = 31
        self.ok(phone.login())
        self.assertEqual(self.slugs(phone.web)["subscribed"], [])

    def test_someone_who_bought_her_posts_for_good_keeps_her_on_top(self):
        self.open_registration(False)   # bought before there were accounts
        buyer = self.other_client()
        self.ok(self.order("content", client=buyer))
        self.assertEqual(self.slugs(buyer)["subscribed"], ["alpha-collection"])


class PageTests(UploaderHarness):
    def test_her_name_signature_and_latest_pictures(self):
        def about(content):
            content["profile"].update(name="桃桃汽水", bio="笑起来会<b>冒泡</b>", tags=["#二次元"])
        self.edit("alpha-collection", about)
        self.add(id="p1", items=[{"media": self.picture()}])
        her = self.uploader()
        self.assertEqual((her["name"], her["signature"], her["tags"]), ("桃桃汽水", "笑起来会冒泡", ["#二次元"]))
        self.assertTrue(0 < len(her["pictures"]) <= 4)

    def test_what_someone_has_of_her(self):
        self.assertIsNone(self.uploader()["plan"])
        phone = self.subscriber(self.plan(days=30, name="内容会员"))
        plan = self.uploader(web=phone.web)["plan"]
        self.assertEqual((plan["name"], plan["days_left"]), ("内容会员", 30))

    def test_how_her_posts_are_sold(self):
        self.assertEqual(self.uploader()["sells"], "once")
        self.plan()
        self.ok(self.admin("PUT", "/pages/alpha", {"on": True}))
        self.assertEqual(self.uploader()["sells"], "plans")

    def test_wechat_is_offered_until_someone_has_it(self):
        self.assertEqual(self.uploader()["wechat"], "sale")
        phone = self.subscriber(self.plan(features=["posts", "wechat"]))
        self.assertEqual(self.uploader(web=phone.web)["wechat"], "open")

    def test_someone_who_is_not_public_has_no_page(self):
        self.assertEqual(self.other_client().get("/api/social/uploaders/nobody").status_code, 404)
        self.ok(self.client.patch(ADMIN + "/api/creators/alpha", json={"status": "removed"}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))
        self.assertEqual(self.other_client().get("/api/social/uploaders/alpha-collection").status_code, 404)


class BackgroundTests(UploaderHarness):
    def test_without_one_of_her_own_it_is_the_cover_of_her_page(self):
        cover = self.picture()
        self.edit("alpha-collection", lambda content: content["cover"].update(image=cover))
        self.assertEqual(self.uploader()["background"], f"/page-media/{cover}")

    def test_hers_is_shown_to_others_only_after_the_admin_agreed(self):
        her = self.invited()
        self.assertTrue(self.uploader(web=her.web)["mine"])
        before = self.uploader()["background"]
        self.ok(self.send_background(her))
        self.assertEqual(self.uploader()["background"], before)
        self.assertTrue(self.uploader(web=her.web)["waiting"])
        self.assertNotIn("waiting", self.uploader())
        waiting = self.ok(self.portal("GET"))["backgrounds"]
        self.assertEqual([w["creator_id"] for w in waiting], ["alpha"])
        self.assertEqual(self.client.get(ADMIN + "/api/page-media/" + waiting[0]["picture"]).status_code, 200)
        self.assertEqual(self.other_client().get("/page-media/" + waiting[0]["picture"]).status_code, 403)
        self.ok(self.decide(True))
        after = self.uploader()["background"]
        self.assertNotEqual(after, before)
        self.assertEqual(self.other_client().get(after).status_code, 200)
        self.assertEqual(self.uploader(web=her.web)["waiting"], False)

    def test_a_refused_one_leaves_the_old_one(self):
        her = self.invited()
        self.ok(self.send_background(her))
        self.ok(self.decide(True))
        kept = self.uploader()["background"]
        self.ok(self.send_background(her, photo(800, 500)))
        self.ok(self.decide(False))
        self.assertEqual(self.uploader()["background"], kept)
        self.assertEqual(self.ok(self.portal("GET"))["backgrounds"], [])

    def test_nobody_else_can_change_it(self):
        her, other, stranger = self.invited(), self.invited("beta", "xiaolu"), self.phone()
        self.assertEqual(self.send_background(other).status_code, 403)
        self.assertEqual(self.send_background(stranger).status_code, 401)
        self.assertEqual(her.web.post("/api/social/uploaders/alpha-collection/background", content=photo()).status_code, 403)
        self.assertEqual(self.other_client().put(SOCIAL + "/backgrounds/alpha", json={"ok": True}).status_code, 401)

    def test_only_pictures(self):
        self.assertEqual(self.send_background(self.invited(), b"<svg/>").status_code, 415)
        self.assertEqual(self.decide(True).status_code, 404)   # nothing waits


class MineTests(UploaderHarness):
    def test_what_i_subscribe_to_the_one_ending_first_on_top(self):
        phone = self.subscriber(self.plan(days=30, name="长的"), self.plan(creator_id="beta", days=5, name="短的"))
        mine = self.ok(phone.web.get("/api/social/me"))
        self.assertEqual([(s["name"], s["days_left"], s["creator"]["slug"]) for s in mine["subscriptions"]],
                         [("短的", 5, "beta-collection"), ("长的", 30, "alpha-collection")])

    def test_a_plan_for_everyone_names_nobody(self):
        phone = self.subscriber(self.plan(creator_id=None))
        self.assertIsNone(self.ok(phone.web.get("/api/social/me"))["subscriptions"][0]["creator"])

    def test_an_uploader_finds_her_own_page(self):
        self.assertEqual([p["slug"] for p in self.ok(self.invited().web.get("/api/social/me"))["pages"]], ["alpha-collection"])
