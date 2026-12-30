"""The AI chat with a subscription: so many replies a day, then the ones that were bought."""
import time
import unittest
from unittest.mock import patch

from test_accounts import AccountHarness
from test_companion_public import PACK, PublicHarness
from test_subscriptions import DAY, PlanHarness

BOTH = {"features": ["posts", "companion"], "daily_replies": 2}


class DailyHarness(PublicHarness):
    ok, phone, open_registration = AccountHarness.ok, AccountHarness.phone, AccountHarness.open_registration
    admin, plan, subscribe = PlanHarness.admin, PlanHarness.plan, PlanHarness.subscribe
    ask = PlanHarness.ask

    def setUp(self):
        super().setUp()
        for slug in ("alpha-collection", "beta-collection"):
            tuning = self.companion(slug)["tuning"]
            self.ok(self.call("PUT", f"/api/companion/tuning?slug={slug}", {**tuning, "packs": [PACK], "trial_rounds": 0}))
        self.open_registration()
        # From a quiet hour, so that a test never runs across midnight in Beijing.
        noon = int(time.time()) // DAY * DAY + 4 * 3600
        self.offset = noon - time.time()
        real = time.time
        self.stack.enter_context(patch("time.time", lambda: real() + self.offset))

    def subscriber(self, *plans, name="小明"):
        """A phone of someone with these plans, ready to chat."""
        customer = self.customer()
        phone = self.phone(customer.web)
        self.ok(phone.register(name))
        for plan in plans:
            self.ok(self.subscribe(phone, plan))
        customer.csrf, customer.account = phone.state()["csrf_token"], phone
        self.ok(customer.agree())
        return customer

    def talk(self, customer, times=1, slug="alpha-collection"):
        return [self.ok(customer.say("今天吃了面", slug)) for _ in range(times)]


