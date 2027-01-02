"""The phone number of an account: proving it with a code, adding it, chatting with it, and a forgotten password
(docs/CHAT_SYSTEM.md, section 12). No test sends a real message: the stand-in keeps what would have been sent."""
import time
import unittest
from unittest.mock import patch

from app import account_words, phone_codes, user_stats
from test_accounts import PASSWORD
from test_accounts_admin import AdminHarness
from test_account_page import run
from test_direct_chat import InboxHarness
import test_direct_chat
from test_page_scripts import NODE, ROOT

MINE, OTHER = "13800138000", "13900139000"


class PhoneMixin:
    """For a harness with accounts: the test runs, and this browser opened its link."""
    def setUp(self):
        easy = patch.object(phone_codes, "WORK", 4)   # what the browser has to work out, made short
        easy.start()
        self.addCleanup(easy.stop)
        super().setUp()
        self.ahead = 0
        clock = patch("app.phone_codes.now", lambda: int(time.time()) + self.ahead)
        clock.start()
        self.addCleanup(clock.stop)

    def accounts_tab(self, method, path="", body=None):
        return self.client.request(method, self.settings.admin_path + "/api/accounts" + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def start_phones(self, stage="test"):
        return self.ok(self.accounts_tab("PUT", "/phone/stage", {"stage": stage}))["phone"]

    def let_in(self, phone):
        """Opens the test's link in this browser."""
        link = self.ok(self.accounts_tab("GET"))["phone"]["link"]
        self.assertEqual(phone.web.get(link.removeprefix(self.settings.app_url)).status_code, 200)
        return phone

    def sent(self):
        """What the stand-in was given, oldest first."""
        return list(self.app.state.sms.sent)

    def worked(self, phone):
        challenge = self.ok(phone.web.get("/api/account/phone/work"))["challenge"]
        return f"{challenge}.{phone_codes.solve(challenge)}"

    def ask(self, phone, number=MINE, purpose="register", work=None):
        return phone.send("POST", "/phone/code", {"phone": number, "purpose": purpose, "work": work or self.worked(phone)})

    def code(self, phone, number=MINE, purpose="register"):
        self.ok(self.ask(phone, number, purpose))
        return self.sent()[-1]["code"]

    def bind(self, phone, number=MINE, code=None):
        return phone.send("PUT", "/phone", {"phone": number, "code": code or self.code(phone, number)})

    def wrong(self, code):
        return f"{(int(code) + 1) % 1000000:06}"


class PhoneHarness(PhoneMixin, AdminHarness):
    def setUp(self):
        super().setUp()
        self.start_phones()

    def member(self, name="小明"):
        phone = self.let_in(self.phone())
        self.ok(phone.register(name))
        return phone


class AddingTests(PhoneHarness):
    def test_the_right_code_adds_the_number_and_only_its_end_is_shown(self):
        phone = self.member()
        self.assertIsNone(phone.me["phone"])
        self.ok(self.bind(phone))
        self.assertEqual(phone.me["phone"], "8000")
        self.assertNotIn(MINE, phone.web.get("/api/account").text)

    def test_the_database_holds_neither_the_number_nor_the_code(self):
        phone = self.member()
        code = self.code(phone)
        self.ok(self.bind(phone, code=code))
        with self.app.state.db.connection() as con:
            kept = "\n".join(con.iterdump())
        self.assertNotIn(MINE, kept)
        self.assertNotIn(f"'{code}'", kept)

    def test_only_mainland_mobile_numbers(self):
        phone = self.member()
        for number in ("", "1380013800", "23800138000", "138001380001", "+85261234567", "12800138000"):
            with self.subTest(number=number):
                self.assertEqual(self.ask(phone, number).status_code, 422)
        self.ok(self.ask(phone, "+86 138-0013-8000"))   # as people write it
        self.assertEqual(self.sent()[-1]["phone"], MINE)

    def test_one_number_belongs_to_one_account_and_only_who_has_it_learns_that(self):
        self.ok(self.bind(self.member("first")))
        self.ahead = 61
        second = self.member("second")
        code = self.code(second)                       # asking tells nothing
        self.assertEqual(self.bind(second, code=code).status_code, 409)
        self.assertIsNone(second.me["phone"])

    def test_a_number_is_not_changed_by_its_owner(self):
        phone = self.member()
        self.ok(self.bind(phone))
        self.assertEqual(self.bind(phone, OTHER).status_code, 409)
        self.assertEqual(phone.me["phone"], "8000")

    def test_it_needs_a_login(self):
        phone = self.let_in(self.phone())
        self.assertEqual(self.bind(phone).status_code, 401)


class CodeTests(PhoneHarness):
    def setUp(self):
        super().setUp()
        self.member_phone = self.member()

    def refused(self, answer, status=422):
        self.assertEqual(answer.status_code, status, answer.text)

    def test_six_digits_that_work_once(self):
        code = self.code(self.member_phone)
        self.assertRegex(code, r"^\d{6}$")
        self.ok(self.bind(self.member_phone, code=code))
        self.ok(self.accounts_tab("DELETE", f"/users/{self.user()['id']}/phone"))
        self.refused(self.bind(self.member_phone, code=code))

    def test_it_is_valid_for_five_minutes(self):
        code = self.code(self.member_phone)
        self.ahead = 301
        self.refused(self.bind(self.member_phone, code=code))

    def test_after_five_wrong_tries_the_right_one_is_dead_too(self):
        code = self.code(self.member_phone)
        for _ in range(5):
            self.refused(self.bind(self.member_phone, code=self.wrong(code)))
        self.refused(self.bind(self.member_phone, code=code))

    def test_four_wrong_tries_are_forgiven(self):
        code = self.code(self.member_phone)
        for _ in range(4):
            self.refused(self.bind(self.member_phone, code=self.wrong(code)))
        self.ok(self.bind(self.member_phone, code=code))

    def test_a_code_is_for_one_number_and_one_purpose(self):
        code = self.code(self.member_phone)
        self.refused(self.bind(self.member_phone, OTHER, code))
        self.refused(self.let_in(self.phone()).send("POST", "/phone/reset", {"phone": MINE, "code": code, "new": "a better one"}))
        self.ok(self.bind(self.member_phone, code=code))

    def test_a_new_code_takes_the_place_of_the_one_before(self):
        first = self.code(self.member_phone)
        self.ahead = 61
        second = self.code(self.member_phone)
        if first != second:
            self.refused(self.bind(self.member_phone, code=first))
        self.ok(self.bind(self.member_phone, code=second))

    def test_a_minute_between_two_codes_for_one_number_whoever_asks(self):
        self.ok(self.ask(self.member_phone))
        other = self.member("other")
        early = self.ask(other)
        self.refused(early, 429)
        self.assertRegex(early.json()["detail"], r"\d+ 秒")
        self.ok(self.ask(other, OTHER))
        self.ahead = 61
        self.ok(self.ask(other))

    def test_one_number_gets_five_codes_a_day(self):
        for n in range(5):
            self.ahead = n * 61
            self.ok(self.ask(self.member_phone))
        self.ahead = 400
        self.refused(self.ask(self.member_phone), 429)
        self.ahead = 86400 + 400
        self.ok(self.ask(self.member_phone))

    def test_the_whole_site_sends_no_more_than_the_admin_allows(self):
        self.ok(self.accounts_tab("PUT", "/phone/limit", {"a_day": 2}))
        self.ok(self.ask(self.member_phone, "13800138001"))
        self.ok(self.ask(self.member_phone, "13800138002"))
        self.refused(self.ask(self.member_phone, "13800138003"), 429)
        self.assertEqual(len(self.sent()), 2)

    def test_a_message_that_could_not_be_sent_says_so_and_can_be_asked_for_again_at_once(self):
        with patch.object(self.app.state.sms, "send", side_effect=phone_codes.NotSent("down")):
            self.refused(self.ask(self.member_phone), 502)
        self.ok(self.ask(self.member_phone))

    def test_the_log_never_has_the_code_or_the_number(self):
        with self.assertLogs("paiddrive.sms", "INFO") as log:
            code = self.code(self.member_phone)
        said = "\n".join(log.output)
        self.assertIn("138****8000", said)
        self.assertNotIn(code, said)
        self.assertNotIn(MINE, said)


class WorkTests(PhoneHarness):
    """What the browser has to work out before each message, so that a program cannot use up the paid ones."""

    def test_without_it_nothing_is_sent(self):
        phone = self.member()
        good = self.ok(phone.web.get("/api/account/phone/work"))["challenge"]
        with patch.object(phone_codes, "WORK", 20):
            hard = self.ok(phone.web.get("/api/account/phone/work"))["challenge"]
        for work in ("", "x", good, good + ".", "made.up.by.hand.1", hard + ".1", good[:-2] + "00." + str(phone_codes.solve(good))):
            with self.subTest(work=work):
                self.assertEqual(self.ask(phone, work=work or "-").status_code, 422)
        self.assertEqual(self.sent(), [])

    def test_it_counts_once_and_not_for_long(self):
        phone = self.member()
        work = self.worked(phone)
        self.ok(self.ask(phone, work=work))
        self.assertEqual(self.ask(phone, OTHER, work=work).status_code, 422)
        late = self.worked(phone)
        self.ahead = 301
        self.assertEqual(self.ask(phone, OTHER, work=late).status_code, 422)


class RegisteringTests(PhoneHarness):
    def setUp(self):
        super().setUp()
        self.new = self.let_in(self.phone())

    def test_without_a_number_it_is_as_before(self):
        self.ok(self.new.register())
        self.assertIsNone(self.new.me["phone"])

    def test_a_number_goes_along_when_its_code_is_right(self):
        self.ok(self.new.register(phone=MINE, code=self.code(self.new)))
        self.assertEqual(self.new.me["phone"], "8000")

    def test_a_number_that_was_not_proven_registers_nobody(self):
        code = self.code(self.new)
        for more in ({"phone": MINE}, {"phone": MINE, "code": ""}, {"phone": MINE, "code": self.wrong(code)}):
            with self.subTest(more=more):
                self.assertEqual(self.new.register(**more).status_code, 422)
        self.assertIsNone(self.new.me)
        self.ok(self.new.register(phone=MINE, code=code))

    def test_a_name_that_is_taken_does_not_use_up_the_code(self):
        self.ok(self.phone().register("taken"))
        code = self.code(self.new)
        self.assertEqual(self.new.register("taken", phone=MINE, code=code).status_code, 409)
        self.ok(self.new.register("free", phone=MINE, code=code))

    def test_a_number_of_another_account_leaves_no_account_behind(self):
        self.ok(self.bind(self.member("first")))
        self.ahead = 61
        self.assertEqual(self.new.register("second", phone=MINE, code=self.code(self.new)).status_code, 409)
        self.ok(self.new.register("second"))


class ForgottenPasswordTests(PhoneHarness):
    NEW = "a better one"

    def setUp(self):
        super().setUp()
        self.old = self.member()
        self.ok(self.bind(self.old))
        self.ahead = 61
        self.new = self.let_in(self.phone())

    def reset(self, code, number=MINE, new=NEW):
        return self.new.send("POST", "/phone/reset", {"phone": number, "code": code, "new": new})

    def test_the_code_sets_a_new_password_logs_in_and_signs_out_every_other_phone(self):
        self.ok(self.reset(self.code(self.new, purpose="reset")))
        self.assertEqual(self.new.me["username"], "小明")
        self.assertIsNone(self.old.me)
        self.assertEqual(self.phone().login(password=PASSWORD).status_code, 401)
        self.ok(self.phone().login(password=self.NEW))

    def test_nobody_can_find_out_whether_a_number_has_an_account(self):
        known, unknown = (self.ask(self.new, number, "reset") for number in (MINE, OTHER))
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))
        self.assertEqual([m["phone"] for m in self.sent() if m["purpose"] == "reset"], [MINE])   # the other one costs nothing
        code = self.sent()[-1]["code"]
        again, other = (self.ask(self.new, number, "reset") for number in (MINE, OTHER))
        self.assertEqual((again.status_code, again.json()), (other.status_code, other.json()))
        wrong, nobody = (self.reset(self.wrong(code), number) for number in (MINE, OTHER))
        self.assertEqual((wrong.status_code, wrong.json()), (nobody.status_code, nobody.json()))

    def test_trouble_with_the_provider_does_not_tell_either(self):
        with patch.object(self.app.state.sms, "send", side_effect=phone_codes.NotSent("down")):
            self.ok(self.ask(self.new, purpose="reset"))

    def test_a_code_for_adding_a_number_resets_nothing(self):
        self.assertEqual(self.reset(self.code(self.new)).status_code, 422)

    def test_a_short_password_is_refused_and_the_code_stays_good(self):
        code = self.code(self.new, purpose="reset")
        self.assertEqual(self.reset(code, new="short").status_code, 422)
        self.ok(self.reset(code))

    def test_an_account_that_was_switched_off_stays_closed(self):
        self.ok(self.accounts_tab("PUT", f"/users/{self.user()['id']}/active", {"on": False}))
        self.assertEqual(self.reset(self.code(self.new, purpose="reset")).status_code, 403)

    def test_a_number_that_customer_service_removed_opens_the_account_no_more(self):
        self.ok(self.accounts_tab("DELETE", f"/users/{self.user()['id']}/phone"))
        self.assertIsNone(self.old.me["phone"])
        self.ok(self.ask(self.new, purpose="reset"))
        self.assertEqual([m for m in self.sent() if m["purpose"] == "reset"], [])
        other = self.member("other")
        self.ahead = 200
        self.ok(self.bind(other))                       # its new owner may have it


