"""Opening the chat with a person to customers (docs/CHAT_SYSTEM.md, step 8): a real SMS provider first, then phone numbers
for everyone, then the chat. The provider is replaced at the network edge (httpx.MockTransport): nothing here sends."""
import json
import unittest

import httpx

from app import sms
from test_account_page import run
from test_direct_chat import InboxHarness
from test_page_scripts import NODE, ROOT
import test_phone_number
from test_phone_number import MINE, PhoneHarness, PhoneMixin

KEYS = {"secret_id": "AKIDexample0000", "secret_key": "secretexample-4321", "app_id": "1400000000", "sign_name": "测试", "template_id": "123", "minutes": True}


class SigningTests(unittest.TestCase):
    def test_a_request_is_signed_as_tencents_own_library_signs_it(self):
        """The expected values were made with tencentcloud-sdk-python-sms 3.1.92 for the same request and time."""
        account = sms.Account("AKIDexample", "secretexample", "1400000000", "测试", "123", True)
        headers, body = sms.signed(account, MINE, "123456", 1798200000)
        self.assertEqual(body.decode(), '{"PhoneNumberSet": ["+8613800138000"], "SmsSdkAppId": "1400000000", "TemplateId": "123", "SignName": "\\u6d4b\\u8bd5", "TemplateParamSet": ["123456", "5"]}')
        self.assertEqual(headers["Authorization"], "TC3-HMAC-SHA256 Credential=AKIDexample/2026-12-25/sms/tc3_request, SignedHeaders=content-type;host, Signature=68b411eef6612467cbde024f4224e4e7d2143d25b0c0486b5eab5403ad273993")
        self.assertEqual({k: headers[k] for k in ("Content-Type", "X-TC-Action", "X-TC-Timestamp", "X-TC-Version", "X-TC-Region")},
                         {"Content-Type": "application/json", "X-TC-Action": "SendSms", "X-TC-Timestamp": "1798200000", "X-TC-Version": "2021-01-11", "X-TC-Region": "ap-guangzhou"})


class ProviderMixin:
    def provider(self, answer=None, live=True):
        """The site runs for real, and the provider gives ``answer``. What it is asked goes into ``self.asked``."""
        self.asked = []

        def reply(request):
            self.asked.append(json.loads(request.content))
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(200, json={"Response": answer or {"SendStatusSet": [{"Code": "Ok", "Message": "send success"}]}})
        self.app.state.sms.live = live
        self.app.state.sms.transport = httpx.MockTransport(reply)

    def save_keys(self, **changes):
        return self.accounts_tab("PUT", "/sms", {**KEYS, **changes})

    def phones_open(self):
        self.provider()
        self.ok(self.save_keys())
        self.start_phones("on")


class ProviderTests(ProviderMixin, PhoneHarness):
    def test_with_keys_the_code_goes_out_and_the_portal_shows_none(self):
        self.provider()
        self.ok(self.save_keys())
        self.ok(self.ask(self.member()))
        only, = self.asked
        self.assertEqual((only["PhoneNumberSet"], only["SignName"], only["TemplateId"]), (["+86" + MINE], "测试", "123"))
        self.assertRegex(only["TemplateParamSet"][0], r"^\d{6}$")
        self.assertEqual(only["TemplateParamSet"][1:], ["5"])
        self.assertEqual(self.ok(self.accounts_tab("GET"))["phone"]["sent"], [])

    def test_a_template_with_the_code_alone_gets_nothing_else(self):
        self.provider()
        self.ok(self.save_keys(minutes=False))
        self.ok(self.ask(self.member()))
        self.assertEqual(len(self.asked[0]["TemplateParamSet"]), 1)

    def test_a_developers_computer_never_sends_a_real_one(self):
        self.provider(live=False)
        self.ok(self.save_keys())
        self.ok(self.ask(self.member()))
        self.assertEqual((self.asked, len(self.sent())), ([], 1))

    def test_a_refusal_is_told_to_the_admin_and_can_be_tried_again_at_once(self):
        phone = self.member()
        for answer, why in (({"SendStatusSet": [{"Code": "FailedOperation.SignatureIncorrectOrUnapproved", "Message": "x"}]}, "FailedOperation.SignatureIncorrectOrUnapproved"),
                            ({"Error": {"Code": "AuthFailure.SignatureFailure", "Message": "x"}}, "AuthFailure.SignatureFailure"), ({"SendStatusSet": []}, "empty"), (httpx.ConnectError("x"), "ConnectError")):
            with self.subTest(why=why):
                self.provider(answer)
                self.ok(self.save_keys())
                self.assertEqual(self.ask(phone).status_code, 502)
                self.assertEqual(self.ok(self.accounts_tab("GET"))["phone"]["sms"]["failed"]["why"], why)
        self.provider()
        self.ok(self.ask(phone))
        self.assertIsNone(self.ok(self.accounts_tab("GET"))["phone"]["sms"]["failed"])

    def test_the_keys_are_locked_and_never_shown_again(self):
        answer = self.save_keys()
        self.ok(answer)
        with self.app.state.db.connection() as con:
            kept = "\n".join(con.iterdump())
        for secret in (KEYS["secret_key"], KEYS["secret_id"]):
            self.assertNotIn(secret, kept)
            self.assertNotIn(secret, answer.text)
        self.assertEqual(answer.json()["phone"]["sms"]["hint"], "0000")

    def test_empty_keys_keep_the_saved_ones_and_wrong_ones_are_refused(self):
        self.assertEqual(self.save_keys(secret_id="", secret_key="").status_code, 422)   # there are none yet
        self.ok(self.save_keys())
        self.ok(self.save_keys(secret_id="", secret_key="", sign_name="新的"))
        self.provider()
        self.ok(self.ask(self.member()))
        self.assertEqual(self.asked[0]["SignName"], "新的")
        for wrong in ({"secret_key": "a b"}, {"secret_key": ""}, {"app_id": "x"}, {"template_id": ""}, {"sign_name": ""}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.save_keys(**wrong).status_code, 422)


