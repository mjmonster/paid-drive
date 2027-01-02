"""One switch for each uploader in the portal's 「UP主」 tab: without it she has her page and no chat at all, neither with her
AI nor with a person. What she had set up, and what was said and paid, is kept for when it is switched on again."""
import unittest

from test_accounts import AccountHarness
from test_companion_public import PublicHarness
from test_direct_plans import PlanHarness
from test_page_admin import ADMIN
from test_page_scripts import NODE, ROOT, run


def switch(test, on, creator="alpha"):
    answer = test.client.patch(ADMIN + f"/api/creators/{creator}", json={"chat": on}, headers={"X-CSRF-Token": test.csrf, "Origin": test.settings.app_url})
    test.assertEqual(answer.status_code, 200, answer.text)
    return next(c for c in answer.json()["creators"] if c["id"] == creator)


class AiChatTests(PublicHarness):
    def entrance(self, slug="alpha-collection"):
        return self.visit(slug).json()["companion"]

    def test_it_is_on_until_the_admin_switches_it_off(self):
        self.assertTrue(all(c["chat_on"] for c in self.creators()))
        self.assertIsNotNone(self.entrance())
        self.assertFalse(switch(self, False)["chat_on"])
        self.assertEqual([c["chat_on"] for c in self.creators()], [c["id"] != "alpha" for c in self.creators()])

    def test_without_it_her_page_stays_and_its_way_to_the_ai_goes(self):
        switch(self, False)
        self.assertEqual(self.visit("alpha-collection").status_code, 200)
        self.assertIsNone(self.entrance())
        self.assertIsNotNone(self.entrance("beta-collection"))        # hers alone
        self.assertEqual(self.fan1.ask("POST", "/enter?slug=alpha-collection").status_code, 409)
        self.fan1.enter("beta-collection")
        cards = self.fan1.ask("POST", "/choose?slug=beta-collection").json()["cards"]
        self.assertEqual([c["slug"] for c in cards], ["beta-collection"])

    def test_an_open_window_can_neither_talk_nor_pay_and_goes_on_later(self):
        self.assertEqual(self.fan1.unlock().status_code, 200)
        fan = self.fan1.enter()["fan"]["id"]
        switch(self, False)
        self.assertEqual(self.fan1.ask("POST", f"/fans/{fan}/chat", {"text": "在吗"}).status_code, 409)
        self.assertEqual(self.fan1.ask("POST", f"/fans/{fan}/orders", {"kind": "pack", "replies": 100, "price_cents": 1000, "id": "f" * 32}).status_code, 409)
        switch(self, True)
        self.assertTrue(self.fan1.enter()["unlocked"])

    def test_the_admin_can_still_prepare_her_ai(self):
        switch(self, False)
        told = self.companion("alpha-collection")
        self.assertEqual((told["stage"], told["chat_on"]), ("public", False))
        self.assertEqual(self.stage("preview").status_code, 200)

    def test_my_account_keeps_what_was_paid_and_does_not_lead_to_a_closed_chat(self):
        AccountHarness.open_registration(self)
        account = self.fan1.web
        told = lambda: account.get("/api/account").json()
        made = account.post("/api/account/register", json={"username": "buyer", "password": "long enough", "agreement": told()["agreement"]["id"]},
                            headers={"X-CSRF-Token": told()["csrf_token"], "Origin": self.settings.app_url})
        self.assertEqual(made.status_code, 200, made.text)
        self.fan1.csrf = told()["csrf_token"]
        self.assertEqual(self.fan1.unlock().status_code, 200)
        self.assertEqual([(c["left"], c["open"]) for c in told()["me"]["chats"]], [(20, True)])
        switch(self, False)
        self.assertEqual([(c["left"], c["open"]) for c in told()["me"]["chats"]], [(20, False)])


class PersonChatTests(PlanHarness):
    def test_without_it_her_page_has_no_chat_button_and_what_was_said_comes_back_later(self):
        fan, her = self.fan(), self.invited()
        self.ok(self.subscribe(fan, self.chat_plan()))
        self.ok(self.write(fan, "在吗"))
        conversation = self.rows_of(her)[0]["id"]
        self.ok(self.answer(her, conversation, "在的"))
        self.assertIsNotNone(self.uploader(web=fan.web)["talk"])
        switch(self, False)
        self.assertIsNone(self.uploader(web=fan.web)["talk"])
        self.assertEqual(self.stands(fan), (403, 403))
        self.assertEqual(self.ok(fan.web.get("/api/direct/unread"))["unread"], 0)       # no red number that leads nowhere
        self.assertEqual(self.stands(fan, "beta-collection"), ("chat", 200))
        switch(self, True)
        self.assertEqual([m["text"] for m in self.ok(self.window(fan))["messages"]], ["在吗", "在的"])

    def test_her_account_has_no_inbox_for_it(self):
        fan, her = self.fan(), self.invited()
        self.ok(self.subscribe(fan, self.chat_plan()))
        self.ok(self.write(fan, "在吗"))
        conversation = self.rows_of(her)[0]["id"]
        mine = lambda: self.ok(her.web.get("/api/social/me"))
        self.assertEqual(mine()["inbox"], 1)
        switch(self, False)
        self.assertIsNone(mine()["inbox"])
        self.assertEqual([p["slug"] for p in mine()["pages"]], ["alpha-collection"])     # her own space stays
        self.assertEqual((self.inbox(her).status_code, self.answer(her, conversation).status_code), (403, 404))

    def test_the_portal_tells_her_own_setting_from_the_switch_above_it(self):
        listed = lambda: next(u for u in self.ok(self.desk("GET"))["uploaders"] if u["id"] == "alpha")
        self.assertEqual((listed()["on"], listed()["chat_on"]), (True, True))
        switch(self, False)
        self.assertEqual((listed()["on"], listed()["chat_on"]), (True, False))


