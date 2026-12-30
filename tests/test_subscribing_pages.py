"""An uploader's page that sells by subscription: what it offers, and WeChat as a product of its own."""
import unittest

from test_daily_replies import BOTH, DailyHarness
from test_page_admin import ADMIN
from test_subscriptions import PlanHarness
from test_who_opens_what import EVERYTHING, POSTS, WhoOpensWhatTests as Grid


class SwitchHarness(PlanHarness):
    def switch(self, on=True, creator_id="alpha"):
        return self.admin("PUT", f"/pages/{creator_id}", {"on": on})

    def subscribing(self, **plan):
        """The page sells by subscription. The plan's id."""
        made = self.plan(**plan)
        self.ok(self.switch())
        return made

    def sub(self, client=None):
        return self.view(client or self.other_client())["page"]["subscribe"]


class SwitchTests(SwitchHarness):
    def test_pages_start_as_they_were(self):
        self.plan()
        self.assertEqual((self.sub()["on"], self.sub()["plans"]), (False, []))
        self.ok(self.order("content", client=self.subscriber().web))

    def test_a_page_can_only_change_over_with_posts_on_offer(self):
        self.assertEqual(self.switch().status_code, 409)
        self.plan(features=["companion"], daily_replies=50)
        self.assertEqual(self.switch().status_code, 409)
        plan = self.plan(creator_id=None)
        self.ok(self.switch())
        self.assertIn(plan, [p["id"] for p in self.sub()["plans"]])
        self.assertFalse(self.bootstrap(self.other_client(), "beta")["page"]["subscribe"]["on"])   # hers alone

    def test_posts_are_then_sold_by_subscription_only(self):
        plan, phone = self.subscribing(), self.subscriber()
        self.assertEqual(self.order("content", client=phone.web).status_code, 409)
        self.ok(self.subscribe(phone, plan))
        self.assertEqual(self.level(phone), "content")

    def test_closing_accounts_or_the_switch_brings_the_old_sale_back(self):
        self.subscribing()
        for back in (lambda: self.open_registration(False), lambda: (self.open_registration(), self.ok(self.switch(False)))):
            back()
            self.assertFalse(self.sub()["on"])
        self.ok(self.order("content", client=self.subscriber().web))

    def test_taking_the_last_plan_off_sale_does_not_bring_it_back(self):
        plan = self.subscribing()
        self.ok(self.admin("PUT", f"/plans/{plan}/sale", {"on": False}))
        self.assertEqual((self.sub()["on"], self.sub()["plans"]), (True, []))
        self.assertEqual(self.order("content", client=self.subscriber().web).status_code, 409)

    def test_the_page_says_what_someone_already_has(self):
        phone = self.subscriber(self.subscribing())
        mine, = self.sub(phone.web)["mine"]
        self.assertEqual((mine["name"], mine["features"]), ("内容会员", ["posts"]))

    def test_every_word_of_it_can_be_edited_and_old_pages_have_some(self):
        content = self.admin_page()["content"]
        words = {name: f"新{n}" for n, name in enumerate(content["subscribe"])}
        content["subscribe"] = words
        self.ok(self.save(content, self.csrf))
        shown = self.sub()
        self.assertEqual({name: shown[name] for name in words}, words)
        self.execute("UPDATE pages SET content_json=json_remove(content_json,'$.subscribe')")
        self.assertTrue(all(self.admin_page()["content"]["subscribe"].values()))


class WeChatAloneTests(SwitchHarness):
    opens = Grid.opens

    def setUp(self):
        super().setUp()
        from test_who_opens_what import VIDEO
        content = self.admin_page()["content"]
        self.picture = self.upload(self.csrf, kind="private").json()["id"]
        content["posts"][1]["hidden_text"] = "paid words"
        content["posts"][1]["items"].append({"media": self.picture})
        self.ok(self.save(content, self.csrf))
        self.execute("INSERT INTO videos(id,collection_id,kind,status,seconds,created_at) VALUES(?,'alpha','private','ready',1,0)", (VIDEO,))
        self.app.state.videos.file(VIDEO).parent.mkdir(exist_ok=True)
        self.app.state.videos.file(VIDEO).write_bytes(b"a converted video")

    def test_it_opens_the_card_and_nothing_else(self):
        self.subscribing()
        phone = self.subscriber()
        order = self.ok(self.order("wechat", client=phone.web))
        self.assertEqual(order["amount_cents"], 1200)
        self.assertEqual(self.opens(phone.web), EVERYTHING - POSTS)
        access = self.view(phone.web)["access"]
        self.assertEqual((access["level"], access["unlocked"], access["order_reference"]), ("wechat", False, order["reference"]))

    def test_with_a_subscription_beside_it_everything_is_open(self):
        plan = self.subscribing()
        phone = self.subscriber(plan)
        self.assertEqual(self.opens(phone.web), POSTS)
        self.ok(self.order("wechat", client=phone.web))
        self.assertEqual(self.opens(phone.web), EVERYTHING)
        self.days = 31
        self.assertEqual(self.opens(phone.web), EVERYTHING - POSTS)      # WeChat was bought for good

    def test_who_bought_wechat_before_keeps_the_posts(self):
        phone = self.subscriber()
        self.ok(self.order("wechat", client=phone.web))
        self.subscribing()
        self.assertEqual(self.opens(phone.web), EVERYTHING)
        self.assertEqual(self.order("wechat", client=phone.web).status_code, 409)

    def test_the_admin_sees_which_of_the_two_it_was(self):
        phone = self.subscriber()
        self.ok(self.order("wechat", client=phone.web))
        self.subscribing()
        other = self.subscriber(name="other")
        self.ok(self.order("wechat", client=other.web))
        found = self.client.post(ADMIN + "/api/orders/search", json={}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}).json()["orders"]
        self.assertEqual([o["feature"] for o in found], ["contact", "wechat"])
        self.assertEqual([p["level"] for p in other.me["purchases"]], ["contact"])


