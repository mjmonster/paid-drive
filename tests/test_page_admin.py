"""Profile page content, its paid/unpaid projection, and the hidden admin editor.

Run with ``python -m unittest discover -s tests -v`` from the project root.
"""
from dataclasses import replace
import os
import re
import unittest
from unittest.mock import patch

from app.config import Settings
from app import page as pages
from test_app import IsolatedProject

ADMIN = "/studio-k3x9Qm2vLp7wTz"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
ORIGIN = {"Origin": "http://testserver"}


class RichTextTests(unittest.TestCase):
    def test_keeps_bold_italic_and_line_breaks_and_escapes_everything_else(self):
        dirty = '<b onclick="x()">粗</b> & <em>斜</em><br><script>alert(1)</script><a href="javascript:x">链</a><div>段</div>'
        self.assertEqual(pages.sanitize_rich(dirty), "<b>粗</b> &amp; <em>斜</em><br>alert(1)链<br>段")

    def test_strong_and_i_normalise_and_unclosed_tags_are_closed(self):
        self.assertEqual(pages.sanitize_rich("<strong>a<i>b"), "<b>a<em>b</em></b>")


class PageModelTests(IsolatedProject):
    def setUp(self):
        super().setUp()
        self.collection = dict(self.collections[0], subtitle="", description="说明", creator="作者")

    def test_seed_puts_previews_in_a_free_post_and_the_rest_in_a_locked_post(self):
        content = pages.seed(self.collection)
        free, locked = content["posts"]
        self.assertEqual((free["locked"], free["items"]), (False, ["image-1", "image-2", "image-3"]))
        self.assertEqual((locked["locked"], locked["items"]), (True, ["image-4", "image-5"]))
        self.assertEqual(content["price_cents"], 1200)

    def test_every_button_and_popup_label_is_editable_and_survives_validation(self):
        content = pages.seed(self.collection)
        content["profile"]["unlock_label"] = "解锁微信"
        content["offer"].update(count_label="个好友已过", dock_button="付门槛")
        content["feed"]["lock_button"] = "付个门槛看全文"
        content["checkout"] = {"title": "付个门槛，加我微信", "subtitle": "68 块，不是买课", "note": "过门不退哦，想清楚呀"}
        clean = pages.validate(content, self.collection, media_kinds={})
        self.assertEqual(clean["profile"]["unlock_label"], "解锁微信")
        self.assertEqual((clean["offer"]["count_label"], clean["offer"]["dock_button"]), ("个好友已过", "付门槛"))
        self.assertEqual(clean["feed"]["lock_button"], "付个门槛看全文")
        self.assertEqual(clean["checkout"], content["checkout"])

    def test_content_saved_before_the_new_labels_still_validates(self):
        content = pages.seed(self.collection)
        for section, key in (("profile", "unlock_label"), ("offer", "count_label"), ("offer", "dock_button"), ("feed", "lock_button")):
            del content[section][key]
        del content["checkout"]
        clean = pages.validate(content, self.collection, media_kinds={})
        self.assertEqual(clean["offer"]["count_label"], "人已解锁")

    def test_count_text_and_post_notes_are_free_text_with_optional_real_count(self):
        content = pages.seed(self.collection)
        content["offer"]["count_text"] = "1,284 个好友已过（占位符）"
        content["posts"][1]["note"] = "这条 3,102 人已过（占位符）"
        clean = pages.validate(content, self.collection, media_kinds={})
        view = pages.for_viewer(clean, self.collection, unlocked=False, payer_count=2)
        self.assertEqual(view["offer"]["count_text"], "1,284 个好友已过（占位符）")
        self.assertEqual(view["posts"][1]["note"], "这条 3,102 人已过（占位符）")
        clean["offer"]["count_text"] = "{n} 个好友已过"
        self.assertEqual(pages.for_viewer(clean, self.collection, unlocked=False, payer_count=1284)["offer"]["count_text"], "1,284 个好友已过")

    def test_one_post_may_be_pinned_and_keeps_its_place_in_the_list(self):
        content = pages.seed(self.collection)
        content["posts"][1]["pinned"] = True
        clean = pages.validate(content, self.collection, media_kinds={})
        self.assertEqual([(p["id"], p["pinned"]) for p in clean["posts"]], [("p-free", False), ("p-paid-1", True)])
        content["posts"][0]["pinned"] = True
        with self.assertRaisesRegex(ValueError, "置顶"):
            pages.validate(content, self.collection, media_kinds={})

    def test_free_post_may_not_show_a_paid_image(self):
        content = pages.seed(self.collection)
        content["posts"][0]["items"].append("image-5")
        with self.assertRaisesRegex(ValueError, "公开动态"):
            pages.validate(content, self.collection, media_kinds={})

    def test_after_payment_button_side_icon_and_support_are_editable(self):
        content = pages.seed(self.collection)
        content["profile"]["paid_label"] = "加我微信"
        content["profile"]["side_button"].update(label="抖音", icon="ico", image="pop")
        content["support"] = {"label": "找我", "title": "有问题找我", "text": "付款或打不开都可以", "qr": "kf"}
        kinds = {"ico": "public", "pop": "public", "kf": "public"}
        clean = pages.validate(content, self.collection, media_kinds=kinds)
        self.assertEqual(clean["profile"]["paid_label"], "加我微信")
        self.assertEqual(clean["profile"]["side_button"], {"label": "抖音", "icon": "ico", "image": "pop"})
        self.assertEqual(clean["support"], content["support"])
        visitor = pages.for_viewer(clean, self.collection, unlocked=False, payer_count=0)
        self.assertEqual(visitor["support"]["qr"], "kf")  # needed before paying
        content["support"]["qr"] = "secret"
        with self.assertRaisesRegex(ValueError, "公开"):
            pages.validate(content, self.collection, media_kinds={**kinds, "secret": "private"})

    def test_page_saved_before_these_fields_gets_the_old_wording(self):
        clean = pages.validate(pages.seed(self.collection), self.collection, media_kinds={})
        self.assertEqual(clean["profile"]["paid_label"], "联系方式")
        self.assertIsNone(clean["profile"]["side_button"]["icon"])
        self.assertEqual((clean["support"]["label"], clean["support"]["title"], clean["support"]["qr"]), ("联系客服", "联系客服", None))

    def test_highlights_are_validated_and_passed_to_viewer(self):
        content = pages.seed(self.collection)
        content["profile"]["highlights"] = [
            {"icon": "tag", "title": "闲置出售", "sub": "小裙子·玩偶·周边"},
            {"icon": "chat", "title": "语音聊天", "sub": "加上微信好友，可语音聊天"},
            {"icon": "bogus", "title": "非法图标回落", "sub": ""},
            {"title": "", "sub": ""},
        ]
        clean = pages.validate(content, self.collection, media_kinds={})
        self.assertEqual(clean["profile"]["highlights"], [
            {"icon": "tag", "title": "闲置出售", "sub": "小裙子·玩偶·周边"},
            {"icon": "chat", "title": "语音聊天", "sub": "加上微信好友，可语音聊天"},
            {"icon": "tag", "title": "非法图标回落", "sub": ""},
        ])
        visitor = pages.for_viewer(clean, self.collection, unlocked=False, payer_count=0)
        self.assertEqual(visitor["profile"]["highlights"][1]["title"], "语音聊天")

    def test_too_many_highlights_rejected(self):
        content = pages.seed(self.collection)
        content["profile"]["highlights"] = [{"title": f"卖点{i}", "sub": ""} for i in range(5)]
        with self.assertRaisesRegex(ValueError, "卖点徽章"):
            pages.validate(content, self.collection, media_kinds={})

    def test_switched_off_highlights_are_kept_for_the_admin_and_never_sent_to_visitors(self):
        content = pages.seed(self.collection)
        content["profile"].update(highlights=[{"icon": "chat", "title": "语音聊天", "sub": "加微信"}], highlights_on=False)
        clean = pages.validate(content, self.collection, media_kinds={})
        self.assertIs(clean["profile"]["highlights_on"], False)
        self.assertEqual(clean["profile"]["highlights"][0]["title"], "语音聊天")
        visitor = pages.for_viewer(clean, self.collection, unlocked=False, payer_count=0)
        self.assertEqual(visitor["profile"]["highlights"], [])

    def test_highlights_saved_before_the_switch_existed_stay_on(self):
        content = pages.seed(self.collection)
        content["profile"]["highlights"] = [{"icon": "tag", "title": "闲置出售", "sub": ""}]
        content["profile"].pop("highlights_on", None)
        visitor = pages.for_viewer(content, self.collection, unlocked=False, payer_count=0)
        self.assertEqual(len(visitor["profile"]["highlights"]), 1)
        self.assertIs(pages.validate(content, self.collection, media_kinds={})["profile"]["highlights_on"], True)

    def test_old_page_without_highlights_still_validates(self):
        content = pages.seed(self.collection)
        del content["profile"]["highlights"]
        clean = pages.validate(content, self.collection, media_kinds={})
        self.assertEqual(clean["profile"]["highlights"], [])

    def test_posts_take_uploaded_images_public_when_free_and_private_when_locked(self):
        content = pages.seed(self.collection)
        content["posts"][0]["items"] = ["image-1", {"media": "pub"}]
        content["posts"][1]["items"] = [{"media": "priv"}, "image-4"]
        clean = pages.validate(content, self.collection, media_kinds={"pub": "public", "priv": "private"})
        self.assertEqual(clean["posts"][0]["items"], ["image-1", {"media": "pub"}])
        self.assertEqual(clean["posts"][1]["items"], [{"media": "priv"}, "image-4"])
        for post, kinds, reason in ((0, {"x": "private"}, "公开"), (1, {"x": "public"}, "私密"), (1, {}, "不存在")):
            with self.subTest(post=post, kinds=kinds):
                content = pages.seed(self.collection)
                content["posts"][post]["items"] = [{"media": "x"}]
                with self.assertRaisesRegex(ValueError, reason):
                    pages.validate(content, self.collection, media_kinds=kinds)

    def test_page_saved_before_the_other_creators_row_still_renders(self):
        content = pages.seed(self.collection)
        del content["peers"]
        view = pages.for_viewer(content, self.collection, unlocked=False, payer_count=0)
        self.assertEqual(view["peers"], {"title": "其他UP主", "note": "点一下，去他们主页看看", "items": []})
        self.assertEqual(pages.validate(content, self.collection, media_kinds={})["peers"]["title"], "其他UP主")

    def test_unknown_image_and_wrong_media_visibility_are_rejected(self):
        content = pages.seed(self.collection)
        content["posts"][1]["items"] = ["nope"]
        with self.assertRaises(ValueError):
            pages.validate(content, self.collection, media_kinds={})
        content = pages.seed(self.collection)
        content["contact"]["qr"] = "m1"
        with self.assertRaisesRegex(ValueError, "私密"):
            pages.validate(content, self.collection, media_kinds={"m1": "public"})
        content = pages.seed(self.collection)
        content["profile"]["avatar"] = "m2"
        with self.assertRaisesRegex(ValueError, "公开"):
            pages.validate(content, self.collection, media_kinds={"m2": "private"})


