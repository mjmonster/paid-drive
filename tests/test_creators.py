"""Managing creators in the admin portal, and the shared creator row on every page.

A creator is created as a draft, configured (price, contact), then activated. Only an
active creator is listed, public in live mode, and for sale. Removing one hides it and
stops sales; earlier buyers keep what they bought.
"""
from dataclasses import replace

from test_app import IsolatedProject
from test_page_admin import ADMIN, ORIGIN, PNG, AdminHarness

LIVE = {"app_mode": "live", "app_url": "https://testserver", "mail_mode": "disabled",
        "zpay_base_url": "https://gateway.example", "zpay_pid": "merchant-123", "zpay_key": "local-test-secret"}


class CreatorHarness(AdminHarness):
    def setUp(self):
        super().setUp()
        self.csrf = self.login()

    def call(self, method, path, body=None, csrf=None, client=None):
        return (client or self.client).request(method, ADMIN + path, json=body, headers={
            "X-CSRF-Token": self.csrf if csrf is None else csrf, "Origin": self.settings.app_url})

    def creators(self):
        response = self.client.get(ADMIN + "/api/creators")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["creators"]

    def create(self, name="小夏", slug="xiaoxia"):
        response = self.call("POST", "/api/creators", {"name": name, "slug": slug})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["creator"]

    def update(self, creator_id, **changes):
        return self.call("PATCH", f"/api/creators/{creator_id}", changes)

    def edit(self, slug, change):
        content = self.client.get(ADMIN + "/api/page", params={"slug": slug}).json()["content"]
        change(content)
        return self.call("PUT", f"/api/page?slug={slug}", {"content": content})

    def activate(self, creator, price=3900):
        def ready(content):
            content["price_cents"] = price
            content["contact"]["wechat_id"] = "wx-xiaoxia"
        self.assertEqual(self.edit(creator["slug"], ready).status_code, 200)
        response = self.update(creator["id"], status="active")
        self.assertEqual(response.status_code, 200, response.text)

    def visit(self, slug, client=None):
        return (client or self.other_client()).get("/api/bootstrap", params={"slug": slug})

    def row(self, slug="alpha-collection"):
        return [p["slug"] for p in self.visit(slug).json()["page"]["peers"]["items"]]

    def order(self, client, slug, collection_id, **extra):
        token = client.get("/api/bootstrap", params={"slug": "alpha-collection"}).json()["csrf_token"]
        return client.post("/api/orders", json={"collection_id": collection_id, **extra},
                           headers={"X-CSRF-Token": token, "Origin": self.settings.app_url})

    def go_live(self):
        """Restart the same site in live mode (admins sign in again: the cookie is https-only)."""
        self.start_app(replace(self.settings, **LIVE))
        response = self.client.post(ADMIN + "/api/login", json={"username": "owner", "password": self.password},
                                    headers={"Origin": self.settings.app_url})
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()["csrf_token"]


