"""「隐藏」: a post that only the admin sees until it is shown again, on an uploader's page and among those without one."""
import json
import unittest

from test_assign_posts import AssignHarness
from test_page_scripts import NODE, EditorScriptTests, run
from test_page_admin import ADMIN
from test_scheduled_posts import HOUR, PostHarness
from test_wechat_import_site import HER
from app.access import now

OPEN, PICTURES = EditorScriptTests.OPEN, EditorScriptTests.PICTURES
del EditorScriptTests


class HerPostTests(PostHarness):
    def change(self, post_id, **values):
        answer = self.edit("alpha-collection", lambda content: next(p for p in content["posts"] if p["id"] == post_id).update(values))
        self.assertEqual(answer.status_code, 200, answer.text)
        return next(p for p in answer.json()["content"]["posts"] if p["id"] == post_id)

    def test_nobody_sees_it_until_it_is_shown_again(self):
        buyer = self.other_client()
        self.buy_demo(client=buyer)
        self.change("p-free", hidden=True, text="先收起来")
        for client in (buyer, None):
            self.assertNotIn("先收起来", json.dumps(self.seen(client), ensure_ascii=False))
        self.assertTrue(self.change("p-free", text="先收起来")["hidden"])      # a save about something else leaves it hidden
        self.change("p-free", hidden=False)
        self.assertIn("p-free", self.ids())

    def test_a_preview_picture_of_it_is_closed_too(self):
        picture = self.upload(self.csrf, kind="private").json()["id"]
        self.schedule(None, locked=True, items=[{"item": "image-5", "preview": True}, {"media": picture, "preview": True}])
        status = lambda: [self.other_client().get(path).status_code for path in ("/media/alpha/v1/image-5", f"/page-media/{picture}")]
        self.assertEqual(status(), [200, 200])
        self.change("later", hidden=True)
        self.assertEqual(status(), [403, 403])

    def test_a_scheduled_one_stays_hidden_when_its_time_comes(self):
        out = now() + HOUR
        self.schedule(out, hidden=True)
        with self.at(out):
            self.assertNotIn("later", self.ids())

    def test_it_keeps_its_time_and_the_mark_that_it_was_edited(self):
        self.schedule(now() - HOUR)
        edited = self.change("later", text="改过")
        self.assertIsNotNone(edited["edited_at"])
        self.change("later", hidden=True)
        shown = self.change("later", hidden=False)
        self.assertEqual((shown["publish_at"], shown["edited_at"]), (edited["publish_at"], edited["edited_at"]))


class NobodysPostTests(AssignHarness):
    def hide(self, post_id, on=True):
        return self.portal("PUT", f"/gallery/{post_id}/hidden", {"on": on})

    def test_it_leaves_the_feed_and_its_link_and_comes_back(self):
        post_id = self.leftover()
        listed, = self.ok(self.hide(post_id))["posts"]
        self.assertTrue(listed["hidden"])
        self.assertEqual(self.nobodys(), [])
        self.assertEqual(self.other_client().get(f"/api/social/posts/-/{post_id}").status_code, 404)
        self.ok(self.hide(post_id, False))
        self.assertEqual([post["id"] for post in self.nobodys()], [post_id])
        self.assertEqual(self.hide("nothing").status_code, 404)
        self.assertEqual(self.other_client().put(ADMIN + f"/api/social/gallery/{post_id}/hidden", json={"on": True}).status_code, 401)

    def test_given_to_an_uploader_it_stays_hidden(self):
        post_id = self.leftover()
        self.ok(self.hide(post_id))
        self.ok(self.assign(post_id))
        self.assertNotIn((HER, post_id), self.ids())
        self.assertTrue(next(post for post in self.hers() if post["id"] == post_id)["hidden"])


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class EditorTests(AssignHarness):
    def test_a_hidden_post_is_marked_in_the_admins_words_and_previews_leave_it_out(self):
        self.ok(self.words(hide_button="收起来", show_button="放出来", hidden_badge="看不见的"))
        page = self.ok(self.client.get(ADMIN + "/api/page", params={"slug": HER}))
        got = run(OPEN + PICTURES + """
          const views = []; const look = () => views.push(b.find('#app').innerHTML);
          look(); await b.click('edit', {edit: 'toggle-hidden', i: '0'}); look();
          const kept = (await saved())[0].hidden;
          await b.click('edit', {edit: 'toggle-hidden', i: '0'});     // the stub's save answered with the page as it was
          await b.click('view', {view: 'visitor'}); look(); return {views, kept};""", page=page, creators=self.ok(self.client.get(ADMIN + "/api/creators")))
        self.assertTrue(got["kept"])
        words = page["content"]["posts"][0]["text"]
        before, hidden, visitor = got["views"]
        self.assertEqual(["看不见的" in view for view in (before, hidden, visitor)], [False, True, False])
        self.assertEqual([words in view for view in (before, hidden, visitor)], [True, True, False])


if __name__ == "__main__":
    unittest.main()
