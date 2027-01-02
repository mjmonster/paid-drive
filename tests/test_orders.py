"""「订单」: every order of the site in one place: who bought what, from which uploader, from where, and what became of it.

Addresses are real public ones, looked up in the file shipped with the app (app/ip2region).
"""
import unittest

import httpx

from app import ip_region
from app.access import enqueue_link
from app.payment_log import PaymentLog
from test_companion_public import FEE, PublicHarness
from test_creators import LIVE, CreatorHarness
from test_page_admin import ADMIN
import test_page_scripts as scripts

SHENZHEN, GUANGZHOU, NANJING = "223.104.63.10", "202.96.128.86", "114.114.114.114"
WECHAT_PHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Mobile/15E148 MicroMessenger/8.0.54 NetType/4G Language/zh_CN")
CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14; 23127PN0CC) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"


class OrdersMixin:
    def phone(self, ip=SHENZHEN, agent=WECHAT_PHONE):
        client = self.other_client()
        return self.dress(client, ip, agent)

    @staticmethod
    def dress(client, ip, agent):
        client._transport.client = (ip, 50000)
        client.headers["User-Agent"] = agent
        return client

    def search(self, **filters):
        response = self.call("POST", "/api/orders/search", filters)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def detail(self, reference):
        response = self.client.get(ADMIN + "/api/orders/" + reference)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def bought(self, client, slug="alpha-collection", collection_id="alpha", **extra):
        response = self.order(client, slug, collection_id, **extra)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["reference"]


