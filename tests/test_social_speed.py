"""动态 stays quick however many posts there are, and what is kept to make it quick is never out of date or shown to the wrong person."""
import time

from app import page as pages
from app.access import now
from test_social_feed import FeedHarness


class SpeedTests(FeedHarness):
    def fill(self, count, slug="alpha-collection"):
        """Straight into the database: an admin's save takes seconds at this size."""
        media, collection = self.picture(slug=slug), self.app.state.catalog.for_slug(slug)
        with self.app.state.db.transaction() as con:
            content = pages.load(con, collection)
            content["posts"] = [{"id": f"p{n}", "time": "", "text": "今天的动态", "locked": False, "hidden_text": "", "items": [{"media": media}] * 4,
                                 "publish_at": now() - 60 - n} for n in range(count)]
            pages.store(con, collection["id"], content)

    def quickest(self, web, path):
        """The best of several: what else the computer does can only make one slower."""
        def once():
            start = time.perf_counter()
            self.ok(web.get(path))
            return time.perf_counter() - start
        once()
        return min(once() for _ in range(10))

    def test_a_hundred_times_the_posts_do_not_make_it_slow(self):
        web = self.other_client()
        paths = ("/api/social/posts", "/api/social/posts/alpha-collection/p3")
        self.fill(50)
        few = {path: self.quickest(web, path) for path in paths}
        self.fill(5000)
        for path, before in few.items():
            with self.subTest(path=path):
                self.assertLess(self.quickest(web, path), before * 5)

    def test_a_stranger_never_gets_what_was_read_for_a_subscriber(self):
        hidden = self.picture("private")
        self.add(id="secret", locked=True, hidden_text="付费的悄悄话", items=[{"media": self.picture("private"), "preview": True}, {"media": hidden}])
        phone, stranger = self.subscriber(self.plan()), self.other_client()
        for web, sees in ((stranger, False), (phone.web, True), (stranger, False), (phone.web, True)):
            for path in ("/api/social/posts", "/api/social/posts/alpha-collection/secret"):
                with self.subTest(path=path, subscriber=sees):
                    text = web.get(path).text
                    self.assertEqual((hidden in text, "付费的悄悄话" in text), (sees, sees))

    def test_a_change_shows_at_once(self):
        web, media = self.other_client(), self.picture()
        self.add(id="one", text="以前的字", items=[{"media": media}])
        self.assertEqual(self.shown("one", web)["text"], "以前的字")

        def change(**to):
            self.ok(self.edit("alpha-collection", lambda content: next(p for p in content["posts"] if p["id"] == "one").update(to)))
        change(text="现在的字")
        self.assertEqual(self.shown("one", web)["text"], "现在的字")
        change(items=[])
        self.assertNotIn(("alpha-collection", "one"), self.ids(web))

    def test_scripts_shortened_on_the_way_are_still_not_sent_twice(self):
        """nginx marks the tag of what it compresses as weak; the app must know it again."""
        web = self.other_client()
        tag = web.get("/assets/social.js").headers["etag"]
        self.assertEqual(web.get("/assets/social.js", headers={"If-None-Match": "W/" + tag}).status_code, 304)


del FeedHarness
