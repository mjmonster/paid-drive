"""The statistics of the AI chat when a visitor can move between uploaders: people are counted once, whoever they look at."""
from test_companion_choose import ChooseHarness
from test_page_admin import ADMIN

FEE = {"kind": "unlock", "replies": 20, "price_cents": 990}


class FunnelTests(ChooseHarness):
    def setUp(self):
        super().setUp()
        self.open_up()
        self.alpha, self.beta = (self.call("POST", f"/api/companion/enter?slug={slug}-collection").json()["fan"]["id"] for slug in ("alpha", "beta"))

    def did(self, fan, *kinds):
        for kind in kinds:
            self.assertEqual(self.call("POST", f"/api/companion/fans/{fan}/events", {"kind": kind}).status_code, 204, kind)

    def unlock(self, fan, order_id):
        self.assertEqual(self.call("POST", f"/api/companion/fans/{fan}/orders", {**FEE, "id": order_id * 32}).status_code, 200)

    def report(self, **params):
        response = self.client.get(ADMIN + "/api/companion/stats", params={"audience": "test", **params})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def people(self, **params):
        return {step["id"]: step["people"] for step in self.report(**params)["steps"]}

    def test_someone_who_looks_at_two_uploaders_is_one_person(self):
        self.did(self.alpha, "seen", "opened", "listed", "picked", "viewed")
        self.did(self.beta, "picked", "viewed")
        self.assertEqual(self.people()["viewed"], 1)
        self.assertEqual([(u["id"], u["viewed"]) for u in self.report()["uploaders"] if u["viewed"]], [("alpha", 1), ("beta", 1)])

    def test_the_choosing_page_shows_how_many_picked_and_whom(self):
        self.did(self.alpha, "seen", "opened", "listed")
        self.assertEqual(self.report()["chooser"], {"saw": 1, "picked": 0, "elsewhere": 0})
        self.did(self.beta, "picked", "viewed")   # came from alpha's page, chose beta
        self.assertEqual(self.report()["chooser"], {"saw": 1, "picked": 1, "elsewhere": 1})
        self.assertEqual({u["id"]: u["picked"] for u in self.report()["uploaders"] if u["picked"]}, {"beta": 1})

    def test_choosing_the_one_whose_page_it_was_is_not_going_elsewhere(self):
        self.did(self.alpha, "listed", "picked")
        self.assertEqual(self.report()["chooser"], {"saw": 1, "picked": 1, "elsewhere": 0})

    def test_with_the_choosing_page_off_the_funnel_is_whole_without_it(self):
        self.did(self.alpha, "seen", "opened", "viewed", "agreed")
        self.unlock(self.alpha, "a")
        steps = self.people()
        self.assertEqual([steps[k] for k in ("seen", "opened", "viewed", "agreed", "unlocked")], [1] * 5)
        self.assertEqual(self.report()["chooser"]["saw"], 0)

    def test_the_notice_comes_before_her_page_and_days_from_before_that_add_up_too(self):
        self.did(self.alpha, "seen", "opened", "viewed")   # until 2026-12-30 consent was asked for only after 「解锁」
        steps = self.report()["steps"]
        self.assertEqual([s["id"] for s in steps][:5], ["seen", "opened", "agreed", "viewed", "wanted"])
        self.assertIn("18+", steps[2]["label"])
        self.assertEqual([s["people"] for s in steps][:5], [1, 1, 1, 1, 0])

    def test_who_tapped_unlock_stands_between_seeing_her_page_and_paying(self):
        self.did(self.alpha, "seen", "opened", "agreed", "viewed", "wanted", "wanted")
        steps = self.report()["steps"]
        self.assertEqual([(s["id"], s["people"]) for s in steps][3:6], [("viewed", 1), ("wanted", 1), ("unlocked", 0)])
        self.assertEqual(steps[4]["label"], "点了解锁或订阅")

    def test_whoever_unlocked_before_taps_were_counted_must_have_tapped(self):
        self.unlock(self.alpha, "a")
        steps = self.people()
        self.assertEqual((steps["wanted"], steps["unlocked"]), (1, 1))

    def test_income_is_split_into_fees_and_packs(self):
        self.unlock(self.alpha, "a")
        self.call("POST", f"/api/companion/fans/{self.alpha}/orders", {"id": "b" * 32, "replies": 100, "price_cents": 1000})
        report = self.report()
        self.assertEqual((report["revenue_cents"], report["unlock_cents"]), (1990, 990))

    def test_free_messages_are_counted_apart_and_running_out_of_them_is_not_running_out_of_replies(self):
        self.tune(packs=[self.PACK], trial_rounds=1)
        self.answer(self.alpha, "在吗")
        self.assertEqual((self.report()["trial"], self.people()["chatted"], self.people()["ended"]), ({"tried": 1, "unlocked": 0}, 1, 0))
        self.unlock(self.alpha, "a")
        self.assertEqual(self.report()["trial"], {"tried": 1, "unlocked": 1})

    def test_rows_from_before_still_count_and_erasing_someone_leaves_no_trace_of_them(self):
        self.did(self.alpha, "seen")
        self.execute("UPDATE companion_activity SET visitor=NULL")
        self.assertEqual(self.people()["seen"], 1)
        self.did(self.beta, "seen")
        self.call("DELETE", f"/api/companion/fans/{self.beta}")
        self.assertEqual(self.people()["seen"], 2)
        rows = str(self.rows("SELECT * FROM companion_activity"))
        self.assertNotIn(self.beta, rows)