class PageOrders(OrdersMixin, CreatorHarness):
    def test_an_order_says_who_bought_which_feature_of_which_uploader_and_from_where(self):
        self.edit("alpha-collection", lambda c: c.update(content_price_cents=500))
        reference = self.bought(self.phone(), tier="content")
        order = self.detail(reference)
        self.assertEqual((order["creator"]["id"], order["creator"]["slug"], order["feature"], order["amount_cents"], order["status"]),
                         ("alpha", "alpha-collection", "content", 500, "paid"))
        self.assertEqual(order["customer"]["ip"], SHENZHEN)
        self.assertEqual(order["customer"]["region"], "广东省 深圳市 · 移动")
        self.assertEqual(order["customer"]["device"], "iPhone · 微信")

    def test_orders_without_a_level_bought_wechat(self):
        self.assertEqual(self.detail(self.bought(self.phone()))["feature"], "wechat")

    def test_the_channel_that_brought_the_buyer_is_kept(self):
        phone = self.phone(agent=CHROME_ANDROID)
        token = phone.get("/api/bootstrap", params={"slug": "alpha-collection"}).json()["csrf_token"]
        phone.post("/api/stats/event", json={"collection_id": "alpha", "kind": "view", "src": "douyin"},
                   headers={"X-CSRF-Token": token, "Origin": self.settings.app_url})
        customer = self.detail(self.bought(phone))["customer"]
        self.assertEqual((customer["source"], customer["device"]), ("抖音", "Android · Chrome"))

    def test_the_other_orders_of_the_same_browser_are_listed_and_no_one_elses(self):
        phone = self.phone()
        first, second = self.bought(phone), self.bought(phone, collection_id="beta")
        stranger = self.bought(self.phone(GUANGZHOU))
        self.assertEqual([o["reference"] for o in self.detail(first)["others"]], [second])
        self.assertEqual(self.detail(stranger)["others"], [])
        numbers = {o["reference"]: o["customer"] for o in self.search()["orders"]}
        self.assertEqual(numbers[first], numbers[second])
        self.assertNotEqual(numbers[first], numbers[stranger])

    def test_the_list_can_be_searched_and_narrowed_and_adds_up_what_was_paid(self):
        a, b = self.bought(self.phone()), self.bought(self.phone(GUANGZHOU), collection_id="beta")
        found = self.search()
        self.assertEqual([o["reference"] for o in found["orders"]], [b, a])
        self.assertEqual((found["total"], found["paid_cents"]), (2, sum(o["amount_cents"] for o in found["orders"])))
        for filters, expected in (({"q": a}, [a]), ({"q": GUANGZHOU}, [b]), ({"creator_id": "alpha"}, [a]), ({"feature": "pack"}, []),
                                  ({"status": "pending"}, []), ({"status": "paid"}, [b, a]), ({"q": "no such order"}, []), ({"offset": 1}, [a])):
            with self.subTest(filters):
                self.assertEqual([o["reference"] for o in self.search(**filters)["orders"]], expected)
        trade = self.detail(a)["trade_no"]
        self.assertEqual([o["reference"] for o in self.search(q=trade)["orders"]], [a])   # the number on a payment receipt

    def test_orders_can_be_narrowed_to_days_in_beijing_time(self):
        late, early = self.bought(self.phone()), self.bought(self.phone())
        # 2026-12-26 23:59:59 and 2026-12-27 00:00:00 in Beijing
        self.execute("UPDATE orders SET created_at=1798300799 WHERE reference=?", (early,))
        self.execute("UPDATE orders SET created_at=1798300800 WHERE reference=?", (late,))
        for days, expected in (({"since": "2026-12-27"}, [late]), ({"until": "2026-12-26"}, [early]), ({"since": "2026-12-26", "until": "2026-12-27"}, [late, early]),
                               ({"since": "2026-12-26", "until": "2026-12-26"}, [early]), ({"since": "2026-12-28"}, [])):
            with self.subTest(days):
                found = self.search(**days)
                self.assertEqual(([o["reference"] for o in found["orders"]], found["total"]), (expected, len(expected)))
        self.assertEqual(self.call("POST", "/api/orders/search", {"since": "yesterday"}).status_code, 422)

    def test_an_email_left_at_checkout_leads_back_to_the_order_even_when_the_site_sends_no_mail(self):
        self.go_live()   # mail is off there
        self.app.state.gateway.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"code": 1, "pid": LIVE["zpay_pid"], "status": 0}))
        phone = self.phone()
        reference = self.bought(phone, email="Fan@Example.com ")
        self.assertEqual(self.bought(phone), reference)   # tried again without it: the same unpaid order, the email stays
        for typed in ("fan@example.com", "FAN@EXAMPLE.COM"):
            self.assertEqual([o["reference"] for o in self.search(q=typed)["orders"]], [reference])
        customer = self.detail(reference)["customer"]
        self.assertEqual((customer["email"], customer["email_verified"]), ("fan@example.com", False))
        self.bought(phone, email="new@example.com")
        self.assertEqual(self.detail(reference)["customer"]["email"], "new@example.com")

    def test_an_order_is_found_by_the_email_typed_at_checkout_after_another_one_was_verified(self):
        reference = self.bought(self.phone(), email="typed@example.com")
        self.execute("UPDATE purchases SET verified_email='verified@example.com'")
        for email in ("typed@example.com", "verified@example.com"):
            self.assertEqual([o["reference"] for o in self.search(q=email)["orders"]], [reference])
        customer = self.detail(reference)["customer"]
        self.assertEqual((customer["email"], customer["email_typed"]), ("verified@example.com", "typed@example.com"))

    def test_an_order_from_before_this_was_kept_still_opens(self):
        reference = self.bought(self.phone())
        self.execute("DELETE FROM order_clients")
        customer = self.detail(reference)["customer"]
        self.assertEqual((customer["ip"], customer["region"], customer["device"]), (None, None, None))

    def test_a_page_b_order_names_the_page_and_the_button(self):
        ab = self.client.get(ADMIN + "/api/ab", params={"slug": "alpha-collection"}).json()
        ab["content"]["offers"] = [{"id": "o-x", "label": "限时特价", "amount_cents": 700, "unlock": "beta", "tier": "wechat"}]
        saved = self.call("PUT", "/api/ab?slug=alpha-collection", {"experiment": {"status": "running", "b_percent": 100}, "content": ab["content"]})
        self.assertEqual(saved.status_code, 200, saved.text)
        phone = self.phone()
        self.visit("alpha-collection", phone)
        order = self.detail(self.bought(phone, offer_id="o-x"))
        self.assertEqual((order["creator"]["id"], order["page"]["id"], order["page"]["variant"], order["page"]["button"]), ("beta", "alpha", "b", "限时特价"))

    def test_only_the_admin_sees_orders_and_only_those_of_this_mode(self):
        reference = self.bought(self.phone())
        stranger = self.phone()
        self.assertEqual(stranger.get(ADMIN + "/api/orders/" + reference).status_code, 401)
        self.assertEqual(self.call("POST", "/api/orders/search", {}, client=stranger).status_code, 401)
        self.go_live()
        self.assertEqual(self.search()["orders"], [])
        self.assertEqual(self.client.get(ADMIN + "/api/orders/" + reference).status_code, 404)

    def test_the_payment_trail_is_told_without_the_waiting(self):
        self.go_live()
        reference = self.bought(self.phone())
        log = PaymentLog(self.app.state.db)
        log.record("check", "pending", reference, "unpaid")
        log.record("notify", "rejected", reference, "amount_mismatch", paid="0.01", expected="12.00")
        self.assertEqual([(e["source"], e["outcome"], e["reason"]) for e in self.detail(reference)["trail"]], [("notify", "rejected", "amount_mismatch")])