class PhonesForEveryoneTests(ProviderMixin, PhoneHarness):
    def test_it_opens_only_when_messages_really_go_out(self):
        for live, keys in ((False, False), (True, False), (False, True)):
            with self.subTest(live=live, keys=keys):
                self.provider(live=live)
                self.accounts_tab("DELETE", "/sms")
                if keys:
                    self.ok(self.save_keys())
                self.assertEqual(self.accounts_tab("PUT", "/phone/stage", {"stage": "on"}).status_code, 422)
        self.phones_open()

    def test_then_everyone_has_it_without_a_link(self):
        self.phones_open()
        phone = self.phone()
        self.assertTrue(phone.state()["phone"])
        self.ok(self.ask(phone))
        self.ok(phone.register(phone=MINE, code=self.asked[-1]["TemplateParamSet"][0]))
        self.assertEqual(phone.me["phone"], "8000")

    def test_the_keys_cannot_be_removed_while_it_is_open(self):
        self.phones_open()
        self.assertEqual(self.accounts_tab("DELETE", "/sms").status_code, 422)
        self.start_phones("off")
        self.ok(self.accounts_tab("DELETE", "/sms"))

    def test_a_lost_key_says_so_and_never_falls_back_to_the_stand_in(self):
        self.phones_open()
        self.app.state.sms.box.path.unlink()
        self.assertEqual(self.ask(self.phone()).status_code, 502)
        self.assertEqual(self.sent(), [])


