"""What the new app's own script tells the statistics, its ways back, and its three buttons. Run in Node."""
import json
from pathlib import Path
import re
import unittest

from test_page_scripts import NODE, run
from test_social_scripts import HER, WORDS, post, run as view

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app/static"
HER_PAGE = {**HER, "signature": "", "background": None, "chat": None, "tags": [], "pictures": [], "locked": 0, "plan": None, "bought": False, "wechat": None, "mine": False}


def told(path, script="", search="", referrer=""):
    """Every report the page sends after it opened at ``path`` and ``script`` ran."""
    return run("""
      let clock = 1e12; const everySecond = [];
      Date.now = () => clock;
      globalThis.setInterval = (fn, ms) => { if (ms === 1000) everySecond.push(fn); return 1; };
      const pass = n => { for (let i = 0; i < n; i += 1) { clock += 1000; everySecond.forEach(fn => fn()); } };
      globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} };
      const settle = b.settle, go = async path => { location.pathname = path; for (const fn of listeners.popstate) fn(); await settle(); };
      Object.assign(location, {pathname: data.path, search: data.search, host: 'shop.example'});
      document.referrer = data.referrer;
      b.find('#tabs').children = []; b.find('#sTrack').parentElement = {clientWidth: 366};
      b.serve({'GET /api/social': {csrf_token: 'c', words: data.words, demo: true}, 'GET /api/social/posts': {posts: [], next: null}, 'GET /api/social/posts/peach/p1': data.post,
        'GET /api/social/uploaders': {subscribed: [], more: []}, 'GET /api/social/uploaders/peach': data.her, 'GET /api/social/me': {user: null, subscriptions: [], pages: []},
        'GET /api/subscriptions': {plans: []}, 'POST /api/social/seen': {}, 'POST /api/social/stay': {}});
      await b.load(...['render', 'subscribe', 'visits', 'social_view', 'social'].map(name => `${data.dir}/${name}.js`));
      """ + script + """
      await settle();
      return b.calls.filter(c => /social\\/(seen|stay)/.test(c.key)).map(c => Object.fromEntries(Object.entries(c.body).filter(([, value]) => value !== null)));
    """, path=path, search=search, referrer=referrer, words=WORDS, post=post(), her=HER_PAGE, dir=str(STATIC))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ReportTests(unittest.TestCase):
    def test_every_page_of_the_app_is_reported_with_whose_it_is(self):
        self.assertEqual(told("/"), [{"step": "posts"}])
        self.assertEqual(told("/chat"), [{"step": "chat"}])
        self.assertEqual(told("/me"), [{"step": "me"}])
        self.assertEqual(told("/u/peach"), [{"step": "uploader", "slug": "peach"}])
        self.assertEqual(told("/p/peach/p1"), [{"step": "post", "slug": "peach", "post": "p1"}])

    def test_closing_a_post_is_not_another_visit_to_the_feed(self):
        self.assertEqual([r["step"] for r in told("/", "await go('/p/peach/p1'); await go('/'); await go('/chat'); await go('/');")], ["posts", "post", "chat", "posts"])

    def test_the_channel_and_the_linking_site_are_told(self):
        self.assertEqual(told("/", search="?src=douyin", referrer="https://www.baidu.com/s?wd=private"), [{"step": "posts", "src": "douyin", "referrer": "www.baidu.com"}])

    def test_looking_at_the_plans_says_which_post_led_there(self):
        self.assertIn({"step": "plans", "slug": "peach", "post": "p1"}, told("/p/peach/p1", "await b.click('do', {do: 'plans', slug: 'peach'});"))

    def test_time_goes_to_the_page_it_was_spent_on(self):
        reports = told("/", "pass(7); await go('/u/peach'); pass(4); document.visibilityState = 'hidden'; await b.fire(document, 'visibilitychange');")
        self.assertEqual([r for r in reports if "seconds" in r], [{"seconds": 7}, {"slug": "peach", "seconds": 4}])


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class WayBackTests(unittest.TestCase):
    def test_every_page_but_the_main_three_has_a_back_button_the_admin_can_name(self):
        back = f'aria-label="{WORDS["back"]}"'
        shown = view("return [V.viewer(data.post), V.uploader(data.her), V.uploaders({subscribed: [], more: []}), V.guest([])];", post=post(), her=HER_PAGE)
        self.assertEqual([back in page for page in shown], [True, True, False, False])


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class ButtonsTests(unittest.TestCase):
    def test_the_buttons_stay_and_only_change_so_that_they_can_move(self):
        html, widths = run("""
          const tab = name => { const label = {scrollWidth: 30, style: {}}, classes = new Set(); return {dataset: {tab: name}, lastElementChild: label, label, classes, setAttribute() {}, removeAttribute() {}, classList: {toggle: (c, on) => on ? classes.add(c) : classes.delete(c)}}; };
          b.find('#tabs').children = ['posts', 'chat', 'me'].map(tab); b.find('#tabs').innerHTML = 'kept';
          globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} };
          location.pathname = '/chat';
          b.serve({'GET /api/social': {csrf_token: 'c', words: data.words, demo: true}, 'GET /api/social/uploaders': {subscribed: [], more: []}});
          await b.load(...['render', 'subscribe', 'visits', 'social_view', 'social'].map(name => `${data.dir}/${name}.js`));
          return [b.find('#tabs').innerHTML, b.find('#tabs').children.map(t => [t.classes.has('is-on'), t.label.style.width])];
        """, words=WORDS, dir=str(STATIC))
        self.assertEqual(html, "kept")
        self.assertEqual(widths, [[False, "0px"], [True, "30px"], [False, "0px"]])


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class UnreadTests(unittest.TestCase):
    def test_the_number_is_shown_up_to_99(self):
        self.assertEqual(view("return [0, 1, 99, 100, 2500].map(V.unread);"), ["", "1", "99", "99+", "99+"])

    def test_only_the_chat_button_carries_it(self):
        self.assertEqual(view("return V.nav();").split("s-unread")[0].count('data-tab="chat"'), 1)
        self.assertEqual(view("return V.nav();").count("s-unread"), 1)

    def test_the_button_shows_and_says_what_the_server_counted(self):
        for count, shown in ((0, ["", True, "聊天"]), (128, ["99+", False, "聊天，128 条未读消息"])):
            with self.subTest(count=count):
                self.assertEqual(run("""
                  globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} };
                  let said = ''; b.find('#sChatTab').setAttribute = (name, value) => { said = value; };
                  location.pathname = '/chat';
                  b.serve({'GET /api/social': {csrf_token: 'c', words: data.words, demo: true, unread: data.count}, 'GET /api/social/uploaders': {subscribed: [], more: []}});
                  await b.load(...['render', 'subscribe', 'visits', 'social_view', 'social'].map(name => `${data.dir}/${name}.js`));
                  return [b.find('#sUnread').textContent, b.find('#sUnread').hidden, said];
                """, words=WORDS, count=count, dir=str(STATIC)), shown)


