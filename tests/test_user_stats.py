"""Registered users in the statistics: how many, who comes back, where sign-ups come from and stop, and who pays again."""
import time
import unittest
from unittest.mock import patch

from test_companion_public import PACK
from test_daily_replies import BOTH, DailyHarness
from test_page_admin import ADMIN
from test_subscriptions import DAY, PlanHarness


class UserHarness(PlanHarness):
    def setUp(self):
        super().setUp()
        # From noon in Beijing, so that a test never runs across midnight there.
        noon, real = int(time.time()) // DAY * DAY + 4 * 3600, self.real_time
        offset = noon - real()
        self.real_time = lambda: real() + offset

    def later(self, days):
        """So many days after the start. The admin's login does not last that long."""
        self.days = days
        self.csrf = self.login()

    def portal(self, method, path, body=None):
        return self.ok(self.client.request(method, ADMIN + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))

    def users(self, days=7):
        return self.portal("GET", f"/api/stats?days={days}")["users"]

    def totals(self, days=7):
        return self.users(days)["totals"]

    def person(self, name):
        phone = self.phone()
        self.ok(phone.register(name))
        return phone

    def uploader(self, name):
        link = self.portal("POST", "/api/accounts/invites", {"creator_id": "alpha"})["url"].split("#invite=")[1]
        phone = self.phone()
        self.ok(phone.register(name, invite=link))
        return phone

    def open_site(self, phone):
        self.assertEqual(phone.web.get("/c/alpha-collection").status_code, 200)


class CountTests(UserHarness):
    def test_registered_users_are_counted_and_invited_uploaders_are_not(self):
        self.person("old")
        self.later(10)
        self.person("new")
        self.uploader("uploader")
        totals = self.totals()
        self.assertEqual((totals["registered"], totals["new"]), (2, 1))
        self.assertEqual(self.totals(30)["new"], 2)

    def test_account_numbers_are_for_the_whole_site_only(self):
        self.person("someone")
        self.assertIsNone(self.portal("GET", "/api/stats?page=alpha")["users"])


class ActivityTests(UserHarness):
    def active(self):
        totals = self.totals()
        return totals["active_today"], totals["active_week"], totals["active_month"]

    def test_someone_on_two_phones_is_one_active_user(self):
        self.person("one")
        other = self.phone()
        self.ok(other.login("one"))
        self.open_site(other)
        self.person("two")
        self.uploader("uploader")
        self.assertEqual(self.active(), (2, 2, 2))

    def test_active_users_of_a_day_a_week_and_a_month(self):
        one, two = self.person("one"), self.person("two")
        self.later(3)
        self.open_site(one)
        self.assertEqual(self.active(), (1, 2, 2))
        self.later(8)
        self.assertEqual(self.active(), (0, 1, 2))
        self.open_site(two)
        self.assertEqual(self.active(), (1, 2, 2))

    def test_a_page_that_only_asks_for_news_by_itself_is_no_activity(self):
        phone = self.person("one")
        self.later(1)
        phone.state()
        self.assertEqual(self.active()[0], 0)

    def test_a_visitor_who_is_logged_out_is_no_active_user(self):
        phone = self.person("one")
        self.ok(phone.logout())
        self.later(1)
        self.open_site(phone)
        self.assertEqual(self.active()[0], 0)

    def test_before_anything_was_recorded_it_is_unknown_not_zero(self):
        self.assertEqual(self.active(), (None, None, None))


