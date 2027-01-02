"""The import key: an agent may add free posts with it, without an uploader or for one, and nothing else."""
from unittest.mock import patch

from app import page as pages
from app.access import now
from app.db import Database
from test_social_feed import FeedHarness, FeedTests, photo  # noqa: F401
from test_page_admin import ADMIN
from test_social_words import SOCIAL

del FeedTests

LINK = "https://mp.weixin.qq.com/s/SoW4zJ0KXjI5FKNUKfAWlg"
HOUR = 3600
HER = "alpha-collection"


class ImportHarness(FeedHarness):
    def setUp(self):
        super().setUp()
        self.key = self.ok(self.portal("POST", "/import-key"))["key"]

    def call(self, method, path, key=None, **options):
        return self.other_client().request(method, "/api/import" + path, headers={"Authorization": f"Bearer {self.key if key is None else key}"}, **options)

    def sent(self, data=None, uploader=None):
        return self.ok(self.call("POST", "/pictures", content=data or photo(), params={"uploader": uploader} if uploader else None))["id"]

    def plan(self, **changes):
        post = {"source": LINK, "account": "山间摄影", "rights": "own", "text": "海边的下午", "publish_at": now() + HOUR, **changes}
        if "pictures" not in post:
            post["pictures"] = [self.sent(uploader=post.get("uploader"))]
        return self.call("POST", "/posts", json=post)

    def nobodys(self):
        return [post for post in self.feed()["posts"] if post["creator"] is None]

    def names(self):
        return {her["slug"]: her["name"] for her in self.ok(self.call("GET", "/uploaders"))["uploaders"]}

    def page_of(self, slug=HER):
        return self.ok(self.client.get(ADMIN + "/api/page", params={"slug": slug}))["content"]

    def hers(self):
        return self.page_of()["posts"]

    def fill(self):
        """As many posts as her page can hold."""
        post = {"time": "", "text": "旧", "locked": False, "hidden_text": "", "items": [], "publish_at": 1000}
        answer = self.edit(HER, lambda content: content.update(posts=[{**post, "id": f"old-{n}"} for n in range(pages.MAX_POSTS)]))
        self.ok(answer)