class AdminHarness(IsolatedProject):
    password = "correct horse battery staple"

    def setUp(self):
        super().setUp()
        self.start_app(replace(self.settings, admin_path=ADMIN))
        from app.auth import create_admin
        create_admin(self.app.state.db, "owner", self.password)

    def login(self, client=None, password=None):
        client = client or self.client
        response = client.post(ADMIN + "/api/login", json={"username": "owner", "password": password or self.password}, headers=ORIGIN)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["csrf_token"]

    def admin_page(self, client=None):
        client = client or self.client
        response = client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def save(self, content, csrf, client=None):
        client = client or self.client
        return client.put(ADMIN + "/api/page", params={"slug": "alpha-collection"}, json={"content": content},
                          headers={"X-CSRF-Token": csrf, **ORIGIN})

    def upload(self, csrf, body=PNG, kind="public", content_type="image/png"):
        return self.client.post(ADMIN + "/api/uploads", params={"slug": "alpha-collection", "kind": kind}, content=body,
                                headers={"X-CSRF-Token": csrf, "Content-Type": content_type, **ORIGIN})


class ViewerProjectionTests(AdminHarness):
    def test_visitor_sees_free_posts_but_not_locked_text_images_or_contact(self):
        page = self.bootstrap()["page"]
        free, locked = page["posts"]
        self.assertEqual(free["items"], ["image-1", "image-2", "image-3"])
        self.assertNotIn("hidden_text", locked)
        self.assertEqual((locked["items"], locked["locked_count"]), ([], 2))
        self.assertIsNone(page["contact"])

    def test_buyer_sees_locked_text_images_and_contact_card(self):
        self.buy_demo()
        page = self.bootstrap()["page"]
        locked = page["posts"][1]
        self.assertEqual(locked["items"], ["image-4", "image-5"])
        self.assertIn("hidden_text", locked)
        self.assertIsNotNone(page["contact"])

    def test_uploaded_image_in_a_locked_post_reaches_buyers_only(self):
        csrf = self.login()
        content = self.admin_page()["content"]
        media = self.upload(csrf, kind="private").json()["id"]
        content["posts"][1]["items"].append({"media": media})
        self.assertEqual(self.save(content, csrf).status_code, 200)
        locked = self.bootstrap()["page"]["posts"][1]
        self.assertEqual((locked["items"], locked["locked_count"]), ([], 3))
        self.assertEqual(self.client.get(f"/page-media/{media}").status_code, 403)
        self.buy_demo()
        self.assertIn({"media": media}, self.bootstrap()["page"]["posts"][1]["items"])
        self.assertEqual(self.client.get(f"/page-media/{media}").status_code, 200)

    def test_payer_count_counts_only_live_unrevoked_purchases_and_can_be_hidden(self):
        self.assertEqual(self.bootstrap()["page"]["payer_count"], 0)
        self.buy_demo()
        self.buy_demo(client=self.other_client())
        self.buy_demo("beta", client=self.other_client())  # another collection does not count
        self.assertEqual(self.bootstrap()["page"]["payer_count"], 2)
        self.execute("UPDATE purchases SET revoked_at=1 WHERE rowid=(SELECT MIN(rowid) FROM purchases)")
        self.assertEqual(self.bootstrap()["page"]["payer_count"], 1)
        csrf = self.login()
        content = self.admin_page()["content"]
        content["offer"]["show_count"] = False
        self.assertEqual(self.save(content, csrf).status_code, 200)
        self.assertIsNone(self.bootstrap()["page"]["payer_count"])

    def test_edited_price_is_what_the_next_order_charges(self):
        csrf = self.login()
        content = self.admin_page()["content"]
        content["price_cents"] = 6800
        self.assertEqual(self.save(content, csrf).status_code, 200)
        self.assertEqual(self.bootstrap()["collection"]["price_cents"], 6800)
        self.buy_demo()
        self.assertEqual(self.rows("SELECT amount_cents FROM orders")[0]["amount_cents"], 6800)


