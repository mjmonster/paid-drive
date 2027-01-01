"""The name others see. The user name stays private, because it is half of the login."""
from test_social_words import SocialHarness, WordTests  # noqa: F401 (harness)

del WordTests


class NicknameTests(SocialHarness):
    def setUp(self):
        super().setUp()
        self.stage("on")

    def me(self, phone):
        return self.ok(phone.web.get("/api/social/me"))

    def rename(self, phone, name):
        return phone.web.put("/api/social/nickname", json={"nickname": name},
                             headers={"X-CSRF-Token": phone.state()["csrf_token"], "Origin": self.settings.app_url})

    def test_someone_new_has_a_made_up_name_that_does_not_give_the_user_name_away(self):
        phone = self.subscriber(name="secretlogin")
        me = self.me(phone)["user"]
        self.assertEqual(me["username"], "secretlogin")
        self.assertRegex(me["nickname"], r"^粉丝\d{4}$")
        self.assertEqual(self.me(phone)["user"]["nickname"], me["nickname"])   # the same every time

    def test_a_new_nickname_is_shown_on_every_phone(self):
        phone, other = self.subscriber(), self.phone()
        self.ok(self.rename(phone, " 糖糖不加冰 "))
        self.ok(other.login())
        self.assertEqual(self.me(other)["user"]["nickname"], "糖糖不加冰")

    def test_names_that_are_refused(self):
        phone = self.subscriber()
        usual = self.me(phone)["user"]["nickname"]
        for name in ("", "一", "长" * 21, "两\n行", "a\u200bb", "加我微信 abc123", "13800138000"):
            with self.subTest(name=name):
                self.assertEqual(self.rename(phone, name).status_code, 422)
        self.assertEqual(self.me(phone)["user"]["nickname"], usual)

    def test_nobody_else_may_take_an_uploaders_name(self):
        def named(content):
            content["profile"]["name"] = "桃桃汽水"
        self.assertEqual(self.edit("alpha-collection", named).status_code, 200)
        phone = self.subscriber()
        for name in ("桃桃汽水", "桃 桃 汽 水"):
            with self.subTest(name=name):
                self.assertEqual(self.rename(phone, name).status_code, 422)

    def test_three_changes_a_day(self):
        phone = self.subscriber()
        for name in ("第一个", "第二个", "第三个"):
            self.ok(self.rename(phone, name))
        self.assertEqual(self.rename(phone, "第四个").status_code, 429)
        self.ok(self.rename(phone, "第三个"))   # the same again is no change
        self.days = 1
        self.ok(self.rename(phone, "第四个"))

    def test_two_people_may_have_the_same_nickname(self):
        first, second = self.subscriber(), self.subscriber(name="小红")
        self.ok(self.rename(first, "糖糖"))
        self.ok(self.rename(second, "糖糖"))

    def test_only_someone_logged_in_has_one(self):
        stranger = self.phone()
        self.assertIsNone(self.me(stranger)["user"])
        self.assertEqual(self.rename(stranger, "路人甲").status_code, 401)

    def test_another_site_cannot_change_it(self):
        phone = self.subscriber()
        self.assertEqual(phone.web.put("/api/social/nickname", json={"nickname": "改掉"}).status_code, 403)