class ImportTests(ImportHarness):
    def test_an_article_waits_for_its_time_and_then_everyone_sees_it(self):
        self.ok(self.plan())
        self.assertEqual(self.nobodys(), [])
        self.days = 1
        post, = self.nobodys()
        self.assertEqual((post["text"], len(post["pictures"])), ("海边的下午", 1))

    def test_the_same_article_is_taken_once_however_its_link_is_written(self):
        self.ok(self.plan())
        self.assertEqual(self.plan(source=LINK + "?scene=21&poc_token=x#wechat_redirect").status_code, 409)
        long = "https://mp.weixin.qq.com/s?__biz=MzA&mid=22&idx=1&sn=ab"
        self.ok(self.plan(source=long + "&chksm=zz#rd"))
        self.assertEqual(self.plan(source="http://mp.weixin.qq.com/s?sn=ab&idx=1&mid=22&__biz=MzA").status_code, 409)
        self.ok(self.plan(source=long.replace("idx=1", "idx=2")))

    def test_a_deleted_post_can_be_imported_again(self):
        self.ok(self.plan())
        listed = self.ok(self.portal("GET", "/gallery"))["posts"][0]
        self.ok(self.portal("DELETE", "/gallery/" + listed["id"]))
        self.ok(self.plan())

    def test_the_admin_sees_where_it_came_from_and_visitors_do_not(self):
        self.ok(self.plan())
        listed = self.ok(self.portal("GET", "/gallery"))["posts"][0]
        self.assertEqual((listed["source"], listed["account"], listed["rights"]), (LINK, "山间摄影", "own"))
        self.days = 1
        answer = self.other_client().get("/api/social/posts").text
        self.assertIn("海边的下午", answer)
        for hidden in ("mp.weixin.qq.com", "山间摄影"):
            self.assertNotIn(hidden, answer)

    def test_changing_the_post_keeps_where_it_came_from(self):
        self.ok(self.plan())
        listed = self.ok(self.portal("GET", "/gallery"))["posts"][0]
        self.ok(self.portal("PUT", "/gallery/" + listed["id"], {"text": "换一句", "pictures": listed["pictures"], "publish_at": listed["publish_at"]}))
        self.assertEqual(self.plan().status_code, 409)

    def test_the_agent_can_see_what_is_planned(self):
        at = now() + HOUR
        self.ok(self.plan(publish_at=at))
        self.assertEqual(self.ok(self.call("GET", "/posts"))["posts"], [{"source": LINK, "publish_at": at}])

    def test_what_is_refused(self):
        for wrong in ({"source": "https://example.com/s/abc"}, {"source": "https://mp.weixin.qq.com.example.com/s/abc"}, {"source": "https://mp.weixin.qq.com/"},
                      {"rights": "none"}, {"publish_at": now() - HOUR}, {"publish_at": None}, {"publish_at": now() + 40 * 24 * HOUR}, {"pictures": []}, {"text": "长" * 3001}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.plan(**wrong).status_code, 422)
        self.assertEqual(self.call("POST", "/pictures", content=b"<svg/>").status_code, 415)

    def test_only_the_key_opens_it_and_it_opens_nothing_else(self):
        for key in ("", "wrong", "错"):
            with self.subTest(key=key):
                headers = {"Authorization": f"Bearer {key}".encode()}
                self.assertEqual(self.other_client().get("/api/import/posts", headers=headers).status_code, 401)
        self.assertEqual(self.other_client().get("/api/import/posts").status_code, 401)
        self.assertEqual(self.client.get("/api/import/posts").status_code, 401)
        self.assertEqual(self.other_client().get(SOCIAL + "/gallery", headers={"Authorization": "Bearer " + self.key}).status_code, 401)

    def test_a_new_key_ends_the_old_one_and_it_can_be_switched_off(self):
        old, self.key = self.key, self.ok(self.portal("POST", "/import-key"))["key"]
        self.assertEqual(self.call("GET", "/posts", key=old).status_code, 401)
        self.ok(self.call("GET", "/posts"))
        self.ok(self.portal("DELETE", "/import-key"))
        self.assertEqual(self.call("GET", "/posts").status_code, 401)
        self.assertIsNone(self.ok(self.portal("GET"))["import_key_at"])

    def test_the_key_is_shown_once_and_only_the_admin_makes_one(self):
        shown = self.portal("GET")
        self.assertIsInstance(shown.json()["import_key_at"], int)
        self.assertNotIn(self.key, shown.text)
        for method in ("POST", "DELETE"):
            self.assertEqual(self.other_client().request(method, SOCIAL + "/import-key").status_code, 401)