class MoneyTests(UserHarness):
    def test_who_never_bought_who_bought_again_and_what_a_buyer_spends(self):
        plan = self.plan()
        self.person("looker")
        self.ok(self.subscribe(self.person("once"), plan))
        twice = self.person("twice")
        self.ok(self.subscribe(twice, plan))
        self.ok(self.subscribe(twice, plan))
        self.ok(self.subscribe(self.uploader("uploader"), plan))
        totals = self.totals()
        self.assertEqual([totals[key] for key in ("paying", "never_bought", "repeat", "average_cents")], [2, 1, 1, 2985])   # 3 × ¥19.90 by two people

    def test_what_was_bought_before_registering_belongs_to_the_account(self):
        phone = self.phone()
        self.open_registration(False)
        self.ok(self.order("content", client=phone.web))
        self.open_registration()
        self.ok(phone.register("buyer"))
        self.assertEqual((self.totals()["paying"], self.totals()["never_bought"]), (1, 0))

    def test_an_order_nobody_paid_is_no_purchase(self):
        self.ok(self.subscribe(self.person("one"), self.plan()))
        self.execute("UPDATE subscriptions SET status='pending',paid_at=NULL")
        totals = self.totals()
        self.assertEqual((totals["paying"], totals["average_cents"], totals["subscribers"], totals["new_subscribers"]), (0, None, 0, 0))


class SubscriberTests(UserHarness):
    def test_subscribers_new_ones_and_those_about_to_end(self):
        plan = self.plan()
        early = self.person("early")
        self.ok(self.subscribe(early, plan))
        self.later(25)
        self.ok(self.subscribe(self.person("late"), plan))
        totals = self.totals()
        self.assertEqual([totals[key] for key in ("subscribers", "new_subscribers", "expiring")], [2, 1, 1])
        self.ok(self.subscribe(early, plan))        # renewed in time: no longer about to end, and not new
        totals = self.totals()
        self.assertEqual([totals[key] for key in ("subscribers", "new_subscribers", "expiring")], [2, 1, 0])

    def test_one_that_customer_service_ended_is_no_subscriber(self):
        order = self.ok(self.subscribe(self.person("one"), self.plan()))
        self.ok(self.admin("PUT", f"/orders/{order['id']}/revoked", {"on": True}))
        self.assertEqual(self.totals()["subscribers"], 0)

    def test_how_many_of_those_that_ended_were_bought_again(self):
        plan = self.plan()
        in_time, too_late, gone, elsewhere = (self.person(name) for name in ("in_time", "too_late", "gone", "elsewhere"))
        for phone in (in_time, too_late, gone, elsewhere):
            self.ok(self.subscribe(phone, plan))
        self.assertEqual((self.totals()["ended"], self.totals()["renewal"]), (0, None))
        self.later(28)
        self.ok(self.subscribe(in_time, plan))
        self.ok(self.subscribe(elsewhere, self.plan(creator_id="beta")))   # another uploader's: not a renewal of hers
        self.later(32)
        self.ok(self.subscribe(too_late, plan))
        totals = self.totals()
        self.assertEqual((totals["ended"], totals["renewed"], totals["renewal"]), (4, 2, 0.5))

    def test_going_on_with_a_plan_for_all_uploaders_is_a_renewal(self):
        phone = self.person("one")
        self.ok(self.subscribe(phone, self.plan()))
        self.later(31)
        self.ok(self.subscribe(phone, self.plan(creator_id=None)))
        self.assertEqual(self.totals()["renewal"], 1.0)


class ChatMoneyTests(DailyHarness):
    def test_replies_bought_in_the_ai_chat_count_as_money_of_the_account(self):
        customer = self.subscriber(self.plan(**BOTH))
        fan = customer.enter()["fan"]["id"]
        self.ok(customer.ask("POST", f"/fans/{fan}/orders", {"kind": "pack", **PACK, "id": "a" * 32}))
        totals = self.ok(self.client.get(ADMIN + "/api/stats"))["users"]["totals"]
        self.assertEqual((totals["repeat"], totals["average_cents"]), (1, 1990 + PACK["price_cents"]))


