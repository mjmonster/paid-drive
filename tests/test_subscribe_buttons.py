"""The real page scripts while an uploader sells by subscription, run under Node: her page, the plans, the chat, the portal."""
import unittest

import test_account_page as pages
from test_page_scripts import NODE
from test_plans_page import PlansTabTests
from test_subscribing_pages import SwitchHarness

TAB = PlansTabTests.tab
del PlansTabTests


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class HerPageTests(SwitchHarness):
    OPEN = """location.pathname = '/c/alpha-collection'; const opened = []; window.open = () => { const tab = {closed: false, location: {}, close() { this.closed = true; }}; opened.push(tab); return tab; };
      const waits = []; const timer = globalThis.setTimeout; globalThis.setTimeout = (fn, ms) => { if (ms === 3000) { waits.push(fn); return 1; } return timer(fn, 0); };
      b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}, 'POST /api/subscriptions': data.order, 'POST /api/subscriptions/s1/refresh': {...data.order, status: data.confirmed ? 'paid' : 'pending', expires_at: 1800000000}});
      await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app); const app = () => b.find('#app').innerHTML, sheet = () => b.find('#modalContent').innerHTML;"""
    ORDER = {"id": "s1", "reference": "2026", "status": "pending", "name": "<会员>", "days": 30, "amount_cents": 1990, "starts_at": None, "expires_at": None, "pay_url": "https://pay.example/submit.php?x=1"}

    def page(self, script, phone=None, order=None, **data):
        view = self.view((phone or self.phone()).web)
        view["site"]["mode"] = "live"
        return pages.run(self.OPEN + script, page=view, order={**self.ORDER, **(order or {})}, **data)

    def test_the_card_and_the_locked_posts_open_the_plans_and_wechat_stays_a_purchase(self):
        self.subscribing(price_cents=2990)
        self.plan(price_cents=990, creator_id=None)
        shown = self.page("return app();")
        self.assertEqual(shown.count('data-action="subscribe"'), 2)      # the card, and the one locked post
        self.assertNotIn('data-tier="content"', shown)
        self.assertEqual(shown.count('data-action="purchase" data-tier="wechat"'), 1)
        self.assertIn("9.90", shown)                                      # from the cheapest

    def test_without_a_plan_on_sale_there_is_no_button_that_leads_nowhere(self):
        self.ok(self.admin("PUT", f"/plans/{self.subscribing()}/sale", {"on": False}))
        self.assertNotIn('data-action="subscribe"', self.page("return app();"))

    def test_the_prices_are_shown_before_the_login_which_comes_with_the_choice(self):
        plan = self.subscribing(name="<会员>", badge="推荐", original_cents=3990)
        got = self.page("await b.click('action', {action: 'subscribe'}); const plans = sheet(); await b.click('action', {action: 'choose-plan', id: data.plan});"
                        "return {plans, gone, kept: JSON.parse(b.store.get('pd-buy')), orders: b.calls.filter(c => c.key === 'POST /api/subscriptions').length};", plan=plan)
        for text in ("&lt;会员&gt;", "推荐", "19.90", "39.90", "30 天"):
            self.assertIn(text, got["plans"])
        self.assertEqual((got["gone"], got["kept"], got["orders"]), (["/account?next=%2Fc%2Falpha-collection"], {"slug": "alpha-collection", "tier": "plans"}, 0))

    def test_back_from_the_login_the_plans_are_open(self):
        self.subscribing()
        got = pages.run("b.store.set('pd-buy', JSON.stringify({slug: 'alpha-collection', tier: 'plans'}));" + self.OPEN + "return sheet();", page=self.view(self.subscriber().web), order=self.ORDER)
        self.assertIn('data-action="choose-plan"', got)

    def test_choosing_opens_alipay_and_the_page_changes_when_it_is_paid(self):
        plan = self.subscribing()
        got = self.page("await b.click('action', {action: 'choose-plan', id: data.plan}); const first = sheet(); await waits.at(-1)(); await b.settle(); return {first, tab: opened[0].location.href, sent: b.calls.find(c => c.key === 'POST /api/subscriptions').body, last: sheet(), parked: b.store.get('paiddrive.pendingSubscription') ?? null};",
                        self.subscriber(), plan=plan, confirmed=True)
        self.assertIn("等待付款", got["first"])
        self.assertEqual((got["tab"], got["sent"], got["parked"]), (self.ORDER["pay_url"], {"plan_id": plan, "slug": "alpha-collection"}, None))
        self.assertIn("订阅成功", got["last"])
        self.assertIn("&lt;会员&gt;", got["last"])

    def test_a_payment_made_while_the_page_was_away_is_found_on_return(self):
        plan = self.subscribing()
        got = self.page("await b.click('action', {action: 'choose-plan', id: data.plan}); await b.fire(document, 'visibilitychange'); return sheet();", self.subscriber(), plan=plan, confirmed=True)
        self.assertIn("订阅成功", got)

    def test_what_a_second_plan_means_is_said_before_paying(self):
        first, other = self.subscribing(), self.plan(features=["posts", "companion"], daily_replies=50)
        sheet = self.page("await b.click('action', {action: 'subscribe'}); return sheet();", self.subscriber(first))
        self.assertIn("续费，从", sheet)
        self.assertIn("不折算差价", sheet)
        self.assertNotEqual(first, other)

    def test_wechat_bought_alone_shows_the_card_the_receipt_and_the_locked_posts(self):
        self.subscribing()
        phone = self.subscriber()
        order = self.ok(self.order("wechat", client=phone.web))
        shown = self.page("return app();", phone)
        for text in ("wx-secret", order["reference"], 'data-action="subscribe"'):
            self.assertIn(text, shown)

    def test_after_paying_for_wechat_alone_the_buyer_gets_the_card_at_once(self):
        self.subscribing()
        phone = self.subscriber()
        order = self.ok(self.order("wechat", client=phone.web))
        got = self.page("b.serve({'GET /api/bootstrap': data.page, 'POST /api/orders/o1/refresh': data.paid}); b.store.set('paiddrive.pendingOrder', 'o1'); await b.fire(document, 'visibilitychange'); return sheet();", phone, paid=order)
        for text in ("（微信）", "wx-secret", order["reference"]):
            self.assertIn(text, got)
        self.assertNotIn("全部内容", got)

    def test_the_editor_shows_every_word_of_it(self):
        content = self.admin_page()
        shown = pages.run("await b.load(data.files.render); return PDPage.render({...data.content, payer_count: 0, peers: {items: []}, subscribe: {...data.content.subscribe, on: false, plans: []}}, {editing: true, unlocked: true, wechat: true, mediaUrl: String, videoUrl: String, item: () => null, itemUrl: () => ''});", content=content["content"])
        for name in content["content"]["subscribe"]:
            self.assertIn(f'data-field="subscribe.{name}"', shown)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PagesInThePortalTests(SwitchHarness):
    tab = TAB

    def test_changing_a_page_over_takes_two_taps(self):
        self.plan()
        got = self.tab("await b.click('pl', {pl: 'subscribe', id: 'alpha'}); const once = calls.filter(c => c[0] === 'PUT').length; await b.click('pl', {pl: 'subscribe', id: 'alpha'}); return [once, calls.find(c => c[0] === 'PUT')];")
        self.assertEqual(got, [0, ["PUT", "/api/subscriptions/pages/alpha", {"on": True}]])

    def test_a_page_with_nothing_left_to_sell_is_pointed_out(self):
        self.ok(self.admin("PUT", f"/plans/{self.subscribing()}/sale", {"on": False}))
        self.assertIn("顾客买不到动态", self.tab("return b.find('#plPages').innerHTML;"))


if __name__ == "__main__":
    unittest.main()