class UploaderTests(ImportHarness):
    """An article as a post of one uploader: it is hers like those written in the editor."""

    def test_it_waits_and_then_is_on_her_page_and_in_the_feed(self):
        at = now() + HOUR
        post_id = self.ok(self.plan(uploader=HER, publish_at=at, text="海边<b>的</b>\n下午"))["id"]
        self.assertNotIn((HER, post_id), self.ids())
        with patch("app.page.now", return_value=at):
            pages.publish_due(Database(self.settings.database_path))
        self.assertIn((HER, post_id), self.ids())
        shown = self.shown(post_id)
        self.assertEqual((shown["text"], shown["locked"]), ("海边<b>的</b>\n下午", 0))
        self.assertEqual(self.other_client().get(shown["pictures"][0]["src"]).status_code, 200)
        self.assertIn(post_id, [post["id"] for post in self.bootstrap(self.other_client())["page"]["posts"]])
        self.assertEqual(self.nobodys(), [])

    def test_her_other_posts_stay_as_they_were(self):
        before = self.hers()
        post_id = self.ok(self.plan(uploader=HER))["id"]
        self.assertEqual([post for post in self.hers() if post["id"] != post_id], before)

    def test_the_same_article_is_taken_once_whoever_it_is_for(self):
        self.ok(self.plan(uploader=HER))
        for uploader in (None, HER, "beta-collection"):
            self.assertEqual(self.plan(**({"uploader": uploader} if uploader else {})).status_code, 409)

    def test_deleted_in_the_editor_it_can_be_imported_again(self):
        post_id = self.ok(self.plan(uploader=HER))["id"]
        self.ok(self.edit(HER, lambda content: content.update(posts=[post for post in content["posts"] if post["id"] != post_id])))
        self.assertEqual(self.ok(self.call("GET", "/posts"))["posts"], [])
        self.ok(self.plan(uploader=HER))

    def test_the_agent_sees_what_is_planned_for_her_too(self):
        at = now() + HOUR
        self.ok(self.plan(uploader=HER, publish_at=at))
        self.assertEqual(self.ok(self.call("GET", "/posts"))["posts"], [{"source": LINK, "publish_at": at}])

    def test_the_admin_sees_where_it_came_from_and_visitors_do_not(self):
        self.ok(self.plan(uploader=HER, publish_at=now() + HOUR))
        listed, = self.ok(self.portal("GET"))["imported"]
        self.assertEqual((listed["source"], listed["account"], listed["rights"], listed["text"], listed["name"]), (LINK, "山间摄影", "own", "海边的下午", self.names()[HER]))
        with patch("app.page.now", return_value=now() + HOUR):
            pages.publish_due(Database(self.settings.database_path))
        answers = self.other_client().get("/api/social/posts").text + self.other_client().get("/api/bootstrap", params={"slug": HER}).text
        self.assertIn("海边的下午", answers)
        for hidden in ("mp.weixin.qq.com", "山间摄影"):
            self.assertNotIn(hidden, answers)

    def test_what_is_refused(self):
        hers, nobodys = self.sent(uploader=HER), self.sent()
        for wrong in ({"uploader": "nobody-here"}, {"uploader": HER, "pictures": [nobodys]}, {"uploader": "beta-collection", "pictures": [hers]}, {"pictures": [hers]},
                      {"uploader": HER, "pictures": []}, {"uploader": HER, "pictures": [hers, hers]}, {"uploader": HER, "text": "&" * 2000}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.plan(**{"pictures": [hers], **wrong}).status_code, 422)
        self.assertEqual(self.call("POST", "/pictures", content=photo(), params={"uploader": "nobody-here"}).status_code, 422)

    def test_a_full_page_takes_no_more(self):
        self.fill()
        self.assertEqual(self.plan(uploader=HER).status_code, 422)
        self.assertEqual(len(self.hers()), pages.MAX_POSTS)
        self.assertEqual({her["slug"]: her["room"] for her in self.ok(self.call("GET", "/uploaders"))["uploaders"]}[HER], 0)

    def test_an_uploader_who_is_not_public_is_not_offered(self):
        self.ok(self.client.patch(ADMIN + "/api/creators/alpha", json={"status": "removed"}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))
        self.assertNotIn(HER, self.names())
        self.assertEqual(self.plan(uploader=HER, pictures=["x"]).status_code, 422)

    def test_an_editor_that_was_open_meanwhile_does_not_lose_it(self):
        """The editor saves the whole page as it was when it was opened."""
        opened = self.page_of()
        known = [post["id"] for post in opened["posts"]]
        post_id = self.ok(self.plan(uploader=HER))["id"]
        opened["profile"]["bio"] = "新的简介"
        saved = self.ok(self.call_page(opened, known))["content"]
        self.assertIn(post_id, [post["id"] for post in saved["posts"]])
        self.assertEqual(saved["profile"]["bio"], "新的简介")
        opened = self.page_of()
        known = [post["id"] for post in opened["posts"]]
        opened["posts"] = [post for post in opened["posts"] if post["id"] != post_id]
        self.assertNotIn(post_id, [post["id"] for post in self.ok(self.call_page(opened, known))["content"]["posts"]])

    def call_page(self, content, known):
        return self.client.put(ADMIN + "/api/page", params={"slug": HER}, json={"content": content, "known_posts": known}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})