class ChatOrders(OrdersMixin, PublicHarness):
    def buyer(self, ip=NANJING, slug="alpha-collection"):
        customer = self.customer()
        self.dress(customer.web, ip, WECHAT_PHONE)
        response = customer.unlock(slug)
        self.assertEqual(response.status_code, 200, response.text)
        return customer, response.json()["order"]["reference"]

    def pack(self, customer, order_id="f" * 32, slug="alpha-collection"):
        offered = self.companion(slug)["tuning"]["packs"][0]
        response = customer.ask("POST", f"/fans/{customer.enter(slug)['fan']['id']}/orders", {**offered, "id": order_id})
        self.assertEqual(response.status_code, 200, response.text)
        return offered, response.json()["order"]["reference"]

    def test_a_chat_order_says_which_uploader_and_how_many_messages_were_bought_and_are_left(self):
        customer, unlocking = self.buyer()
        offered, reference = self.pack(customer)
        order = self.detail(reference)
        self.assertEqual((order["creator"]["id"], order["feature"], order["replies"]), ("alpha", "pack", offered["replies"]))
        self.assertEqual(order["chat"], {"unlocked": True, "bought": FEE["replies"] + offered["replies"], "left": FEE["replies"] + offered["replies"]})
        self.assertEqual(order["customer"]["region"], "江苏省 南京市 · 南京新锋信息")
        customer.say("你好")
        self.assertEqual(self.detail(reference)["chat"]["left"], FEE["replies"] + offered["replies"] - 1)
        self.assertEqual((self.detail(unlocking)["feature"], self.detail(unlocking)["replies"]), ("unlock", FEE["replies"]))

    def test_photo_and_chat_orders_of_one_phone_belong_to_one_customer(self):
        customer, chat = self.buyer()
        page = self.bought(customer.web)
        other_uploader = customer.unlock("beta-collection", "e" * 32).json()["order"]["reference"]
        self.assertEqual({o["reference"] for o in self.detail(chat)["others"]}, {page, other_uploader})
        rows = {o["reference"]: o for o in self.search()["orders"]}
        self.assertEqual({rows[r]["customer"] for r in (chat, page, other_uploader)}, {rows[chat]["customer"]})

    def test_erasing_a_customer_takes_the_address_and_device_too(self):
        _, reference = self.buyer()
        self.assertEqual(self.call("DELETE", f"/api/companion/orders/{reference}/person").status_code, 200)
        order = self.detail(reference)
        self.assertEqual((order["customer"]["ip"], order["customer"]["number"], order["chat"], order["amount_cents"]), (None, None, None, FEE["price_cents"]))
        self.assertEqual(self.search(q=NANJING)["orders"], [])


