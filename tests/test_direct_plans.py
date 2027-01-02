"""Who may chat with a person: by a plan that includes it, for as long as it lasts (docs/CHAT_SYSTEM.md, section 10), who
may buy such a plan, and how long fans wait."""
import unittest

from test_direct_chat import ChatHarness, InboxHarness
from test_page_admin import ADMIN


class PlanHarness(InboxHarness):
    def setUp(self):
        super().setUp()
        self.sold = self.chat_plan(creator_id="alpha", days=30)

    def fan(self, name="小糖"):
        """May test, and has no plan yet."""
        return self.joined(name, plan=False)

    def stands(self, phone, slug="alpha-collection"):
        """(what the window shows, whether writing works) for who is allowed a window at all."""
        answer = self.window(phone, slug)
        if answer.status_code != 200:
            return answer.status_code, self.write(phone, slug=slug).status_code
        shown = answer.json()
        kind = next((key for key in ("notice", "offer", "closed", "muted", "ended", "off") if shown.get(key)), "chat")
        return kind, self.write(phone, slug=slug).status_code


class WhoMayChatTests(PlanHarness):
    """Every row of the table, in its order."""

    def test_not_logged_in(self):
        self.assertEqual(self.stands(self.phone()), (401, 401))

    def test_without_a_plan_the_plans_are_offered(self):
        self.assertEqual(self.stands(self.fan()), ("offer", 428))

    def test_a_plan_without_the_chat_is_not_enough(self):
        fan = self.fan()
        self.ok(self.subscribe(fan, self.plan()))
        self.assertEqual(self.stands(fan)[0], "offer")

    def test_a_plan_for_her_opens_hers_and_one_for_all_opens_all(self):
        one, all_ = self.fan("one"), self.fan("all")
        self.ok(self.subscribe(one, self.sold))
        self.ok(self.subscribe(all_, self.chat_plan()))
        self.assertEqual([self.stands(one), self.stands(all_)], [("chat", 200)] * 2)
        self.assertEqual(self.stands(all_, "beta-collection"), ("chat", 200))
        self.assertNotEqual(self.stands(one, "beta-collection")[0], "chat")

    def test_who_just_paid_sees_the_notice_first(self):
        fan = self.joined(plan=False, agreed=False)
        self.ok(self.subscribe(fan, self.sold))
        self.assertEqual(self.stands(fan), ("notice", 428))

    def test_after_it_ended_the_old_messages_stay_and_renewing_goes_on(self):
        fan, her = self.fan(), self.invited()
        self.ok(self.subscribe(fan, self.sold))
        self.ok(self.write(fan, "在吗"))
        conversation = self.rows_of(her)[0]["id"]
        self.days = 31
        for phone, name in ((fan, "小糖"), (her, "taotao")):
            self.ok(phone.login(name))
        self.assertEqual(self.stands(fan), ("ended", 403))
        self.assertTrue(self.ok(self.window(fan))["renew"])
        self.csrf = self.login()
        self.ok(self.admin("PUT", f"/plans/{self.sold}/sale", {"on": False}))
        self.assertFalse(self.ok(self.window(fan))["renew"])           # nothing to renew with
        self.ok(self.admin("PUT", f"/plans/{self.sold}/sale", {"on": True}))
        self.assertEqual([m["text"] for m in self.ok(self.window(fan))["messages"]], ["在吗"])
        self.ok(self.answer(her, conversation, "还是回你一下"))       # what was asked while it ran may be answered
        self.assertEqual(self.ok(fan.web.get("/api/direct/unread"))["unread"], 1)
        self.ok(self.window(fan, after=0))
        refused = self.write(fan, "我不想活了")
        self.assertEqual((refused.status_code, refused.json()["help"]), (403, True))
        self.ok(self.subscribe(fan, self.sold))
        self.assertEqual(self.stands(fan), ("chat", 200))

    def test_what_was_bought_for_good_brings_no_chat(self):
        fan = self.fan()
        self.ok(self.order("wechat", client=fan.web))
        self.assertEqual(self.stands(fan)[0], "offer")

    def test_an_uploader_who_is_switched_off_is_read_and_not_written_to(self):
        fan, new = self.fan(), self.fan("new")
        for phone in (fan, new):
            self.ok(self.subscribe(phone, self.chat_plan()))
        self.ok(self.write(fan, "在吗"))
        self.ok(self.desk("PUT", "/uploaders/alpha", {"on": False}))
        self.assertEqual(self.stands(fan), ("off", 403))
        self.assertEqual(self.stands(new), (403, 403))              # never talked to her: no chat at all
        self.assertIsNone(self.uploader(web=new.web)["talk"])
        self.assertEqual(self.stands(fan, "beta-collection"), ("chat", 200))


