"""动态: every uploader's posts together, newest first, and only those with a picture the visitor may see."""
import json
import uuid
import io

from PIL import Image

from app.access import now
from test_image_variants import photo as noisy_photo
from test_page_admin import ADMIN
from test_social_words import SocialHarness, SwitchTests, WordTests  # noqa: F401

del SwitchTests, WordTests


def photo(width=40, height=50, colour=(200, 100, 50)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(out, "PNG")
    return out.getvalue()


class FeedHarness(SocialHarness):
    def setUp(self):
        super().setUp()
        self.stage("on")

    def add(self, slug="alpha-collection", **post):
        """A post on top of her page."""
        post = {"id": "new", "time": "", "text": "新动态", "locked": False, "hidden_text": "", "items": [], "publish_at": now() - 60, **post}
        answer = self.edit(slug, lambda content: content["posts"].insert(0, post))
        self.assertEqual(answer.status_code, 200, answer.text)

    def picture(self, kind="public", slug="alpha-collection", data=None):
        answer = self.client.post(ADMIN + "/api/uploads", params={"slug": slug, "kind": kind}, content=data or photo(),
                                  headers={"X-CSRF-Token": self.csrf, "Content-Type": "image/png", "Origin": self.settings.app_url})
        return self.ok(answer)["id"]

    def loose(self, data=None):
        """A picture uploaded in 「新版」, before it is anyone's."""
        return self.ok(self.client.post(ADMIN + "/api/social/pictures", content=data or photo(), headers={"X-CSRF-Token": self.csrf, "Content-Type": "image/png", "Origin": self.settings.app_url}))["id"]

    def leftover(self, *pictures, text="街景", publish_at=None, source=None, account=None, rights=None) -> str:
        """A post without an uploader, as they were made before every post had to belong to one."""
        post_id = uuid.uuid4().hex[:16]
        self.execute("INSERT INTO gallery_posts(id,text,pictures_json,publish_at,source,account,rights) VALUES(?,?,?,?,?,?,?)",
                     (post_id, text, json.dumps(list(pictures) or [self.loose()]), publish_at or now(), source, account, rights))
        return post_id

    def feed(self, web=None, **params):
        return self.ok((web or self.other_client()).get("/api/social/posts", params=params))

    def ids(self, web=None, **params):
        return [(post["creator"] and post["creator"]["slug"], post["id"]) for post in self.feed(web, **params)["posts"]]

    def shown(self, post_id, web=None):
        return next(post for post in self.feed(web)["posts"] if post["id"] == post_id)


class FeedTests(FeedHarness):
    def test_posts_of_all_uploaders_newest_first(self):
        for slug, post_id, ago in (("alpha-collection", "a1", 300), ("beta-collection", "b1", 200), ("alpha-collection", "a2", 100)):
            self.add(slug, id=post_id, publish_at=now() - ago, items=[{"media": self.picture(slug=slug)}])
        self.assertEqual(self.ids()[:3], [("alpha-collection", "a2"), ("beta-collection", "b1"), ("alpha-collection", "a1")])

    def test_a_post_without_a_picture_to_see_is_left_out(self):
        self.add(id="words-only")
        self.add(id="all-locked", locked=True, items=[{"media": self.picture("private")}])
        self.add(id="one-preview", locked=True, items=[{"media": self.picture("private")}, {"media": self.picture("private"), "preview": True}])
        shown = [post_id for _, post_id in self.ids()]
        self.assertIn("one-preview", shown)
        self.assertNotIn("words-only", shown)
        self.assertNotIn("all-locked", shown)

    def test_what_is_locked_is_only_a_number(self):
        hidden = self.picture("private")
        self.add(id="mixed", locked=True, hidden_text="付费的悄悄话", items=[{"media": self.picture("private"), "preview": True}, {"media": hidden}])
        response = self.other_client().get("/api/social/posts")
        post = next(p for p in response.json()["posts"] if p["id"] == "mixed")
        self.assertEqual((len(post["pictures"]), post["locked"]), (1, 1))
        self.assertNotIn(hidden, response.text)
        self.assertNotIn("付费的悄悄话", response.text)

    def test_a_subscriber_sees_everything_and_the_pictures_open(self):
        hidden = self.picture("private")
        self.add(id="secret", locked=True, hidden_text="付费的悄悄话", items=[{"media": hidden}])
        phone = self.subscriber(self.plan())
        post = self.shown("secret", phone.web)
        self.assertEqual((len(post["pictures"]), post["locked"]), (1, 0))
        self.assertIn("付费的悄悄话", post["text"])
        self.assertEqual(phone.web.get(post["pictures"][0]["src"]).status_code, 200)
        self.assertEqual(self.other_client().get(post["pictures"][0]["src"]).status_code, 403)

    def test_a_scheduled_post_waits(self):
        self.add(id="later", publish_at=now() + 3600, items=[{"media": self.picture()}])
        self.assertNotIn(("alpha-collection", "later"), self.ids())

    def test_every_picture_says_its_size_and_colour_before_it_loads(self):
        self.add(id="sized", items=[{"media": self.picture(data=photo(40, 50, (200, 100, 50)))}])
        picture = self.shown("sized")["pictures"][0]
        self.assertEqual((picture["width"], picture["height"], picture["tone"]), (40, 50, "#c86432"))

    def test_a_photo_taken_sideways_says_the_size_it_is_shown_in(self):
        out, turned = io.BytesIO(), Image.Exif()
        turned[0x0112] = 6
        Image.new("RGB", (80, 40)).save(out, "JPEG", exif=turned)
        self.add(id="sideways", items=[{"media": self.picture(data=out.getvalue())}])
        picture = self.shown("sideways")["pictures"][0]
        self.assertEqual((picture["width"], picture["height"]), (40, 80))

    def test_a_file_that_cannot_be_read_does_not_break_the_page(self):
        self.add(id="broken", items=[{"media": self.picture(data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)}])
        self.assertIsNone(self.shown("broken")["pictures"][0]["tone"])

    def test_the_feed_has_a_small_copy_for_phones(self):
        self.add(id="big", items=[{"media": self.picture(data=noisy_photo(2000, 2500))}])   # one flat colour is stored smaller than any copy
        src = self.shown("big")["pictures"][0]["src"]
        small = Image.open(io.BytesIO(self.other_client().get(src, params={"size": "feed"}).content))
        self.assertEqual(small.size, (448, 560))

    def test_it_comes_a_page_at_a_time_and_nothing_twice_when_a_new_post_appears(self):
        picture = self.picture()
        for number in range(25):
            self.add(id=f"p{number}", publish_at=now() - 1000 + number, items=[{"media": picture}])
        first = self.feed()
        self.assertEqual(len(first["posts"]), 20)
        self.add(id="brand-new", items=[{"media": picture}])
        second = self.feed(after=first["next"])
        seen = [p["id"] for p in first["posts"]] + [p["id"] for p in second["posts"] if p["creator"]["slug"] == "alpha-collection"]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertTrue({f"p{n}" for n in range(25)} <= set(seen))
        self.assertIsNone(second["next"])

    def test_the_rest_still_comes_when_the_last_post_seen_was_deleted(self):
        picture = self.picture()
        for number in range(25):
            self.add(id=f"p{number}", publish_at=now() - 1000 + number, items=[{"media": picture}])
        first = self.feed()
        last = first["posts"][-1]["id"]
        self.edit("alpha-collection", lambda content: content.update(posts=[p for p in content["posts"] if p["id"] != last]))
        self.assertIn("p4", [p["id"] for p in self.feed(after=first["next"])["posts"]])

    def test_a_removed_uploader_is_gone_from_it(self):
        self.add(id="hers", items=[{"media": self.picture()}])
        self.ok(self.client.patch(ADMIN + "/api/creators/alpha", json={"status": "removed"}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))
        self.assertNotIn("alpha-collection", [slug for slug, _ in self.ids()])

    def test_one_post_opens_by_itself(self):
        self.add(id="alone", items=[{"media": self.picture()}])
        post = self.ok(self.other_client().get("/api/social/posts/alpha-collection/alone"))
        self.assertEqual((post["id"], post["creator"]["slug"]), ("alone", "alpha-collection"))
        self.assertEqual(self.other_client().get("/api/social/posts/alpha-collection/nothing").status_code, 404)

    def test_it_says_how_her_locked_pictures_are_sold_and_who_already_has_them(self):
        self.add(id="p1", items=[{"media": self.picture()}])
        plan = self.plan()
        self.assertEqual((self.shown("p1")["creator"]["sells"], self.shown("p1")["creator"]["has"]), ("once", False))
        self.ok(self.admin("PUT", "/pages/alpha", {"on": True}))
        self.assertEqual(self.shown("p1")["creator"]["sells"], "plans")
        self.assertTrue(self.shown("p1", self.subscriber(plan).web)["creator"]["has"])

    def test_it_is_closed_with_the_rest_of_the_new_app(self):
        self.stage("off")
        self.assertEqual(self.other_client().get("/api/social/posts").status_code, 404)