class PlanTests(PlanHarness):
    """A plan with a chat is not offered where there is none: nobody pays for what they cannot open."""
    def names(self, phone, slug="alpha-collection"):
        return sorted(p["name"] for p in self.offers(phone, slug)["plans"])

    def test_plans_with_either_chat_leave_her_page_and_no_other(self):
        fan = self.fan()
        self.plan(name="内容会员", creator_id=None)
        ai = self.plan(name="AI 会员", creator_id="alpha", features=["posts", "companion"], daily_replies=50)
        self.plan(name="全站 AI", creator_id=None, features=["posts", "companion"], daily_replies=50)
        self.assertEqual(self.names(fan), sorted(["内容会员", "AI 会员", "全站 AI", "真人聊天"]))
        switch(self, False)
        self.assertEqual(self.names(fan), ["内容会员"])
        self.assertEqual(self.names(fan, "beta-collection"), sorted(["内容会员", "全站 AI"]))
        self.assertEqual([self.subscribe(fan, plan).status_code for plan in (ai, self.sold)], [409, 409])

    def test_the_admin_is_told_when_nothing_is_left_to_subscribe_to(self):
        self.plan(name="AI 会员", features=["posts", "companion"], daily_replies=50)
        self.ok(self.admin("PUT", "/pages/alpha", {"on": True}))
        self.assertFalse(switch(self, True)["nothing_to_sell"])
        self.assertTrue(switch(self, False)["nothing_to_sell"])
        self.plan(name="内容会员")
        listed = next(c for c in self.client.get(ADMIN + "/api/creators").json()["creators"] if c["id"] == "alpha")
        self.assertFalse(listed["nothing_to_sell"])


@unittest.skipUnless(NODE, "Node is needed to run the page scripts")
class PortalTests(PublicHarness):
    def tab(self, script):
        return run("""const sent = [], said = [];
          await b.load(data.files.render, data.files.creators);
          const api = async (path, {method = 'GET', body} = {}) => { if (method !== 'GET') sent.push([method, path, body]); return structuredClone(data.creators); };
          await PDCreators.open(b.find('#app'), {api, base: '', toast: text => said.push(text), changed() {}, active: () => true}); await b.settle(); const html = () => b.find('#app').innerHTML;""" + script,
                   creators=self.client.get(ADMIN + "/api/creators").json())

    def test_switching_off_takes_two_taps_and_says_what_it_does(self):
        got = self.tab("await b.click('creator', {creator: 'chat-off', id: 'alpha'}); const once = sent.length; await b.click('creator', {creator: 'chat-off', id: 'alpha'}); return {html: html(), once, sent, said};")
        self.assertIn('data-creator="chat-off" data-id="alpha"', got["html"])
        self.assertEqual((got["once"], got["sent"]), (0, [["PATCH", "/api/creators/alpha", {"chat": False}]]))
        self.assertIn("已经付过钱", got["said"][0])

    def test_switching_on_takes_one(self):
        switch(self, False)
        got = self.tab("await b.click('creator', {creator: 'chat-on', id: 'alpha'}); return {html: html(), sent};")
        self.assertIn('data-creator="chat-on" data-id="alpha"', got["html"])
        self.assertIn('data-creator="chat-off" data-id="beta"', got["html"])
        self.assertEqual(got["sent"], [["PATCH", "/api/creators/alpha", {"chat": True}]])

    def test_the_other_two_tabs_say_that_the_switch_above_them_is_off(self):
        person = {"id": "alpha", "name": "她", "on": True, "answering": 1, "plans": 1, "subscribers": 0, "waiting": 0, "long": 0, "usual_wait": None, "talking": 0}
        for on in (True, False):
            with self.subTest(on=on):
                shown = run("""b.serve({}); await b.load(data.files.render, data.direct);
                  await PDDirect.open(b.find('#app'), {api: async () => structuredClone(data.overview), toast() {}, active: () => true}); await b.settle(); return b.find('#dsUploaders').innerHTML;""",
                            direct=str(ROOT / "app/admin_static/direct.js"),
                            overview={"stage": "on", "phones_open": False, "cases": [], "blocked": [], "people": [], "uploaders": [{**person, "chat_on": on}], "testers": [],
                                      "limits": {"longest": 1, "a_minute": 1, "a_day": 1}, "banned": "", "fields": [], "terms": {"keep_days": 365}})
                self.assertEqual("整个关闭" in shown, not on)


if __name__ == "__main__":
    unittest.main()
