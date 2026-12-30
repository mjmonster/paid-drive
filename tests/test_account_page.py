"""The real scripts of the account page, the buttons that lead there, and the portal's 「用户」 tab, run under Node."""
import json
import subprocess
import unittest

from test_accounts_admin import AdminHarness
from test_page_admin import ADMIN
from test_page_scripts import NODE, ROOT

FILES = {"render": "static/render.js", "app": "static/app.js", "subscribe": "static/subscribe.js", "account": "static/account.js", "users": "admin_static/users.js"}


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
    OPEN = "location.pathname = '/c/alpha-collection'; b.serve({'GET /api/bootstrap': data.page, 'POST /api/stats/event': {}, ...(data.more || {})}); await b.load(data.files.render, data.files.subscribe, data.files.app);"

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

    def edit_words(self, **words):
        self.ok(self.call("PUT", "/words", {**self.ok(self.call("GET"))["words"], **words}))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class AccountPageTests(AdminHarness):
    def page(self, script, phone=None, hash="", search="", **replies):
        phone = phone or self.phone()
        return run("Object.assign(location, {pathname: '/account', hash: data.hash, search: data.search}); b.serve({'GET /api/account': data.account, ...data.replies}); await b.load(data.files.render, data.files.account);"
                   "const shown = () => b.find('#account').innerHTML; const sent = path => b.calls.filter(c => c.key === path).map(c => c.body);" + script,
                   account=phone.state(), hash=hash, search=search, replies=replies)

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

    def test_an_invitation_shows_its_link(self):
        got = self.tab("b.find('#usCreator').value = 'alpha'; await b.click('us', {us: 'invite'}); return {sent: calls.at(-1), shown: b.find('#usUploaders').innerHTML};",
                       **{"POST /api/accounts/invites": {**self.ok(self.call("GET")), "url": "http://testserver/account#invite=abc", "days": 7}})
        self.assertEqual(got["sent"], ["POST", "/api/accounts/invites", {"creator_id": "alpha"}])
        self.assertIn("http://testserver/account#invite=abc", got["shown"])


if __name__ == "__main__":
    unittest.main()
