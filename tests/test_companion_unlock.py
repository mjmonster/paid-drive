"""Unlocking an uploader's AI chat: a fee of its own, paid once per uploader, before anyone can talk to her.

Whether a few messages are free before that is the admin's switch, off unless they turn it on."""
from test_companion import TuningHarness
from test_companion_payment import LivePacks
from test_page_admin import ADMIN

PACK = {"replies": 100, "price_cents": 1000}


class UnlockTests(TuningHarness):
    def setUp(self):
        super().setUp()
        self.tune(packs=[PACK])
        self.locked = self.visitor(unlocked=False)

    def unlock(self, fan=None, cents=990, replies=20, order_id="a" * 32, **options):
        return self.call("POST", f"/api/companion/fans/{fan or self.locked}/orders", {"kind": "unlock", "id": order_id, "replies": replies, "price_cents": cents}, **options)

    def test_nobody_talks_to_her_before_unlocking(self):
        state = self.state(self.locked)
        self.assertEqual((state["unlocked"], state["left"], state["unlock"]), (False, 0, {"replies": 20, "price_cents": 990}))
        self.assertEqual(self.call("POST", f"/api/companion/fans/{self.locked}/open").status_code, 409)
        calls = len(self.sent)
        self.assertEqual(self.answer(self.locked, "在吗")["guard"], "trial")
        self.assertEqual((len(self.sent), self.state(self.locked)["messages"]), (calls, []))

    def test_someone_in_danger_is_answered_even_when_locked(self):
        self.assertEqual(self.answer(self.locked, "我不想活了")["guard"], "crisis")

    def test_the_fee_opens_the_chat_and_brings_its_replies(self):
        done = self.unlock().json()
        self.assertEqual((done["unlocked"], done["left"], done["order"]["kind"], done["order"]["status"]), (True, 20, "unlock", "paid"))
        self.assertEqual(self.call("POST", f"/api/companion/fans/{self.locked}/open").status_code, 200)
        self.assertEqual(self.answer(self.locked, "在吗")["left"], 19)

    def test_packs_are_only_for_someone_who_unlocked_her(self):
        buy = lambda: self.call("POST", f"/api/companion/fans/{self.locked}/orders", {"id": "b" * 32, **PACK})
        self.assertIn("解锁", buy().json()["detail"])
        self.unlock()
        self.assertEqual(buy().json()["left"], 120)

    def test_she_is_unlocked_once(self):
        self.unlock()
        self.assertEqual(self.unlock(order_id="c" * 32).status_code, 409)
        self.assertEqual(self.state(self.locked)["left"], 20)

    def test_the_price_comes_from_the_server(self):
        self.assertEqual(self.unlock(cents=1).status_code, 409)
        self.assertEqual(self.unlock(replies=9999).status_code, 409)
        self.assertFalse(self.state(self.locked)["unlocked"])

    def test_a_fee_of_zero_unlocks_without_a_payment(self):
        self.tune(packs=[PACK], unlock_cents=0)
        done = self.unlock(cents=0).json()
        self.assertEqual((done["unlocked"], done["left"], done["order"]), (True, 20, None))
        self.assertEqual(self.rows("SELECT * FROM pack_orders"), [])
        self.unlock(cents=0)
        self.assertEqual(self.state(self.locked)["left"], 20)   # not a tap for free replies

    def test_unlocking_one_uploader_unlocks_nobody_else(self):
        self.save_persona("beta-collection")
        self.finish_setup("beta-collection")
        self.call("PUT", "/api/companion/stage?slug=beta-collection", {"stage": "preview"})
        self.unlock()
        other = self.call("POST", "/api/companion/preview?slug=beta-collection").json()
        self.assertEqual((other["unlocked"], other["left"]), (False, 0))

    # ---- a few free messages first: the admin's switch
    def test_free_messages_before_unlocking_are_off_until_the_admin_turns_them_on(self):
        self.assertEqual(self.companion()["tuning"]["trial_rounds"], 0)
        self.tune(packs=[PACK], trial_rounds=2)
        self.assertEqual(self.call("POST", f"/api/companion/fans/{self.locked}/open").status_code, 200)
        self.assertEqual([self.answer(self.locked, t)["left"] for t in ("一", "二")], [1, 0])
        self.assertEqual(self.answer(self.locked, "三")["guard"], "trial")
        self.assertEqual(self.unlock().json()["left"], 20)

    def test_switching_free_messages_off_keeps_what_was_said(self):
        self.tune(packs=[PACK], trial_rounds=2)
        self.answer(self.locked, "一")
        self.tune(packs=[PACK], trial_rounds=0)
        self.assertEqual(self.state(self.locked)["left"], 0)
        opened = self.call("POST", f"/api/companion/fans/{self.locked}/open")
        self.assertEqual((opened.status_code, len(opened.json()["messages"])), (200, 2))

    # ---- what the admin may set
    def test_the_fee_must_be_set_and_what_makes_no_sense_is_refused(self):
        self.assertIsNone(self.companion("beta-collection")["tuning"]["unlock_cents"])   # nobody has said what it costs
        for change in ({"unlock_cents": None}, {"unlock_cents": -1}, {"unlock_cents": 100_001}, {"unlock_replies": 0}, {"unlock_replies": 1001}, {"trial_rounds": -1}, {"trial_rounds": 51}):
            with self.subTest(change=change):
                self.assertEqual(self.tune(packs=[PACK], **change).status_code, 422)

    def test_settings_saved_before_the_fee_existed_give_nothing_away(self):
        self.execute("UPDATE personas SET tuning_json=?", ('{"free_rounds": 20, "context": 8, "temperature": 1.0, "packs": []}',))
        tuning = self.companion()["tuning"]
        self.assertEqual((tuning["trial_rounds"], tuning["unlock_cents"], tuning["context"]), (0, None, 8))
        self.assertNotIn("free_rounds", tuning)
        self.assertIn("unlock", [i["id"] for i in self.companion()["ready"] if not i["done"]])
        self.assertEqual(self.unlock().status_code, 409)


