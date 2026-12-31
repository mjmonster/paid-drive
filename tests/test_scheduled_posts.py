"""Posts with a publishing time (定时发布).

Nothing runs in the background: whether a post is out is worked out from its time on every
visit, so a restart can neither miss nor repeat one.
"""
import json
from unittest.mock import patch

from app import companion, page as pages
from app.access import now
from test_creators import CreatorHarness
from test_page_admin import ADMIN

HOUR = 3600


class ScheduledPostTests(CreatorHarness):
    def schedule(self, at, **post):
        post = {"id": "later", "time": "", "text": "明天的秘密", "locked": False, "hidden_text": "", "items": [], "publish_at": at, **post}
        return self.edit("alpha-collection", lambda c: c["posts"].insert(0, post))

    def seen(self, client=None):
        response = self.visit("alpha-collection", client)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def ids(self, client=None):
        return [post["id"] for post in self.seen(client)["page"]["posts"]]

    def at(self, moment):
        return patch("app.page.now", return_value=moment)

    def test_a_post_appears_by_itself_when_its_time_comes(self):
        out = now() + HOUR
        self.assertEqual(self.schedule(out).status_code, 200)
        with self.at(out - 1):
            self.assertEqual(self.ids(), ["p-free", "p-paid-1"])
        with self.at(out):
            self.assertEqual(self.ids(), ["later", "p-free", "p-paid-1"])

    def test_a_preview_picture_of_a_scheduled_post_opens_only_when_the_post_is_out(self):
        picture = self.upload(self.csrf, kind="private").json()["id"]
        out = now() + HOUR
        self.schedule(out, locked=True, items=[{"item": "image-5", "preview": True}, {"media": picture, "preview": True}])
        paths = ("/media/alpha/v1/image-5", f"/page-media/{picture}")
        visitor = self.other_client()
        with self.at(out - 1):
            self.assertEqual([visitor.get(path).status_code for path in paths], [403, 403])
        with self.at(out):
            self.assertEqual([visitor.get(path).status_code for path in paths], [200, 200])

    def test_a_time_that_is_not_a_time_is_refused(self):
        for wrong in ("2027-01-01", True, -5, 1.5, 10 ** 12):   # the last one is milliseconds, a likely mistake
            with self.subTest(wrong=wrong):
                response = self.schedule(wrong)
                self.assertEqual(response.status_code, 422)
                self.assertIn("发布时间", response.json()["detail"])

    def test_posts_without_a_time_are_out_at_once(self):
        self.schedule(None)
        self.assertEqual(self.ids()[0], "later")

    def test_buyers_wait_for_it_too_and_it_is_not_even_counted(self):
        buyer = self.other_client()
        self.buy_demo(client=buyer)
        out = now() + HOUR
        self.schedule(out, locked=True, hidden_text="付费的明天", pinned=True)
        with self.at(out - 1):
            for client in (buyer, None):
                shown = json.dumps(self.seen(client), ensure_ascii=False)
                self.assertNotIn("明天", shown)
        with self.at(out):
            self.assertIn("付费的明天", json.dumps(self.seen(buyer), ensure_ascii=False))
            self.assertNotIn("付费的明天", json.dumps(self.seen(), ensure_ascii=False))

    def test_the_admin_still_sees_it_in_the_editor(self):
        out = now() + HOUR
        self.schedule(out)
        post = self.client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"}).json()["content"]["posts"][0]
        self.assertEqual((post["id"], post["publish_at"]), ("later", out))

    def test_the_ai_companion_does_not_mention_it_before_its_time(self):
        out = now() + HOUR
        self.schedule(out)

        def told():
            answer = self.client.get(ADMIN + "/api/companion", params={"slug": "alpha-collection"})
            self.assertEqual(answer.status_code, 200, answer.text)
            return answer.json()["persona"]["facts"]
        with self.at(out - 1):
            self.assertNotIn("明天的秘密", told())
        with self.at(out):
            self.assertIn("明天的秘密", told())

    def test_the_opening_message_quotes_the_latest_post_that_is_out(self):
        page = {"profile": {"name": "小阿"}, "contact": {}, "posts": [
            {"locked": False, "text": "明天的秘密", "publish_at": now() + HOUR}, {"locked": False, "text": "今天风很大", "publish_at": None}]}
        self.assertEqual(companion.opening({"opening": "刚发了「{最新动态}」"}, page), "刚发了「今天风很大」")

    def test_every_scheduling_button_and_label_is_edited_per_page(self):
        words = {name: f"新{i}" for i, name in enumerate(pages.SCHEDULE_DEFAULT)}
        self.assertEqual(self.edit("alpha-collection", lambda c: c.update(schedule=words)).status_code, 200)
        self.assertEqual(self.client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"}).json()["content"]["schedule"], words)
        self.assertNotIn("schedule", self.seen()["page"])   # they are for the editor

    def test_a_page_saved_before_scheduling_existed_opens_with_the_usual_words(self):
        self.edit("alpha-collection", lambda c: None)
        old = json.loads(self.rows("SELECT content_json FROM pages WHERE collection_id='alpha'")[0]["content_json"])
        old.pop("schedule", None)
        for post in old["posts"]:
            post.pop("publish_at", None)
        self.execute("UPDATE pages SET content_json=? WHERE collection_id='alpha'", (json.dumps(old),))
        self.assertEqual(self.ids(), ["p-free", "p-paid-1"])
        words = self.client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"}).json()["content"]["schedule"]
        self.assertEqual(words["button"], "定时发布")

    def add(self, name, moment, **post):
        """Save a new post at that moment, at the bottom of the list, where only its time can bring it up."""
        with self.at(moment):
            response = self.edit("alpha-collection", lambda c: c["posts"].append({"id": name, "text": name, "locked": False, "items": [], **post}))
        self.assertEqual(response.status_code, 200, response.text)

    def test_the_latest_post_is_on_top_whatever_order_they_were_written_in(self):
        start = now() - 10 * HOUR
        self.add("scheduled", start, publish_at=start + 3 * HOUR)
        self.add("first", start + HOUR)
        self.add("second", start + 2 * HOUR)
        with self.at(start + 2 * HOUR):
            self.assertEqual(self.ids(), ["second", "first", "p-free", "p-paid-1"])
        with self.at(start + 3 * HOUR):
            self.assertEqual(self.ids(), ["scheduled", "second", "first", "p-free", "p-paid-1"])

    def test_saving_again_does_not_move_a_post(self):
        start = now() - 10 * HOUR
        self.add("first", start)
        self.add("second", start + HOUR)
        with self.at(start + 5 * HOUR):
            self.edit("alpha-collection", lambda c: c["posts"][1].update(text="改了字"))
        self.assertEqual(self.ids(), ["second", "first", "p-free", "p-paid-1"])

    def test_a_scheduled_post_published_early_counts_from_that_moment(self):
        start = now() - 10 * HOUR
        self.add("early", start, publish_at=start + 9 * HOUR)
        self.add("other", start + HOUR)
        with self.at(start + 2 * HOUR):
            self.edit("alpha-collection", lambda c: next(p for p in c["posts"] if p["id"] == "early").update(publish_at=None))
            self.assertEqual(self.ids()[:2], ["early", "other"])

    def test_posts_from_before_there_were_times_keep_the_order_the_admin_gives_them(self):
        self.edit("alpha-collection", lambda c: c["posts"].reverse())
        self.assertEqual(self.ids(), ["p-paid-1", "p-free"])