class UploaderSwitchTests(PlanHarness):
    def listed(self, creator="alpha"):
        return next(u for u in self.ok(self.desk("GET"))["uploaders"] if u["id"] == creator)

    def test_she_can_only_be_opened_with_someone_who_answers(self):
        self.ok(self.desk("PUT", "/uploaders/alpha", {"on": False}))
        self.execute("DELETE FROM uploader_pages WHERE creator_id='alpha'")
        self.assertEqual(self.desk("PUT", "/uploaders/alpha", {"on": True}).status_code, 422)
        self.invited()
        self.ok(self.desk("PUT", "/uploaders/alpha", {"on": True}))
        self.assertEqual((self.listed()["on"], self.listed()["answering"]), (True, 1))
        self.assertEqual(self.desk("PUT", "/uploaders/nobody", {"on": True}).status_code, 404)

    def test_she_is_closed_by_itself_when_the_last_one_who_answers_is_removed(self):
        fan = self.fan()
        self.ok(self.subscribe(fan, self.sold))
        self.ok(self.write(fan))
        self.execute("DELETE FROM uploader_pages WHERE creator_id='alpha'")
        self.assertEqual(self.stands(fan), ("off", 403))
        self.assertEqual(self.offers(fan)["plans"], [])


class SellingTests(PlanHarness):
    """While the chat is a test, customers neither see nor can buy a plan with it."""

    def names(self, phone, slug="alpha-collection"):
        return [p["name"] for p in self.offers(phone, slug)["plans"]]

    def test_only_who_may_test_sees_and_buys_it(self):
        usual = self.plan(name="内容会员")
        fan, customer = self.fan(), self.phone()
        self.ok(customer.register("customer"))
        self.assertEqual((self.names(fan), self.names(customer), self.names(self.phone())), (["真人聊天", "内容会员"], ["内容会员"], ["内容会员"]))
        self.assertEqual(self.subscribe(customer, self.sold).status_code, 409)
        self.ok(self.subscribe(customer, usual))
        self.ok(self.desk("PUT", "/stage", {"stage": "off"}))
        self.assertEqual(self.names(fan), ["内容会员"])
        self.assertEqual(self.subscribe(fan, self.sold).status_code, 409)

    def test_it_is_not_sold_for_an_uploader_without_the_chat(self):
        everyone, fan = self.chat_plan(name="全站"), self.fan()
        self.ok(self.desk("PUT", "/uploaders/beta", {"on": False}))
        self.assertEqual((self.names(fan), self.names(fan, "beta-collection")), (["真人聊天", "全站"], []))
        self.ok(self.subscribe(fan, everyone))

    def test_her_old_page_does_not_offer_it_to_customers_either(self):
        self.plan(name="内容会员")
        self.ok(self.admin("PUT", "/pages/alpha", {"on": True}))
        self.assertEqual([p["name"] for p in self.bootstrap(self.other_client())["page"]["subscribe"]["plans"]], ["内容会员"])

    def test_a_page_cannot_live_on_a_plan_customers_do_not_see(self):
        self.chat_plan(name="都有", creator_id="alpha", features=["posts", "person"])
        self.assertEqual(self.admin("PUT", "/pages/alpha", {"on": True}).status_code, 409)

    def test_who_is_under_18_cannot_buy_it_or_be_given_it(self):
        fan = self.fan()
        user = self.rows("SELECT id FROM users WHERE username='小糖'")[0]["id"]
        self.execute("UPDATE direct_people SET underage_at=1 WHERE user_id=?", (user,))
        self.assertEqual(self.subscribe(fan, self.sold).status_code, 409)
        self.assertEqual(self.admin("POST", "/given", {"id": "a" * 32, "user_id": user, "plan_id": self.sold, "reason": "x"}).status_code, 409)

    def test_the_button_is_there_when_she_can_be_subscribed_to_and_not_when_nothing_is_for_sale(self):
        fan = self.fan()
        self.assertEqual(self.uploader(web=fan.web)["talk"], "/chat/alpha-collection")
        self.ok(self.admin("PUT", f"/plans/{self.sold}/sale", {"on": False}))
        self.assertIsNone(self.uploader(web=fan.web)["talk"])

    def test_the_plan_says_what_it_includes(self):
        plan, = self.offers(self.fan())["plans"]
        self.assertEqual(plan["includes"], ["真人聊天"])


