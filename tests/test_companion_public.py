"""The AI chat for real fans: who they are, what they may see and do, and what customer service can do for them."""
import re

from app import chat_terms
from test_companion_choose import ChooseHarness
from test_page_admin import ADMIN

FEE = {"kind": "unlock", "replies": 20, "price_cents": 990}
PACK = {"replies": 100, "price_cents": 1000}


class PublicHarness(ChooseHarness):
    def setUp(self):
        super().setUp()
        self.launch()
        self.fan1 = self.customer()

    def give_support(self, slug="alpha-collection"):
        qr = self.client.post(ADMIN + f"/api/uploads?slug={slug}&kind=public", content=self.PICTURE, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}).json()["id"]
        self.edit(slug, lambda c: c.setdefault("support", {}).update(qr=qr, text="加客服微信"))
        return qr

    from test_page_admin import PNG as PICTURE

    def launch(self, *slugs):
        for slug in slugs or ("alpha-collection", "beta-collection"):
            if not self.companion(slug)["saved"]:
                self.save_persona(slug)
            self.finish_setup(slug)
            self.give_support(slug)
            self.assertEqual(self.stage("public", slug).status_code, 200, self.stage("public", slug).text)

    def stage(self, stage, slug="alpha-collection"):
        return self.call("PUT", f"/api/companion/stage?slug={slug}", {"stage": stage})

    class Customer:
        """A phone of someone who has never seen the admin portal."""
        def __init__(self, test):
            self.test, self.web = test, test.other_client()
            self.csrf = self.web.get("/api/companion/session").json()["csrf_token"]

        def ask(self, method, path, body=None, csrf=None):
            return self.web.request(method, "/api/companion" + path, json=body, headers={"X-CSRF-Token": csrf or self.csrf, "Origin": self.test.settings.app_url})

        def enter(self, slug="alpha-collection"):
            response = self.ask("POST", f"/enter?slug={slug}")
            self.test.assertEqual(response.status_code, 200, response.text)
            return response.json()

        def agree(self):
            return self.ask("POST", "/agree", {"version": self.enter()["terms_version"]})

        def unlock(self, slug="alpha-collection", order_id=None):
            fan = self.enter(slug)["fan"]["id"]
            self.agree()
            self.test.orders = getattr(self.test, "orders", 0) + 1
            return self.ask("POST", f"/fans/{fan}/orders", {**FEE, "id": order_id or f"{self.test.orders:032x}"})

        def say(self, text, slug="alpha-collection"):
            return self.ask("POST", f"/fans/{self.enter(slug)['fan']['id']}/chat", {"text": text})

    def customer(self):
        return self.Customer(self)