class ChatForEveryoneTests(ProviderMixin, PhoneMixin, InboxHarness):
    def setUp(self):
        super().setUp()
        self.chat_plan()

    def open_chat(self):
        self.phones_open()
        self.ok(self.desk("PUT", "/stage", {"stage": "on"}))

    def customer(self, name="路人"):
        phone = self.phone()
        self.ok(phone.register(name))
        return phone

    def talk(self, phone=None):
        return self.uploader(web=(phone or self.phone()).web)["talk"]

    def chatting(self, name="路人"):
        """A customer with the plan who agreed to the notice."""
        fan = self.customer(name)
        self.give(name, self.ok(fan.web.get("/api/subscriptions?slug=alpha-collection"))["plans"][0]["id"])
        self.ok(self.agree(fan))
        return fan

    def test_it_opens_without_phone_numbers_and_nobody_is_asked_for_one(self):
        self.ok(self.desk("PUT", "/stage", {"stage": "on"}))
        fan = self.customer()
        plan, = self.ok(fan.web.get("/api/subscriptions?slug=alpha-collection"))["plans"]
        self.assertNotIn("needs", plan)
        self.give("路人", plan["id"])
        self.ok(self.agree(fan))
        self.assertNotIn("phone", self.ok(self.window(fan)))
        self.ok(self.write(fan, "你好"))

    def test_phone_numbers_can_be_closed_under_an_open_chat_and_it_goes_on_without(self):
        self.open_chat()
        fan = self.chatting()
        self.assertEqual(self.write(fan).status_code, 403)
        self.start_phones("off")
        self.assertNotIn("phone", self.ok(self.window(fan)))
        self.ok(self.write(fan))

    def test_a_test_of_phone_numbers_under_an_open_chat_asks_only_the_test_accounts(self):
        """Customers cannot see the fields then, so asking them would lock them out."""
        self.ok(self.desk("PUT", "/stage", {"stage": "on"}))
        fan, tester = self.chatting(), self.joined()
        self.start_phones("test")
        self.assertNotIn("needs", self.ok(fan.web.get("/api/subscriptions?slug=alpha-collection"))["plans"][0])
        self.ok(self.write(fan))
        self.assertIn("phone", self.ok(self.window(tester)))
        self.assertEqual(self.write(tester).status_code, 403)

    def test_phone_numbers_opened_later_are_asked_for_and_what_was_said_stays(self):
        self.ok(self.desk("PUT", "/stage", {"stage": "on"}))
        fan = self.chatting()
        self.ok(self.write(fan, "以前的"))
        self.phones_open()
        shown = self.ok(self.window(fan))
        self.assertEqual([m["text"] for m in shown["messages"]], ["以前的"])
        self.assertIn("phone", shown)
        self.assertEqual(self.write(fan).status_code, 403)
        self.ok(self.ask(fan))
        self.ok(self.bind(fan, code=self.asked[-1]["TemplateParamSet"][0]))
        self.ok(self.write(fan))

    def test_a_customer_goes_the_whole_way_from_the_plan_to_an_answer(self):
        self.open_chat()
        fan, her = self.customer(), self.invited()
        self.assertIn("offer", self.ok(self.window(fan)))
        plan, = self.ok(fan.web.get("/api/subscriptions?slug=alpha-collection"))["plans"]
        self.assertIn("手机号", plan["needs"])
        self.give("路人", plan["id"])
        self.assertIn("notice", self.ok(self.window(fan)))
        self.ok(self.agree(fan))
        self.assertIn("phone", self.ok(self.window(fan)))
        self.assertEqual(self.write(fan).status_code, 403)
        self.ok(self.ask(fan))
        self.ok(self.bind(fan, code=self.asked[-1]["TemplateParamSet"][0]))
        self.ok(self.write(fan, "你好"))
        row, = self.rows_of(her)
        self.ok(self.answer(her, row["id"], "在的"))
        self.assertEqual([m["text"] for m in self.ok(self.window(fan))["messages"]], ["你好", "在的"])

    def test_guests_see_the_button_and_the_plans_and_log_in_to_go_on(self):
        self.assertIsNone(self.talk())
        self.open_chat()
        self.assertEqual(self.talk(), "/chat/alpha-collection")
        guest = self.phone()
        self.assertEqual(len(self.ok(guest.web.get("/api/subscriptions?slug=alpha-collection"))["plans"]), 1)
        self.assertEqual(self.window(guest).status_code, 401)

    def test_an_uploader_who_does_not_take_part_offers_nothing(self):
        self.open_chat()
        self.ok(self.desk("PUT", "/uploaders/alpha", {"on": False}))
        self.assertIsNone(self.talk())
        self.assertIsNone(self.talk(self.customer()))

    def test_back_to_the_test_customers_see_nothing_and_test_accounts_go_on(self):
        self.open_chat()
        fan, tester = self.customer(), self.joined()
        self.ok(self.desk("PUT", "/stage", {"stage": "test"}))
        self.assertEqual((self.window(fan).status_code, self.window(tester).status_code), (403, 200))
        self.assertEqual(self.ok(fan.web.get("/api/subscriptions?slug=alpha-collection"))["plans"], [])


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PhonePortalTests(ProviderMixin, PhoneHarness):
    def tab(self, script):
        return run(test_phone_number.PortalTests.TAB + script, overview=self.ok(self.accounts_tab("GET")), found=self.ok(self.accounts_tab("POST", "/search", {})))

    def test_opening_is_offered_only_when_messages_go_out_and_takes_two_taps(self):
        self.assertNotIn('data-us="phone-on"', self.tab("return part();"))
        self.provider()
        self.ok(self.save_keys())
        got = self.tab("const shown = part(); await b.click('us', {us: 'phone-on'}); const once = changes().length; await b.click('us', {us: 'phone-on'}); return {shown, once, sent: changes()};")
        self.assertIn('data-us="phone-on"', got["shown"])
        self.assertNotIn("最近的验证码", got["shown"])       # they really went out
        self.assertEqual((got["once"], got["sent"]), (0, [["PUT", "/api/accounts/phone/stage", {"stage": "on"}]]))

    def test_it_can_be_closed_under_an_open_chat_with_two_taps_and_a_warning(self):
        self.phones_open()
        self.ok(self.client.put(self.settings.admin_path + "/api/direct/stage", json={"stage": "on"}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))
        got = self.tab("const shown = part(); await b.click('us', {us: 'phone-close'}); const once = changes().length; await b.click('us', {us: 'phone-close'}); return {shown, once, sent: changes()};")
        self.assertIn('data-us="phone-close"', got["shown"])
        self.assertIn("us-warn", got["shown"])
        self.assertEqual((got["once"], got["sent"]), (0, [["PUT", "/api/accounts/phone/stage", {"stage": "off"}]]))

    def test_the_keys_are_typed_here_and_only_their_end_comes_back(self):
        self.ok(self.save_keys())
        got = self.tab("const shown = b.find('#usSms').innerHTML; const f = {id: 'usSmsForm', elements: Object.fromEntries(Object.entries({secret_id: '', secret_key: '', app_id: '1400000000', sign_name: '测试', template_id: '9'}).map(([k, value]) => [k, {value}]))}; f.elements.minutes = {checked: false};"
                       "await b.fire(document, 'submit', {target: {closest: s => s === '#usSmsForm' ? f : null}}); return {shown, sent: changes()};")
        self.assertIn("••••0000", got["shown"])
        self.assertIn("演示", got["shown"])                  # this site does not run for real
        self.assertEqual(got["sent"], [["PUT", "/api/accounts/sms", {"secret_id": "", "secret_key": "", "app_id": "1400000000", "sign_name": "测试", "template_id": "9", "minutes": False}]])

    def test_a_failed_message_is_shown(self):
        self.provider({"SendStatusSet": [{"Code": "FailedOperation.<b>", "Message": "x"}]})
        self.ok(self.save_keys())
        self.ask(self.member())
        self.assertIn("FailedOperation.&lt;b&gt;", self.tab("return part();"))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ChatPortalTests(unittest.TestCase):
    def tab(self, stage, phones_open, script):
        data = {"stage": stage, "phones_open": phones_open, "cases": [], "blocked": [], "people": [], "uploaders": [], "testers": [], "limits": {"longest": 1, "a_minute": 1, "a_day": 1}, "banned": "", "fields": [], "terms": {"keep_days": 365}}
        return run("""b.serve({}); await b.load(data.files.render, data.direct); const calls = [];
          const api = async (path, options = {}) => { calls.push([options.method || 'GET', path, options.body ?? null]); return structuredClone(data.overview); };
          await PDDirect.open(b.find('#app'), {api, toast() {}, active: () => true}); await b.settle(); const shown = () => b.find('#dsStage').innerHTML;""" + script, overview=data, direct=str(ROOT / "app/admin_static/direct.js"))

    def test_opening_takes_two_taps_and_says_whether_numbers_are_checked(self):
        script = "const first = shown(); await b.click('di', {di: 'on'}); const once = calls.length; await b.click('di', {di: 'on'}); return {first, once, sent: calls.at(-1)};"
        for checked in (False, True):
            with self.subTest(checked=checked):
                got = self.tab("test", checked, script)
                self.assertIn('data-di="on"', got["first"])
                self.assertEqual("us-warn" in got["first"], not checked)
                self.assertEqual((got["once"], got["sent"]), (1, ["PUT", "/api/direct/stage", {"stage": "on"}]))

    def test_an_open_chat_without_numbers_keeps_the_warning(self):
        self.assertIn("us-warn", self.tab("on", False, "return shown();"))
        self.assertNotIn("us-warn", self.tab("on", True, "return shown();"))

    def test_an_open_chat_goes_back_to_the_test_with_two_taps(self):
        got = self.tab("on", True, "const first = shown(); await b.click('di', {di: 'shut'}); const once = calls.length; await b.click('di', {di: 'shut'}); return {first, once, sent: calls.at(-1)};")
        self.assertIn("已开放", got["first"])
        self.assertEqual((got["once"], got["sent"]), (1, ["PUT", "/api/direct/stage", {"stage": "test"}]))


if __name__ == "__main__":
    unittest.main()