class CreatorLifecycleTests(CreatorHarness):
    def test_a_new_creator_is_configured_activated_and_sold_without_a_deploy(self):
        creator = self.create()
        self.assertEqual((creator["status"], creator["price_cents"]), ("draft", None))
        self.activate(creator)
        page = self.visit("xiaoxia").json()
        self.assertEqual((page["page"]["profile"]["name"], page["collection"]["price_cents"]), ("小夏", 3900))
        self.assertTrue(page["page"]["for_sale"])
        buyer = self.other_client()
        order = self.order(buyer, "xiaoxia", creator["id"])
        self.assertEqual((order.status_code, order.json()["amount_cents"]), (200, 3900), order.text)
        bought = self.visit("xiaoxia", buyer).json()
        self.assertEqual(bought["page"]["contact"]["wechat_id"], "wx-xiaoxia")
        self.assertIsNone(bought["collection"]["download_url"])   # no collection files, so no empty ZIP

    def test_uploads_work_on_a_new_creator_and_paid_ones_stay_private(self):
        creator = self.create()
        media = self.client.post(ADMIN + "/api/uploads", params={"slug": "xiaoxia", "kind": "private"}, content=PNG,
                                 headers={"X-CSRF-Token": self.csrf, "Content-Type": "image/png", **ORIGIN}).json()["id"]
        saved = self.edit("xiaoxia", lambda c: c["posts"].append(
            {"id": "p1", "text": "付费", "locked": True, "items": [{"media": media}]}))
        self.assertEqual(saved.status_code, 200, saved.text)
        self.activate(creator)
        buyer = self.other_client()
        self.assertEqual(buyer.get(f"/page-media/{media}").status_code, 403)
        self.order(buyer, "xiaoxia", creator["id"])
        self.assertEqual(buyer.get(f"/page-media/{media}").status_code, 200)

    def test_activation_names_what_is_still_missing(self):
        creator = self.create()
        refused = self.update(creator["id"], status="active")
        self.assertEqual(refused.status_code, 422)
        self.assertIn("价格", refused.json()["detail"])
        self.assertIn("联系方式", refused.json()["detail"])

        def almost(content):
            content["price_cents"] = 3900
            content["contact"]["wechat_id"] = "wx"
            content["offer"]["count_text"] = "836 人（占位符）"
        self.edit("xiaoxia", almost)
        self.assertIn("占位符", self.update(creator["id"], status="active").json()["detail"])

    def test_an_active_creator_cannot_be_saved_without_a_price(self):
        self.activate(self.create())
        refused = self.edit("xiaoxia", lambda c: c.update(price_cents=None))
        self.assertEqual(refused.status_code, 422)
        self.assertIn("价格", refused.json()["detail"])

    def test_bad_or_taken_links_are_refused(self):
        self.create()
        for name, slug, reason in (("x", "xiaoxia", "已被使用"), ("x", "alpha-collection", "已被使用"),
                                   ("x", "../studio", "链接"), ("x", "", "链接"), ("  ", "ok", "名字")):
            with self.subTest(slug=slug, name=name):
                response = self.call("POST", "/api/creators", {"name": name, "slug": slug})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn(reason, response.json()["detail"])

    def test_managing_creators_needs_an_admin_session_and_csrf(self):
        creator = self.create()
        stranger = self.other_client()
        self.assertEqual(stranger.get(ADMIN + "/api/creators").status_code, 401)
        body = {"name": "x", "slug": "x"}
        self.assertEqual(self.call("POST", "/api/creators", body, client=stranger).status_code, 401)
        self.assertEqual(self.call("POST", "/api/creators", body, csrf="wrong").status_code, 403)
        self.assertEqual(self.call("PATCH", f"/api/creators/{creator['id']}", {"slug": "y"}, csrf="wrong").status_code, 403)
        self.assertEqual(self.call("PUT", "/api/creators/order", {"ids": []}, csrf="wrong").status_code, 403)


class SharedRowTests(CreatorHarness):
    def test_every_page_shows_the_same_list_without_itself(self):
        self.activate(self.create())
        self.assertEqual(self.row("alpha-collection"), ["beta-collection", "xiaoxia"])
        self.assertEqual(self.row("xiaoxia"), ["alpha-collection", "beta-collection"])

    def test_name_and_avatar_follow_the_creators_own_page(self):
        avatar = self.upload(self.csrf).json()["id"]
        self.edit("alpha-collection", lambda c: c["profile"].update(name="豆包", avatar=avatar))
        peer = self.visit("beta-collection").json()["page"]["peers"]["items"][0]
        self.assertEqual(peer, {"name": "豆包", "slug": "alpha-collection", "avatar": avatar})

    def test_reordering_changes_every_row_and_needs_the_whole_list(self):
        self.activate(self.create())
        ids = [c["id"] for c in self.creators()]
        self.assertEqual(self.call("PUT", "/api/creators/order", {"ids": ids[::-1]}).status_code, 200)
        self.assertEqual(self.row(), ["xiaoxia", "beta-collection"])
        self.assertEqual(self.call("PUT", "/api/creators/order", {"ids": ids[:1]}).status_code, 409)

    def test_a_changed_link_updates_rows_and_the_old_link_still_opens(self):
        creator = self.create()
        self.activate(creator)
        self.assertEqual(self.update(creator["id"], slug="summer").status_code, 200)
        self.assertEqual(self.row(), ["beta-collection", "summer"])
        self.assertEqual(self.visit("summer").status_code, 200)
        self.assertEqual(self.visit("xiaoxia").json()["collection"]["slug"], "summer")
        taken = self.call("POST", "/api/creators", {"name": "别人", "slug": "xiaoxia"})
        self.assertEqual(taken.status_code, 422)   # shared links must never open someone else's page

    def test_copies_of_the_old_per_page_list_are_ignored(self):
        def old_copy(content):
            content["peers"] = {"title": "看看她们", "note": "", "items": [{"name": "旧", "slug": "old", "avatar": None}]}
        self.assertEqual(self.edit("alpha-collection", old_copy).status_code, 200)
        self.assertEqual(self.visit("alpha-collection").json()["page"]["peers"]["title"], "看看她们")
        self.assertEqual(self.row(), ["beta-collection"])


