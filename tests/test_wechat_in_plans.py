"""A plan may include her WeChat, beside selling it by itself."""
import re
import unittest

import test_account_page as pages
from test_page_scripts import NODE
from test_plans_page import PlansTabTests
from test_subscribe_buttons import HerPageTests
from test_subscribing_pages import PageBTests, SwitchHarness

ALL_THREE = {"features": ["posts", "companion", "wechat"], "daily_replies": 50}
page_b, buttons, PLANS_BUTTON, OLD_BUTTON, OPEN, ORDER, tab = PageBTests.page_b, PageBTests.buttons, PageBTests.PLANS, PageBTests.OLD, HerPageTests.OPEN, HerPageTests.ORDER, PlansTabTests.tab
del PageBTests, HerPageTests, PlansTabTests


class WeChatInPlansTests(SwitchHarness):
    def card(self, phone, slug="alpha"):
        """What of the WeChat card this phone gets: its text, and its code."""
        contact = self.bootstrap(phone.web, slug)["page"]["contact"]
        return (contact or {}).get("wechat_id"), phone.web.get(f"/page-media/{self.qr}").status_code

    def test_her_card_is_open_while_the_plan_lasts_and_closed_after(self):
        phone = self.subscriber(self.plan(**ALL_THREE))
        for self.days, seen in ((0, ("wx-secret", 200)), (29, ("wx-secret", 200)), (31, (None, 403))):
            with self.subTest(day=self.days):
                self.assertEqual(self.card(phone), seen)

    def test_other_plans_still_leave_it_out(self):
        self.assertEqual(self.card(self.subscriber(self.plan(features=["posts", "companion"], daily_replies=5))), (None, 403))

    def test_a_plan_with_nothing_but_wechat_opens_the_card_and_no_posts(self):
        phone = self.subscriber(self.plan(features=["wechat"]))
        self.assertEqual(self.card(phone), ("wx-secret", 200))
        view = self.view(phone.web)
        self.assertEqual((view["access"]["unlocked"], view["access"]["level"]), (False, "wechat"))
        self.assertNotIn("hidden_text", view["page"]["posts"][1])

    def test_whoever_has_the_card_sees_page_a_where_it_is(self):
        self.subscribing()
        page_b(self, PLANS_BUTTON)
        self.assertEqual(buttons(self), ["o-plans"])
        phone = self.subscriber(self.plan(features=["wechat"]))
        self.assertIsNone(buttons(self, phone.web))

    def test_it_is_not_sold_twice_and_can_be_bought_when_the_plan_is_over(self):
        plan = self.subscribing(**ALL_THREE)
        phone = self.subscriber(plan)
        self.assertEqual(self.order("wechat", client=phone.web).status_code, 409)
        self.days = 31
        self.ok(self.order("wechat", client=phone.web))
        self.assertEqual(self.card(phone), ("wx-secret", 200))

    def test_a_plan_for_one_uploader_opens_only_her_card(self):
        phone = self.subscriber(self.plan(creator_id="beta", features=["wechat"]))
        self.assertEqual(self.card(phone), (None, 403))

    def test_who_has_her_card_is_among_those_who_unlocked(self):
        self.subscriber(self.plan(features=["wechat"]))
        self.assertEqual(self.view()["page"]["payer_count"], 1)

    def test_customers_are_told_what_a_plan_includes(self):
        self.plan(**ALL_THREE)
        plan, = self.offers()["plans"]
        self.assertEqual(plan["includes"], ["付费动态", "AI 聊天，每天 50 条", "微信"])

    def test_the_agreements_leave_it_to_the_payment_page(self):
        from app import account_words, chat_terms
        for text in (account_words.AGREEMENT, chat_terms.AGREEMENT):
            self.assertNotIn("微信不包含", text)
            self.assertNotIn("都不包含微信", text)
        self.assertIn("是否包含微信，以付款页面写明的为准", account_words.AGREEMENT)