class StepTests(UserHarness):
    def visit(self, phone, src="douyin"):
        self.assertEqual(self.post("/api/stats/event", {"collection_id": "alpha", "kind": "view", "src": src}, phone.web).status_code, 204)

    def look(self, phone, step="opened"):
        return phone.send("POST", "/step", {"step": step}).status_code

    def steps(self):
        steps = self.users()["steps"]
        return [steps[key] for key in ("visitors", "opened", "tried", "done", "paid")]

    def test_each_step_from_a_visit_to_a_payment_counts_browsers(self):
        plan, phones = self.plan(), [self.phone() for _ in range(5)]
        for phone in phones:
            self.visit(phone)
        for phone in phones[1:]:
            self.assertEqual((self.look(phone), self.look(phone)), (204, 204))
        self.assertEqual(phones[2].register("x").status_code, 422)      # tried, and was refused
        self.ok(phones[3].register("registered"))
        self.ok(phones[4].register("buyer"))
        self.ok(self.subscribe(phones[4], plan))
        self.assertEqual(self.steps(), [5, 4, 3, 2, 1])

    def test_what_was_paid_before_registering_did_not_follow_from_it(self):
        phone = self.phone()
        self.open_registration(False)
        self.ok(self.order("content", client=phone.web))
        self.open_registration()
        self.later(1)
        self.ok(phone.register("buyer"))
        self.assertEqual(self.steps()[3:], [1, 0])

    def test_visitors_from_before_the_steps_were_recorded_are_left_out(self):
        self.visit(self.phone())
        self.assertIsNone(self.users()["steps"])
        self.later(2)
        phone = self.phone()
        self.visit(phone)
        self.look(phone)
        self.assertEqual(self.steps(), [1, 1, 0, 0, 0])

    def test_invited_uploaders_take_no_part_in_it(self):
        self.uploader("uploader")
        self.assertIsNone(self.users()["steps"])

    def test_the_browser_can_only_say_that_it_opened_the_form(self):
        for step in ("done", "tried", "hack"):
            self.assertEqual(self.look(self.phone(), step), 422)

    def test_channels_bring_registered_users_and_buyers(self):
        plan = self.plan()
        for name, src in (("a", "douyin"), ("b", "douyin"), ("c", "qq")):
            phone = self.phone()
            self.visit(phone, src)
            self.ok(phone.register("user_" + name))
            if name == "a":
                self.ok(self.subscribe(phone, plan))
        self.person("unknown")
        self.assertEqual([(s["label"], s["registered"], s["paying"], s["revenue_cents"]) for s in self.users()["sources"]],
                         [("抖音", 2, 1, 1990), ("QQ", 1, 0, 0), ("无来源记录", 1, 0, 0)])

    def test_the_channel_stays_when_the_browser_logs_in_again(self):
        phone = self.phone()
        self.visit(phone)
        self.ok(phone.register("one"))
        self.ok(phone.logout())
        self.ok(phone.login("one"))
        self.assertEqual([s["label"] for s in self.users()["sources"]], ["抖音"])
        self.assertEqual(self.steps()[3], 1)


class ReturnTests(UserHarness):
    def returned(self):
        return {r["after"]: (r["users"], r["back"]) for r in self.users()["returned"]}

    def test_who_is_back_one_and_seven_and_thirty_days_after_registering(self):
        loyal, lost = self.person("loyal"), self.person("lost")
        self.later(1)
        self.open_site(loyal)
        self.open_site(lost)
        self.assertEqual(self.returned(), {1: (0, 0), 7: (0, 0), 30: (0, 0)})      # the day is not over yet
        self.later(7)
        self.open_site(loyal)
        self.later(8)
        self.assertEqual(self.returned(), {1: (2, 2), 7: (2, 1), 30: (0, 0)})
        self.later(31)
        self.assertEqual(self.returned()[30], (2, 0))

    def test_days_before_activity_was_recorded_are_not_held_against_anyone(self):
        phone = self.person("early")
        self.execute("DELETE FROM user_days")
        self.later(3)
        self.open_site(phone)
        self.later(8)
        self.assertEqual(self.returned(), {1: (0, 0), 7: (1, 0), 30: (0, 0)})


class DayTests(UserHarness):
    def test_each_day_has_its_own_numbers(self):
        one, plan = self.person("one"), self.plan()
        self.later(1)
        two = self.person("two")
        self.open_site(one)
        self.ok(self.subscribe(two, plan))
        days = self.users()["days"]
        self.assertEqual(len(days), 7)
        self.assertEqual([[d[key] for key in ("new", "active", "buyers", "new_subscribers")] for d in days[-3:]], [[0, None, 0, 0], [1, 1, 0, 0], [1, 2, 1, 1]])