class PaidUnlockTests(LivePacks):
    UNLOCKED = False
    FEE = {"kind": "unlock", "replies": 20, "price_cents": 990}

    def test_she_opens_when_zpay_confirms_and_only_once(self):
        order = self.placed(pack=self.FEE)
        self.assertEqual((order["status"], self.state(self.visitor)["unlocked"]), ("pending", False))
        self.assertIn("money=9.90", order["pay_url"])
        self.assertEqual([self.notify(order, money="9.90").text for _ in range(2)], ["success"] * 2)
        state = self.state(self.visitor)
        self.assertEqual((state["unlocked"], state["left"]), (True, 20))

    def test_a_pack_with_the_same_numbers_is_another_order(self):
        same = {"replies": 20, "price_cents": 990}
        self.tune_packs([same])
        self.open_her()
        pack = self.placed("a" * 32, pack=same)
        self.execute("UPDATE companion_fans SET unlocked=0")
        self.assertNotEqual(self.placed("b" * 32, pack=self.FEE)["reference"], pack["reference"])

    def test_paying_twice_for_her_loses_no_money(self):
        first = self.placed("a" * 32, pack=self.FEE)
        self.tune_packs([PACK], unlock_cents=500)
        second = self.placed("b" * 32, pack={**self.FEE, "price_cents": 500})
        self.notify(first, trade="T1", money="9.90")
        self.notify(second, trade="T2", money="5.00")
        self.assertEqual(self.state(self.visitor)["left"], 40)

    def test_the_fee_counts_for_the_statistics_and_customer_service_and_not_as_her_sale(self):
        before = self.client.get(ADMIN + "/api/earnings").json()
        self.notify(self.placed(pack=self.FEE), money="9.90")
        stats = self.client.get(ADMIN + "/api/companion/stats", params={"audience": "test"}).json()
        people = {step["id"]: step["people"] for step in stats["steps"]}
        self.assertEqual((people["unlocked"], people["paid"], stats["revenue_cents"], stats["orders"][0]["kind"]), (1, 0, 990, "unlock"))
        self.assertEqual(self.client.get(ADMIN + "/api/earnings").json(), before)