class ChatTests(PhoneMixin, InboxHarness):
    """The row about the phone number in docs/CHAT_SYSTEM.md, section 10."""
    def setUp(self):
        super().setUp()
        self.fan = self.joined()

    def test_without_phone_numbers_the_chat_is_as_before(self):
        self.ok(self.write(self.fan))
        self.assertNotIn("phone", self.ok(self.window(self.fan)))

    def test_nobody_writes_without_a_number_and_everything_said_before_can_be_read(self):
        self.ok(self.write(self.fan, "以前的"))
        self.start_phones()
        shown = self.ok(self.window(self.fan))
        self.assertEqual([m["text"] for m in shown["messages"]], ["以前的"])
        self.assertIn("即时通讯", shown["phone"]["phone_chat_text"])
        refused = self.write(self.fan)
        self.assertEqual(refused.status_code, 403)
        self.assertIn("手机号", refused.json()["detail"])

    def test_with_a_number_the_conversation_is_open(self):
        self.start_phones()
        self.ok(self.bind(self.fan))                    # a test account needs no link
        self.assertNotIn("phone", self.ok(self.window(self.fan)))
        self.ok(self.write(self.fan))

    def test_the_notice_about_the_age_comes_before_the_number(self):
        self.start_phones()
        new = self.joined("new", agreed=False)
        self.assertIn("notice", self.ok(self.window(new)))
        self.ok(self.agree(new))
        self.assertIn("phone", self.ok(self.window(new)))

    def test_who_has_no_plan_sees_the_plans_first(self):
        self.start_phones()
        self.chat_plan()
        self.assertIn("offer", self.ok(self.window(self.joined("new", plan=False))))

    def test_signs_of_self_harm_bring_help_also_without_a_number(self):
        self.start_phones()
        self.assertTrue(self.write(self.fan, "我不想活了").json()["help"])

    def test_a_number_that_was_removed_closes_the_field_again(self):
        self.start_phones()
        self.ok(self.bind(self.fan))
        user = self.rows("SELECT id FROM users WHERE username='小糖'")[0]["id"]
        self.ok(self.accounts_tab("DELETE", f"/users/{user}/phone"))
        self.assertEqual(self.write(self.fan).status_code, 403)

    def test_every_plan_with_the_chat_says_so_before_paying(self):
        self.chat_plan(name="聊天", creator_id="alpha")
        self.plan(name="内容", creator_id="alpha")
        needs = lambda: {p["name"]: p.get("needs") for p in self.ok(self.fan.web.get("/api/subscriptions?slug=alpha-collection"))["plans"]}
        self.assertEqual(needs(), {"聊天": None, "内容": None})
        self.start_phones()
        self.assertEqual(needs(), {"聊天": "真人聊天需要绑定手机号后使用。", "内容": None})