class CustomerTests(OrdersMixin, CreatorHarness):
    def test_a_customer_keeps_their_number_after_a_recovery_link(self):
        phone = self.phone()
        first = self.bought(phone)
        before = self.detail(first)["customer"]["number"]
        with self.app.state.db.transaction() as con:
            purchase = con.execute("SELECT id FROM purchases").fetchone()["id"]
            link = enqueue_link(con, self.settings, purpose="manual", purchase_id=purchase)
        token = phone.get("/api/bootstrap", params={"slug": "alpha-collection"}).json()["csrf_token"]
        used = phone.post("/api/access/redeem", json={"token": link.split("#token=")[1]}, headers={"X-CSRF-Token": token, "Origin": self.settings.app_url})
        self.assertEqual(used.status_code, 200, used.text)
        second = self.bought(phone, collection_id="beta")
        self.assertEqual([o["reference"] for o in self.detail(second)["others"]], [first])
        self.assertEqual(self.detail(first)["customer"]["number"], self.detail(second)["customer"]["number"])
        self.assertEqual({o["reference"] for o in self.search(q=self.detail(first)["customer"]["number"])["orders"]}, {first, second})
        self.assertTrue(before)

    def test_places_are_told_from_the_address_alone(self):
        for ip, place in (("119.29.29.29", "北京市 · 腾讯"), ("8.8.8.8", "United States California Mountain View · Google LLC"), ("1.36.0.1", "香港特别行政区 · 电讯盈科"),
                          ("::ffff:223.104.63.10", "广东省 深圳市 · 移动"), ("172.17.0.1", "内网地址"), ("2408:8000::1", None), ("testclient", None), (None, None)):
            with self.subTest(ip):
                self.assertEqual(ip_region.locate(ip), place)