class LiveVisibilityTests(CreatorHarness):
    def test_a_draft_is_previewed_in_demo_but_hidden_in_live_and_never_for_sale(self):
        creator = self.create()
        self.edit("xiaoxia", lambda c: c.update(price_cents=3900))
        demo = self.visit("xiaoxia").json()
        self.assertFalse(demo["page"]["for_sale"])
        self.assertEqual(self.order(self.other_client(), "xiaoxia", creator["id"]).status_code, 409)
        self.assertIn("xiaoxia", self.row())
        self.go_live()
        self.assertEqual(self.visit("xiaoxia").status_code, 404)
        self.assertEqual(self.order(self.other_client(), "xiaoxia", creator["id"]).status_code, 409)
        self.assertNotIn("xiaoxia", self.row())

    def test_a_removed_creator_disappears_but_its_buyers_keep_access(self):
        buyer = self.other_client()
        self.order(buyer, "beta-collection", "beta")
        self.assertEqual(self.update("beta", status="removed").status_code, 200)
        self.assertEqual(self.visit("beta-collection").status_code, 404)
        self.assertEqual(self.row(), [])
        self.assertEqual(self.other_client().get("/media/beta/v1/image-1").status_code, 404)
        self.assertEqual(self.order(self.other_client(), "beta-collection", "beta").status_code, 409)
        kept = self.visit("beta-collection", buyer).json()
        self.assertTrue(kept["access"]["unlocked"])
        self.assertEqual(buyer.get("/media/beta/v1/image-5").status_code, 200)
        self.assertEqual(buyer.get(kept["collection"]["download_url"]).status_code, 200)

    def test_a_removed_creator_stays_removed_after_a_restart_and_can_be_restored_as_a_draft(self):
        self.update("beta", status="removed")
        self.start_app()
        self.assertEqual(self.visit("beta-collection").status_code, 404)
        self.csrf = self.login()
        self.assertEqual(self.update("beta", status="draft").status_code, 200)
        self.assertEqual({c["id"]: c["status"] for c in self.creators()}["beta"], "draft")

    def test_a_page_b_button_cannot_sell_a_removed_creator(self):
        ab = self.client.get(ADMIN + "/api/ab", params={"slug": "alpha-collection"}).json()
        ab["content"]["offers"].append({"id": "o-beta", "label": "beta", "amount_cents": 500, "unlock": "beta"})
        saved = self.call("PUT", "/api/ab?slug=alpha-collection",
                          {"experiment": {"status": "running", "b_percent": 100}, "content": ab["content"]})
        self.assertEqual(saved.status_code, 200, saved.text)
        offers = lambda: [o["id"] for o in self.visit("alpha-collection").json()["bpage"]["offers"]]
        self.assertEqual(offers(), ["o-1", "o-beta"])
        self.update("beta", status="removed")
        self.assertEqual(offers(), ["o-1"])
        self.assertEqual(self.order(self.other_client(), "alpha-collection", "alpha", offer_id="o-beta").status_code, 409)


class CatalogSeedingTests(IsolatedProject):
    """collections.json seeds creators; the admin portal owns them afterwards."""

    def status(self, slug):
        return self.other_client().get("/api/bootstrap", params={"slug": slug}).status_code

    def test_a_collection_without_a_price_starts_as_a_draft(self):
        del self.collections[1]["price_cents"]
        self.write_catalog()
        self.start_app(replace(self.settings, **LIVE))
        self.assertEqual((self.status("alpha-collection"), self.status("beta-collection")), (200, 404))

    def test_taking_a_collection_out_of_the_file_still_hides_it_and_adding_it_back_shows_it(self):
        self.start_app()
        beta = self.collections.pop()
        self.write_catalog()
        self.start_app()
        self.assertEqual(self.status("beta-collection"), 404)
        self.collections.append(beta)
        self.write_catalog()
        self.start_app()
        self.assertEqual(self.status("beta-collection"), 200)