class OpeningToFansTests(PublicHarness):
    def test_only_an_uploader_opened_to_fans_can_be_entered(self):
        self.assertEqual(self.fan1.enter()["name"], self.fan1.enter()["name"])
        for stage in ("preview", "off"):
            self.stage(stage)
            closed = self.fan1.ask("POST", "/enter?slug=alpha-collection")
            self.assertEqual(closed.status_code, 409)
            self.assertNotRegex(closed.json()["detail"], "后台|设置|模型|密钥")

    def test_it_cannot_be_opened_without_customer_service_or_before_her_page_is_public(self):
        self.stage("off")
        self.edit("alpha-collection", lambda c: c["support"].update(qr=None))
        self.assertIn("客服二维码", self.stage("public").json()["detail"])
        self.assertEqual(self.stage("preview").status_code, 200)
        self.give_support()
        self.execute("UPDATE creators SET status='removed' WHERE id='alpha'")
        self.assertIn("公开主页", self.stage("public").json()["detail"])

    def test_something_missing_later_closes_it_to_fans_by_itself(self):
        self.fan1.unlock()
        self.call("DELETE", "/api/companion/settings")
        self.assertEqual(self.fan1.ask("POST", "/enter?slug=alpha-collection").status_code, 409)

    def test_someone_who_paid_goes_on_when_only_a_pack_is_missing_but_not_when_she_is_closed(self):
        self.fan1.unlock()
        fan = self.fan1.enter()["fan"]["id"]
        say = lambda: self.fan1.ask("POST", f"/fans/{fan}/chat", {"text": "嗨"}).status_code
        self.call("PUT", "/api/companion/tuning?slug=alpha-collection", {**self.companion()["tuning"], "packs": []})
        self.assertEqual(say(), 200)
        self.stage("off")
        self.assertEqual(say(), 409)

    def test_the_sites_own_pages_are_still_themselves(self):
        for path in ("/", "/c/alpha-collection"):
            self.assertNotIn("companion_chat.js", self.other_client().get(path).text)

    def test_her_page_has_the_entrance_only_while_it_is_open_to_fans(self):
        entrance = lambda: self.other_client().get("/api/bootstrap", params={"slug": "alpha-collection"}).json()["companion"]
        self.assertEqual(entrance()["name"], self.fan1.enter()["name"])
        for stage in ("preview", "off"):
            self.stage(stage)
            self.assertIsNone(entrance())

    def test_the_choice_holds_only_those_open_to_fans(self):
        self.fan1.enter()
        slugs = lambda: [c["slug"] for c in self.fan1.ask("POST", "/choose?slug=alpha-collection").json()["cards"]]
        self.assertEqual(slugs(), ["alpha-collection", "beta-collection"])
        self.stage("preview", "beta-collection")
        self.assertEqual(slugs(), ["alpha-collection"])

    def test_the_chat_page_is_served_without_search_engines_or_outside_scripts(self):
        page = self.other_client().get("/c/alpha-collection/chat")
        self.assertEqual(page.status_code, 200)
        self.assertIn("noindex", page.headers["x-robots-tag"])
        self.assertNotIn("51.la", page.text)
        for asset in re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text):
            self.assertEqual(self.other_client().get(asset).status_code, 200, asset)


class WhoIsWhoTests(PublicHarness):
    def test_each_phone_is_someone_else_and_the_same_phone_is_recognised(self):
        self.fan1.unlock()
        self.assertTrue(self.fan1.enter()["unlocked"])
        self.assertFalse(self.customer().enter()["unlocked"])

    def test_nobody_reaches_anothers_chat_orders_or_memories(self):
        order = self.fan1.unlock().json()["order"]
        self.fan1.say("我养了一只猫")
        fan, thief = self.fan1.enter(), self.customer()
        thief.agree()
        mine = fan["fan"]["id"]
        self.execute("INSERT INTO companion_memories(fan_id,kind,text,created_at) VALUES(?,'fact','养猫',1)", (mine,))
        memory, reply = self.fan1.enter()["memories"][0]["id"], self.fan1.enter()["messages"][-1]["id"]
        for method, path, body in (("GET", f"/fans/{mine}", None), ("POST", f"/fans/{mine}/open", None), ("POST", f"/fans/{mine}/chat", {"text": "嗨"}), ("POST", f"/fans/{mine}/retry", None),
                                   ("POST", f"/fans/{mine}/orders", {**FEE, "id": "f" * 32}), ("POST", f"/orders/{order['id']}/refresh", None), ("DELETE", f"/fans/{mine}/messages", None),
                                   ("DELETE", f"/memories/{memory}", None), ("PUT", f"/messages/{reply}/rating", {"vote": "up"}), ("PUT", f"/fans/{mine}/greetings", {"on": False}),
                                   ("POST", f"/fans/{mine}/events", {"kind": "viewed"})):
            with self.subTest(path=path, method=method):
                self.assertEqual(thief.ask(method, path, body).status_code, 404)

    def test_the_admin_cannot_read_or_list_what_fans_say(self):
        self.fan1.unlock()
        self.fan1.say("只和你说的秘密")
        shown = self.fan1.enter()
        self.fan1.ask("PUT", f"/messages/{shown['messages'][-1]['id']}/rating", {"vote": "down"})
        self.assertEqual(self.client.get(ADMIN + f"/api/companion/fans/{shown['fan']['id']}").status_code, 404)
        self.assertNotIn(shown["fan"]["id"], str(self.companion()["fans"]))
        ratings = self.client.get(ADMIN + "/api/companion/ratings?slug=alpha-collection").json()
        self.assertNotIn("秘密", str(ratings))
        self.assertEqual([(v["up"], v["down"]) for v in ratings["from_fans"]], [(0, 1)])

    def test_the_admins_own_routes_stay_closed_to_fans(self):
        for method, path in (("GET", ""), ("PUT", "/stage"), ("GET", "/stats"), ("GET", "/ratings"), ("GET", "/settings"), ("POST", "/fans"), ("GET", "/chooser"), ("POST", "/orders/find")):
            with self.subTest(path=path):
                self.assertIn(self.fan1.ask(method, path, {} if method != "GET" else None).status_code, (404, 405))

    def test_writing_needs_the_pages_own_token_and_a_phone_that_entered(self):
        self.assertEqual(self.fan1.ask("POST", "/enter?slug=alpha-collection", csrf="wrong").status_code, 403)
        fan = self.fan1.enter()["fan"]["id"]
        self.assertEqual(self.customer().ask("GET", f"/fans/{fan}").status_code, 404)

    def test_nothing_internal_is_sent_to_a_fan(self):
        shown = self.fan1.enter()
        self.assertNotIn("model", shown)
        self.assertNotRegex(str(shown), r"deepseek|sk-|" + re.escape(ADMIN))

    def test_only_the_pictures_a_fan_is_shown_can_be_fetched(self):
        used, other = self.picture(), self.picture()
        self.call("PUT", "/api/companion/intro?slug=alpha-collection", {**self.companion()["intro"], "media": used})
        get = lambda media: self.fan1.web.get(f"/api/companion/media/{media}").status_code
        self.assertEqual((get(used), get(other), get("nothing")), (200, 404, 404))
        self.call("PUT", "/api/companion/intro?slug=alpha-collection", {**self.companion()["intro"], "show": "picture", "picture": other})
        self.assertEqual(get(other), 200)
        self.stage("off")
        self.assertEqual(get(used), 404)


