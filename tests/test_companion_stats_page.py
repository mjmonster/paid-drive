"""The portal's statistics screen for the AI chat, run under Node."""
import unittest

from test_page_scripts import NODE, ROOT, run


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class StatsPageTests(unittest.TestCase):
    OPEN = """
      const root = b.find('#cpStatsBox'), asked = [];
      await b.load(data.files.render, data.js);
      const ids = ['seen', 'opened', 'agreed', 'chatted', 'ended', 'chose', 'paid'], people = data.people || [100, 40, 30, 24, 6, 3, 1];
      const row = extra => ({...Object.fromEntries(ids.map((id, i) => [id, people[i]])), revenue_cents: 990, picked: 5, ...extra});
      const report = {mode: data.mode || 'live', audience: 'customer', steps: ids.map((id, i) => ({id, label: '步骤' + i, people: people[i]})), replies: 60, typical_replies: 2.5, returned: 6, revenue_cents: 990, unlock_cents: 390, chooser: data.chooser || {saw: 0, picked: 0, elsewhere: 0}, trial: data.trial || {tried: 0, unlocked: 0},
        days: [row({day: '2026-12-26'})], uploaders: [row({id: 'a', name: '<小阿>'})], orders: [{reference: '2026001', creator_id: 'a', replies: 100, amount_cents: 990, status: 'pending', created_at: 1800000000, paid_at: null}]};
      const ctx = {slug: 'alpha', active: () => true, toast() {}, api: async (path, {method, body} = {}) => { asked.push(body ? [path, body] : path); return body ? {orders: [{...report.orders[0], reference: '2026777', email: 'fan@example.com'}]} : report; }};
      await window.PDCompanionStats.open(root, ctx);
    """

    def stats(self, script, **data):
        return run(self.OPEN + script, js=str(ROOT / "app/admin_static/companion_stats.js"), **data)

    def test_the_funnel_says_how_many_got_there_and_where_most_left(self):
        html = self.stats("return root.innerHTML;")
        for text in ("40.0%", "24.0%", "¥9.9", "2.5", "25.0%", "2026001", "待付款", "&lt;小阿&gt;"):
            self.assertIn(text, html)
        self.assertRegex(html, "流失最多[^<]*步骤0[^<]*步骤1")

    def test_with_only_a_few_people_it_warns_instead_of_concluding(self):
        html = self.stats("return root.innerHTML;", people=[3, 1, 1, 1, 0, 0, 0])
        self.assertIn("人数太少", html)
        self.assertNotIn("流失最多", html)

    def test_nobody_yet_is_said_plainly(self):
        html = self.stats("return root.innerHTML;", people=[0] * 7)
        self.assertIn("还没有", html)
        self.assertNotIn("NaN", html)

    def test_the_choosing_page_and_free_messages_are_shown_only_when_they_were_used(self):
        without = self.stats("return root.innerHTML;")
        self.assertIn("没有人看到选人页", without)
        self.assertNotIn("试聊后解锁", without)
        html = self.stats("return root.innerHTML;", chooser={"saw": 40, "picked": 30, "elsewhere": 12}, trial={"tried": 10, "unlocked": 4})
        for text in ("75.0%", "40.0%", "试聊后解锁", "被选中"):
            self.assertIn(text, html)

    def test_income_says_what_it_is_made_of(self):
        html = self.stats("return root.innerHTML;")
        self.assertIn("解锁 ¥3.9", html)
        self.assertIn("套餐 ¥6", html)

    def test_a_step_with_more_people_than_the_one_before_shows_no_false_percentage(self):
        html = self.stats("return root.innerHTML;", people=[2, 1, 8, 1, 0, 0, 0])
        self.assertNotIn("800.0%", html)
        self.assertNotIn("400.0%", html)

    def test_customer_service_finds_an_order_by_number_or_email(self):
        result = self.stats("""
          const form = {elements: {q: {value: ' fan@example.com '}}, closest: s => s === '#csFind' ? form : null};
          await b.fire(document, 'submit', {target: form});
          return {asked: asked.at(-1), html: b.find('#csOrders').innerHTML};
        """)
        self.assertEqual(result["asked"], ["/api/companion/orders/find", {"q": "fan@example.com", "audience": "customer"}])
        self.assertIn("2026777", result["html"])
        self.assertIn("fan@example.com", result["html"])

    def test_customer_service_can_help_a_buyer_from_their_order(self):
        result = self.stats("""
          const real = ctx.api; ctx.api = async (path, options = {}) => options.method && !path.endsWith('/find') ? (asked.push([options.method, path]), {url: 'https://x/c/a/chat#move=1', days: 3}) : real(path, options);
          report.orders[0] = {...report.orders[0], status: 'paid', person: 1, underage: 1}; await b.click('cs-days', {csDays: '7'});
          const html = b.find('#cpStatsBox').innerHTML; window.confirm = () => true;
          for (const act of ['move', 'adult', 'erase']) await b.click('cs-order', {csOrder: act, id: '2026001'});
          return {html, asked: asked.slice(-6).filter(x => Array.isArray(x)), link: b.find('#csLink').innerHTML};
        """)
        for text in ("恢复到新手机", "解除未成年", "删除资料"):
            self.assertIn(text, result["html"])
        self.assertEqual(result["asked"], [["POST", "/api/companion/orders/2026001/move"], ["POST", "/api/companion/orders/2026001/adult"], ["DELETE", "/api/companion/orders/2026001/person"]])

    def test_a_test_order_offers_no_customer_service(self):
        self.assertNotIn("恢复到新手机", self.stats("return root.innerHTML;"))

    def test_what_is_shown_can_be_chosen(self):
        asked = self.stats("""
          await b.click('cs-audience', {csAudience: 'test'}); await b.click('cs-days', {csDays: '7'}); await b.click('cs-scope', {csScope: 'one'});
          return asked;
        """)
        self.assertEqual(asked, ["/api/companion/stats?days=30&audience=customer", "/api/companion/stats?days=30&audience=test",
                                 "/api/companion/stats?days=7&audience=test", "/api/companion/stats?days=7&audience=test&slug=alpha"])
