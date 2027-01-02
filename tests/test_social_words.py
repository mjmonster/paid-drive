"""The new app (动态 / 聊天 / 我的): its switch, and one shared set of texts that the admin can change."""
from test_page_admin import ADMIN
from test_subscriptions import PlanHarness

SOCIAL = ADMIN + "/api/social"


class SocialHarness(PlanHarness):
    def portal(self, method, path="", body=None):
        return self.client.request(method, SOCIAL + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def edit(self, slug, change):
        content = self.ok(self.client.get(ADMIN + "/api/page", params={"slug": slug}))["content"]
        change(content)
        return self.client.put(ADMIN + "/api/page", params={"slug": slug}, json={"content": content},
                               headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def stage(self, stage):
        return self.ok(self.portal("PUT", "/stage", {"stage": stage}))

    def words(self, **typed):
        return self.portal("PUT", "/words", {"words": typed})

    def app_state(self, web=None, **params):
        return (web or self.other_client()).get("/api/social", params=params)


class SwitchTests(SocialHarness):
    def test_the_new_app_is_off_until_the_admin_turns_it_on(self):
        self.assertEqual(self.app_state().status_code, 404)
        old_home = self.other_client().get("/").text
        self.stage("on")
        self.assertEqual(self.app_state().status_code, 200)
        self.assertNotEqual(self.other_client().get("/").text, old_home)
        self.stage("off")
        self.assertEqual(self.other_client().get("/").text, old_home)
        self.assertEqual(self.app_state().status_code, 404)

    def test_an_uploaders_shared_link_keeps_opening_the_page_it_always_did(self):
        before = self.other_client().get("/c/alpha-collection").text
        self.stage("on")
        self.assertEqual(self.other_client().get("/c/alpha-collection").text, before)

    def test_only_who_has_the_preview_link_sees_it_while_it_is_being_prepared(self):
        link = self.stage("preview")["preview"]
        friend, stranger = self.other_client(), self.other_client()
        friend.get(link)
        self.assertEqual(self.app_state(friend).status_code, 200)
        self.assertEqual(self.app_state(stranger).status_code, 404)
        self.stage("off")
        self.assertEqual(self.app_state(friend).status_code, 404)

    def test_nothing_is_unread_while_there_is_no_chat_between_people(self):
        self.stage("on")
        self.assertEqual(self.app_state().json()["unread"], 0)

    def test_the_portal_knows_when_nobody_could_register(self):
        self.assertTrue(self.ok(self.portal("GET"))["accounts_open"])
        self.ok(self.client.put(ADMIN + "/api/accounts/open", json={"on": False}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))
        self.assertFalse(self.stage("on")["accounts_open"])

    def test_a_new_preview_link_ends_the_old_one(self):
        friend = self.other_client()
        friend.get(self.stage("preview")["preview"])
        self.stage("off")
        self.stage("preview")
        self.assertEqual(self.app_state(friend).status_code, 404)

    def test_its_pages_have_addresses_that_can_be_shared_and_lead_home_while_it_is_off(self):
        paths = ("/chat", "/me", "/u/alpha-collection", "/p/alpha-collection/p-free", "/p/-/abc")
        for path in paths:
            with self.subTest(path=path):
                away = self.other_client().get(path, follow_redirects=False)
                self.assertEqual((away.status_code, away.headers["location"]), (307, "/"))
        self.stage("on")
        home = self.other_client().get("/").text
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.other_client().get(path).text, home)

    def test_an_uploaders_own_page_knows_whether_there_is_an_app_to_go_back_to(self):
        self.assertFalse(self.bootstrap(self.other_client())["site"]["social"])
        self.stage("on")
        self.assertTrue(self.bootstrap(self.other_client())["site"]["social"])

    def test_payment_and_recovery_links_keep_their_own_page(self):
        pages = {path: self.other_client().get(path).text for path in ("/payment/return", "/recover", "/verify-email")}
        self.stage("on")
        for path, before in pages.items():
            with self.subTest(path=path):
                self.assertEqual(self.other_client().get(path).text, before)


class WordTests(SocialHarness):
    def setUp(self):
        super().setUp()
        self.stage("on")

    def test_every_page_starts_from_the_shared_texts(self):
        words = self.app_state().json()["words"]
        self.assertEqual((words["locked"], words["locked_button"], words["tab_posts"]), ("这张图片上锁了", "查看订阅套餐", "动态"))

    def test_the_admin_changes_one_text_and_the_others_stay(self):
        self.ok(self.words(locked="订阅才能看哦"))
        words = self.app_state().json()["words"]
        self.assertEqual((words["locked"], words["locked_button"]), ("订阅才能看哦", "查看订阅套餐"))

    def test_an_emptied_text_goes_back_to_the_shared_one(self):
        self.ok(self.words(locked="订阅才能看哦"))
        self.ok(self.words(locked="  "))
        self.assertEqual(self.app_state().json()["words"]["locked"], "这张图片上锁了")

    def test_the_portal_lists_every_text_with_its_group_and_shared_wording(self):
        shown = self.ok(self.portal("GET"))
        listed = {field["name"]: field for field in shown["fields"]}
        public = set(self.app_state().json()["words"])
        self.assertEqual(public - set(listed), set())
        self.assertEqual({listed[name]["group"] for name in set(listed) - public}, {"导入公众号文章（只有后台看到）", "发布、隐藏和归属（只有后台看到）"})
        self.assertEqual(listed["locked"]["usual"], "这张图片上锁了")
        self.assertTrue(all(field["label"] and field["group"] for field in listed.values()))

    def test_texts_that_are_refused(self):
        for wrong in ({"locked": "长" * 200}, {"no_such_text": "x"}, {"days_left": "快到期了"}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.words(**wrong).status_code, 422)
        self.assertEqual(self.app_state().json()["words"]["locked"], "这张图片上锁了")

    def test_only_the_admin_reads_and_changes_them(self):
        stranger = self.other_client()
        self.assertEqual(stranger.get(SOCIAL).status_code, 401)
        for path, body in (("/words", {"words": {}}), ("/stage", {"stage": "off"})):
            self.assertEqual(stranger.put(SOCIAL + path, json=body).status_code, 401)


class PortalTabTests(SocialHarness):
    def test_the_portal_has_the_tab_and_its_script(self):
        portal = self.client.get(ADMIN).text
        self.assertIn('data-view="social"', portal)
        self.assertIn(f'src="{ADMIN}/social.js"', portal)
        self.assertEqual(self.client.get(ADMIN + "/social.js").status_code, 200)