class OutsideStatisticsTests(unittest.TestCase):
    def test_the_new_front_page_keeps_the_outside_statistics_of_the_old_one(self):
        old, new = ((STATIC / name).read_text("utf-8") for name in ("index.html", "social.html"))
        found = re.findall(r'<script charset.*?</script>\n<script>.*?</script>', old)
        self.assertEqual(len(found), 1)
        self.assertIn(found[0], new)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class WayBackTests(unittest.TestCase):
    """The page's own back button beside the phone's, over a history that works like a browser's."""
    def walk(self, script, path="/chat", state=None):
        return run("""
          const stack = [{path: '/elsewhere', state: null}, {path: data.path, state: data.state}]; let at = 1;
          const show = () => { location.pathname = stack[at].path; history.state = stack[at].state; };
          Object.assign(history, {
            pushState(state, _, path) { stack.splice(at + 1, 99, {path, state}); at += 1; show(); },
            replaceState(state, _, path) { stack[at] = {path, state}; show(); },
            back() { move(-1); }});
          const move = by => { at = Math.max(0, Math.min(stack.length - 1, at + by)); show(); if (at) for (const fn of listeners.popstate) fn({state: history.state}); };
          globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} };
          b.find('#tabs').children = []; b.find('#sTrack').parentElement = {clientWidth: 366}; location.host = 'shop.example'; document.referrer = ''; show();
          b.serve({'GET /api/social': {csrf_token: 'c', words: data.words, demo: true}, 'GET /api/social/posts': {posts: [], next: null}, 'GET /api/social/uploaders': {subscribed: [], more: []},
            'GET /api/social/uploaders/peach': data.her, 'GET /api/social/me': {user: null, subscriptions: [], pages: []}, 'POST /api/social/seen': {}, 'POST /api/social/stay': {}});
          await b.load(...['render', 'subscribe', 'visits', 'social_view', 'social'].map(name => `${data.dir}/${name}.js`));
          const tap = async path => { const link = {href: 'http://t' + path}; await b.fire(document, 'click', {target: {closest: s => s === 'a[data-go]' ? link : null, id: ''}}); };
          const phone = async by => { move(by); await b.settle(); }, back = () => b.click('do', {do: 'back'});
          """ + script + " return location.pathname;", path=path, state=state, words=WORDS, her=HER_PAGE, dir=str(STATIC))

    def test_it_goes_back_to_the_page_before(self):
        self.assertEqual(self.walk("await tap('/me'); await tap('/u/peach'); await back();"), "/me")

    def test_who_came_by_a_link_gets_the_list(self):
        self.assertEqual(self.walk("await back();", path="/u/peach"), "/chat")

    def test_after_the_phones_own_back_button_it_does_not_leave_the_site(self):
        self.assertEqual(self.walk("await tap('/me'); await phone(-1); await back();", path="/u/peach"), "/chat")

    def test_after_going_forward_again_it_knows_the_way(self):
        self.assertEqual(self.walk("await tap('/me'); await tap('/u/peach'); await phone(-1); await phone(1); await back();"), "/me")

    def test_it_still_knows_after_the_page_was_loaded_anew(self):
        self.assertEqual(self.walk("await tap('/u/peach'); await phone(-1); await phone(1); await back();", path="/chat"), "/chat")
        self.assertEqual(self.walk("await back();", path="/u/peach", state={"inside": 1}), "/elsewhere")   # the page before, whatever it is here
