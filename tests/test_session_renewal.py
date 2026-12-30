"""How long a browser keeps what it bought: as long as it comes back within the session time (90 days)."""
import time
import unittest
from unittest.mock import patch

from test_app import IsolatedProject

DAY = 86400


class SessionRenewalTests(IsolatedProject):
    def setUp(self):
        super().setUp()
        self.start_app()
        self.real_time, self.days = time.time, 0
        # The whole process's clock, so the test browser drops an expired cookie as a real one does.
        self.stack.enter_context(patch("time.time", lambda: self.real_time() + self.days * DAY))

    def test_a_buyer_who_keeps_visiting_keeps_access_after_90_days(self):
        self.buy_demo()
        for self.days in (60, 120, 180):
            with self.subTest(day=self.days):
                self.assertTrue(self.bootstrap()["access"]["unlocked"])
                self.assertEqual(self.client.get("/media/alpha/v1/image-5").status_code, 200)

    def test_a_browser_away_for_longer_than_90_days_has_to_recover_access(self):
        self.buy_demo()
        self.days = 91
        self.assertFalse(self.bootstrap()["access"]["unlocked"])

    def test_a_public_picture_never_carries_the_buyers_cookie(self):
        """A shared cache may keep a public answer and give it to other people, cookie included."""
        self.buy_demo()
        self.days = 60
        picture = self.client.get("/media/alpha/v1/image-1")
        self.assertIn("public", picture.headers["cache-control"])
        self.assertNotIn("set-cookie", picture.headers)
        self.assertIn("set-cookie", self.client.get("/media/alpha/v1/image-5").headers)

    def test_one_visit_renews_once(self):
        self.buy_demo()
        self.days = 60
        answers = [self.client.get("/api/bootstrap", params={"slug": "alpha-collection"}) for _ in range(3)]
        self.assertEqual(["set-cookie" in answer.headers for answer in answers], [True, False, False])

    def test_the_browser_session_that_recovery_replaced_stays_ended(self):
        self.buy_demo(email="buyer@example.com")
        token = self.latest_mail_token("buyer@example.com")
        csrf, before = self.bootstrap()["csrf_token"], dict(self.client.cookies)
        self.days = 60
        # A new link, opened as the first request of the day: replacing and renewing meet in one answer.
        self.execute("UPDATE recovery_tokens SET expires_at=expires_at+?", (self.days * DAY,))
        answer = self.client.post("/api/access/redeem", json={"token": token}, headers={"X-CSRF-Token": csrf, "Origin": self.settings.app_url})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertTrue(self.bootstrap()["access"]["unlocked"])
        old = self.other_client()
        old.cookies.update(before)
        self.assertFalse(self.bootstrap(old)["access"]["unlocked"])


if __name__ == "__main__":
    unittest.main()