class DailyTests(DailyHarness):
    def test_a_subscriber_chats_without_unlocking_her_up_to_the_days_limit(self):
        customer = self.subscriber(self.plan(**BOTH))
        entered = customer.enter()
        self.assertEqual((entered["unlocked"], entered["left"], entered["today"]), (True, 2, {"limit": 2, "left": 2}))
        answers = self.talk(customer, 3)
        self.assertEqual([(a["guard"], a["left"]) for a in answers], [(None, 1), (None, 0), ("trial", 0)])

    def test_the_next_day_in_beijing_there_are_new_ones_and_none_are_saved_up(self):
        customer = self.subscriber(self.plan(**BOTH))
        self.talk(customer)
        self.offset += 11.9 * 3600          # 23:54 in Beijing, the same day
        self.assertEqual(customer.enter()["left"], 1)
        self.offset += 0.2 * 3600           # past midnight
        self.assertEqual(customer.enter()["left"], 2)

    def test_bought_replies_are_used_after_the_days_and_stay_for_good(self):
        plan = self.plan(**BOTH)
        customer = self.subscriber(plan)
        fan = customer.enter()["fan"]["id"]
        self.ok(customer.ask("POST", f"/fans/{fan}/orders", {"kind": "pack", **PACK, "id": "a" * 32}))
        self.assertEqual(customer.enter()["left"], 102)
        self.talk(customer, 3)
        entered = customer.enter()
        self.assertEqual((entered["today"]["left"], entered["paid"], entered["left"]), (0, 99, 99))
        self.offset += 31 * DAY             # the subscription is over
        self.assertEqual(customer.enter()["paid"], 99)
        self.assertEqual(self.talk(customer)[0]["left"], 98)

    def test_when_it_ends_the_chat_can_still_be_read_but_not_continued(self):
        customer = self.subscriber(self.plan(**BOTH))
        self.talk(customer)
        self.offset += 31 * DAY
        entered = customer.enter()
        self.assertEqual((entered["unlocked"], entered["left"], entered["today"], len(entered["messages"]) > 0), (False, 0, None, True))
        self.ok(customer.ask("POST", f"/fans/{entered['fan']['id']}/open"))
        self.assertEqual(self.talk(customer)[0]["guard"], "trial")
        self.assertEqual([c["slug"] for c in customer.account.me["chats"]], ["alpha-collection"])

    def test_the_days_replies_of_a_plan_for_all_are_shared_by_all_uploaders(self):
        customer = self.subscriber(self.plan(creator_id=None, **BOTH))
        self.talk(customer)
        self.assertEqual(self.talk(customer, slug="beta-collection")[0]["left"], 0)
        self.assertEqual(customer.enter()["left"], 0)

    def test_two_plans_for_two_uploaders_each_bring_their_own(self):
        customer = self.subscriber(self.plan(**BOTH), self.plan(creator_id="beta", **BOTH))
        self.talk(customer, 2)
        self.assertEqual((customer.enter()["left"], customer.enter("beta-collection")["left"]), (0, 2))

    def test_a_plan_without_the_chat_leaves_the_chat_as_it_was(self):
        customer = self.subscriber(self.plan())
        entered = customer.enter()
        self.assertEqual((entered["unlocked"], entered["left"], entered["today"]), (False, 0, None))

    def test_a_fan_who_unlocked_her_for_good_keeps_that_and_uses_the_days_first(self):
        customer = self.subscriber()
        self.ok(customer.unlock())
        self.ok(self.subscribe(customer.account, self.plan(**BOTH)))
        self.talk(customer)
        entered = customer.enter()
        self.assertEqual((entered["today"]["left"], entered["paid"]), (1, 20))

    def test_another_phone_of_the_account_shares_the_limit(self):
        customer = self.subscriber(self.plan(**BOTH))
        self.talk(customer)
        other = self.customer()
        self.ok(self.phone(other.web).login())
        other.csrf = self.phone(other.web).state()["csrf_token"]
        self.assertEqual(self.talk(other)[0]["left"], 0)

    def test_another_answer_costs_one_too_and_a_blocked_message_none(self):
        customer = self.subscriber(self.plan(**BOTH))
        self.talk(customer)
        fan = customer.enter()["fan"]["id"]
        customer.say("你是真人吗")          # answered by a rule
        self.assertEqual(customer.enter()["left"], 1)
        self.ok(customer.ask("POST", f"/fans/{fan}/retry"))
        self.assertEqual(customer.enter()["left"], 0)

    def test_someone_under_18_cannot_buy_a_plan_with_the_chat(self):
        with_chat, without = self.plan(**BOTH), self.plan()
        customer = self.subscriber()
        customer.enter()
        self.execute("UPDATE companion_visitors SET underage=1")
        self.assertEqual(self.subscribe(customer.account, with_chat).status_code, 409)
        self.ok(self.subscribe(customer.account, without))

    def test_the_choosing_page_shows_her_as_open(self):
        customer = self.subscriber(self.plan(**BOTH))
        customer.enter()
        customer.enter("beta-collection")
        cards = {c["slug"]: (c["unlocked"], c["left"]) for c in self.ok(customer.ask("POST", "/choose?slug=alpha-collection"))["cards"]}
        self.assertEqual(cards, {"alpha-collection": (True, 2), "beta-collection": (False, 0)})


class CostTests(DailyHarness):
    USAGE = {"prompt_tokens": 1000, "completion_tokens": 50, "prompt_cache_hit_tokens": 400}

    def test_what_the_provider_counts_is_kept_and_priced(self):
        customer = self.subscriber(self.plan(**BOTH))
        inner = self.app.state.companion_model.transport

        def counted(request):
            answer = inner.handle_request(request)
            import httpx, json
            return httpx.Response(200, json={**json.loads(answer.read()), "usage": self.USAGE})
        import httpx
        self.app.state.companion_model.transport = httpx.MockTransport(counted)
        self.talk(customer)
        self.ok(self.admin("PUT", "/rates", {"hit": 0.02, "miss": 1, "output": 4}))
        cost = self.ok(self.admin("GET"))["cost"]
        calls = self.rows("SELECT SUM(calls) n FROM model_usage")[0]["n"]
        self.assertGreaterEqual(calls, 2)     # the reply, and what is learnt from it
        self.assertEqual((cost["replies"], cost["tokens_in"], cost["tokens_out"]), (1, 1000 * calls, 50 * calls))
        self.assertAlmostEqual(cost["yuan"], calls * (400 * 0.02 + 600 * 1 + 50 * 4) / 1e6)
        self.assertAlmostEqual(cost["per_reply"], cost["yuan"])

    def test_without_counts_there_is_no_cost_and_the_chat_goes_on(self):
        self.talk(self.subscriber(self.plan(**BOTH)))
        cost = self.ok(self.admin("GET"))["cost"]
        self.assertIsNone(cost["per_reply"])

    def test_rates_that_are_no_prices_are_refused(self):
        self.assertEqual(self.admin("PUT", "/rates", {"hit": -1, "miss": 1, "output": 4}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
