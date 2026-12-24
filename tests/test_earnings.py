"""「结算」: what each creator has earned, what was paid out, and what is still owed.

All money arrives in the platform's one ZPay account; payouts happen outside the site
and are only recorded here.
"""
import uuid

from test_creators import CreatorHarness
from test_page_admin import ADMIN


class EarningsHarness(CreatorHarness):
    def rows(self):
        response = self.client.get(ADMIN + "/api/earnings")
        self.assertEqual(response.status_code, 200, response.text)
        return {r["id"]: r for r in response.json()["creators"]}

    def money(self, creator_id):
        row = self.rows()[creator_id]
        return row["earned_cents"], row["paid_out_cents"], row["owed_cents"]

    def sell(self, slug, collection_id, **extra):
        response = self.order(self.other_client(), slug, collection_id, **extra)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class EarningsTests(EarningsHarness):
    def test_each_creator_earns_only_their_own_sales(self):
        self.activate(self.create())
        xiaoxia = next(c["id"] for c in self.creators() if c["slug"] == "xiaoxia")
        self.sell("xiaoxia", xiaoxia)
        self.sell("xiaoxia", xiaoxia)
        self.sell("alpha-collection", "alpha")
        self.assertEqual(self.money(xiaoxia), (7800, 0, 7800))
        self.assertEqual(self.money("alpha"), (1200, 0, 1200))
        self.assertEqual(self.money("beta"), (0, 0, 0))
        self.assertEqual(self.rows()[xiaoxia]["month_cents"], 7800)

    def test_unpaid_orders_and_demo_sales_are_not_live_earnings(self):
        self.sell("alpha-collection", "alpha")
        self.go_live()
        self.assertEqual(self.sell("alpha-collection", "alpha")["status"], "pending")
        self.assertEqual(self.money("alpha"), (0, 0, 0))

    def test_a_page_b_sale_belongs_to_the_creator_whose_content_was_unlocked(self):
        ab = self.client.get(ADMIN + "/api/ab", params={"slug": "alpha-collection"}).json()
        ab["content"]["offers"].append({"id": "o-beta", "label": "beta", "amount_cents": 500, "unlock": "beta"})
        self.call("PUT", "/api/ab?slug=alpha-collection",
                  {"experiment": {"status": "running", "b_percent": 100}, "content": ab["content"]})
        self.sell("alpha-collection", "alpha", offer_id="o-beta")
        self.assertEqual(self.money("beta"), (500, 0, 500))
        self.assertEqual(self.money("alpha"), (0, 0, 0))

    def test_a_removed_creator_is_still_owed(self):
        self.sell("beta-collection", "beta")
        owed = self.money("beta")[2]
        self.assertGreater(owed, 0)
        self.update("beta", status="removed")
        self.assertEqual(self.money("beta")[2], owed)
        self.assertEqual(self.rows()["beta"]["status"], "removed")


class PayoutTests(EarningsHarness):
    def setUp(self):
        super().setUp()
        self.sell("alpha-collection", "alpha")   # 12.00
        self.sell("alpha-collection", "alpha")   # 24.00 in all

    def pay(self, amount_cents, creator_id="alpha", payout_id=None, note="支付宝转账 0001", **options):
        return self.call("POST", "/api/payouts", {"id": payout_id or uuid.uuid4().hex, "creator_id": creator_id,
                                                  "amount_cents": amount_cents, "note": note}, **options)

    def history(self, creator_id="alpha"):
        response = self.client.get(ADMIN + f"/api/earnings/{creator_id}")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_a_payout_reduces_only_that_creators_balance(self):
        self.sell("beta-collection", "beta")
        beta = self.money("beta")
        self.assertEqual(self.pay(1000).status_code, 200)
        self.assertEqual(self.money("alpha"), (2400, 1000, 1400))
        self.assertEqual(self.money("beta"), beta)

    def test_paying_more_than_is_owed_is_refused(self):
        refused = self.pay(2401)
        self.assertEqual(refused.status_code, 422)
        self.assertIn("24.00", refused.json()["detail"])
        self.assertEqual(self.pay(2400).status_code, 200)
        self.assertEqual(self.pay(1).status_code, 422)
        self.assertEqual(self.money("alpha"), (2400, 2400, 0))

    def test_amounts_must_be_whole_positive_cents(self):
        for amount in (0, -100, 1.5, "100", True):
            with self.subTest(amount=amount):
                self.assertEqual(self.pay(amount).status_code, 422)
        self.assertEqual(self.money("alpha"), (2400, 0, 2400))

    def test_sending_the_same_payout_twice_records_it_once(self):
        same = uuid.uuid4().hex
        self.assertEqual([self.pay(1000, payout_id=same).status_code for _ in range(2)], [200, 200])
        self.assertEqual(self.money("alpha"), (2400, 1000, 1400))
        self.assertEqual(self.pay(500, payout_id=same).status_code, 409)

    def test_a_cancelled_payout_restores_the_balance_and_stays_in_the_history(self):
        payout = uuid.uuid4().hex
        self.pay(1000, payout_id=payout)
        for _ in range(2):   # cancelling twice changes nothing more
            self.assertEqual(self.call("POST", f"/api/payouts/{payout}/cancel").status_code, 200)
        self.assertEqual(self.money("alpha"), (2400, 0, 2400))
        entry, = self.history()["payouts"]
        self.assertEqual((entry["id"], entry["amount_cents"], entry["note"], entry["created_by"]),
                         (payout, 1000, "支付宝转账 0001", "owner"))
        self.assertIsNotNone(entry["cancelled_at"])
        self.assertEqual(self.call("POST", "/api/payouts/unknown/cancel").status_code, 404)

    def test_the_history_lists_that_creators_paid_orders(self):
        self.sell("beta-collection", "beta")
        orders = self.history()["orders"]
        self.assertEqual([o["amount_cents"] for o in orders], [1200, 1200])
        self.assertTrue(all(o["reference"] and o["paid_at"] for o in orders))
        self.assertEqual(self.client.get(ADMIN + "/api/earnings/nobody").status_code, 404)
        self.assertEqual(self.pay(1, creator_id="nobody").status_code, 404)

    def test_a_removed_creator_can_still_be_paid(self):
        self.update("alpha", status="removed")
        self.assertEqual(self.pay(2400).status_code, 200)

    def test_settling_needs_an_admin_session_and_csrf(self):
        payout = uuid.uuid4().hex
        self.pay(1000, payout_id=payout)
        stranger = self.other_client()
        for path in ("/api/earnings", "/api/earnings/alpha"):
            self.assertEqual(stranger.get(ADMIN + path).status_code, 401)
        self.assertEqual(self.pay(1, client=stranger).status_code, 401)
        self.assertEqual(self.pay(1, csrf="wrong").status_code, 403)
        self.assertEqual(self.call("POST", f"/api/payouts/{payout}/cancel", client=stranger).status_code, 401)
        self.assertEqual(self.call("POST", f"/api/payouts/{payout}/cancel", csrf="wrong").status_code, 403)
        self.assertEqual(self.money("alpha"), (2400, 1000, 1400))