class AdminAccessTests(AdminHarness):
    def test_admin_is_absent_without_admin_path_and_obvious_paths_never_exist(self):
        for path in ("/admin", "/api/admin/page", "/login", "/admin/login"):
            self.assertEqual(self.client.get(path).status_code, 404, path)
        self.start_app(replace(self.settings, admin_path=""))
        self.assertEqual(self.client.get(ADMIN).status_code, 404)

    def test_admin_path_must_be_unguessable_and_not_shadow_a_public_route(self):
        for bad in ("/admin", "/ab/cd", "/api/k3x9Qm2vLp7wTzqq", "/assets-k3x9Qm2vLp7w", "/a//bcdefghij",
                    "/abc/../defgh", "/qwerty/9137/", "/c/qwerty9137"):
            with self.subTest(bad), self.assertRaises(ValueError):
                replace(self.settings, admin_path=bad).validate()

    def test_multi_segment_admin_path_is_accepted_and_the_leading_slash_is_optional(self):
        with patch.dict(os.environ, {"ADMIN_PATH": "qwerty/9137"}, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.admin_path, "/qwerty/9137")
        settings.validate()

    def test_portal_page_is_served_but_not_indexed(self):
        response = self.client.get(ADMIN)
        self.assertEqual(response.status_code, 200)
        self.assertIn("noindex", response.headers["x-robots-tag"])

    def test_login_failures_look_identical_and_are_rate_limited(self):
        wrong = self.client.post(ADMIN + "/api/login", json={"username": "owner", "password": "nope-nope-nope"}, headers=ORIGIN)
        unknown = self.client.post(ADMIN + "/api/login", json={"username": "ghost", "password": "nope-nope-nope"}, headers=ORIGIN)
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertEqual(wrong.json(), unknown.json())
        codes = [self.client.post(ADMIN + "/api/login", json={"username": "owner", "password": "x" * 12}, headers=ORIGIN).status_code
                 for _ in range(10)]
        self.assertIn(429, codes)
        locked_out = self.client.post(ADMIN + "/api/login", json={"username": "owner", "password": self.password}, headers=ORIGIN)
        self.assertEqual(locked_out.status_code, 429)

    def test_every_tab_stays_in_sight_however_many_there_are(self):
        # A row that scrolls sideways without a scrollbar hid 「数据」 as soon as two more tabs were added.
        rules = " ".join(re.findall(r"(?m)^\.toolbar \.seg\{([^}]*)\}", self.client.get(ADMIN + "/editor.css").text))
        self.assertIn("flex-wrap:wrap", rules)
        self.assertNotIn("overflow", rules)

    def test_session_cookie_is_scoped_to_the_hidden_path(self):
        self.login()
        cookie = next(c for c in self.client.cookies.jar if c.name == "paiddrive_admin")
        self.assertEqual(cookie.path, ADMIN)
        self.assertTrue(cookie.has_nonstandard_attr("HttpOnly"))

    def test_editing_needs_an_admin_session_and_csrf(self):
        self.assertEqual(self.client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"}).status_code, 401)
        csrf = self.login()
        content = self.admin_page()["content"]
        self.assertEqual(self.save(content, "wrong").status_code, 403)
        other = self.other_client()
        self.assertEqual(self.save(content, csrf, client=other).status_code, 401)

    def test_logout_ends_the_session(self):
        csrf = self.login()
        self.client.post(ADMIN + "/api/logout", headers={"X-CSRF-Token": csrf, **ORIGIN})
        self.assertEqual(self.client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"}).status_code, 401)


class AdminEditingTests(AdminHarness):
    def test_saved_text_is_sanitised_and_shown_to_visitors(self):
        csrf = self.login()
        content = self.admin_page()["content"]
        content["profile"]["bio"] = "你好<b>朋友</b><img src=x onerror=alert(1)><script>x</script>"
        content["profile"]["tags"] = ["#风景", "#慢生活"]
        response = self.save(content, csrf)
        self.assertEqual(response.status_code, 200, response.text)
        page = self.bootstrap()["page"]
        self.assertEqual(page["profile"]["bio"], "你好<b>朋友</b>x")
        self.assertEqual(page["profile"]["tags"], ["#风景", "#慢生活"])

    def test_invalid_content_is_refused_with_a_reason(self):
        csrf = self.login()
        content = self.admin_page()["content"]
        content["posts"][0]["items"].append("image-5")
        response = self.save(content, csrf)
        self.assertEqual(response.status_code, 422)
        self.assertIn("公开动态", response.json()["detail"])

    def test_uploads_accept_images_only_within_the_size_limit(self):
        csrf = self.login()
        self.assertEqual(self.upload(csrf).status_code, 200)
        self.assertEqual(self.upload(csrf, b"<svg onload=alert(1)>", content_type="image/svg+xml").status_code, 415)
        self.assertEqual(self.upload(csrf, b"<html>", content_type="image/png").status_code, 415)
        self.assertEqual(self.upload(csrf, PNG.ljust(5 * 1024 * 1024, b"\x00")).status_code, 200)
        self.assertEqual(self.upload(csrf, PNG.ljust(5 * 1024 * 1024 + 1, b"\x00")).status_code, 413)

    def test_private_contact_qr_is_only_served_to_buyers(self):
        csrf = self.login()
        public_id = self.upload(csrf).json()["id"]
        private_id = self.upload(csrf, kind="private").json()["id"]
        content = self.admin_page()["content"]
        content["profile"]["avatar"] = public_id
        content["contact"]["qr"] = private_id
        self.assertEqual(self.save(content, csrf).status_code, 200)
        visitor = self.other_client()
        self.assertEqual(visitor.get(f"/page-media/{public_id}").status_code, 200)
        self.assertEqual(visitor.get(f"/page-media/{private_id}").status_code, 403)
        self.buy_demo(client=visitor)
        served = visitor.get(f"/page-media/{private_id}")
        self.assertEqual((served.status_code, served.headers["content-type"], served.content), (200, "image/png", PNG))

    def test_admin_can_preview_paid_images_without_buying(self):
        self.login()
        data = self.admin_page()
        self.assertEqual(self.client.get(ADMIN + "/api/items/alpha/v1/image-5").status_code, 200)
        self.assertEqual(self.client.get("/media/alpha/v1/image-5").status_code, 403)
        self.assertEqual(len(data["collection"]["items"]), 5)


class AdminFromEnvironmentTests(IsolatedProject):
    """The admin account can be preset in .env, so deploying needs no CLI step."""

    def login(self, username, password):
        return self.client.post(ADMIN + "/api/login", json={"username": username, "password": password}, headers=ORIGIN)

    def test_admin_from_env_is_created_at_startup_and_env_password_stays_authoritative(self):
        settings = replace(self.settings, admin_path=ADMIN, admin_username="editor01", admin_password="first-password-123")
        self.start_app(settings)
        self.assertEqual(self.login("editor01", "first-password-123").status_code, 200)
        self.start_app(replace(settings, admin_password="second-password-456"))  # restart with a changed .env
        self.assertEqual(self.login("editor01", "first-password-123").status_code, 401)
        self.assertEqual(self.login("editor01", "second-password-456").status_code, 200)
        self.assertEqual(len(self.rows("SELECT id FROM admins")), 1)

    def test_half_configured_or_weak_env_admin_is_refused(self):
        for overrides in ({"admin_username": "editor01"}, {"admin_password": "long-enough-pass"},
                          {"admin_username": "editor01", "admin_password": "short"},
                          {"admin_username": "editor01", "admin_password": "long-enough-pass", "admin_path": ""}):
            with self.subTest(overrides), self.assertRaises(ValueError):
                replace(self.settings, **{"admin_path": ADMIN, **overrides}).validate()

    def test_admin_password_never_appears_in_settings_repr(self):
        settings = replace(self.settings, admin_username="editor01", admin_password="secret-value-123", zpay_key="zk-secret")
        self.assertNotIn("secret-value-123", repr(settings))
        self.assertNotIn("zk-secret", repr(settings))


class PageSeedFileTests(IsolatedProject):
    """A page committed under content/pages/ is what a fresh server starts with."""

    def write_seed(self, **changes):
        seed = pages.seed(dict(self.collections[0], creator="作者", subtitle="", description=""))
        seed["profile"]["name"] = "豆包不是沙包"
        seed["profile"]["avatar"] = {"file": "alpha/avatar.png"}
        seed["contact"]["qr"] = {"file": "alpha/qr.png"}
        seed.update(changes)
        folder = self.content / "pages" / "alpha"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "avatar.png").write_bytes(PNG)
        (folder / "qr.png").write_bytes(PNG + b"qr")
        (self.content / "pages" / "alpha.json").write_text(__import__("json").dumps(seed, ensure_ascii=False), "utf-8")
        return seed

    def test_fresh_server_starts_with_the_committed_page_and_its_images(self):
        self.write_seed()
        self.start_app()
        page = self.bootstrap()["page"]
        self.assertEqual(page["profile"]["name"], "豆包不是沙包")
        avatar = self.client.get(f"/page-media/{page['profile']['avatar']}")
        self.assertEqual((avatar.status_code, avatar.content), (200, PNG))
        self.buy_demo()
        qr = self.bootstrap()["page"]["contact"]["qr"]
        self.assertEqual(self.other_client().get(f"/page-media/{qr}").status_code, 403)  # contact QR stays private

    def test_committed_page_carries_post_uploads_side_icon_and_support_qr_through_export(self):
        seed = self.write_seed()
        folder = self.content / "pages" / "alpha"
        for name in ("icon", "kf", "free", "paid"):
            (folder / f"{name}.png").write_bytes(PNG + name.encode())
        seed["profile"]["side_button"].update(label="抖音", icon={"file": "alpha/icon.png"})
        seed["support"] = {"label": "找我", "title": "客服", "text": "", "qr": {"file": "alpha/kf.png"}}
        seed["posts"][0]["items"].append({"media": {"file": "alpha/free.png"}})
        seed["posts"][1]["items"].append({"media": {"file": "alpha/paid.png"}})
        self.write_seed(**seed)
        for name in ("icon", "kf", "free", "paid"):
            (folder / f"{name}.png").write_bytes(PNG + name.encode())
        self.start_app()

        def check(page, client, bought):
            fetch = lambda media_id: client.get(f"/page-media/{media_id}")
            self.assertEqual(fetch(page["profile"]["side_button"]["icon"]).content, PNG + b"icon")
            self.assertEqual(fetch(page["support"]["qr"]).content, PNG + b"kf")
            self.assertEqual(fetch(page["posts"][0]["items"][-1]["media"]).content, PNG + b"free")
            if bought:
                self.assertEqual(fetch(page["posts"][1]["items"][-1]["media"]).content, PNG + b"paid")
            else:
                self.assertEqual(page["posts"][1]["items"], [])
        check(self.bootstrap()["page"], self.client, bought=False)
        self.buy_demo()
        check(self.bootstrap()["page"], self.client, bought=True)

        import shutil
        (self.content / "pages" / "alpha.json").unlink()
        shutil.rmtree(folder)
        with self.app.state.db.connection() as con:
            pages.export_seed(con, self.app.state.catalog.get("alpha"), self.content)
        self.start_app(replace(self.settings, database_path=self.root / "fresh.sqlite3"))
        check(self.bootstrap()["page"], self.client, bought=False)
        self.buy_demo()
        check(self.bootstrap()["page"], self.client, bought=True)

    def test_admin_edits_survive_a_restart_with_the_seed_still_present(self):
        self.write_seed()
        self.start_app(replace(self.settings, admin_path=ADMIN, admin_username="owner", admin_password="long-enough-pass"))
        csrf = self.client.post(ADMIN + "/api/login", json={"username": "owner", "password": "long-enough-pass"}, headers=ORIGIN).json()["csrf_token"]
        content = self.client.get(ADMIN + "/api/page", params={"slug": "alpha-collection"}).json()["content"]
        content["profile"]["name"] = "改过的名字"
        self.client.put(ADMIN + "/api/page", params={"slug": "alpha-collection"}, json={"content": content},
                        headers={"X-CSRF-Token": csrf, **ORIGIN})
        self.start_app()
        self.assertEqual(self.bootstrap()["page"]["profile"]["name"], "改过的名字")
        self.assertEqual(len(self.rows("SELECT id FROM page_media")), 2)  # not re-imported

    def test_a_broken_seed_stops_startup_with_a_reason(self):
        for label, changes in (("paid image in free post", {"posts": [{"locked": False, "items": ["image-5"]}]}),
                               ("missing file", {"cover": {"image": {"file": "alpha/nope.png"}}}),
                               ("escaping path", {"cover": {"image": {"file": "../collections.json"}}})):
            with self.subTest(label):
                self.write_seed(**changes)
                with self.assertRaises(ValueError):
                    self.start_app(replace(self.settings, database_path=self.root / f"{label}.sqlite3"))

    def test_export_writes_a_seed_that_a_fresh_server_reproduces(self):
        self.write_seed()
        self.start_app()
        before = self.bootstrap()["page"]
        (self.content / "pages" / "alpha.json").unlink()
        import shutil
        shutil.rmtree(self.content / "pages" / "alpha")
        with self.app.state.db.connection() as con:
            pages.export_seed(con, self.app.state.catalog.get("alpha"), self.content)
        self.start_app(replace(self.settings, database_path=self.root / "fresh.sqlite3"))
        after = self.bootstrap()["page"]
        strip = lambda p: {k: v for k, v in p.items() if k not in {"profile", "contact", "payer_count"}}
        self.assertEqual(strip(before), strip(after))
        self.assertEqual(after["profile"]["name"], "豆包不是沙包")
        self.assertEqual(self.client.get(f"/page-media/{after['profile']['avatar']}").content, PNG)


class AdminAccountTests(IsolatedProject):
    def test_password_is_stored_as_a_salted_hash_and_usernames_are_unique(self):
        from app.auth import create_admin, verify_password
        from app.db import Database
        db = Database(self.settings.database_path)
        create_admin(db, "owner", "a long passphrase")
        stored = self.rows("SELECT password_hash FROM admins")[0]["password_hash"]
        self.assertNotIn("a long passphrase", stored)
        self.assertTrue(verify_password("a long passphrase", stored))
        self.assertFalse(verify_password("a long passphrasE", stored))
        with self.assertRaises(ValueError):
            create_admin(db, "owner", "another passphrase")
        with self.assertRaises(ValueError):
            create_admin(db, "second", "short")


if __name__ == "__main__":
    unittest.main()


class UnlimitedPostImagesTests(AdminHarness):
    def test_a_locked_post_holds_any_number_of_pictures_and_buyers_see_them_all(self):
        csrf = self.login()
        content = self.admin_page()["content"]
        uploads = [self.upload(csrf, kind="private").json()["id"] for _ in range(30)]
        content["posts"][1]["items"] = ["image-4", "image-5"] + [{"media": m} for m in uploads]
        saved = self.save(content, csrf)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.bootstrap()["page"]["posts"][1]["locked_count"], 32)
        self.buy_demo()
        self.assertEqual(len(self.bootstrap()["page"]["posts"][1]["items"]), 32)

    def test_a_large_page_save_is_accepted_but_public_requests_stay_small(self):
        csrf = self.login()
        content = self.admin_page()["content"]
        for n in range(12):
            content["posts"].append({"id": f"long-{n}", "time": "", "text": "长" * 2000, "locked": True, "hidden_text": "", "items": []})
        saved = self.save(content, csrf)
        self.assertEqual(saved.status_code, 200, saved.text)
        big = self.post("/api/stats/event", {"collection_id": "alpha", "kind": "view", "pad": "x" * 20000})
        self.assertEqual(big.status_code, 413)


