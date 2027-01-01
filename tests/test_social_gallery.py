"""Pictures the admin posts without an uploader: free for everyone, and shown without a name."""
from app.access import now
from test_social_feed import FeedHarness, FeedTests, photo  # noqa: F401
from test_social_words import SOCIAL

del FeedTests


class GalleryTests(FeedHarness):
    def loose(self, data=None):
        answer = self.client.post(SOCIAL + "/pictures", content=data or photo(), headers={"X-CSRF-Token": self.csrf, "Content-Type": "image/png", "Origin": self.settings.app_url})
        return self.ok(answer)["id"]

    def publish(self, *pictures, text="蓝色没有尽头", publish_at=None):
        return self.portal("POST", "/gallery", {"text": text, "pictures": list(pictures), "publish_at": publish_at})

    def first(self):
        return self.feed()["posts"][0]

    def test_it_is_in_the_feed_without_an_uploader_and_everyone_sees_every_picture(self):
        self.ok(self.publish(self.loose(), self.loose()))
        post = self.first()
        self.assertEqual((post["creator"], post["text"], post["locked"], len(post["pictures"])), (None, "蓝色没有尽头", 0, 2))
        self.assertEqual(self.other_client().get(post["pictures"][0]["src"]).status_code, 200)
        self.assertEqual(self.ok(self.other_client().get(f"/api/social/posts/-/{post['id']}"))["id"], post["id"])

    def test_it_takes_its_place_by_time_among_the_uploaders(self):
        self.add(id="older", publish_at=now() - 300, items=[{"media": self.picture()}])
        self.ok(self.publish(self.loose()))
        self.add(id="newer", publish_at=now() + 0, items=[{"media": self.picture()}])
        self.assertEqual([creator for creator, _ in self.ids()[:3]].count(None), 1)
        self.assertEqual(self.ids()[2], ("alpha-collection", "older"))

    def test_it_can_wait_for_a_time(self):
        self.ok(self.publish(self.loose(), publish_at=now() + 86400))
        self.assertNotIn(None, [creator for creator, _ in self.ids()])
        self.days = 2
        self.assertIn(None, [creator for creator, _ in self.ids()])

    def test_it_can_be_changed_and_deleted(self):
        self.ok(self.publish(self.loose()))
        listed = self.ok(self.portal("GET", "/gallery"))["posts"][0]
        self.ok(self.portal("PUT", f"/gallery/{listed['id']}", {"text": "换一句", "pictures": listed["pictures"], "publish_at": listed["publish_at"]}))
        self.assertEqual(self.first()["text"], "换一句")
        self.ok(self.portal("DELETE", f"/gallery/{listed['id']}"))
        self.assertNotIn(None, [creator for creator, _ in self.ids()])
        self.assertEqual(self.portal("DELETE", f"/gallery/{listed['id']}").status_code, 404)

    def test_what_is_refused(self):
        paid = self.picture("private")
        for pictures in ((), ("0" * 32,), (paid,)):
            with self.subTest(pictures=pictures):
                self.assertEqual(self.publish(*pictures).status_code, 422)
        self.assertEqual(self.client.post(SOCIAL + "/pictures", content=b"<svg/>", headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}).status_code, 415)

    def test_only_the_admin_can(self):
        stranger = self.other_client()
        self.assertEqual(stranger.get(SOCIAL + "/gallery").status_code, 401)
        self.assertEqual(stranger.post(SOCIAL + "/gallery", json={"text": "", "pictures": ["x"], "publish_at": None}).status_code, 401)
        self.assertEqual(stranger.post(SOCIAL + "/pictures", content=photo()).status_code, 401)
