"""A post without an uploader is given to one: it becomes a free post of her page, the same post at the same time."""
import unittest

import test_account_page as scripts
from app.access import now
from test_page_admin import ADMIN
from test_page_scripts import NODE
from test_social_words import SOCIAL
from test_wechat_import_site import HER, LINK, ImportHarness

scripts.FILES["social_admin"] = "admin_static/social.js"


class AssignHarness(ImportHarness):
    def gallery(self):
        return self.ok(self.portal("GET", "/gallery"))["posts"]

    def assign(self, post_id, creator_id="alpha"):
        return self.portal("POST", f"/gallery/{post_id}/assign", {"creator_id": creator_id})


class AssignTests(AssignHarness):
    def test_it_is_hers_in_the_feed_and_on_her_page_and_still_free(self):
        at = now() - 500
        post_id = self.leftover(self.loose(), self.loose(), text="一 <b>\n二", publish_at=at)
        before, others = self.nobodys()[0], self.hers()
        self.assertEqual(self.ok(self.assign(post_id))["posts"], [])
        self.assertEqual(self.nobodys(), [])
        post = self.shown(post_id)
        self.assertEqual((post["creator"]["slug"], post["text"], post["at"], post["locked"]), (HER, "一 <b>\n二", at, 0))
        self.assertEqual(post["pictures"], before["pictures"])
        self.assertEqual(self.other_client().get(post["pictures"][0]["src"]).status_code, 200)
        self.assertIn(post_id, [one["id"] for one in self.bootstrap(self.other_client())["page"]["posts"]])
        self.assertEqual([one for one in self.hers() if one["id"] != post_id], others)

    def test_her_page_can_be_edited_and_saved_with_it(self):
        post_id = self.leftover()
        self.ok(self.assign(post_id))
        self.ok(self.edit(HER, lambda content: next(p for p in content["posts"] if p["id"] == post_id).update(text="换一句")))
        self.assertEqual(self.shown(post_id)["text"], "换一句")

    def test_one_that_waits_goes_on_waiting(self):
        post_id = self.leftover(publish_at=now() + 86400)
        self.ok(self.assign(post_id))
        self.assertNotIn((HER, post_id), self.ids())
        self.assertTrue(next(post for post in self.hers() if post["id"] == post_id)["waiting"])

    def test_a_link_shared_before_still_opens_it(self):
        post_id = self.leftover()
        self.ok(self.assign(post_id))
        self.assertEqual(self.ok(self.other_client().get(f"/api/social/posts/-/{post_id}"))["creator"]["slug"], HER)
        self.assertEqual(self.other_client().get("/api/social/posts/-/nothing").status_code, 404)

    def test_who_opened_it_is_still_counted(self):
        post_id, web = self.leftover(), self.other_client()
        token = self.ok(web.get("/api/social"))["csrf_token"]
        web.post("/api/social/seen", json={"step": "post", "slug": "-", "post": post_id}, headers={"X-CSRF-Token": token, "Origin": self.settings.app_url})
        self.ok(self.assign(post_id))
        row, = self.ok(self.client.get(ADMIN + "/api/stats"))["app"]["posts"]
        self.assertEqual((row["text"], row["visitors"], bool(row["by"])), ("街景", 1, True))

    def test_an_imported_one_keeps_where_it_came_from_and_is_not_imported_twice(self):
        post_id = self.leftover(source=LINK, account="山间摄影", rights="own")
        answer = self.ok(self.assign(post_id))
        listed, = answer["imported"]
        self.assertEqual((listed["source"], listed["account"], listed["rights"], listed["creator_id"]), (LINK, "山间摄影", "own", "alpha"))
        self.assertEqual(self.plan().status_code, 409)

    def test_a_picture_that_another_post_shows_too_stays_there(self):
        shared = self.loose()
        one, two = self.leftover(shared), self.leftover(shared, text="另一组")
        self.ok(self.assign(one))
        left, = self.gallery()
        self.ok(self.portal("PUT", f"/gallery/{two}", {"text": "还能改", "pictures": left["pictures"], "publish_at": left["publish_at"]}))
        self.ok(self.edit(HER, lambda content: content["profile"].update(bio="还能存")))

    def test_what_is_refused_changes_nothing(self):
        post_id = self.leftover()
        self.assertEqual([self.assign("nothing").status_code, self.assign(post_id, "nobody").status_code], [404, 422])
        self.fill()
        full = self.assign(post_id)
        self.assertEqual((full.status_code, "50" in full.json()["detail"]), (422, True))
        self.assertEqual([post["id"] for post in self.gallery()], [post_id])
        self.ok(self.portal("PUT", f"/gallery/{post_id}", {"text": "还在", "pictures": self.gallery()[0]["pictures"], "publish_at": None}))
        self.assertEqual(self.other_client().post(SOCIAL + f"/gallery/{post_id}/assign", json={"creator_id": "alpha"}).status_code, 401)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PortalTests(AssignHarness):
    def tab(self, script):
        return scripts.run("""b.serve({}); await b.load(data.files.render, data.files.social_admin); const calls = [], said = [];
          const api = async (path, {method = 'GET', body} = {}) => { if (method !== 'GET') calls.push([method, path, body]); return structuredClone(method !== 'GET' ? {posts: [], imported: []} : path.endsWith('/gallery') ? data.posts : data.social); };
          await PDSocialAdmin.open(b.find('#app'), {api, base: '/portal', toast: text => said.push(text), active: () => true}); await b.settle(); const list = () => b.find('#soGallery').innerHTML;""" + script,
                           social=self.ok(self.portal("GET")), posts=self.ok(self.portal("GET", "/gallery")))

    def test_choosing_her_and_two_taps_give_it_to_her(self):
        post_id = self.leftover()
        self.ok(self.words(assign_button="交给她"))
        got = self.tab(f"""const before = list(), press = () => b.click('so', {{so: 'assign', id: '{post_id}'}}), pick = b.find('#soTo-{post_id}'); b.find('#soPost').elements = {{text: {{value: '写到一半'}}, at: {{value: ''}}}};
          pick.value = ''; await press(); await press(); const none = calls.length;
          pick.value = 'alpha'; await press(); const once = calls.length; await press(); return {{before, none, once, calls, after: list()}};""")
        for text in ("交给她", f'id="soTo-{post_id}"', 'value="alpha"', 'value="beta"'):
            self.assertIn(text, got["before"])
        self.assertEqual((got["none"], got["once"]), (0, 0))
        self.assertEqual(got["calls"], [["POST", f"/api/social/gallery/{post_id}/assign", {"creator_id": "alpha"}]])
        self.assertNotIn(post_id, got["after"])
        self.assertIn("写到一半", got["after"])      # what was being typed in the form stays

    def test_a_new_post_is_sent_with_her_and_an_older_one_is_hidden_and_shown(self):
        post_id = self.leftover()
        self.ok(self.words(hide_button="收起来", publish_to="给谁"))
        got = self.tab(f"""const before = list();
          b.find('#soPost').elements = {{her: {{value: 'beta'}}, text: {{value: '新的'}}, at: {{value: '2030-01-01T20:00'}}}};
          await b.click('so', {{so: 'hide', id: '{post_id}'}}); await b.click('so', {{so: 'show', id: '{post_id}'}});
          await b.fire(document, 'submit', {{target: {{id: 'soPost'}}}}); return {{before, calls}};""")
        for text in ("收起来", "给谁", 'name="her"'):
            self.assertIn(text, got["before"])
        path = f"/api/social/gallery/{post_id}/hidden"
        self.assertEqual(got["calls"], [["PUT", path, {"on": True}], ["PUT", path, {"on": False}],
                                        ["POST", "/api/social/gallery", {"text": "新的", "pictures": [], "publish_at": 1893499200, "creator_id": "beta"}]])

    def test_the_list_of_older_posts_goes_when_none_is_left(self):
        self.assertNotIn("以前没有UP主的图片", self.tab("return list();"))
        self.leftover()
        self.assertIn("以前没有UP主的图片", self.tab("return list();"))


if __name__ == "__main__":
    unittest.main()