class WeChatAloneSwitchTests(SwitchHarness):
    def alone(self, on, creator_id="alpha"):
        return self.admin("PUT", f"/pages/{creator_id}/wechat", {"on": on})

    def test_it_is_on_as_it_starts_and_off_it_is_no_longer_sold(self):
        self.subscribing()
        phone = self.subscriber()
        self.assertTrue(self.sub()["wechat_alone"])
        self.ok(self.alone(False))
        self.assertFalse(self.sub()["wechat_alone"])
        self.assertEqual(self.order("wechat", client=phone.web).status_code, 409)
        self.ok(self.alone(True))
        self.ok(self.order("wechat", client=phone.web))

    def test_who_bought_it_keeps_it(self):
        self.subscribing()
        phone = self.subscriber()
        self.ok(self.order("wechat", client=phone.web))
        self.ok(self.alone(False))
        self.assertEqual(self.view(phone.web)["page"]["contact"]["wechat_id"], "wx-secret")

    def test_it_changes_nothing_on_a_page_that_sells_once(self):
        self.ok(self.alone(False))
        self.assertTrue(self.sub()["wechat_alone"])
        self.ok(self.order("wechat", client=self.subscriber().web))

    def test_it_is_one_uploaders_own(self):
        self.subscribing(creator_id=None)
        self.ok(self.switch(creator_id="beta"))
        self.ok(self.alone(False))
        self.assertTrue(self.bootstrap(self.other_client(), "beta")["page"]["subscribe"]["wechat_alone"])
        self.assertEqual(self.alone(False, "nobody").status_code, 404)

    def test_page_b_hides_its_wechat_button_too(self):
        self.subscribing()
        page_b(self, PLANS_BUTTON, OLD_BUTTON)
        self.assertEqual(buttons(self), ["o-plans", "o-old"])
        self.ok(self.alone(False))
        self.assertEqual(buttons(self), ["o-plans"])
        self.assertEqual(self.post("/api/orders", {"collection_id": "alpha", "offer_id": "o-old"}, self.subscriber().web).status_code, 409)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class WeChatInPlansPageTests(SwitchHarness):
    tab = tab
    alone = WeChatAloneSwitchTests.alone

    def green(self):
        shown = pages.run(OPEN + "return app();", page=self.view(), order=ORDER)
        found = re.search(r'<button class="btn btn-green"[^>]*data-action="(\w+)"', shown)
        return found and found[1]

    def test_the_green_button_goes_where_wechat_is_sold(self):
        self.subscribing()
        self.assertEqual(self.green(), "purchase")
        self.ok(self.alone(False))
        self.assertIsNone(self.green())                 # sold nowhere
        self.plan(features=["wechat"])
        self.assertEqual(self.green(), "subscribe")     # in a plan

    def test_the_switch_stands_beside_the_page_in_the_portal(self):
        self.subscribing()
        got = self.tab("const shown = b.find('#plPages').innerHTML; await b.click('pl', {pl: 'wechat-off', id: 'alpha'}); await b.click('pl', {pl: 'wechat-off', id: 'alpha'}); return {shown, put: calls.find(c => c[0] === 'PUT')};")
        self.assertIn("单独卖微信", got["shown"])
        self.assertEqual(got["put"], ["PUT", "/api/subscriptions/pages/alpha/wechat", {"on": False}])

    def test_a_wechat_only_plan_can_be_made_from_a_template(self):
        form = self.tab("await b.click('pl', {pl: 'new', id: '2'}); return b.find('#plEdit').innerHTML;")
        self.assertIn('name="feature:wechat" checked', form)
        self.assertNotIn('name="feature:posts" checked', form)
        self.assertRegex(form, r'value="alpha" selected')     # not everyone's WeChat by mistake

    def test_the_list_says_what_is_in_a_plan(self):
        self.subscribing(**ALL_THREE)
        shown = pages.run(OPEN + "await b.click('action', {action: 'subscribe'}); return sheet();", page=self.view(), order=ORDER)
        for words in ("付费动态", "AI 聊天，每天 50 条", "微信"):
            self.assertIn(words, shown)

    def test_after_subscribing_the_card_is_there_at_once(self):
        phone = self.subscriber(self.subscribing(**ALL_THREE))
        shown = pages.run(OPEN + "await b.click('action', {action: 'choose-plan', id: 'x'}); await b.settle(); return sheet();", page=self.view(phone.web), order={**ORDER, "status": "paid", "expires_at": 1800000000})
        self.assertIn("订阅成功", shown)
        self.assertIn("wx-secret", shown)

    def test_the_form_warns_that_a_plan_for_all_opens_every_card(self):
        form = self.tab("await b.click('pl', {pl: 'new', id: '0'}); return b.find('#plEdit').innerHTML;")
        self.assertIn('name="feature:wechat"', form)
        self.assertIn("所有UP主的微信", form)


if __name__ == "__main__":
    unittest.main()