class TestStageTests(PhoneMixin, AdminHarness):
    """Nobody else sees any of it while there is no real provider."""
    def closed(self, phone):
        self.assertFalse(phone.state()["phone"])
        self.assertEqual(phone.web.get("/api/account/phone/work").status_code, 403)
        for method, path, body in (("POST", "/phone/code", {"phone": MINE, "purpose": "register", "work": "x"}), ("PUT", "/phone", {"phone": MINE, "code": "123456"}),
                                   ("POST", "/phone/reset", {"phone": MINE, "code": "123456", "new": "a better one"})):
            self.assertEqual(phone.send(method, path, body).status_code, 403)
        self.assertEqual(phone.register("someone", phone=MINE, code="123456").status_code, 403)

    def test_it_is_off_until_the_admin_starts_the_test(self):
        self.closed(self.phone())

    def test_only_browsers_with_the_link_take_part_and_it_ends_with_the_test(self):
        self.start_phones()
        phone = self.let_in(self.phone())
        self.assertTrue(phone.state()["phone"])
        self.closed(self.phone())
        self.start_phones("off")
        self.start_phones()                            # a new test has a new link
        self.closed(phone)

    def test_it_cannot_be_opened_for_everyone_yet(self):
        self.assertEqual(self.accounts_tab("PUT", "/phone/stage", {"stage": "on"}).status_code, 422)

    def test_customers_cannot_read_the_codes_and_the_portal_hides_the_number(self):
        self.start_phones()
        phone = self.let_in(self.phone())
        code = self.code(phone)
        self.assertNotIn(code, phone.web.get("/api/account").text)
        shown, = self.ok(self.accounts_tab("GET"))["phone"]["sent"]
        self.assertEqual((shown["phone"], shown["code"]), ("138****8000", code))
        self.assertEqual(self.phone().web.get(self.settings.admin_path + "/api/accounts").status_code, 401)