class WaitingTests(PlanHarness):
    """Without these figures paying fans could wait for days and nobody would notice."""
    def setUp(self):
        super().setUp()
        self.fans, self.her = [self.joined(name) for name in ("one", "two", "three")], self.invited()

    def at(self, hours):
        self.days = hours / 24

    def figures(self, creator="alpha"):
        self.csrf = self.login()      # the portal's login is over after some hours
        return next(u for u in self.ok(self.desk("GET"))["uploaders"] if u["id"] == creator)

    def conversation(self, text):
        return next(r["id"] for r in self.rows_of(self.her) if r["last"] == text)

    def test_who_waits_and_who_waits_longer_than_a_day(self):
        self.ok(self.write(self.fans[0], "一"))
        self.at(20)
        self.ok(self.write(self.fans[0], "还在吗"))     # the wait began with the first
        self.ok(self.write(self.fans[1], "二"))
        self.at(25)
        shown = self.figures()
        self.assertEqual((shown["waiting"], shown["long"], shown["talking"]), (2, 1, 2))
        self.assertEqual([self.figures("beta")[key] for key in ("waiting", "long", "talking", "usual_wait")], [0, 0, 0, None])

    def test_the_usual_wait_is_the_middle_one_of_all_answers(self):
        for fan, text, hours in zip(self.fans, "一二三", (1, 2, 30)):
            self.at(0)
            self.ok(self.write(fan, text))
            self.at(hours)
            self.ok(self.answer(self.her, self.conversation(text), "在"))
            self.ok(self.answer(self.her, next(r["id"] for r in self.rows_of(self.her) if r["last"] == "在"), "又一条"))   # no second answer to the same question
        self.assertAlmostEqual(self.figures()["usual_wait"] / 3600, 2, delta=0.1)

    def test_how_many_have_the_chat_now(self):
        self.ok(self.subscribe(self.fan("buyer"), self.sold))
        self.assertEqual((self.figures()["subscribers"], self.figures("beta")["subscribers"]), (4, 3))


class RenewingForAllTests(ChatHarness):
    def test_a_chat_plan_for_all_can_be_renewed_whoever_takes_no_part(self):
        self.begin_test()
        plan, fan = self.chat_plan(), self.joined(plan=False)
        self.give("小糖", plan)
        offers = lambda: [p["id"] for p in self.ok(fan.web.get("/api/subscriptions"))["plans"]]
        self.assertEqual(offers(), [plan])
        self.ok(self.desk("PUT", "/uploaders/alpha", {"on": False}))     # the first uploader
        self.assertEqual(offers(), [plan])
        self.ok(self.desk("PUT", "/uploaders/beta", {"on": False}))      # nobody is left to chat with
        self.assertEqual(offers(), [])


if __name__ == "__main__":
    unittest.main()
