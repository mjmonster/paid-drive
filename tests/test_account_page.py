"""The real scripts of the account page, the buttons that lead there, and the portal's 「用户」 tab, run under Node."""
import json
import subprocess
import unittest

from test_accounts_admin import AdminHarness
from test_page_admin import ADMIN
from test_page_scripts import NODE, ROOT

FILES = {"render": "static/render.js", "app": "static/app.js", "subscribe": "static/subscribe.js", "visits": "static/visits.js", "account": "static/account.js", "users": "admin_static/users.js"}


def run(script, **data):
    source = ("const b = require(%s); const data = JSON.parse(require('fs').readFileSync(0, 'utf8')); const gone = []; const kept = new Map();\n"
              "location.assign = to => gone.push(to); globalThis.localStorage = {getItem: k => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v)};\n"
              "const form = (name, values, checked = {}) => { const elements = {}; for (const [k, v] of Object.entries(values)) elements[k] = {value: v, checked: Boolean(checked[k])};\n"
              "  const f = {dataset: {form: name}, elements, reportValidity: () => true}; f.closest = s => s.startsWith('form') ? f : null; return b.fire(document, 'submit', {target: f}); };\n"
              "(async () => {%s})().then(r => process.stdout.write(JSON.stringify(r), () => process.exit(0)), e => {console.error(e); process.exit(1);})"
              % (json.dumps(str(ROOT / "tests/browser_stub.js")), script))
    out = subprocess.run([NODE, "-e", source], input=json.dumps({"files": {k: str(ROOT / "app" / v) for k, v in FILES.items()}, "base": ADMIN, **data}),
                         capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PublicPageTests(AdminHarness):
    OPEN = "location.pathname = '/c/alpha-collection'; b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}, ...(data.more || {})}); await b.load(data.files.render, data.files.subscribe, data.files.visits, data.files.app);"

    def page(self, script, web=None, **data):
        return run(self.OPEN + script, page=self.view(web or self.other_client()), **data)

    def test_a_visitor_who_wants_to_buy_is_sent_to_the_account_page_and_nothing_is_ordered(self):
        got = self.page("await b.click('action', {action: 'purchase', tier: 'content'}); return {gone, orders: b.calls.filter(c => c.key === 'POST /api/orders').length};")
        self.assertEqual(got, {"gone": ["/account?next=%2Fc%2Falpha-collection"], "orders": 0})

    def test_back_from_logging_in_the_checkout_they_wanted_is_open(self):
        phone = self.phone()
        self.ok(phone.register())
        got = run(
            "b.store.set('pd-buy', JSON.stringify({slug: 'alpha-collection', tier: 'content'}));" + self.OPEN +
            "return {open: b.find('#modal').open, tier: /data-tier=\"(\\w+)\"/.exec(b.find('#modalContent').innerHTML)?.[1], left: b.store.get('pd-buy') ?? null};",
            page=self.view(phone.web))
        self.assertEqual(got, {"open": True, "tier": "content", "left": None})

    def test_the_page_offers_the_login_in_the_admins_words(self):
        self.edit_words(entry="进来坐坐")
        inserted = "const put = []; b.find('#app .foot-actions').insertAdjacentHTML = (where, html) => put.push(html); b.find('#app .owned-card').insertAdjacentHTML = (where, html) => put.push(html);"
        self.assertIn("进来坐坐", run(inserted + self.OPEN + "return put.join('');", page=self.view(self.other_client())))
        self.open_registration(False)
        self.assertEqual(run(inserted + self.OPEN + "return put.join('');", page=self.view(self.other_client())), "")

    # What is put into the page's top bar (page A) or on top of it (page B).
    TOP = "const top = []; for (const s of ['#app .cover-top', '#app .bpage']) b.find(s).insertAdjacentHTML = (where, html) => top.push(html);"
    PANEL = "await b.click('action', {action: 'account'}); const sheet = () => b.find('#modalContent').innerHTML;"

    def member(self, email="", **me):
        phone = self.phone()
        self.ok(phone.register())
        self.ok(phone.send("PUT", "/email", {"email": email}))
        state = phone.state()
        state["me"].update(me)
        return phone, {"more": {"GET /api/account": state}}

    def test_the_button_at_the_top_leads_to_the_login_or_opens_the_panel(self):
        self.edit_words(top_entry="进来<b>", top_mine="我<b>")
        guest = run(self.TOP + self.OPEN + "return top;", page=self.view(self.other_client()))
        self.assertEqual(len(guest), 1)
        self.assertIn('href="/account?next=%2Fc%2Falpha-collection"', guest[0])
        self.assertIn("进来&lt;b&gt;", guest[0])
        phone, more = self.member()
        mine, = run(self.TOP + self.OPEN + "return top;", page=self.view(phone.web), **more)
        self.assertIn('data-action="account"', mine)
        self.assertIn("我&lt;b&gt;", mine)

    def test_page_b_has_the_button_at_the_top_too(self):
        page = {**self.view(self.other_client()), "variant": "b", "bpage": {"texts": [], "offers": []}}
        got = run("globalThis.wrap = () => { window.PDBPage = {render: () => '', layout() {}}; };" + self.TOP + self.OPEN.replace("await b.load(", "wrap(); await b.load(") + "return top;", page=page)
        self.assertEqual(len(got), 1)
        self.assertIn("登录 / 注册", got[0])

    def test_there_is_no_button_at_the_top_while_accounts_are_closed(self):
        self.open_registration(False)
        self.assertEqual(run(self.TOP + self.OPEN + "return top;", page=self.view(self.other_client())), [])

    def test_the_panel_shows_name_email_and_plans(self):
        plan = {"name": "<会员>", "starts_at": 1700000000, "expires_at": 1800000000, "daily_replies": 50, "creator": {"name": "Alpha", "slug": "alpha-collection"}}
        phone, more = self.member("buyer@example.com", subscriptions=[plan])
        shown = run(self.OPEN + self.PANEL + "return sheet();", page=self.view(phone.web), **more)
        for part in ("小明", "buyer@example.com", "&lt;会员&gt; · Alpha", "到 2027/1/15"):
            self.assertIn(part, shown)
        self.assertNotIn('data-form="account-email"', shown)
        self.assertNotIn("还没有订阅", shown)

    def test_without_an_email_the_panel_asks_for_one_and_saves_it(self):
        phone, more = self.member()
        saved = phone.state()
        saved["me"]["email"] = "new@example.com"
        more["more"]["PUT /api/account/email"] = saved
        got = run(self.OPEN + self.PANEL + "const first = sheet(); await form('account-email', {email: 'new@example.com'}); return {first, sent: b.calls.filter(c => c.key === 'PUT /api/account/email').map(c => c.body), then: sheet()};",
                  page=self.view(phone.web), **more)
        self.assertIn('data-form="account-email"', got["first"])
        self.assertIn("还没有订阅", got["first"])
        self.assertEqual(got["sent"], [{"email": "new@example.com"}])
        self.assertIn("new@example.com", got["then"])
        self.assertNotIn('data-form="account-email"', got["then"])

    def test_a_login_that_ended_meanwhile_leads_to_the_login(self):
        phone, more = self.member()
        more["more"]["GET /api/account"]["me"] = None
        self.assertEqual(run(self.OPEN + self.PANEL + "return gone;", page=self.view(phone.web), **more), ["/account?next=%2Fc%2Falpha-collection"])

    def edit_words(self, **words):
        self.ok(self.call("PUT", "/words", {**self.ok(self.call("GET"))["words"], **words}))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class AccountPageTests(AdminHarness):
    def page(self, script, phone=None, hash="", search="", **replies):
        phone = phone or self.phone()
        return run("Object.assign(location, {pathname: '/account', hash: data.hash, search: data.search}); b.serve({'GET /api/account': data.account, ...data.replies}); await b.load(data.files.render, data.files.subscribe, data.files.account);"
                   "const shown = () => b.find('#account').innerHTML; const sent = path => b.calls.filter(c => c.key === path).map(c => c.body);" + script,
                   account=phone.state(), hash=hash, search=search, replies=replies)

    def test_the_way_back_is_on_top_and_leads_to_where_they_came_from(self):
        shown = self.page("return shown();", search="?next=/me")
        self.assertTrue(shown.startswith('<p class="acct-back"><a href="/me">'), shown[:80])
        self.assertEqual(shown.count("返回"), 1)

    def registered(self):
        phone = self.phone()
        self.ok(phone.register())
        return phone

    def test_registering_sends_the_agreement_that_was_shown_and_then_shows_the_password_once(self):
        got = self.page("await form('register', {username: '小明', password: 'correct horse'}); return {sent: sent('POST /api/account/register'), shown: shown(), kept: [...kept.values()]};",
                        **{"POST /api/account/register": self.registered().state()})
        self.assertEqual(got["sent"], [{"username": "小明", "password": "correct horse", "agreement": self.phone().state()["agreement"]["id"]}])
        self.assertIn("correct horse", got["shown"])
        self.assertNotIn("correct horse", "".join(got["kept"]))   # never stored in the browser

    def test_after_registering_an_email_may_be_left_before_going_on(self):
        account = self.registered().state()
        for email, sent in (("", []), (" a@b.cn ", [{"email": "a@b.cn"}])):
            with self.subTest(email=email):
                got = self.page("await b.click('do', {do: 'quick'}); const asked = shown(); await form('done', {email: data.search_email}); return {asked, sent: sent('PUT /api/account/email'), gone};".replace("data.search_email", json.dumps(email)),
                                search="?next=%2Fc%2Falpha-collection", **{"POST /api/account/register": account, "PUT /api/account/email": account})
                self.assertIn('name="email"', got["asked"])
                self.assertIn("找回邮箱（选填）", got["asked"])
                self.assertEqual((got["sent"], got["gone"]), (sent, ["/c/alpha-collection"]))

    def test_an_email_that_is_refused_keeps_the_password_on_the_screen(self):
        got = self.page("await form('register', {username: '小明', password: 'correct horse'}); await form('done', {email: 'a@b.cn'}); return {shown: shown(), gone};",
                        search="?next=%2Fc%2Falpha-collection", **{"POST /api/account/register": self.registered().state()})   # no answer for the email: 404
        self.assertIn("correct horse", got["shown"])
        self.assertEqual(got["gone"], [])

    def test_the_login_offers_the_reset_which_logs_in(self):
        account = self.registered().state()
        got = self.page("await b.click('do', {do: 'to-login'}); const login = shown(); await b.click('do', {do: 'to-reset'}); const asked = shown();"
                        "await form('reset', {who: ' a@b.cn ', old: 'correct horse', new: 'a better one'}); return {login, asked, sent: sent('POST /api/account/reset'), gone, kept: [...kept.values()]};",
                        search="?next=%2Fc%2Falpha-collection", **{"POST /api/account/reset": account})
        self.assertIn('data-do="to-reset"', got["login"])
        for field in ("who", "old", "new"):
            self.assertIn(f'name="{field}"', got["asked"])
        self.assertEqual(got["sent"], [{"who": "a@b.cn", "old": "correct horse", "new": "a better one"}])
        self.assertEqual((got["gone"], got["kept"]), (["/c/alpha-collection"], ["小明"]))    # the name, never what was typed

    def test_showing_the_form_to_register_is_reported_once_and_never_for_an_invited_uploader(self):
        script = "await b.click('do', {do: 'to-login'}); await b.click('do', {do: 'to-register'}); return sent('POST /api/account/step');"
        self.assertEqual(self.page(script), [{"step": "opened"}])
        self.assertEqual(self.page("return sent('POST /api/account/step');", phone=self.registered()), [])
        invited = {"POST /api/account/invite": {"name": "Alpha", "slug": "alpha-collection"}}
        self.assertEqual(self.page(script, hash="#invite=" + "x" * 30, **invited), [])

    def test_the_agreement_stands_before_the_buttons_that_agree_to_it(self):
        shown = self.page("return shown();", search="?next=%2Fc%2Falpha-collection")
        self.assertLess(shown.index("《账号协议》"), shown.index("同意协议，一键注册"))
        self.assertLess(shown.index("同意协议，一键注册"), shown.index("同意协议并注册"))
        self.assertNotIn("checkbox", shown)

    def test_one_tap_registers_with_a_name_and_password_the_server_accepts(self):
        got = self.page("await b.click('do', {do: 'quick'}); return {sent: sent('POST /api/account/register'), shown: shown()};", search="?next=%2Fc%2Falpha-collection", **{"POST /api/account/register": self.registered().state()})
        only, = got["sent"]
        self.assertIn(only["password"], got["shown"])
        self.ok(self.phone().register(only["username"], only["password"], agreement=only["agreement"]))

    def test_after_logging_in_people_go_back_only_to_a_page_of_this_site(self):
        account = self.registered().state()
        for search, expected in (("?next=%2Fc%2Falpha-collection", ["/c/alpha-collection"]), ("?next=%2Fc%2Falpha-collection%2Fchat", ["/c/alpha-collection/chat"]),
                                 ("?next=https%3A%2F%2Fevil.example", []), ("?next=%2F%2Fevil.example", []), ("?next=%2Fc%2F..%2F..%2Fx", [])):
            with self.subTest(search=search):
                self.assertEqual(self.page("await form('login', {username: '小明', password: 'correct horse'}); return gone;", search=search, **{"POST /api/account/login": account}), expected)

    def test_something_bought_before_the_login_is_offered_before_going_back(self):
        account = self.registered().state()
        account["me"]["loose"]["purchases"] = 1
        got = self.page("await form('login', {username: '小明', password: 'correct horse'}); return {gone, shown: shown()};", search="?next=%2Fc%2Falpha-collection", **{"POST /api/account/login": account})
        self.assertEqual(got["gone"], [])
        self.assertIn('data-do="merge"', got["shown"])

    def test_an_invitation_names_the_page_and_goes_along_with_the_registration(self):
        self.open_registration(False)
        got = self.page("const first = shown(); await form('register', {username: '小明', password: 'correct horse'}); return {first, sent: sent('POST /api/account/register')};",
                        hash="#invite=" + "x" * 43, **{"POST /api/account/invite": {"name": "Collection <alpha>", "slug": "alpha-collection"}, "POST /api/account/register": self.phone().state()})
        self.assertIn("「Collection &lt;alpha&gt;」", got["first"])
        self.assertEqual(got["sent"][0]["invite"], "x" * 43)

    def test_while_registration_is_closed_only_the_login_is_offered(self):
        self.open_registration(False)
        shown = self.page("return shown();")
        self.assertIn('data-form="login"', shown)
        self.assertNotIn('data-do="to-register"', shown)

    def test_names_and_words_cannot_put_markup_on_the_page(self):
        words = self.ok(self.call("GET"))["words"]
        self.ok(self.call("PUT", "/words", {name: "<i>x同意" for name in words}))
        for phone in (self.phone(), self.registered()):
            self.assertNotIn("<i>x", self.page("return shown();", phone=phone))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class UsersTabTests(AdminHarness):
    def tab(self, script, **replies):
        self.ok(self.phone().register("小明", invite=self.invite()))   # works while registration is closed too
        return run("""b.serve({}); await b.load(data.files.render, data.files.users); const calls = [], said = [];
          const api = async (path, options = {}) => { calls.push([options.method || 'GET', path, options.body ?? null]); const key = (options.method || 'GET') + ' ' + path; if (key in data.replies) return structuredClone(data.replies[key]);
            if (path === '/api/accounts/search') return structuredClone(data.found); return structuredClone(data.overview); };
          await PDUsers.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); await b.settle();""" + script,
                   overview=self.ok(self.call("GET")), found=self.ok(self.call("POST", "/search", {})), replies=replies)

    def test_every_word_has_a_field_and_all_are_saved_together(self):
        words = self.ok(self.call("GET"))["words"]
        got = self.tab("const drawn = b.find('#usWords').innerHTML; b.find('#usWordsForm').elements = Object.fromEntries(data.overview.fields.map(f => [f.name, {value: f.name === 'entry' ? '进来' : data.overview.words[f.name]}]));"
                       "await b.fire(document, 'submit', {target: {closest: s => s === '#usWordsForm' ? b.find('#usWordsForm') : null}}); return {drawn, put: calls.find(c => c[0] === 'PUT')};")
        for name in words:
            self.assertIn(f'name="{name}"', got["drawn"])
        self.assertEqual(got["put"], ["PUT", "/api/accounts/words", {**words, "entry": "进来"}])

    def test_opening_accounts_says_what_it_does_and_needs_a_second_tap(self):
        self.open_registration(False)
        from app import chat_terms
        with self.app.state.db.transaction() as con:
            chat_terms.store(con, chat_terms.ChatTerms(agreement=chat_terms.AGREEMENT.replace(chat_terms.ACCOUNTS, chat_terms.NO_ACCOUNTS)))
        got = self.tab("await b.click('us', {us: 'open'}); const once = calls.filter(c => c[0] === 'PUT').length; await b.click('us', {us: 'open'}); return {once, puts: calls.filter(c => c[0] === 'PUT'), shown: b.find('#usAccess').innerHTML};")
        self.assertEqual((got["once"], got["puts"]), (0, [["PUT", "/api/accounts/open", {"on": True}]]))
        self.assertIn("没有账号", got["shown"])   # the chat texts that are no longer true

    def test_a_reset_password_takes_two_taps_and_is_shown(self):
        got = self.tab("const id = data.found.users[0].id; data.replies['POST /api/accounts/users/' + id + '/password'] = {username: '小明', password: 'abcd2345xy'};"
                       "await b.click('us', {us: 'reset', id}); const once = calls.length; await b.click('us', {us: 'reset', id}); return {more: calls.length - once, shown: b.find('#usList').innerHTML};")
        self.assertEqual(got["more"], 1)
        self.assertIn("abcd2345xy", got["shown"])

    def test_removing_an_email_takes_two_taps_and_is_offered_only_where_there_is_one(self):
        got = self.tab("const id = data.found.users[0].id, before = b.find('#usList').innerHTML; data.found.users[0].email = 'a@b.cn'; await b.fire(document, 'submit', {target: {closest: s => s === '#usFind' ? {elements: {q: {value: ''}}} : null}}); const after = b.find('#usList').innerHTML;"
                       "await b.click('us', {us: 'free', id}); const once = calls.filter(c => c[0] === 'DELETE').length; await b.click('us', {us: 'free', id}); return {before, after, once, sent: calls.filter(c => c[0] === 'DELETE').map(c => c[1].split('/').at(-1))};")
        self.assertNotIn('data-us="free"', got["before"])
        self.assertIn('data-us="free"', got["after"])
        self.assertEqual((got["once"], got["sent"]), (0, ["email"]))

    GIVE = """const id = data.found.users[0].id; await b.click('us', {us: 'give', id}); const form = b.find('#usList').innerHTML;
      const send = async (plan, reason) => { const f = {elements: {plan_id: {value: plan}, reason: {value: reason}}}; await b.fire(document, 'submit', {target: {closest: s => s === '#usGive' ? f : null}}); };
      const sent = () => calls.filter(c => c[1].endsWith('/given')).map(c => c[2]);"""
    PLANS = {"GET /api/subscriptions": {"creators": [{"id": "alpha", "name": "阿尔法"}], "plans": [{"id": "p1", "name": "<甲>", "creator_id": "alpha", "days": 30, "on_sale": True}, {"id": "p2", "name": "乙", "creator_id": None, "days": 7, "on_sale": False}]}}

    def test_opening_a_plan_for_someone_asks_which_and_why(self):
        got = self.tab(self.GIVE + "await send('p2', ' 活动赠送 '); return {form, id, sent: sent(), said, after: b.find('#usList').innerHTML};", **self.PLANS, **{"POST /api/subscriptions/given": {}})
        for words in ("小明", "&lt;甲&gt;", "阿尔法", "30 天", "全部UP主", "未上架", "核实支付"):
            self.assertIn(words, got["form"])
        only, = got["sent"]
        self.assertRegex(only.pop("id"), r"^[0-9a-f]{32}$")
        self.assertEqual(only, {"user_id": got["id"], "plan_id": "p2", "reason": "活动赠送"})
        self.assertIn("已开通", got["said"][-1])
        self.assertNotIn('id="usGive"', got["after"])

    def test_trying_again_after_a_lost_answer_cannot_open_it_twice(self):
        got = self.tab(self.GIVE + "data.replies['POST /api/subscriptions/given'] = null; const broken = structuredClone; globalThis.structuredClone = x => { if (x === null) throw new Error('断网'); return broken(x); };"
                       "await send('p1', '补开'); await send('p1', '补开'); globalThis.structuredClone = broken; return {ids: sent().map(x => x.id), said, form: b.find('#usList').innerHTML};", **self.PLANS)
        self.assertEqual(len(got["ids"]), 2)
        self.assertEqual(got["ids"][0], got["ids"][1])
        self.assertIn('id="usGive"', got["form"])

    def test_an_invitation_shows_its_link(self):
        got = self.tab("b.find('#usCreator').value = 'alpha'; await b.click('us', {us: 'invite'}); return {sent: calls.at(-1), shown: b.find('#usUploaders').innerHTML};",
                       **{"POST /api/accounts/invites": {**self.ok(self.call("GET")), "url": "http://testserver/account#invite=abc", "days": 7}})
        self.assertEqual(got["sent"], ["POST", "/api/accounts/invites", {"creator_id": "alpha"}])
        self.assertIn("http://testserver/account#invite=abc", got["shown"])


if __name__ == "__main__":
    unittest.main()
