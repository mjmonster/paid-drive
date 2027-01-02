"""Publishing pictures in 「新版」, always for an uploader, and the older posts without one: free for everyone, and shown without a name."""
from app.access import now
from test_social_feed import FeedHarness, FeedTests, photo  # noqa: F401
from test_social_words import SOCIAL

del FeedTests


class GalleryTests(FeedHarness):
    def first(self):
        return self.feed()["posts"][0]

    def test_it_is_in_the_feed_without_an_uploader_and_everyone_sees_every_picture(self):
        self.leftover(self.loose(), self.loose(), text="蓝色没有尽头")
        post = self.first()
        self.assertEqual((post["creator"], post["text"], post["locked"], len(post["pictures"])), (None, "蓝色没有尽头", 0, 2))
        self.assertEqual(self.other_client().get(post["pictures"][0]["src"]).status_code, 200)
        self.assertEqual(self.ok(self.other_client().get(f"/api/social/posts/-/{post['id']}"))["id"], post["id"])

    def test_it_takes_its_place_by_time_among_the_uploaders(self):
        self.add(id="older", publish_at=now() - 300, items=[{"media": self.picture()}])
        self.leftover()
        self.add(id="newer", publish_at=now() + 0, items=[{"media": self.picture()}])
        self.assertEqual([creator for creator, _ in self.ids()[:3]].count(None), 1)
        self.assertEqual(self.ids()[2], ("alpha-collection", "older"))

    def test_it_can_wait_for_a_time(self):
        self.leftover(publish_at=now() + 86400)
        self.assertNotIn(None, [creator for creator, _ in self.ids()])
        self.days = 2
        self.assertIn(None, [creator for creator, _ in self.ids()])

    def test_it_can_be_changed_and_deleted(self):
        self.leftover()
        listed = self.ok(self.portal("GET", "/gallery"))["posts"][0]
        self.ok(self.portal("PUT", f"/gallery/{listed['id']}", {"text": "换一句", "pictures": listed["pictures"], "publish_at": listed["publish_at"]}))
        self.assertEqual(self.first()["text"], "换一句")
        self.ok(self.portal("DELETE", f"/gallery/{listed['id']}"))
        self.assertNotIn(None, [creator for creator, _ in self.ids()])
        self.assertEqual(self.portal("DELETE", f"/gallery/{listed['id']}").status_code, 404)

    def test_a_post_without_an_uploader_cannot_be_changed_into_nonsense(self):
        post_id, paid = self.leftover(), self.picture("private")
        for pictures in ((), ("0" * 32,), (paid,)):
            with self.subTest(pictures=pictures):
                self.assertEqual(self.portal("PUT", f"/gallery/{post_id}", {"text": "", "pictures": list(pictures), "publish_at": None}).status_code, 422)

    def test_only_the_admin_can(self):
        stranger = self.other_client()
        self.assertEqual(stranger.get(SOCIAL + "/gallery").status_code, 401)
        self.assertEqual(stranger.post(SOCIAL + "/gallery", json={"text": "", "pictures": ["x"], "publish_at": None, "creator_id": "alpha"}).status_code, 401)
        self.assertEqual(stranger.post(SOCIAL + "/pictures", content=photo()).status_code, 401)


class PublishTests(FeedHarness):
    """A new post is always someone's."""
    def publish(self, *pictures, **values):
        return self.portal("POST", "/gallery", {"text": "蓝色没有尽头", "pictures": list(pictures) or [self.loose()], "publish_at": None, "creator_id": "alpha", **values})

    def test_it_is_a_free_post_of_her_page(self):
        answer = self.ok(self.publish(self.loose(), self.loose()))
        self.assertEqual(answer["posts"], [])                        # nothing new without an uploader
        post = self.feed()["posts"][0]
        self.assertEqual((post["creator"]["slug"], post["text"], post["locked"], len(post["pictures"])), ("alpha-collection", "蓝色没有尽头", 0, 2))
        self.assertEqual(self.other_client().get(post["pictures"][0]["src"]).status_code, 200)
        self.ok(self.edit("alpha-collection", lambda content: content["profile"].update(bio="还能存")))

    def test_it_can_wait_for_a_full_or_half_hour(self):
        at = (now() // 1800 + 4) * 1800
        self.ok(self.publish(publish_at=at))
        self.assertNotIn("蓝色没有尽头", [post["text"] for post in self.feed()["posts"]])
        self.assertEqual(self.publish(publish_at=at + 60).status_code, 422)

    def test_what_is_refused(self):
        paid, hers = self.picture("private"), self.picture()
        for wrong in ({"creator_id": ""}, {"creator_id": "nobody"}, {"pictures": []}, {"pictures": ["0" * 32]}, {"pictures": [paid]}, {"pictures": [hers]}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.publish(**wrong).status_code, 422)
        nobodys = {"text": "", "pictures": [self.loose()], "publish_at": None}
        self.assertEqual(self.portal("POST", "/gallery", nobodys).status_code, 422)
        self.assertEqual(self.client.post(SOCIAL + "/pictures", content=b"<svg/>", headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}).status_code, 415)