class ConsentTests(PublicHarness):
    def test_nothing_is_sold_or_said_before_the_rules_are_accepted_and_that_is_on_record(self):
        fan = self.fan1.enter()
        self.assertFalse(fan["agreed"])
        order = lambda: self.fan1.ask("POST", f"/fans/{fan['fan']['id']}/orders", {**FEE, "id": "a" * 32})
        self.assertEqual((order().status_code, self.fan1.say("嗨").status_code), (409, 409))
        self.assertEqual(self.fan1.ask("POST", "/agree", {"version": 1}).status_code, 409)   # not what they were shown
        self.assertEqual(self.fan1.agree().status_code, 200)
        self.assertTrue(self.fan1.enter()["agreed"])
        self.assertEqual(order().status_code, 200)
        self.assertEqual(self.rows("SELECT agreed_to FROM companion_visitors")[0]["agreed_to"], fan["terms_version"])

    def test_new_terms_must_be_accepted_again(self):
        self.fan1.unlock()
        self.execute("UPDATE chat_terms SET updated_at=updated_at+10")
        self.assertFalse(self.fan1.enter()["agreed"])
        self.assertEqual(self.fan1.say("嗨").status_code, 409)

    def test_someone_in_danger_is_answered_whatever_they_accepted(self):
        self.assertEqual(self.fan1.say("我不想活了").json()["guard"], "crisis")


class UnderageTests(PublicHarness):
    def test_saying_so_to_one_ends_it_with_everyone_also_later(self):
        self.fan1.unlock()
        self.fan1.enter("beta-collection")
        self.assertEqual(self.fan1.say("我今年15岁").json()["guard"], "minor")
        self.assertTrue(self.fan1.enter("beta-collection")["fan"]["underage"])
        self.assertEqual(self.fan1.unlock("beta-collection").status_code, 409)
        self.launch("gamma-collection") if any(u["id"] == "gamma" for u in self.chooser()["uploaders"]) else None
        self.assertFalse(self.customer().enter()["fan"]["underage"])

    def test_customer_service_can_undo_a_mistake(self):
        reference = self.fan1.unlock().json()["order"]["reference"]
        self.fan1.say("我今年15岁")
        self.assertTrue(self.find(reference)["underage"])
        self.assertEqual(self.call("POST", f"/api/companion/orders/{reference}/adult").status_code, 200)
        self.assertFalse(self.fan1.enter()["fan"]["underage"])

    def find(self, reference):
        return self.call("POST", "/api/companion/orders/find", {"q": reference, "audience": "customer"}).json()["orders"][0]