class StatisticsTests(PhoneHarness):
    def steps(self):
        answer = self.client.get(self.settings.admin_path + "/api/stats?days=7")
        return self.ok(answer)["users"]["phone"]

    def test_how_many_saw_it_asked_for_a_code_and_finished(self):
        self.assertIsNone(self.steps())                  # nothing to show before it is used
        first, second = self.member("first"), self.let_in(self.phone())
        for phone in (first, first, second):
            self.assertEqual(phone.send("POST", "/step", {"step": "phone_seen"}).status_code, 204)
        self.ok(self.bind(first))
        self.ok(second.register("second", phone=OTHER, code=self.code(second, OTHER)))
        self.ahead = 61
        third = self.let_in(self.phone())
        code = self.code(third, purpose="reset")
        self.ok(third.send("POST", "/phone/reset", {"phone": MINE, "code": code, "new": "a better one"}))
        self.assertEqual(self.steps(), {"phone_seen": 2, "phone_sent": 2, "phone_done": 2, "phone_forgot": 1, "phone_reset": 1})


class CustomerServiceTests(PhoneHarness):
    def found(self, q):
        return [(u["username"], u["phone"]) for u in self.ok(self.accounts_tab("POST", "/search", {"q": q}))["users"]]

    def test_an_account_is_found_by_its_whole_number_and_shows_only_the_end(self):
        """For someone who got a number that had another owner before."""
        self.ok(self.bind(self.member()))
        self.member("other")
        self.assertEqual(self.found(" 138 0013 8000 "), [("小明", "8000")])
        self.assertEqual((self.found("8000"), self.found(OTHER)), ([], []))

    def test_removing_what_is_not_there_says_so(self):
        self.member()
        self.assertEqual(self.accounts_tab("DELETE", f"/users/{self.user()['id']}/phone").status_code, 404)

    def test_a_saved_agreement_without_the_number_is_pointed_out_once_it_is_asked_for(self):
        words = self.ok(self.accounts_tab("GET"))["words"]
        self.assertIn("手机号只用来", words["agreement"])
        self.ok(self.accounts_tab("PUT", "/words", {**words, "agreement": "旧的协议。使用本站的日期"}))
        said = lambda: "".join(self.ok(self.accounts_tab("GET"))["agreement_missing"])
        self.assertIn("手机号只用来", said())
        self.start_phones("off")
        self.assertEqual(said(), "")


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class AccountPageTests(PhoneHarness):
    """The real scripts. The work before a code is done for real, and the server's own check decides whether it was."""
    def page(self, script, phone=None, **replies):
        phone = phone or self.let_in(self.phone())
        replies = {"GET /api/account/phone/work": {"challenge": self.app.state.phones.work.challenge()} if phone.state()["phone"] else {}, "POST /api/account/phone/code": {"wait": 60}, "POST /api/account/step": {}, **replies}
        return run("Object.assign(location, {pathname: '/account'}); b.serve({'GET /api/account': data.account, ...data.replies}); await b.load(data.files.render, data.files.subscribe, data.phone, data.files.account);"
                   "const shown = () => b.find('#account').innerHTML; const sent = path => b.calls.filter(c => c.key === path).map(c => c.body);"
                   "const ask = async (purpose, number) => { const said = b.find('said'), f = {elements: {phone: {value: number}}, querySelector: () => said}; await b.click('phone', {phone: purpose}, {form: f}); for (let i = 0; i < 50 && !said.textContent; i += 1) await new Promise(r => setTimeout(r, 20)); return said.textContent; };" + script,
                   account=phone.state(), replies=replies, phone=str(ROOT / "app/static/phone.js"))

    def test_the_browser_does_work_that_the_server_accepts(self):
        got = self.page("const said = await ask('register', '138 0013 8000'); return {said, sent: sent('POST /api/account/phone/code')};")
        only, = got["sent"]
        self.assertEqual((only["phone"], only["purpose"]), ("138 0013 8000", "register"))
        self.assertTrue(self.app.state.phones.work.done(only["work"]))
        self.assertIn("已发送", got["said"])

    def test_the_browsers_sum_is_right_for_every_length(self):
        import hashlib
        texts = ["", "abc"] + ["x" * n for n in (54, 55, 56, 63, 64, 65, 119, 120, 200)]
        got = self.page("return data.replies.texts.map(text => PDPhone.sha256(text));", texts=texts)
        self.assertEqual(got, [hashlib.sha256(text.encode()).hexdigest() for text in texts])

    def test_registering_offers_the_field_and_sends_it_only_when_it_was_filled_in(self):
        new = self.phone()
        self.ok(new.register("someone"))
        account = new.state()
        send = "await form('register', {username: '小明', password: 'correct horse', phone: data.replies.typed, code: '123456'}); return {shown: first, sent: sent('POST /api/account/register')};"
        for typed, more in (("", {}), (" 13800138000 ", {"phone": "13800138000", "code": "123456"})):
            with self.subTest(typed=typed):
                got = self.page("const first = shown();" + send, typed=typed, **{"POST /api/account/register": account})
                self.assertIn('name="phone"', got["shown"])
                self.assertIn("使用真人聊天需要绑定手机号", got["shown"])
                only, = got["sent"]
                self.assertEqual({k: v for k, v in only.items() if k in ("phone", "code")}, more)

    def test_while_it_is_closed_the_pages_say_nothing_about_it(self):
        phone = self.phone()
        self.assertNotIn('name="phone"', self.page("return shown();", phone))
        self.assertNotIn("to-phone-reset", self.page("await b.click('do', {do: 'to-login'}); return shown();", phone))
        self.ok(phone.register())
        self.assertNotIn('name="phone"', self.page("return shown();", phone))

    def test_the_account_page_adds_a_number_and_then_shows_its_end(self):
        phone = self.member()
        before = phone.state()
        self.ok(self.bind(phone))
        after = phone.state()
        got = self.page("const first = shown(); await form('phone', {phone: '13800138000', code: '123456'}); return {first, after: shown(), sent: sent('PUT /api/account/phone'), seen: sent('POST /api/account/step')};",
                        phone, **{"GET /api/account": before, "PUT /api/account/phone": after})
        self.assertIn('data-form="phone"', got["first"])
        self.assertEqual(got["sent"], [{"phone": "13800138000", "code": "123456"}])
        self.assertIn("尾号 8000", got["after"])
        self.assertNotIn('data-form="phone"', got["after"])
        self.assertEqual(got["seen"], [{"step": "phone_seen"}])

    def test_a_forgotten_password_is_reset_from_the_login(self):
        account = self.member().state()
        got = self.page("await b.click('do', {do: 'to-login'}); const login = shown(); await b.click('do', {do: 'to-phone-reset'}); const asked = shown(); await form('phone-reset', {phone: '13800138000', code: '123456', new: 'a better one'});"
                        "return {login, asked, sent: sent('POST /api/account/phone/reset'), after: shown()};", **{"POST /api/account/phone/reset": account})
        self.assertIn('data-do="to-phone-reset"', got["login"])
        self.assertIn('data-phone="reset"', got["asked"])
        self.assertEqual(got["sent"], [{"phone": "13800138000", "code": "123456", "new": "a better one"}])
        self.assertIn("小明", got["after"])


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PortalTests(PhoneHarness):
    TAB = """b.serve({}); await b.load(data.files.render, data.files.users); const calls = [], said = [];
      const api = async (path, options = {}) => { calls.push([options.method || 'GET', path, options.body ?? null]); return structuredClone(path === '/api/accounts/search' ? data.found : data.overview); };
      await PDUsers.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); await b.settle(); const part = () => b.find('#usPhone').innerHTML, changes = () => calls.filter(c => c[0] !== 'GET' && !c[1].endsWith('/search'));"""

    def tab(self, script):
        return run(self.TAB + script, overview=self.ok(self.accounts_tab("GET")), found=self.ok(self.accounts_tab("POST", "/search", {})))

    def test_the_test_shows_its_link_and_the_codes_that_were_not_really_sent(self):
        phone = self.member()
        code = self.code(phone)
        got = self.tab("return part();")
        for words in (code, "138****8000", "/account?phone_test=", "不会真的发送短信"):
            self.assertIn(words, got)

    def test_starting_is_one_tap_and_stopping_two(self):
        self.assertEqual(self.tab("await b.click('us', {us: 'phone-off'}); const once = changes().length; await b.click('us', {us: 'phone-off'}); return [once, changes()];"),
                         [0, [["PUT", "/api/accounts/phone/stage", {"stage": "off"}]]])
        self.start_phones("off")
        got = self.tab("const shown = part(); await b.click('us', {us: 'phone-test'}); return {shown, sent: changes()};")
        self.assertNotIn("phone_test=", got["shown"])
        self.assertEqual(got["sent"], [["PUT", "/api/accounts/phone/stage", {"stage": "test"}]])

    def test_the_maximum_for_a_day_is_saved(self):
        got = self.tab("await b.fire(document, 'submit', {target: {closest: s => s === '#usPhoneLimit' ? {elements: {a_day: {value: '50'}}} : null}}); return changes();")
        self.assertEqual(got, [["PUT", "/api/accounts/phone/limit", {"a_day": 50}]])

    def test_a_number_is_shown_by_its_end_and_removed_with_two_taps(self):
        self.ok(self.bind(self.member()))
        self.member("other")
        got = self.tab("const id = data.found.users.find(u => u.phone).id, shown = b.find('#usList').innerHTML; await b.click('us', {us: 'unbind', id}); const once = changes().length; await b.click('us', {us: 'unbind', id}); return {shown, once, path: changes()[0], id};")
        self.assertIn("8000", got["shown"])
        self.assertEqual(got["shown"].count('data-us="unbind"'), 1)
        self.assertEqual((got["once"], got["path"][:2]), (0, ["DELETE", f"/api/accounts/users/{got['id']}/phone"]))

    def test_the_statistics_page_shows_the_steps(self):
        phone = self.member()
        self.ok(self.bind(phone))
        stats = (ROOT / "app/admin_static/stats.js").read_text()
        for step in user_stats.PHONE + ("talk_phone",):
            self.assertIn(step, stats)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ChatWindowTests(unittest.TestCase):
    """The chat asks on the spot, and then goes on by itself."""
    OPEN = test_direct_chat.WindowTests.OPEN
    PHONE = {name: text for name, text in account_words.AccountWords().model_dump().items() if name.startswith("phone_")}

    def open(self, script, **more):
        return test_direct_chat.WindowTests.open(self, "const put = [], usual2 = globalThis.fetch; globalThis.fetch = async (path, options = {}) => { if (path !== '/api/account/phone') return usual2(path, options); put.push(JSON.parse(options.body)); data.talk = data.later; return {ok: true, status: 200, json: async () => ({})}; };"
                                "const steps = () => b.calls.filter(c => c.key === 'POST /api/social/seen').map(c => c.body.step); const page = () => b.find('#talk').innerHTML;" + script,
                                first={"messages": [], "more": False, "revision": 0, "read_to": 0, "phone": self.PHONE, **more}, later={"messages": [], "more": False, "revision": 0, "read_to": 0})

    def test_who_has_no_number_is_asked_in_place_of_the_chat_and_it_opens_after_the_right_code(self):
        got = self.open("const first = page(); await b.fire(document, 'submit', {target: {dataset: {form: 'phone'}, elements: {phone: {value: '13800138000'}, code: {value: '123456'}}}}); return {first, put, after: page(), steps: steps(), asked};")
        for words in ("使用真人聊天前，请先绑定手机号", "即时通讯", "暂不使用", "获取验证码"):
            self.assertIn(words, got["first"])
        self.assertNotIn('data-form="talk"', got["first"])
        self.assertEqual(got["put"], [{"phone": "13800138000", "code": "123456"}])
        self.assertIn('data-form="talk"', got["after"])
        self.assertEqual(got["steps"], ["talk_phone", "talk"])

    def test_who_chatted_before_reads_on_and_is_asked_in_place_of_the_field(self):
        message = {"id": 1, "mine": True, "text": "以前的", "at": 1798200000}
        got = self.open("const first = page(), said = shown(); await b.click('do', {do: 'talk-phone'}); const form = page(); await b.click('do', {do: 'talk-later'}); return {first, said, asked: form, again: page()};", messages=[message])
        self.assertIn("以前的", got["said"])
        self.assertIn('data-do="talk-phone"', got["first"])
        self.assertNotIn('data-form="talk"', got["first"])
        self.assertIn('data-form="phone"', got["asked"])
        self.assertIn('data-do="talk-phone"', got["again"])

    def test_who_is_asked_right_after_the_notice_counts_in_the_statistics_too(self):
        notice = {"id": "v1", "title": "t", "text": "x", "enter": "同意", "leave": "返回", "link": "l", "agreement": "a"}
        got = test_direct_chat.WindowTests.open(self, "await b.click('do', {do: 'talk-agree'}); return {page: b.find('#talk').innerHTML, steps: b.calls.filter(c => c.key === 'POST /api/social/seen').map(c => c.body.step), seen: b.calls.filter(c => c.key === 'POST /api/account/step').map(c => c.body.step)};",
                                                first={"notice": notice}, later={"messages": [], "more": False, "revision": 0, "read_to": 0, "phone": self.PHONE})
        self.assertIn('data-form="phone"', got["page"])
        self.assertEqual((got["steps"], got["seen"]), (["talk", "talk_phone"], ["phone_seen"]))

    def test_the_countdown_goes_on_quietly_after_the_form_was_left(self):
        from app.phone_codes import WORK_VALID   # any challenge will do: nobody checks it here
        got = self.open(f"const said = b.find('said'), f = {{elements: {{phone: {{value: '13800138000'}}}}, querySelector: () => said}}, button = {{...b.find('button'), dataset: {{phone: 'register'}}}}; button.closest = s => s === '[data-phone]' ? button : f;"
                        f"const before = globalThis.fetch; globalThis.fetch = async (path, options = {{}}) => path.endsWith('/phone/work') ? {{ok: true, json: async () => ({{challenge: '{WORK_VALID}.1.x.y'}})}} : path.endsWith('/phone/code') ? {{ok: true, json: async () => ({{wait: 60}})}} : before(path, options);"
                        "await b.fire(document, 'click', {target: button}); const during = button.textContent; await b.click('do', {do: 'talk-later'}); await pass(61); return {during, after: button.textContent};")
        self.assertEqual(got, {"during": "60 秒后可以重新获取", "after": "获取验证码"})

    def test_who_does_not_want_to_goes_back(self):
        self.assertEqual(self.open("await b.click('do', {do: 'talk-later'}); return went;"), ["/u/peach"])


if __name__ == "__main__":
    unittest.main()