class PageBTests(SwitchHarness):
    def page_b(self, *offers):
        base = {"background": None, "texts": [], "buttons": {"x": 10, "y": 40, "w": 80}, "support_label": "客服"}
        answer = self.client.put(ADMIN + "/api/ab?slug=alpha-collection", json={"experiment": {"status": "running", "b_percent": 100}, "content": {**base, "offers": list(offers)}},
                                 headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})
        self.assertEqual(answer.status_code, 200, answer.text)

    OLD = {"id": "o-old", "label": "解锁全部", "amount_cents": 500, "unlock": "alpha", "tier": "wechat"}
    POSTS = {"id": "o-posts", "label": "看动态", "amount_cents": 300, "unlock": "alpha", "tier": "content"}
    PLANS = {"id": "o-plans", "label": "订阅", "amount_cents": None, "unlock": "alpha", "tier": "plans"}

    def buttons(self, client=None):
        page = self.view(client or self.other_client())["bpage"]
        return page and [o["id"] for o in page["offers"]]

    def test_page_b_waits_until_it_has_a_subscribe_button(self):
        self.page_b(self.OLD, self.POSTS)
        self.assertEqual(self.buttons(), ["o-old", "o-posts"])
        self.subscribing()
        self.assertIsNone(self.buttons())          # its old buttons promise what is no longer sold
        self.page_b(self.PLANS, self.OLD, self.POSTS)
        self.assertEqual(self.buttons(), ["o-plans", "o-old"])

    def test_an_order_from_page_a_is_not_counted_for_a_page_b_that_is_not_shown(self):
        self.page_b(self.OLD)
        phone = self.subscriber()
        self.assertEqual(self.buttons(phone.web), ["o-old"])
        self.subscribing()
        self.ok(self.order("wechat", client=phone.web))
        self.assertEqual(self.rows("SELECT variant,ab_page FROM orders"), [{"variant": None, "ab_page": None}])

    def test_a_subscribe_button_is_not_shown_on_a_page_that_sells_once(self):
        self.page_b(self.PLANS, self.OLD)
        self.assertEqual(self.buttons(), ["o-old"])
        self.page_b(self.PLANS)
        self.assertIsNone(self.buttons())

    def test_its_buttons_sell_the_same_as_page_a(self):
        self.page_b(self.PLANS, self.OLD, self.POSTS)
        self.subscribing()
        phone = self.subscriber()
        buy = lambda offer: self.post("/api/orders", {"collection_id": "alpha", "offer_id": offer}, phone.web)
        self.assertEqual([buy(o).status_code for o in ("o-plans", "o-posts")], [409, 409])
        self.ok(buy("o-old"))
        access = self.view(phone.web)["access"]
        self.assertEqual((access["level"], access["unlocked"]), ("wechat", False))
        self.assertIsNone(self.buttons(phone.web))   # who has bought sees page A, where the card is


class ChatSwitchTests(DailyHarness):
    """The AI chat of an uploader who sells by subscription."""
    switch = SwitchHarness.switch

    def test_the_chat_offers_the_plans_with_ai_and_no_unlocking(self):
        ai = self.plan(**BOTH)
        self.plan()
        customer = self.subscriber()
        self.assertIsNone(customer.enter()["subscribe"])
        self.ok(self.switch())
        entered = customer.enter()
        self.assertEqual([p["id"] for p in entered["subscribe"]["plans"]], [ai])
        self.assertEqual(customer.unlock().status_code, 409)
        card, = [c for c in self.ok(customer.ask("POST", "/choose?slug=alpha-collection"))["cards"] if c["slug"] == "alpha-collection"]
        self.assertEqual(card["subscribe"], entered["subscribe"]["chat_button"])

    def test_without_a_plan_with_ai_the_chat_is_sold_as_before(self):
        self.plan()
        self.ok(self.switch())
        customer = self.subscriber()
        self.assertIsNone(customer.enter()["subscribe"])
        self.ok(customer.unlock())

    def test_who_unlocked_her_before_goes_on_and_buys_replies(self):
        customer = self.subscriber()
        self.ok(customer.unlock())
        self.plan(**BOTH)
        self.ok(self.switch())
        entered = customer.enter()
        self.assertEqual((entered["unlocked"], entered["paid"]), (True, 20))
        from test_companion_public import PACK
        self.ok(customer.ask("POST", f"/fans/{entered['fan']['id']}/orders", {"kind": "pack", **PACK, "id": "b" * 32}))
        self.assertEqual(customer.enter()["paid"], 120)


del Grid, PlanHarness, DailyHarness

if __name__ == "__main__":
    unittest.main()