class NewPhoneTests(PublicHarness):
    """There is no login, so customer service sends a buyer a link that opens their chats on another phone."""

    def link(self, reference):
        response = self.call("POST", f"/api/companion/orders/{reference}/move")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["url"]

    def move(self, phone, url):
        return phone.ask("POST", "/move", {"code": url.split("#move=")[1]})

    def test_the_link_brings_everything_to_the_new_phone_once(self):
        reference = self.fan1.unlock().json()["order"]["reference"]
        self.fan1.say("嗨")
        url, phone = self.link(reference), self.customer()
        self.assertTrue(url.startswith(self.settings.app_url + "/c/alpha-collection/chat#move="))
        self.assertEqual(self.move(phone, url).status_code, 200)
        moved = phone.enter()
        self.assertEqual((moved["unlocked"], moved["left"], len(moved["messages"])), (True, 19, 2))
        self.assertTrue(self.fan1.enter()["unlocked"])
        self.assertEqual(self.move(self.customer(), url).status_code, 400)

    def test_what_the_new_phone_already_bought_is_added_not_lost(self):
        reference = self.fan1.unlock().json()["order"]["reference"]
        phone = self.customer()
        phone.unlock()
        phone.unlock("beta-collection")
        self.assertEqual(self.move(phone, self.link(reference)).status_code, 200)
        self.assertEqual((phone.enter()["left"], phone.enter("beta-collection")["left"]), (40, 20))

    def test_a_link_expires_and_a_made_up_one_is_refused(self):
        reference = self.fan1.unlock().json()["order"]["reference"]
        url = self.link(reference)
        self.execute("UPDATE companion_moves SET expires_at=1")
        self.assertEqual(self.move(self.customer(), url).status_code, 400)
        self.assertEqual(self.move(self.customer(), "x#move=" + "a" * 43).status_code, 400)

    def test_customer_service_can_erase_someone_who_asks(self):
        reference = self.fan1.unlock().json()["order"]["reference"]
        self.fan1.say("我养了一只猫")
        self.assertEqual(self.call("DELETE", f"/api/companion/orders/{reference}/person").status_code, 200)
        self.assertEqual((self.rows("SELECT * FROM companion_messages WHERE content LIKE '%猫%'"), self.rows("SELECT * FROM companion_visitors")), ([], []))
        self.assertEqual(len(self.rows("SELECT * FROM pack_orders")), 1)   # the money stays on record
        self.assertFalse(self.fan1.enter()["unlocked"])

    def test_none_of_it_works_for_a_test_order_or_without_an_admin(self):
        self.assertEqual(self.call("POST", "/api/companion/orders/2026/move").status_code, 404)
        self.assertEqual(self.call("POST", "/api/companion/orders/2026/move", client=self.other_client()).status_code, 401)


class RealNumbersTests(PublicHarness):
    def people(self, audience):
        return {s["id"]: s["people"] for s in self.client.get(ADMIN + "/api/companion/stats", params={"audience": audience}).json()["steps"]}

    def test_fans_are_counted_as_fans_from_her_page_to_paying(self):
        visitor = self.customer()
        self.assertEqual(visitor.ask("POST", "/seen", {"slug": "alpha-collection"}).status_code, 204)
        fan = visitor.enter()["fan"]["id"]
        visitor.ask("POST", f"/fans/{fan}/events", {"kind": "opened"})
        visitor.unlock()
        visitor.ask("POST", f"/fans/{fan}/events", {"kind": "agreed"})
        visitor.say("嗨")
        people = self.people("customer")
        self.assertEqual([people[k] for k in ("seen", "opened", "agreed", "unlocked", "chatted")], [1] * 5)
        self.assertEqual(set(self.people("test").values()), {0})

    def test_a_fan_who_looks_at_two_is_one_person_and_two_fans_are_two(self):
        for phone in (self.fan1, self.customer()):
            for slug in ("alpha-collection", "beta-collection"):
                phone.ask("POST", f"/fans/{phone.enter(slug)['fan']['id']}/events", {"kind": "viewed"})
        self.assertEqual(self.people("customer")["viewed"], 2)
