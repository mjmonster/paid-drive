"""Who may open what: every kind of buyer against everything that is sold, through the public site.

What people already paid for must survive every change to how access is decided, so this table is written out by hand.
"""
import unittest

from test_page_admin import ADMIN
from test_tiers import TierHarness

EVERYTHING = {"paid picture", "ZIP", "paid text", "uploaded picture", "video", "video link", "WeChat ID", "WeChat code"}
POSTS = EVERYTHING - {"WeChat ID", "WeChat code"}
VIDEO = "5" * 32


class WhoOpensWhatTests(TierHarness):
    def setUp(self):
        super().setUp()
        content = self.admin_page()["content"]
        self.picture = self.upload(self.csrf, kind="private").json()["id"]
        locked = content["posts"][1]
        locked["hidden_text"] = "paid words"
        locked["items"].append({"media": self.picture})
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        self.execute("INSERT INTO videos(id,collection_id,kind,status,seconds,created_at) VALUES(?,'alpha','private','ready',1,0)", (VIDEO,))
        self.app.state.videos.file(VIDEO).parent.mkdir(exist_ok=True)   # no ffmpeg needed: only who gets the file matters here
        self.app.state.videos.file(VIDEO).write_bytes(b"a converted video")

    def opens(self, client, version="v1") -> set:
        view = self.view(client)
        answers = {"paid picture": client.get(f"/media/alpha/{version}/image-5"), "ZIP": client.get(f"/files/alpha/{version}/download"),
                   "uploaded picture": client.get(f"/page-media/{self.picture}"), "video": client.get(f"/video/{VIDEO}"),
                   "video link": self.post(f"/api/videos/{VIDEO}/link", client=client), "WeChat code": client.get(f"/page-media/{self.qr}")}
        self.assertLessEqual({answer.status_code for answer in answers.values()}, {200, 403})
        found = {name for name, answer in answers.items() if answer.status_code == 200}
        if view["page"]["posts"][1].get("hidden_text") == "paid words":
            found.add("paid text")
        if (view["page"]["contact"] or {}).get("wechat_id") == "wx-secret":
            found.add("WeChat ID")
        return found

    def bought(self, *tiers, change=None):
        client = self.other_client()
        for tier in tiers:
            order = self.order(tier, client=client)
            self.assertEqual(order.status_code, 200, order.text)
            if change:
                self.execute(change, (order.json()["id"],))
        return client

    def test_what_each_buyer_opens(self):
        for who, client, level, expected in (
            ("a visitor", self.other_client(), None, set()),
            ("bought the posts", self.bought("content"), "content", POSTS),
            ("bought WeChat", self.bought("wechat"), "wechat", EVERYTHING),
            ("bought the posts, then WeChat", self.bought("content", "wechat"), "wechat", EVERYTHING),
            ("bought before there were price levels", self.bought("wechat", change="UPDATE orders SET tier=NULL WHERE id=?"), "wechat", EVERYTHING),
            ("bought, then was revoked", self.bought("wechat", change="UPDATE purchases SET revoked_at=1 WHERE order_id=?"), None, set()),
            ("has not paid yet", self.bought("wechat", change="UPDATE orders SET status='pending' WHERE id=?"), None, set()),
            ("paid with play money, on the real site", self.bought("wechat", change="UPDATE orders SET mode='live' WHERE id=?"), None, set()),
        ):
            with self.subTest(who=who):
                self.assertEqual(self.opens(client), expected)
                access = self.view(client)["access"]
                self.assertEqual((access["unlocked"], access["level"]), (bool(expected), level))

    def test_one_uploaders_buyer_opens_nothing_of_another(self):
        client = self.other_client()
        self.buy_demo("beta", client=client)
        self.assertEqual(self.opens(client), set())

    def test_only_the_wechat_level_revoked_leaves_the_posts(self):
        client = self.bought("content")
        wechat = self.order("wechat", client=client).json()
        self.execute("UPDATE purchases SET revoked_at=1 WHERE order_id=?", (wechat["id"],))
        self.assertEqual(self.opens(client), POSTS)

    def test_a_newer_set_of_files_is_not_part_of_an_older_purchase(self):
        client = self.bought("content")
        self.collections[0]["version"] = "v2"
        self.write_catalog()
        self.start_app()
        returning = self.other_client()
        returning.cookies.update(client.cookies)
        self.assertEqual(self.view(returning)["collection"]["version"], "v1")
        self.assertEqual(self.opens(returning), POSTS)
        self.assertEqual(self.opens(returning, "v2"), POSTS - {"paid picture", "ZIP"})
        self.assertEqual(self.order("content", client=returning).status_code, 200)   # so it may be bought
        self.assertEqual(self.opens(returning, "v2"), POSTS)


class PortalIsClosedTests(TierHarness):
    OPEN = {ADMIN + "/api/login"}

    def test_every_part_of_the_portal_refuses_strangers_and_forged_changes(self):
        """Read from the app itself, so a route added later is checked too."""
        stranger, checked = self.other_client(), 0
        for path, methods in ((r.path, r.methods) for r in self.app.routes if getattr(r, "methods", None)):
            if not path.startswith(ADMIN + "/api/") or path in self.OPEN:
                continue
            url = path.replace("{message_id}", "1").replace("{memory_id}", "1").replace("{rating_id}", "1")
            for method in methods - {"HEAD"}:
                with self.subTest(route=f"{method} {path}"):
                    checked += 1
                    body = {} if method == "GET" else {"json": {}}
                    self.assertIn(stranger.request(method, url, **body).status_code, {401, 422})   # 422: the form is checked before anyone is asked
                    if method != "GET":
                        self.assertIn(self.client.request(method, url, **body).status_code, {403, 422})
        self.assertGreater(checked, 50)


if __name__ == "__main__":
    unittest.main()