class LockedPostPreviewTests(AdminHarness):
    """In a locked post the admin marks pictures anyone may see; the rest need a purchase."""

    def setUp(self):
        super().setUp()
        self.csrf = self.login()
        self.content = self.admin_page()["content"]
        self.shown, self.hidden = (self.upload(self.csrf, kind="private").json()["id"] for _ in range(2))
        self.content["posts"][1]["items"] = [{"item": "image-4", "preview": True}, "image-5",
                                             {"media": self.shown, "preview": True}, {"media": self.hidden}]
        saved = self.save(self.content, self.csrf)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.visitor = self.other_client()

    def test_visitors_get_only_the_previews_and_a_count_of_the_rest(self):
        locked = self.bootstrap(self.visitor)["page"]["posts"][1]
        self.assertEqual(locked["items"], [{"item": "image-4", "preview": True}, {"media": self.shown, "preview": True}])
        self.assertEqual(locked["locked_count"], 2)
        self.assertNotIn("hidden_text", locked)

    def test_the_page_gets_a_link_only_for_preview_collection_pictures(self):
        urls = {item["id"]: item["url"] for item in self.bootstrap(self.visitor)["collection"]["items"]}
        self.assertEqual(urls["image-4"], "/media/alpha/v1/image-4")
        self.assertIsNone(urls["image-5"])

    def test_preview_pictures_load_for_anyone_and_the_rest_stay_locked(self):
        for url in ("/media/alpha/v1/image-4", f"/page-media/{self.shown}"):
            with self.subTest(url=url):
                response = self.visitor.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.headers["cache-control"].startswith("private"))
        for url in ("/media/alpha/v1/image-5", f"/page-media/{self.hidden}"):
            with self.subTest(url=url):
                self.assertEqual(self.visitor.get(url).status_code, 403)

    def test_unmarking_a_preview_locks_it_again(self):
        self.content["posts"][1]["items"] = ["image-4", "image-5", {"media": self.shown}, {"media": self.hidden}]
        self.assertEqual(self.save(self.content, self.csrf).status_code, 200)
        self.assertEqual(self.visitor.get("/media/alpha/v1/image-4").status_code, 403)
        self.assertEqual(self.visitor.get(f"/page-media/{self.shown}").status_code, 403)
        self.assertEqual(self.bootstrap(self.visitor)["page"]["posts"][1]["locked_count"], 4)

    def test_buyers_see_every_picture(self):
        self.buy_demo(client=self.visitor)
        self.assertEqual(len(self.bootstrap(self.visitor)["page"]["posts"][1]["items"]), 4)
        self.assertEqual(self.visitor.get(f"/page-media/{self.hidden}").status_code, 200)


class PreviewValidationTests(PageModelTests.__base__):
    def setUp(self):
        super().setUp()
        self.collection = dict(self.collections[0], subtitle="", description="", creator="作者")

    def test_free_posts_drop_the_preview_flag_and_still_refuse_paid_pictures(self):
        content = pages.seed(self.collection)
        content["posts"][0]["items"] = [{"item": "image-1", "preview": True}, {"media": "pub", "preview": True}]
        clean = pages.validate(content, self.collection, media_kinds={"pub": "public"})
        self.assertEqual(clean["posts"][0]["items"], ["image-1", {"media": "pub"}])
        content["posts"][0]["items"] = [{"item": "image-5", "preview": True}]
        with self.assertRaisesRegex(ValueError, "公开动态"):
            pages.validate(content, self.collection, media_kinds={})

    def test_unknown_collection_pictures_are_refused_in_either_form(self):
        content = pages.seed(self.collection)
        content["posts"][1]["items"] = [{"item": "nope", "preview": True}]
        with self.assertRaisesRegex(ValueError, "已不在合集中"):
            pages.validate(content, self.collection, media_kinds={})
