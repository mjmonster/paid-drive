"""The portal's statistics screen for the AI chat, run under Node."""
import unittest

from test_page_scripts import NODE, ROOT, run


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class StatsPageTests(unittest.TestCase):
    OPEN = """
      const root = b.find('#cpStatsBox'), asked = [];
      await b.load(data.files.render, data.js);
      const ids = ['seen', 'opened', 'agreed', 'chatted', 'ended', 'chose', 'paid'], people = data.people || [100, 40, 30, 24, 6, 3, 1];
      const row = extra => ({...Object.fromEntries(ids.map((id, i) => [id, people[i]])), revenue_cents: 990, ...extra});
      const report = {mode: data.mode || 'live', audience: 'customer', steps: ids.map((id, i) => ({id, label: '步骤' + i, people: people[i]})), replies: 60, typical_replies: 2.5, returned: 6, revenue_cents: 990,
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

    def test_customer_service_finds_an_order_by_number_or_email(self):
        result = self.stats("""
          const form = {elements: {q: {value: ' fan@example.com '}}, closest: s => s === '#csFind' ? form : null};
          await b.fire(document, 'submit', {target: form});
          return {asked: asked.at(-1), html: b.find('#csOrders').innerHTML};
        """)
        self.assertEqual(result["asked"], ["/api/companion/orders/find", {"q": "fan@example.com", "audience": "customer"}])
        self.assertIn("2026777", result["html"])
        self.assertIn("fan@example.com", result["html"])

    def test_what_is_shown_can_be_chosen(self):
        asked = self.stats("""
          await b.click('cs-audience', {csAudience: 'test'}); await b.click('cs-days', {csDays: '7'}); await b.click('cs-scope', {csScope: 'one'});
          return asked;
        """)
        self.assertEqual(asked, ["/api/companion/stats?days=30&audience=customer", "/api/companion/stats?days=30&audience=test",
                                 "/api/companion/stats?days=7&audience=test", "/api/companion/stats?days=7&audience=test&slug=alpha"])