@unittest.skipUnless(scripts.NODE, "Node is needed to run the browser scripts")
class OrderScriptTests(OrdersMixin, CreatorHarness):
    """The 「订单」 tab, on what the server really answers."""
    OPEN = scripts.EditorScriptTests.OPEN.replace("data.files.creators,", "data.files.creators, data.files.orders,") + """
      b.serve({[`POST ${data.base}/api/orders/search`]: data.found, [`GET ${data.base}/api/orders/${data.detail.reference}`]: data.detail});
      const html = () => b.find('#app').innerHTML;
    """

    def open(self, script, reference):
        return scripts.run(self.OPEN + script, page=self.admin_page(), creators=self.client.get(ADMIN + "/api/creators").json(),
                   found=self.search(), detail=self.detail(reference))

    def test_the_tab_lists_orders_and_opens_one(self):
        reference = self.bought(self.phone())
        listed, opened = self.open("""
          await b.click('view', {view: 'orders'});
          const listed = html();
          await b.click('od', {od: 'open', id: data.detail.reference});
          return [listed, html()];
        """, reference)
        for words in ("解锁微信", "¥12.00", "已付款", "广东省 深圳市 · 移动"):
            self.assertIn(words, listed)
        for words in (reference, "223.104.63.10", "iPhone · 微信", "模拟支付"):
            self.assertIn(words, opened)
        self.assertNotIn(reference + "</dd>", listed)

    def test_the_email_typed_at_checkout_is_shown_beside_a_different_verified_one(self):
        reference = self.bought(self.phone(), email="typed@example.com")
        self.execute("UPDATE purchases SET verified_email='verified@example.com'")
        opened = self.open("await b.click('open-order', {openOrder: data.detail.reference}); return html();", reference)
        self.assertIn("verified@example.com（已验证）", opened)
        self.assertIn("typed@example.com", opened)

    def test_days_are_chosen_by_hand_or_with_one_tap(self):
        reference = self.bought(self.phone())
        sent = self.open("""
          Date.now = () => Date.parse('2026-12-26T17:00:00Z');   // already the 27th in Beijing
          await b.click('view', {view: 'orders'});
          await b.click('od-days', {odDays: '7'});
          const field = {dataset: {odFilter: 'until'}, value: '2026-12-25'}; field.closest = s => s === '[data-od-filter]' ? field : null;
          await b.fire(document, 'change', {target: field});
          await b.click('od-days', {odDays: '1'});
          await b.click('od-days', {odDays: '0'});
          return b.calls.filter(c => c.key.endsWith('/orders/search')).map(c => [c.body.since || '', c.body.until || '']);
        """, reference)
        self.assertEqual(sent, [["", ""], ["2026-12-21", "2026-12-27"], ["2026-12-21", "2026-12-25"], ["2026-12-27", "2026-12-27"], ["", ""]])

    def test_an_order_number_elsewhere_in_the_portal_opens_the_order(self):
        reference = self.bought(self.phone())
        opened, asked = self.open("""
          await b.click('open-order', {openOrder: data.detail.reference});
          return [html(), b.calls.find(c => c.key.endsWith('/orders/search')).body];
        """, reference)
        self.assertIn("223.104.63.10", opened)
        self.assertEqual(asked["q"], reference)

    WAITING = "Object.assign(data.detail, {status: 'pending', method: 'alipay', paid_at: null}); Object.assign(data.found.orders[0], {status: 'pending', paid_at: null});"

    def checked(self, answer):
        """The tab after 「核实支付」, for what the server answers."""
        reference = self.bought(self.phone())
        return self.open(self.WAITING + """
          const said = b.find('#toast'), path = `POST ${data.base}/api/orders/${data.detail.reference}/check`;
          await b.click('open-order', {openOrder: data.detail.reference});
          b.serve({[path]: {...data.answer, order: {...data.detail, status: data.answer.outcome === 'accepted' ? 'paid' : 'pending'}}});
          const before = html();
          await b.click('od', {od: 'check', id: data.detail.reference});
          return {before, after: html(), asked: b.calls.filter(c => c.key === path).length, said: said.textContent};
        """.replace("data.answer", "(" + answer + ")"), reference)

    def test_an_unpaid_order_can_be_checked_with_the_payment_platform(self):
        got = self.checked("{outcome: 'accepted', reason: null}")
        self.assertIn('data-od="check"', got["before"])
        self.assertEqual(got["asked"], 1)
        self.assertIn("已确认付款", got["said"])
        self.assertNotIn('data-od="check"', got["after"])
        self.assertNotIn("未付款</span>", got["after"])

    def test_a_check_that_finds_no_payment_says_why_and_opens_nothing(self):
        for answer, words in (("{outcome: 'pending', reason: 'unpaid'}", "还没有付款"), ("{outcome: 'rejected', reason: 'amount_mismatch'}", "金额不一致"), ("{outcome: 'failed', reason: 'unreachable'}", "连不上支付平台")):
            with self.subTest(answer=answer):
                got = self.checked(answer)
                self.assertIn(words, got["said"])
                self.assertIn('data-od="check"', got["after"])

    def test_a_paid_or_simulated_order_has_nothing_to_check(self):
        for change in ("", "Object.assign(data.detail, {status: 'pending'});"):
            self.assertNotIn('data-od="check"', self.open(change + "await b.click('open-order', {openOrder: data.detail.reference}); return html();", self.bought(self.phone())))

    def test_what_a_buyer_typed_or_sent_cannot_become_markup(self):
        reference = self.bought(self.phone())
        self.execute("UPDATE orders SET email='<img src=x>@a.b'")
        self.execute("UPDATE order_clients SET source='<img src=y>'")
        self.assertNotIn("<img", self.open("await b.click('open-order', {openOrder: data.detail.reference}); return html();", reference))
