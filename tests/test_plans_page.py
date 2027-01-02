"""The real scripts around subscriptions, run under Node: the portal's 「订阅」 tab and the account page."""
import unittest

import test_account_page as pages
from test_page_scripts import NODE
from test_subscriptions import PLAN, PlanHarness

pages.FILES["plans"] = "admin_static/plans.js"


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PlansTabTests(PlanHarness):
    def tab(self, script, **data):
        return pages.run("""b.serve({}); await b.load(data.files.render, data.files.plans); const calls = [], said = [];
          const api = async (path, options = {}) => { calls.push([options.method || 'GET', path, options.body ?? null]); return structuredClone(path.endsWith('/search') ? data.found : data.overview); };
          await PDPlans.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); await b.settle();
          const save = async values => { const f = b.find('#plForm'); f.elements = values; await b.fire(document, 'submit', {target: {closest: s => s === '#plForm' ? f : null}}); };""" + script,
                         overview=self.ok(self.admin("GET")), found=self.ok(self.admin("POST", "/search", {})), **data)

    FIELDS = "name: {value: 'AI 会员'}, creator_id: {value: ''}, days: {value: '30'}, price: {value: '29.9'}, original: {value: ''}, daily_replies: {value: '50'}, badge: {value: '推荐'}, note: {value: ''}, button: {value: '订阅'}, 'feature:posts': {checked: true}, 'feature:companion': {checked: true}"

    def test_a_new_plan_starts_from_a_filled_in_template_and_is_saved_in_cents(self):
        got = self.tab("await b.click('pl', {pl: 'new', id: '1'}); const form = b.find('#plEdit').innerHTML; await save({" + self.FIELDS + "}); return {form, sent: calls.find(c => c[1].endsWith('/plans'))};")
        self.assertIn('value="29.9"', got["form"])
        self.assertIn('value="50"', got["form"])
        self.assertEqual(got["sent"], ["POST", "/api/subscriptions/plans", {**PLAN, "name": "AI 会员", "creator_id": None, "price_cents": 2990, "features": ["posts", "companion"], "daily_replies": 50, "badge": "推荐"}])
        self.assertEqual(self.admin("POST", "/plans", got["sent"][2]).status_code, 200)

    def test_every_feature_of_the_site_is_a_tick_box(self):
        form = self.tab("data.overview.features.party = '群聊'; await PDPlans.open(b.find('#app'), {api, toast() {}, active: () => true}); await b.click('pl', {pl: 'new', id: '0'}); return b.find('#plEdit').innerHTML;")
        for name in ("posts", "companion", "party"):
            self.assertIn(f'name="feature:{name}"', form)

    def test_without_the_chat_no_daily_replies_are_sent(self):
        sent = self.tab("await b.click('pl', {pl: 'new', id: '1'}); const f = {" + self.FIELDS + "}; f['feature:companion'].checked = false; await save(f); return calls.find(c => c[1].endsWith('/plans'))[2];")
        self.assertEqual((sent["features"], sent["daily_replies"]), (["posts"], 0))

    def test_plans_are_listed_with_what_they_are_and_moved(self):
        first, second = self.plan(name="<甲>"), self.plan(name="乙", creator_id=None, features=["companion"], daily_replies=50)
        got = self.tab("const shown = b.find('#plList').innerHTML; await b.click('pl', {pl: 'down', id: data.first}); return {shown, moved: calls.at(-1)};", first=first)
        for text in ("&lt;甲&gt;", "全部UP主", "¥19.90", "30 天", "每天 50 条"):
            self.assertIn(text, got["shown"])
        self.assertEqual(got["moved"], ["PUT", "/api/subscriptions/plans/order", {"ids": [second, first]}])

    def test_ending_someones_subscription_takes_two_taps(self):
        self.subscriber(self.plan())
        got = self.tab("const id = data.found.subscriptions[0].id; await b.click('pl', {pl: 'revoke', id}); const once = calls.filter(c => c[0] === 'PUT').length; await b.click('pl', {pl: 'revoke', id}); return [once, calls.find(c => c[0] === 'PUT')[2]];")
        self.assertEqual(got, [0, {"on": True}])

    def test_plans_opened_by_customer_service_are_listed_and_ended_with_two_taps(self):
        plan, phone = self.plan(), self.subscriber()
        user = self.rows("SELECT id FROM users")[0]["id"]
        self.ok(self.admin("POST", "/given", {"id": "a" * 32, "user_id": user, "plan_id": plan, "reason": "<补开>"}))
        got = self.tab("const shown = b.find('#plPeople').innerHTML, id = data.found.given[0].id; await b.click('pl', {pl: 'end', id}); const once = calls.filter(c => c[0] === 'PUT').length; await b.click('pl', {pl: 'end', id}); return {shown, once, put: calls.find(c => c[0] === 'PUT')};")
        for words in ("客服开通", "小明", "&lt;补开&gt;", "owner", "有效"):
            self.assertIn(words, got["shown"])
        self.assertEqual((got["once"], got["put"]), (0, ["PUT", f"/api/subscriptions/given/{'a' * 32}/revoked", {"on": True}]))

    def test_what_is_wrong_with_a_plan_is_said_in_words(self):
        for wrong, words in (({"days": 0}, "天数"), ({"price_cents": 0}, "价格"), ({"features": []}, "勾选"), ({"original_cents": 1}, "原价")):
            with self.subTest(wrong=wrong):
                self.assertIn(words, self.admin("POST", "/plans", {**PLAN, **wrong}).json()["detail"])

    def test_the_account_page_shows_the_last_day(self):
        phone = self.subscriber(self.plan(name="<甲>"))
        shown = pages.run("Object.assign(location, {pathname: '/account', hash: '', search: ''}); b.serve({'GET /api/account': data.account}); await b.load(data.files.render, data.files.subscribe, data.files.account); return b.find('#account').innerHTML;", account=phone.state())
        self.assertIn("&lt;甲&gt;", shown)
        self.assertRegex(shown, r"到 20\d\d/\d+/\d+")


if __name__ == "__main__":
    unittest.main()
