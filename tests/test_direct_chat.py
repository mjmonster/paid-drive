"""The chat with a person: who may open it, that a message is saved once and seen by nobody else, and its window."""
from pathlib import Path
import unittest
import uuid

from test_page_admin import ADMIN
from test_page_scripts import NODE, run
from test_social_scripts import HER, WORDS, run as view
from test_social_uploaders import UploaderHarness


class ChatHarness(UploaderHarness):
    def setUp(self):
        super().setUp()
        self.stage("on")

    def desk(self, method, path="", body=None):
        """The portal's 「真人聊天」 tab."""
        return self.client.request(method, ADMIN + "/api/direct" + path, json=body, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})

    def chat_plan(self, **changes) -> str:
        """A plan with 「真人聊天」, by itself."""
        return self.plan(**{"name": "真人聊天", "creator_id": None, "days": 3660, "features": ["person"], **changes})

    def give(self, name, plan):
        user = self.rows("SELECT id FROM users WHERE username=?", (name,))[0]["id"]
        self.ok(self.admin("POST", "/given", {"id": uuid.uuid4().hex, "user_id": user, "plan_id": plan, "reason": "test"}))

    def joined(self, name="小糖", agreed=True, plan=True):
        """A test account; ``plan``: with one that includes the chat, for every uploader and for years."""
        phone = self.phone()
        self.ok(phone.register(name))
        self.ok(self.desk("POST", "/testers", {"username": name}))
        if plan:
            self.give(name, self.chat_plan(on=False))
        if agreed:
            self.ok(self.agree(phone))
        return phone

    def agree(self, phone, version=None):
        return self.say(phone, "/agree", {"version": version or self.ok(self.desk("GET"))["terms"]["id"]})

    def say(self, phone, path, body):
        return phone.web.post("/api/direct" + path, json=body, headers={"X-CSRF-Token": phone.state()["csrf_token"], "Origin": self.settings.app_url})

    def begin_test(self):
        """The test runs, and both uploaders take part: each has someone who answers."""
        self.ok(self.phone().register("helper"))
        self.execute("INSERT INTO uploader_pages(user_id,creator_id,created_at) SELECT users.id,creators.id,1 FROM users,creators WHERE username='helper'")
        for creator in ("alpha", "beta"):
            self.ok(self.desk("PUT", f"/uploaders/{creator}", {"on": True}))
        self.ok(self.desk("PUT", "/stage", {"stage": "test"}))

    def window(self, phone, slug="alpha-collection", **params):
        return phone.web.get("/api/direct/to/" + slug, params=params)

    def write(self, phone, text="在吗", key=None, slug="alpha-collection"):
        return phone.web.post("/api/direct/to/" + slug, json={"client_id": key or uuid.uuid4().hex, "text": text},
                              headers={"X-CSRF-Token": phone.state()["csrf_token"], "Origin": self.settings.app_url})


class WhoMayChatTests(ChatHarness):
    def test_it_is_closed_until_the_admin_starts_a_test_and_closes_again(self):
        phone = self.joined()
        self.assertEqual(self.window(phone).status_code, 403)
        self.begin_test()
        self.assertEqual(self.window(phone).status_code, 200)
        self.ok(self.desk("PUT", "/stage", {"stage": "off"}))
        self.assertEqual((self.window(phone).status_code, self.write(phone).status_code), (403, 403))

    def test_only_named_test_accounts_get_in(self):
        self.begin_test()
        phone, other = self.joined(), self.phone()
        self.ok(other.register("路人"))
        self.assertEqual([self.window(p).status_code for p in (phone, other, self.phone())], [200, 403, 401])
        self.assertEqual([self.write(p).status_code for p in (other, self.phone())], [403, 401])
        listed, = self.ok(self.desk("GET"))["testers"]
        self.assertEqual(listed["username"], "小糖")
        self.ok(self.desk("DELETE", "/testers/" + listed["user_id"]))
        self.assertEqual(self.window(phone).status_code, 403)

    def test_it_cannot_be_opened_for_everyone_yet(self):
        self.assertEqual(self.desk("PUT", "/stage", {"stage": "on"}).status_code, 422)

    def test_a_name_without_an_account_is_refused(self):
        self.assertEqual(self.desk("POST", "/testers", {"username": "没有这个人"}).status_code, 404)

    def test_nobody_chats_as_a_fan_with_a_page_they_look_after(self):
        self.begin_test()
        her = self.invited("alpha", "taotao")
        self.ok(self.desk("POST", "/testers", {"username": "taotao"}))
        self.give("taotao", self.chat_plan(on=False))
        self.assertEqual((self.window(her).status_code, self.window(her, "beta-collection").status_code), (403, 200))

    def test_an_uploader_who_is_not_shown_is_not_found(self):
        self.begin_test()
        self.assertEqual(self.window(self.joined(), "nobody").status_code, 404)


class RenamedTests(ChatHarness):
    def test_the_chat_opens_under_her_old_address(self):
        self.begin_test()
        fan = self.joined()
        self.ok(self.write(fan, "以前的"))
        self.execute("UPDATE creators SET slug='taotao' WHERE id='alpha'")
        self.execute("INSERT INTO creator_slugs(slug,creator_id) VALUES('taotao','alpha')")
        self.ok(self.write(fan, "现在的"))                          # an open window still has the old address
        for slug in ("alpha-collection", "taotao"):
            shown = self.ok(self.window(fan, slug))
            self.assertEqual((shown["other"]["slug"], [m["text"] for m in shown["messages"]]), ("taotao", ["以前的", "现在的"]))


class MessageTests(ChatHarness):
    def setUp(self):
        super().setUp()
        self.begin_test()

    def texts(self, phone, **where):
        return [m["text"] for m in self.ok(self.window(phone, **where))["messages"]]

    def test_what_someone_wrote_is_there_again_on_another_phone(self):
        phone = self.joined()
        self.assertEqual(self.texts(phone), [])
        sent = self.ok(self.write(phone, "  在吗？\n今天忙不忙  "))
        self.assertEqual((sent["text"], sent["mine"]), ("在吗？\n今天忙不忙", True))
        other = self.phone()
        self.ok(other.login("小糖"))
        self.assertEqual(self.ok(self.window(other))["messages"], [sent])

    def test_the_same_message_sent_twice_is_saved_once(self):
        phone, key = self.joined(), uuid.uuid4().hex
        first, again = (self.ok(self.write(phone, key=key)) for _ in range(2))
        self.assertEqual(first, again)
        self.assertEqual(len(self.texts(phone)), 1)
        self.ok(self.write(phone))   # the same words on purpose are another message
        self.assertEqual(len(self.texts(phone)), 2)

    def test_nobody_sees_or_touches_someone_elses_conversation(self):
        one, two, key = self.joined("one"), self.joined("two"), uuid.uuid4().hex
        first = self.ok(self.write(one, "只给你看", key=key))
        self.assertEqual(self.texts(two), [])
        second = self.ok(self.write(two, "我的", key=key))   # even with the same id from the phone
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual((self.texts(one), self.texts(two)), (["只给你看"], ["我的"]))

    def test_each_uploader_has_a_conversation_of_her_own(self):
        phone = self.joined()
        self.ok(self.write(phone, "给甲"))
        self.ok(self.write(phone, "给乙", slug="beta-collection"))
        self.assertEqual((self.texts(phone), self.texts(phone, slug="beta-collection")), (["给甲"], ["给乙"]))

    def test_opening_the_window_writes_nothing(self):
        phone = self.joined()
        self.ok(self.window(phone))
        self.assertEqual(self.rows("SELECT * FROM direct_conversations"), [])

    def test_empty_and_too_long_messages_are_refused(self):
        phone = self.joined()
        self.assertEqual([self.write(phone, text).status_code for text in ("", " \n ", "字" * 501, "字" * 500)], [422, 422, 422, 200])

    def test_what_was_typed_stays_as_it_was_but_invisible_signs_do_not(self):
        phone = self.joined()
        for typed, kept in (("你好\u3000呀 👨\u200d👩\u200d👧 ❤\ufe0f", None), ("<b>粗</b> & 'x'", None), ("a\r\nb", "a\nb"), ("a\x00b\u202ec", "abc")):
            with self.subTest(typed=typed):
                self.assertEqual(self.ok(self.write(phone, typed))["text"], kept or typed)
        self.assertEqual(self.write(phone, "\u200b\u200b").status_code, 422)

    def test_an_id_that_is_not_one_is_refused(self):
        phone = self.joined()
        self.assertEqual(self.write(phone, key="1").status_code, 422)

    def test_the_latest_messages_come_first_and_older_ones_when_asked(self):
        phone = self.joined()
        self.ok(self.desk("PUT", "/limits", {"longest": 500, "a_minute": 60, "a_day": 1000}))
        for n in range(53):
            self.ok(self.write(phone, str(n)))
        latest = self.ok(self.window(phone))
        self.assertEqual(([m["text"] for m in latest["messages"]], latest["more"]), ([str(n) for n in range(3, 53)], True))
        older = self.ok(self.window(phone, before=latest["messages"][0]["id"]))
        self.assertEqual(([m["text"] for m in older["messages"]], older["more"]), (["0", "1", "2"], False))

    def test_the_window_says_who_she_is_and_who_they_are_but_no_numbers_of_the_site(self):
        phone = self.joined()
        shown = self.ok(self.window(phone))
        self.assertEqual((shown["other"]["slug"], shown["me"]["username"], shown["longest"]), ("alpha-collection", "小糖", 500))
        self.assertEqual(set(shown), {"other", "me", "longest", "messages", "more", "revision", "read_to"})


class LimitTests(ChatHarness):
    def setUp(self):
        super().setUp()
        self.begin_test()

    def limits(self, **changes):
        return self.desk("PUT", "/limits", {"longest": 500, "a_minute": 10, "a_day": 30, **changes})

    def test_so_many_a_day_to_each_uploader_and_a_retry_counts_once(self):
        self.ok(self.limits(a_day=2))
        phone, key = self.joined(), uuid.uuid4().hex
        self.ok(self.write(phone, key=key))
        self.ok(self.write(phone, key=key))
        last = uuid.uuid4().hex
        self.ok(self.write(phone, key=last))
        self.assertEqual(self.write(phone).status_code, 429)
        self.ok(self.write(phone, key=last))   # it was saved: asking again is no new message
        self.ok(self.write(phone, slug="beta-collection"))
        self.days = 1
        self.ok(self.write(phone))

    def test_so_many_a_minute_to_all_together(self):
        self.ok(self.limits(a_minute=2))
        phone = self.joined()
        self.ok(self.write(phone))
        self.ok(self.write(phone, slug="beta-collection"))
        self.assertEqual(self.write(phone).status_code, 429)
        self.days = 61 / 86400
        self.ok(self.write(phone))

    def test_limits_that_make_no_sense_are_refused_and_the_switch_stays(self):
        self.assertEqual(self.limits(a_day=0).status_code, 422)
        self.ok(self.limits(longest=5))
        shown = self.ok(self.desk("GET"))
        self.assertEqual((shown["stage"], shown["limits"]["longest"]), ("test", 5))
        self.assertEqual(self.write(self.joined(), "六个字六个字").status_code, 422)


class InboxHarness(ChatHarness):
    def setUp(self):
        super().setUp()
        self.begin_test()

    def inbox(self, phone, **where):
        return phone.web.get("/api/direct/inbox", params=where)

    def rows_of(self, phone):
        return self.ok(self.inbox(phone))["conversations"]

    def desk_window(self, phone, conversation, **where):
        return phone.web.get(f"/api/direct/{conversation}/messages", params=where)

    def answer(self, phone, conversation, text="在的", key=None):
        return phone.web.post(f"/api/direct/{conversation}/messages", json={"client_id": key or uuid.uuid4().hex, "text": text},
                              headers={"X-CSRF-Token": phone.state()["csrf_token"], "Origin": self.settings.app_url})


class AnsweringTests(InboxHarness):
    def test_a_fan_and_an_uploader_talk_to_each_other(self):
        fan, her = self.joined(), self.invited()
        self.ok(self.write(fan, "在吗"))
        row, = self.rows_of(her)
        self.ok(self.answer(her, row["id"], "在的呀"))
        self.ok(self.write(fan, "太好了"))
        seen = [[(m["text"], m["mine"]) for m in self.ok(window)["messages"]] for window in (self.window(fan), self.desk_window(her, row["id"]))]
        self.assertEqual(seen[0], [("在吗", True), ("在的呀", False), ("太好了", True)])
        self.assertEqual(seen[1], [("在吗", False), ("在的呀", True), ("太好了", False)])

    def test_her_window_names_the_fan_by_nickname_only_and_says_how_long_they_subscribe(self):
        fan, her = self.joined("login_name", plan=False), self.invited()
        self.give("login_name", self.chat_plan(days=30, on=False))
        self.ok(self.subscribe(fan, self.plan(days=90)))      # without the chat: says nothing about it
        self.ok(self.write(fan))
        conversation = self.rows_of(her)[0]["id"]
        shown = self.desk_window(her, conversation)
        self.assertEqual(self.ok(shown)["other"]["days_left"], 30)
        self.assertEqual(self.ok(shown)["me"]["slug"], "alpha-collection")
        for answer in (shown, self.inbox(her)):
            self.assertNotIn("login_name", answer.text)
        self.days = 31
        self.ok(her.login("taotao"))
        self.assertIsNone(self.ok(self.desk_window(her, conversation))["other"]["days_left"])

    def test_only_who_looks_after_the_page_reads_and_answers(self):
        fan, her, other_page = self.joined(), self.invited(), self.invited("beta", "beibei")
        self.ok(self.write(fan, "只给你看"))
        conversation = self.rows_of(her)[0]["id"]
        self.assertEqual(self.rows_of(other_page), [])
        for who, status in ((other_page, 404), (fan, 404), (self.phone(), 401)):
            self.assertEqual((self.desk_window(who, conversation).status_code, self.answer(who, conversation).status_code), (status, status))
        self.assertEqual((self.inbox(fan).status_code, self.inbox(self.phone()).status_code), (403, 401))

    def test_an_uploader_who_is_removed_loses_the_inbox_at_once_and_the_next_one_goes_on(self):
        fan, her = self.joined(), self.invited()
        self.ok(self.write(fan, "在吗"))
        conversation = self.rows_of(her)[0]["id"]
        self.ok(self.answer(her, conversation, "在的"))
        self.execute("DELETE FROM uploader_pages")
        self.assertEqual((self.inbox(her).status_code, self.desk_window(her, conversation).status_code), (403, 404))
        new = self.invited(name="xinren")
        self.assertEqual([(m["text"], m["mine"]) for m in self.ok(self.desk_window(new, conversation))["messages"]], [("在吗", False), ("在的", True)])

    def test_who_typed_an_answer_is_kept_but_not_told_to_the_fan(self):
        fan, her = self.joined(), self.invited()
        self.ok(self.write(fan))
        self.ok(self.answer(her, self.rows_of(her)[0]["id"]))
        who, = self.rows("SELECT u.username FROM direct_messages m JOIN users u ON u.id=m.author_id WHERE side='uploader'")
        self.assertEqual(who["username"], "taotao")
        self.assertNotIn("taotao", self.window(fan).text)

    def test_an_answer_sent_twice_is_saved_once_and_she_has_no_daily_limit(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 5, "a_minute": 1, "a_day": 1}))
        fan, her, key = self.joined(), self.invited(), uuid.uuid4().hex
        self.ok(self.write(fan))
        conversation = self.rows_of(her)[0]["id"]
        first, again = (self.ok(self.answer(her, conversation, key=key)) for _ in range(2))
        self.assertEqual(first, again)
        self.ok(self.answer(her, conversation, "第二条"))
        self.assertEqual(self.answer(her, conversation, "这条实在太长").status_code, 422)
        self.assertEqual(len(self.ok(self.desk_window(her, conversation))["messages"]), 3)

    def test_it_closes_with_the_test(self):
        fan, her = self.joined(), self.invited()
        self.ok(self.write(fan))
        conversation = self.rows_of(her)[0]["id"]
        self.ok(self.desk("PUT", "/stage", {"stage": "off"}))
        self.assertEqual((self.inbox(her).status_code, self.desk_window(her, conversation).status_code, self.answer(her, conversation).status_code), (403, 404, 404))


class NewsTests(InboxHarness):
    """"Anything after message 501?", asked every few seconds by both sides."""
    def setUp(self):
        super().setUp()
        self.fan, self.her = self.joined(), self.invited()
        self.first = self.ok(self.write(self.fan, "一"))["id"]
        self.conversation = self.rows_of(self.her)[0]["id"]

    def news(self, after, side="fan"):
        return self.ok(self.window(self.fan, after=after) if side == "fan" else self.desk_window(self.her, self.conversation, after=after))

    def test_only_what_came_after_the_bookmark_is_told_to_both_sides(self):
        self.assertEqual(self.news(self.first)["messages"], [])
        self.ok(self.answer(self.her, self.conversation, "二"))
        self.ok(self.write(self.fan, "三"))
        self.assertEqual([(m["text"], m["mine"]) for m in self.news(self.first)["messages"]], [("二", False), ("三", True)])
        self.assertEqual([(m["text"], m["mine"]) for m in self.news(self.first, "uploader")["messages"]], [("二", True), ("三", False)])
        self.assertEqual(len(self.news(0)["messages"]), 3)

    def test_the_answer_is_small(self):
        self.assertEqual(set(self.news(self.first)), {"messages", "more", "revision"})

    def test_after_a_long_absence_nothing_is_skipped(self):
        from app import direct_messages
        from unittest.mock import patch
        for text in "二三四":
            self.ok(self.answer(self.her, self.conversation, text))
        with patch.object(direct_messages, "PAGE_SIZE", 2):
            part = self.news(self.first)
            rest = self.news(part["messages"][-1]["id"])
        self.assertEqual(([m["text"] for m in part["messages"]], part["more"]), (["二", "三"], True))
        self.assertEqual(([m["text"] for m in rest["messages"]], rest["more"]), (["四"], False))

    def test_a_removed_message_is_gone_and_the_revision_tells_open_windows(self):
        self.assertEqual(self.news(self.first)["revision"], self.ok(self.window(self.fan))["revision"])
        from app import direct_messages
        with self.app.state.db.transaction() as con:
            direct_messages.remove(con, self.first, "owner")
        self.assertEqual(self.ok(self.window(self.fan))["messages"], [])
        for side in ("fan", "uploader"):
            self.assertEqual(self.news(self.first, side)["revision"], 1)

    def test_asking_never_writes(self):
        from unittest.mock import patch
        self.news(self.first)   # the session of this browser is fresh now
        with patch.object(type(self.app.state.db), "transaction", side_effect=AssertionError("wrote")):
            self.news(self.first)
            self.news(self.first, "uploader")
            self.rows_of(self.her)

    def test_someone_who_asks_far_too_often_is_slowed_down_and_others_are_not(self):
        from unittest.mock import patch
        self.stack.enter_context(patch("app.meter.time.monotonic", return_value=1000.0))   # all within one minute
        answers = [self.window(self.fan, after=self.first).status_code for _ in range(130)]
        self.assertEqual((answers[0], answers[-1]), (200, 429))
        self.ok(self.desk_window(self.her, self.conversation, after=self.first))
        self.ok(self.write(self.fan, "还能写"))


class UnreadTests(InboxHarness):
    def setUp(self):
        super().setUp()
        self.fan, self.her = self.joined(plan=False), self.invited()
        self.give("小糖", self.chat_plan(creator_id="alpha", days=30, on=False))
        self.ok(self.write(self.fan, "在吗"))
        self.conversation = self.rows_of(self.her)[0]["id"]

    def says(self, *texts):
        return [self.ok(self.answer(self.her, self.conversation, text))["id"] for text in texts]

    def has_read(self, phone, to, path="to/alpha-collection"):
        return phone.web.post(f"/api/direct/{path}/read", json={"to": to}, headers={"X-CSRF-Token": phone.state()["csrf_token"], "Origin": self.settings.app_url})

    def count(self, phone=None):
        """The red number, which every place has to agree on."""
        web = (phone or self.fan).web
        asked = self.ok(web.get("/api/direct/unread"))
        rows = self.ok(web.get("/api/social/uploaders"))
        totals = {asked["unread"], self.ok(web.get("/api/social"))["unread"], sum(u["unread"] for group in rows.values() for u in group), sum(t["unread"] for t in asked["by"].values())}
        self.assertEqual(len(totals), 1, totals)
        return totals.pop()

    def test_what_she_wrote_is_unread_until_it_was_seen_on_any_phone(self):
        self.assertEqual(self.count(), 0)          # one's own message is never unread
        *_, last = self.says("一", "二")
        other = self.phone()
        self.ok(other.login("小糖"))
        self.assertEqual((self.count(), self.count(other)), (2, 2))
        self.assertEqual(self.ok(self.has_read(self.fan, last))["unread"], 0)
        self.assertEqual((self.count(), self.count(other)), (0, 0))

    def test_opening_or_asking_alone_reads_nothing(self):
        self.says("一")
        self.ok(self.window(self.fan))
        self.ok(self.window(self.fan, after=0))
        self.assertEqual(self.count(), 1)

    def test_the_bookmark_only_moves_forward_and_never_past_what_is_there(self):
        first, second = self.says("一", "二")
        self.ok(self.has_read(self.fan, second))
        self.ok(self.has_read(self.fan, first))    # an old request that arrives late
        self.assertEqual(self.count(), 0)
        self.ok(self.has_read(self.fan, 10**9))
        self.assertEqual(self.ok(self.window(self.fan))["read_to"], second)
        self.says("三")
        self.assertEqual(self.count(), 1)

    def test_removed_messages_do_not_count(self):
        first, _ = self.says("一", "二")
        from app import direct_messages
        with self.app.state.db.transaction() as con:
            direct_messages.remove(con, first, "owner")
        self.assertEqual(self.count(), 1)

    def test_the_list_shows_the_last_message_and_before_it_her_signature(self):
        rows = lambda: {u["slug"]: (u["last"], u["unread"]) for group in self.ok(self.fan.web.get("/api/social/uploaders")).values() for u in group}
        self.says("晚点见")
        self.assertEqual(rows(), {"alpha-collection": ("晚点见", 1), "beta-collection": (None, 0)})

    def test_who_wrote_stays_on_top_after_the_subscription_ended_until_it_is_read(self):
        last, = self.says("还在吗")
        self.days = 31
        self.ok(self.fan.login("小糖"))
        self.assertEqual(self.slugs(self.fan.web)["subscribed"], ["alpha-collection"])
        self.ok(self.has_read(self.fan, last))
        self.assertEqual(self.slugs(self.fan.web)["subscribed"], [])

    def test_only_the_two_sides_move_their_own_bookmark(self):
        stranger = self.joined("stranger")
        desk = self.conversation
        self.assertEqual([self.has_read(who, 1, desk).status_code for who in (stranger, self.fan, self.phone())], [404, 404, 401])
        last, = self.says("一")
        self.ok(self.has_read(self.her, last, desk))
        self.assertEqual(self.count(), 1)          # her reading is not the fan's

    def test_her_inbox_counts_what_she_has_not_seen(self):
        self.ok(self.write(self.fan, "还在吗"))
        unread = lambda: self.rows_of(self.her)[0]["unread"]
        self.assertEqual(unread(), 2)
        last = self.ok(self.desk_window(self.her, self.conversation))["messages"][-1]["id"]
        self.ok(self.has_read(self.her, last, self.conversation))
        self.assertEqual(unread(), 0)
        self.assertIsNotNone(self.rows_of(self.her)[0]["waiting_since"])   # seen is not answered

    def test_who_has_no_conversation_has_nothing_to_ask_about_and_a_closed_chat_counts_nothing(self):
        other = self.phone()
        self.ok(other.register("路人"))
        state = lambda phone: {key: self.ok(phone.web.get("/api/social"))[key] for key in ("unread", "asks")}
        self.assertEqual((state(other), state(self.phone())), ({"unread": 0, "asks": False},) * 2)
        self.says("一")
        self.assertEqual(state(self.fan), {"unread": 1, "asks": True})
        self.assertEqual(self.phone().web.get("/api/direct/unread").status_code, 401)
        self.ok(self.desk("PUT", "/stage", {"stage": "off"}))
        self.assertEqual(state(self.fan), {"unread": 0, "asks": False})

    def test_reading_what_was_read_writes_nothing(self):
        last, = self.says("一")
        self.ok(self.has_read(self.fan, last))
        from unittest.mock import patch
        token = self.fan.state()["csrf_token"]
        with patch.object(type(self.app.state.db), "transaction", side_effect=AssertionError("wrote")):
            self.ok(self.fan.web.post("/api/direct/to/alpha-collection/read", json={"to": last}, headers={"X-CSRF-Token": token, "Origin": self.settings.app_url}))
            self.ok(self.fan.web.get("/api/direct/unread"))


class InboxTests(InboxHarness):
    def test_who_waits_longest_is_on_top_and_answered_ones_come_last(self):
        her, fans = self.invited(), [self.joined(name) for name in ("first", "second", "third")]
        for minute, (who, text) in enumerate(((0, "一"), (1, "二"), (2, "三"), (0, "还在吗"))):
            self.days = minute / 1440
            self.ok(self.write(fans[who], text))
        names = lambda: [row["last"] for row in self.rows_of(her)]
        self.assertEqual(names(), ["还在吗", "二", "三"])   # the first has waited since "一"
        rows = self.rows_of(her)
        self.assertLess(rows[0]["waiting_since"], rows[1]["waiting_since"])
        self.ok(self.answer(her, rows[0]["id"], "来了"))
        rows = self.rows_of(her)
        self.assertEqual([(r["last"], r["mine"]) for r in rows], [("二", False), ("三", False), ("来了", True)])
        self.assertIsNone(rows[-1]["waiting_since"])

    def test_one_account_has_one_inbox_for_all_its_pages(self):
        her, fan = self.invited(), self.joined()
        link = self.ok(self.client.post(ADMIN + "/api/accounts/invites", json={"creator_id": "beta"}, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url}))["url"].split("invite=")[1]
        self.ok(her.send("POST", "/invite/accept", {"invite": link}))
        self.ok(self.write(fan))
        self.ok(self.write(fan, slug="beta-collection"))
        self.assertEqual([r["her"]["slug"] for r in self.rows_of(her)], ["alpha-collection", "beta-collection"])

    def test_a_long_inbox_comes_in_parts(self):
        from app import direct_messages
        from unittest.mock import patch
        her = self.invited()
        for name in ("a1", "a2", "a3"):
            self.ok(self.write(self.joined(name), name))
        with patch.object(direct_messages, "PAGE_SIZE", 2):
            first, rest = self.ok(self.inbox(her)), self.ok(self.inbox(her, offset=2))
        self.assertEqual(([r["last"] for r in first["conversations"]], first["more"]), (["a1", "a2"], True))
        self.assertEqual(([r["last"] for r in rest["conversations"]], rest["more"]), (["a3"], False))

    def test_the_way_in_says_how_many_wait_and_only_uploaders_have_one(self):
        her, fan = self.invited(), self.joined()
        waiting = lambda phone: self.ok(phone.web.get("/api/social/me"))["inbox"]
        self.assertEqual((waiting(her), waiting(fan)), (0, None))
        self.ok(self.write(fan))
        self.ok(self.write(fan))
        self.assertEqual(waiting(her), 1)
        self.ok(self.answer(her, self.rows_of(her)[0]["id"]))
        self.assertEqual(waiting(her), 0)
        self.ok(self.desk("PUT", "/stage", {"stage": "off"}))
        self.assertIsNone(waiting(her))

    def test_its_pages_have_addresses_of_the_app(self):
        home = self.other_client().get("/").text
        for path in ("/inbox", "/inbox/" + "a" * 32):
            self.assertEqual(self.other_client().get(path).text, home)
        self.assertIn(r"inbox(?:\/[0-9a-f]+)?", (STATIC / "account.js").read_text("utf-8"))


class WayInTests(ChatHarness):
    def test_her_button_leads_to_the_person_only_for_who_may_chat(self):
        self.begin_test()
        phone, other = self.joined(), self.phone()
        self.ok(other.register("路人"))
        self.assertEqual([self.uploader(web=p.web)["talk"] for p in (phone, other, self.phone())], ["/chat/alpha-collection", None, None])
        self.ok(self.subscribe(phone, self.plan()))
        listed = self.ok(phone.web.get("/api/social/uploaders"))["subscribed"][0]
        self.assertEqual(listed["talk"], "/chat/alpha-collection")

    def test_the_window_has_an_address_of_the_app_and_login_leads_back_to_it(self):
        home = self.other_client().get("/").text
        self.assertEqual(self.other_client().get("/chat/alpha-collection").text, home)
        self.assertIn(r"chat(?:\/[A-Za-z0-9_-]+)?", (STATIC / "account.js").read_text("utf-8"))

    def test_opening_it_is_a_step_in_the_statistics(self):
        phone = self.phone()
        for step in ("talk_offer", "talk"):
            self.assertEqual(self.post("/api/social/seen", {"step": step, "slug": "alpha-collection"}, phone.web).status_code, 204)
        shown = {s["step"]: s["visitors"] for s in self.ok(self.client.get(ADMIN + "/api/stats"))["app"]["steps"]}
        self.assertEqual((shown["talk_offer"], shown["talk"]), (1, 1))
        self.assertRegex((STATIC.parent / "admin_static/stats.js").read_text("utf-8"), r"talk: \['")


STATIC = Path(__file__).resolve().parents[1] / "app/static"
TAO = {"name": "桃桃<b>", "slug": "peach", "avatar": None}


def said(n, text="在吗", mine=True, at=1798200000):
    return {"id": n, "mine": mine, "text": text, "at": at}


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class WindowTests(unittest.TestCase):
    """The window itself. ``answers``: what the server does with each message sent, in turn: "save", "lose" (saved, but the
    connection breaks), "hang" (nothing ever comes back) or [status, words]. ``pass(seconds)`` lets time go by."""
    OPEN = """
      globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} }; globalThis.matchMedia = () => ({matches: true});
      b.find('#sTrack').parentElement = {clientWidth: 366}; b.find('#tabs').children = [];
      const went = []; location.assign = path => went.push(path); history.replaceState = (a, c, path) => { went.push(path); location.pathname = path; };
      location.pathname = '/chat/peach';
      b.serve({'GET /api/social': {csrf_token: 'c', words: data.words, demo: true}, 'POST /api/social/seen': {}, 'POST /api/social/stay': {}, 'GET /api/social/uploaders/peach': data.page});
      let clock = 1798200000000; const timers = []; Date.now = () => clock;
      globalThis.setTimeout = (fn, ms) => { const timer = {at: clock + ms, fn}; timers.push(timer); return timer; };
      globalThis.clearTimeout = timer => { const at = timers.indexOf(timer); if (at >= 0) timers.splice(at, 1); };
      const pass = async seconds => { const end = clock + seconds * 1000;
        for (;;) { const [next] = timers.filter(x => x.at <= end).sort((one, two) => one.at - two.at); if (!next) break; clearTimeout(next); clock = next.at; next.fn(); await b.settle(); }
        clock = end; };
      const see = async state => { document.visibilityState = state; await b.fire(document, 'visibilitychange'); };
      const usual = globalThis.fetch, sent = [], saved = new Map(), asked = [], read = [], reported = [], agreed = []; let news = [], revision = 0, down = false;
      globalThis.fetch = async (path, options = {}) => {
        const reply = (status, body) => ({ok: status === 200, status, json: async () => structuredClone(body)});
        if (path.endsWith('/direct/agree')) { agreed.push(JSON.parse(options.body).version); data.talk = data.later; return reply(data.agreeing, {detail: '协议刚刚更新了'}); }
        if (!path.includes('/direct/to/')) return usual(path, options);
        if (data.closed) return reply(data.closed, {detail: 'x'});
        if (path.includes('after=')) { const after = Number(path.split('after=')[1]); asked.push([(clock - 1798200000000) / 1000, after]); if (down) throw new TypeError('network'); return reply(200, {messages: news.filter(m => m.id > after), more: false, revision}); }
        if (options.method !== 'POST') return path.includes('before=') ? reply(200, {...data.talk, messages: data.older, more: false}) : reply(200, data.talk);
        if (path.endsWith('/report')) { reported.push(JSON.parse(options.body)); return reply(200, {}); }
        if (path.endsWith('/read')) { read.push(JSON.parse(options.body).to); return down ? reply(502, {}) : reply(200, {unread: 7, by: {}}); }
        const body = JSON.parse(options.body), answer = data.answers.shift() ?? 'save';
        sent.push(body);
        if (Array.isArray(answer)) return reply(answer[0], {detail: answer[1], ...answer[2]});
        if (!saved.has(body.client_id)) saved.set(body.client_id, {id: 100 + saved.size, mine: true, text: body.text, at: 1798200000});
        if (answer === 'hang') return new Promise(() => {});
        if (answer === 'lose') throw new TypeError('network');
        if (answer.closed) data.talk = data.later;
        return reply(200, {...saved.get(body.client_id), ...(typeof answer === 'object' ? answer : {})});
      };
      await b.load(...['render', 'subscribe', 'visits', 'phone', 'social_view', 'social_poll', 'social_talk', 'social'].map(name => `${data.dir}/${name}.js`));
      const shown = () => b.find('#sSaid').innerHTML;
      const write = async text => { b.find('#sWrite').value = text; b.fire(document, 'submit', {target: {dataset: {form: 'talk'}, elements: {text: b.find('#sWrite')}}}); await b.settle(); };   // not waited for: it may be waiting itself
    """

    def open(self, script, messages=(), more=False, older=(), answers=(), closed=None, first=None, later=None, agreeing=200, plans=(), **extra):
        page = {**HER, "signature": "", "background": None, "chat": None, "talk": None, "tags": [], "pictures": [], "locked": 0, "plan": None, "bought": False, "wechat": None, "mine": False}
        who = {"other": TAO, "me": {"username": "fan", "nickname": "糖糖"}, "longest": 500}
        whole = {**who, "messages": list(messages), "more": more, "revision": 0, "read_to": 0, **extra}
        return run(self.OPEN + script, words=WORDS, dir=str(STATIC), closed=closed, page=page, older=list(older), answers=list(answers), agreeing=agreeing, plans=list(plans),
                   talk={**who, **first} if first else whole, later={**who, **later} if later else whole)

    def test_both_faces_stand_beside_what_was_said(self):
        shown = self.open("return shown();", [said(1, "在吗"), said(2, "在的<i>", mine=False)])
        self.assertLess(shown.index("在吗"), shown.index("在的&lt;i&gt;"))
        self.assertEqual((shown.count('class="s-say is-mine"'), shown.count('class="s-say"')), (1, 1))
        self.assertIn(">糖<", shown)
        self.assertIn(">桃<", shown)

    def test_an_empty_conversation_says_what_to_expect(self):
        self.assertIn(WORDS["talk_empty"], self.open("return shown();"))

    def test_a_message_appears_at_once_and_stays_once_it_is_saved(self):
        got = self.open("await write(' 晚安 '); return [shown(), sent, b.find('#sWrite').value];")
        self.assertEqual(got[0].count("晚安"), 1)
        self.assertNotIn("is-waiting", got[0])
        self.assertEqual([m["text"] for m in got[1]], ["晚安"])
        self.assertRegex(got[1][0]["client_id"], "^[0-9a-f]{32}$")
        self.assertEqual(got[2], "")

    def test_a_lost_answer_keeps_the_words_and_trying_again_does_not_double_them(self):
        got = self.open("await write('晚安'); await pass(10); const lost = shown(); await b.click('do', {do: 'talk-again', id: sent[0].client_id}); return [lost, shown(), sent, saved.size];", answers=["lose"] * 3)
        self.assertIn(WORDS["talk_failed"], got[0])
        self.assertNotIn(WORDS["talk_failed"], got[1])
        self.assertEqual(got[1].count("晚安"), 1)
        self.assertEqual(len({m["client_id"] for m in got[2]}), 1)
        self.assertEqual((len(got[2]), got[3]), (4, 1))

    def test_a_short_loss_is_mended_without_the_fan_noticing(self):
        got = self.open("await write('晚安'); const first = shown(); await pass(1); return [first, shown(), sent.length, saved.size];", answers=["lose", "save"])
        self.assertIn("is-waiting", got[0])
        self.assertNotIn(WORDS["talk_failed"], got[0])
        self.assertNotIn("is-waiting", got[1])
        self.assertEqual(got[2:], [2, 1])

    def test_an_answer_that_never_comes_does_not_hold_up_the_next_message(self):
        got = self.open("await write('一'); write('二'); await pass(60); return [shown(), sent.map(m => m.text)];", answers=["hang", "hang", "hang", "save"])
        self.assertIn(WORDS["talk_failed"], got[0])
        self.assertEqual(got[1], ["一", "一", "一", "二"])

    def test_a_refused_message_says_why_and_is_not_offered_again(self):
        shown = self.open("await write('电话'); return shown();", answers=[[422, "这条<不行>"]])
        self.assertIn("这条&lt;不行&gt;", shown)
        self.assertNotIn("talk-again", shown)

    def test_too_many_says_so_and_can_be_sent_later(self):
        shown = self.open("await write('一'); return shown();", answers=[[429, "请稍等一分钟。"]])
        self.assertIn("请稍等一分钟。", shown)
        self.assertIn("talk-again", shown)

    def test_trouble_of_the_server_is_told_like_a_lost_connection(self):
        shown = self.open("await write('一'); await pass(10); return shown();", answers=[[502, "Bad gateway"]] * 3)
        self.assertIn(WORDS["talk_failed"], shown)
        self.assertNotIn('role="alert"', shown)

    def test_messages_are_sent_one_after_the_other(self):
        self.assertEqual(self.open("write('一'); write('二'); await write('三'); return sent.map(m => m.text);"), ["一", "二", "三"])

    def test_nothing_is_sent_when_nothing_was_typed(self):
        self.assertEqual(self.open("await write('  \\n '); return sent;"), [])

    # ---- what the other side writes -----------------------------------------------------------
    def test_what_she_writes_appears_by_itself_within_three_seconds(self):
        got = self.open("await pass(3); const before = shown(); news = [data.hers]; await pass(3); return [before, shown(), asked];".replace("data.hers", "{id: 2, mine: false, text: '在的呀', at: 1798200003}"), [said(1, "在吗")])
        self.assertNotIn("在的呀", got[0])
        self.assertLess(got[1].index("在吗"), got[1].index("在的呀"))
        self.assertEqual(got[2], [[3, 1], [6, 1]])

    def test_sending_does_not_skip_what_she_wrote_just_before(self):
        """She wrote 99 and the fan's message became 100. Asking "after 100" would never bring 99."""
        got = self.open("news = [{id: 99, mine: false, text: '先到的', at: 1798200000}, {id: 100, mine: true, text: '后到的', at: 1798200000}]; await write('后到的'); await pass(3); return [shown(), asked];", [said(1)])
        self.assertEqual(got[1][0][1], 1)
        self.assertLess(got[0].index("先到的"), got[0].index("后到的"))
        self.assertEqual(got[0].count("后到的"), 1)

    def test_it_asks_less_when_nothing_happens_and_more_when_someone_types(self):
        got = self.open("await pass(200); const quiet = asked.map(a => a[0]); asked.length = 0; await b.fire(document, 'input', {target: {id: 'sWrite'}}); await pass(7); return [quiet, asked.map(a => a[0])];")
        self.assertEqual(got[0][:3], [3, 6, 9])
        self.assertLessEqual(len([at for at in got[0] if at > 75]), 9)     # every 15 seconds
        self.assertEqual(got[1], [200, 203, 206])

    def test_a_hidden_page_does_not_ask_and_asks_at_once_when_it_is_back(self):
        got = self.open("await see('hidden'); await pass(100); const hidden = asked.length; await see('visible'); return [hidden, asked.length];")
        self.assertEqual(got, [0, 1])

    def test_a_lost_connection_is_asked_about_less_and_mends_itself(self):
        got = self.open("down = true; await pass(60); const tries = asked.length; down = false; news = [{id: 2, mine: false, text: '回来了', at: 1798200000}]; await pass(30); return [tries, shown()];", [said(1)])
        self.assertLess(got[0], 8)
        self.assertIn("回来了", got[1])

    def test_a_message_that_gets_through_ends_the_waiting_after_a_bad_connection(self):
        got = self.open("down = true; await pass(25); down = false; news = [{id: 2, mine: false, text: '刚写的', at: 1798200000}]; await write('我回来了'); return shown();", [said(1)])
        self.assertIn("刚写的", got)

    def test_leaving_the_window_ends_the_asking(self):
        self.assertEqual(self.open("location.pathname = '/u/peach'; for (const fn of listeners.popstate) await fn(); await b.settle(); await pass(60); return asked.length;"), 0)

    def test_an_open_window_leads_away_when_the_chat_is_closed_or_the_login_ends(self):
        for status, place in ((403, "/u/peach"), (401, "/account?next=%2Fchat%2Fpeach")):
            with self.subTest(status=status):
                self.assertEqual(self.open(f"data.closed = {status}; await pass(4); return went;"), [place])

    def test_a_removed_message_disappears_from_an_open_window(self):
        got = self.open("const before = shown(); data.talk.messages = []; data.talk.revision = revision = 1; await pass(3); return [before, shown()];", [said(1, "删掉的")])
        self.assertIn("删掉的", got[0])
        self.assertNotIn("删掉的", got[1])

    def test_who_reads_older_messages_is_not_pulled_down_but_told(self):
        script = "const box = b.find('#sSaid'); Object.assign(box, {scrollHeight: 1000, clientHeight: 300, scrollTop: %d}); news = [{id: 2, mine: false, text: '新', at: 1798200000}]; await pass(3); return [box.scrollTop, b.find('#sNew').hidden];"
        self.assertEqual(self.open(script % 100, [said(1)]), [100, False])
        self.assertEqual(self.open(script % 690, [said(1)]), [1000, True])

    # ---- the notice, help and reports ------------------------------------------------------------
    NOTICE = {"notice": {"id": "v1", "title": "仅限<18>", "text": "谁回复", "enter": "同意18", "leave": "未满18", "link": "协议", "agreement": "一<b>、\n二"}}

    def test_the_notice_stands_in_place_of_the_chat_until_it_is_agreed_to(self):
        got = self.open("const first = b.find('#talk').innerHTML; await b.click('do', {do: 'talk-agreement'}); const words = b.find('#window').innerHTML; await pass(60); const quiet = asked.length; await b.click('do', {do: 'talk-agree'}); return [first, words, quiet, agreed, b.find('#talk').innerHTML, shown()];", [said(1, "旧消息")], first=self.NOTICE)
        for words in ("仅限&lt;18&gt;", "谁回复", "同意18", "未满18"):
            self.assertIn(words, got[0])
        self.assertNotIn("sWrite", got[0])
        self.assertIn("一&lt;b&gt;", got[1])
        self.assertEqual(got[2:4], [0, ["v1"]])
        self.assertIn("sWrite", got[4])
        self.assertIn("旧消息", got[5])

    def test_words_that_changed_meanwhile_are_shown_again(self):
        new = {"notice": {**self.NOTICE["notice"], "id": "v2", "title": "新的标题"}}
        shown = self.open("await b.click('do', {do: 'talk-agree'}); return b.find('#talk').innerHTML;", first=self.NOTICE, later=new, agreeing=409)
        self.assertIn("新的标题", shown)

    def test_who_is_too_young_goes_back_and_is_not_asked_again_on_this_visit(self):
        got = self.open("await b.click('do', {do: 'talk-leave'}); const first = [...went]; location.pathname = '/chat/peach'; for (const fn of listeners.popstate) await fn(); await b.settle(); return [first, went, agreed];", first=self.NOTICE)
        self.assertEqual(got, [["/u/peach"], ["/u/peach", "/u/peach"], []])

    PLANS = [{"id": "p1", "name": "只看图", "creator_id": "x", "features": ["posts"], "price_cents": 1990, "original_cents": None, "days": 30, "badge": "", "note": "", "includes": ["付费动态"]},
             {"id": "p2", "name": "能聊天", "creator_id": "x", "features": ["posts", "person"], "price_cents": 4990, "original_cents": None, "days": 30, "badge": "", "note": "", "includes": ["付费动态", "真人聊天"]}]
    SHOP = "const shop = globalThis.fetch; globalThis.fetch = async (path, options) => path.startsWith('/api/subscriptions') ? {ok: true, status: 200, json: async () => ({plans: data.plans, mine: []})} : path === '/api/social/me' ? {ok: true, status: 200, json: async () => ({user: {}, subscriptions: [], pages: []})} : shop(path, options);"

    def test_who_has_no_plan_is_offered_those_with_the_chat_and_only_those(self):
        got = self.open("const page = b.find('#talk').innerHTML;" + self.SHOP + "await b.click('do', {do: 'talk-plans'}); return [page, b.find('#window').innerHTML, b.calls.filter(c => c.key.includes('/seen')).map(c => c.body.step), asked.length];", first={"offer": True}, plans=self.PLANS)
        self.assertIn(WORDS["talk_offer_title"], got[0])
        self.assertNotIn("sWrite", got[0])
        self.assertIn("能聊天", got[1])
        self.assertNotIn("只看图", got[1])
        self.assertEqual(got[2], ["talk_offer", "plans"])      # its own step: seen, and not subscribed yet
        self.assertEqual(got[3], 0)

    def test_after_it_ended_the_messages_stay_and_the_field_becomes_a_way_to_renew(self):
        got = self.open("return [shown(), b.find('#talk').innerHTML];", [said(1, "旧消息")], ended=True, renew=True)
        self.assertIn("旧消息", got[0])
        self.assertIn(WORDS["refused_ended"], got[1])
        self.assertIn('data-do="talk-plans"', got[1])
        self.assertNotIn("sWrite", got[1])
        self.assertNotIn('data-do="talk-plans"', self.open("return b.find('#talk').innerHTML;", [said(1)], ended=True, renew=False))

    def test_an_uploader_who_takes_part_no_more_is_read_only(self):
        shown = self.open("return b.find('#talk').innerHTML;", [said(1)], off=True)
        self.assertIn(WORDS["refused_off"], shown)
        self.assertNotIn("sWrite", shown)

    def test_help_comes_at_once_also_when_the_message_was_refused(self):
        for answer in ({"help": True}, [403, "不能发言", {"help": True}]):
            with self.subTest(answer=answer):
                shown = self.open("await write('不想活了'); return [b.find('#window').open, b.find('#window').innerHTML];", answers=[answer])
                self.assertTrue(shown[0])
                for number in ("12356", "120", "110"):
                    self.assertIn(f'href="tel:{number}"', shown[1])

    def test_a_chat_that_was_closed_says_so_and_asks_no_more(self):
        got = self.open("await write('我15岁'); const before = asked.length; await pass(60); return [b.find('#talk').innerHTML, asked.length - before];", answers=[{"closed": True}], later={"closed": True})
        self.assertIn(WORDS["talk_minor"], got[0])
        self.assertNotIn("sWrite", got[0])
        self.assertEqual(got[1], 0)

    def test_who_is_muted_reads_and_sees_why_in_place_of_the_field(self):
        got = self.open("return [shown(), b.find('#talk').innerHTML];", [said(1, "旧消息")], muted="骚扰<i>")
        self.assertIn("旧消息", got[0])
        self.assertIn(WORDS["talk_muted"].replace("{原因}", "骚扰&lt;i&gt;"), got[1])
        self.assertNotIn("sWrite", got[1])

    def test_what_the_other_side_wrote_can_be_reported_and_ones_own_cannot(self):
        got = self.open("const html = shown(); await b.click('do', {do: 'report', id: '2'}); const form = b.find('#window').innerHTML; await b.fire(document, 'submit', {target: {dataset: {form: 'report', id: '2'}, elements: {reason: {value: ' 骂人 '}}}}); return [html, form, reported, b.find('#toast').textContent, b.find('#window').open];",
                        [said(1), said(2, "骂你", mine=False)])
        self.assertEqual(got[0].count('data-do="report"'), 1)
        self.assertIn('data-id="2"', got[1])
        self.assertEqual(got[2], [{"message_id": 2, "reason": "骂人"}])
        self.assertEqual(got[3:], [WORDS["report_done"], False])

    # ---- what was read -------------------------------------------------------------------------
    def test_what_is_on_screen_is_told_as_read_once_and_the_number_follows(self):
        got = self.open("await pass(6); return [read, b.find('#sUnread').textContent];", [said(1, mine=False), said(2, mine=False), said(3)])
        self.assertEqual(got, [[2], "7"])          # up to her last one; the fan's own needs no reading

    def test_what_arrives_while_the_window_is_open_is_read_too(self):
        self.assertEqual(self.open("news = [{id: 2, mine: false, text: '新', at: 1798200000}]; await pass(3); return read;", [said(1, mine=False)]), [1, 2])

    def test_nothing_is_read_while_the_page_is_hidden(self):
        got = self.open("document.visibilityState = 'hidden'; news = [{id: 2, mine: false, text: '新', at: 1798200000}]; await pass(10); const before = [...read]; await see('visible'); return [before, read];", [said(1)])
        self.assertEqual(got, [[], [2]])

    def test_what_is_below_is_read_only_when_it_was_scrolled_to(self):
        got = self.open("""const box = b.find('#sSaid'); Object.assign(box, {scrollHeight: 1000, clientHeight: 300, scrollTop: 100}); news = [{id: 2, mine: false, text: '新', at: 1798200000}]; await pass(3);
          const before = [...read]; box.scrollTop = 700; box.onscroll(); await b.settle(); return [before, read];""", [said(1)])
        self.assertEqual(got, [[], [2]])

    def test_a_reading_that_was_not_told_is_told_later(self):
        got = self.open("down = true; news = [{id: 2, mine: false, text: '新', at: 1798200000}]; down = false; await pass(3); return read;", [said(1)])
        self.assertEqual(got, [2])

    def test_older_messages_are_put_before_the_others(self):
        shown = self.open("const before = shown(); await b.click('do', {do: 'talk-older'}); return [before, shown()];", [said(51, "新的")], more=True, older=[said(1, "旧的")])
        self.assertIn(WORDS["talk_older"], shown[0])
        self.assertLess(shown[1].index("旧的"), shown[1].index("新的"))
        self.assertNotIn(WORDS["talk_older"], shown[1])

    def test_who_is_not_logged_in_logs_in_and_who_may_not_chat_sees_her_page(self):
        self.assertEqual(self.open("return went;", closed=401), ["/account?next=%2Fchat%2Fpeach"])
        self.assertEqual(self.open("return went;", closed=403), ["/u/peach"])

    def test_the_rules_stand_above_the_messages_for_both_sides(self):
        fan = self.open("return b.find('#talk').innerHTML;", [said(1)])
        self.assertIn(WORDS["talk_rules"], fan)
        for word in ("18", "联系方式"):
            self.assertIn(word, WORDS["talk_rules"])
            self.assertIn(word, WORDS["desk_rules"])
        her = self.open("return b.find('#talk').innerHTML;", [said(1)], other={"nickname": "糖糖", "days_left": 3}, me=TAO)
        self.assertIn(WORDS["desk_rules"], her)
        self.assertNotIn(WORDS["talk_rules"], her)

    def test_the_uploader_sees_the_same_window_with_the_sides_swapped(self):
        shown = self.open("const state = {me: data.talk.other, other: {nickname: '糖<i>糖', days_left: 6}, messages: data.talk.messages, more: false, unsent: []}; return [PDSocialView.talk(state), PDSocialView.said(state)];",
                          [said(1, "在吗", mine=False), said(2, "在的")])
        self.assertIn("糖&lt;i&gt;糖", shown[0])
        self.assertIn(WORDS["fan_plan"].replace("{天数}", "6"), shown[0])
        self.assertNotIn("/u/", shown[0])   # a fan has no page
        self.assertLess(shown[1].index(">糖<"), shown[1].index(">桃<"))

    def test_her_page_offers_the_person_and_the_ai_apart(self):
        her = {**HER, "signature": "", "background": None, "chat": "/c/peach/chat", "talk": "/chat/peach", "tags": [], "pictures": [], "locked": 0, "plan": None, "bought": False, "wechat": None, "mine": False}
        both, ai = view("return [V.uploader(data.her), V.uploader({...data.her, talk: null})];", her=her)
        self.assertIn('href="/chat/peach"', both)
        self.assertIn(WORDS["her_ai_chat"], both)
        self.assertNotIn(WORDS["her_ai_chat"], ai)   # without the chat with a person everything stays as it was
        self.assertIn('href="/c/peach/chat"', ai)
        row = view("return V.uploaders({subscribed: [data.her], more: []});", her=her)
        self.assertIn('href="/chat/peach"', row)
        self.assertNotIn("/c/peach/chat", row)

    # Two pages are opened one after the other and the first answer is late: ``late(path)`` holds that answer back until ``release()``.
    TWO = """
      const to = []; let release;
      const late = (path, status, body) => { const before = globalThis.fetch; globalThis.fetch = (asked, options = {}) => asked === path && (options.method || 'GET') === 'GET'
        ? new Promise(done => { release = async () => { done({ok: status === 200, status, json: async () => structuredClone(body)}); await b.settle(); }; }) : before(asked, options); };
      const listen = () => { const before = globalThis.fetch; globalThis.fetch = (asked, options = {}) => { if (options.method === 'POST' && asked.includes('/direct/to/')) to.push(asked.split('/to/')[1]); return before(asked, options); }; };
      const go = async path => { location.pathname = path; for (const fn of listeners.popstate) fn(); await b.settle(); };
      const shownTo = () => b.find('#talk').innerHTML, lily = {...data.talk, other: {...data.talk.other, name: 'LILY', slug: 'lily'}};
    """

    def test_a_chat_that_loads_late_does_not_take_the_place_of_the_one_opened_after_it(self):
        shown, to = self.open(self.TWO + """
          late('/api/direct/to/lily', 200, lily); listen();
          await go('/chat/lily'); await go('/chat/peach'); await release();
          await write('only for peach');
          return [shownTo().includes('LILY'), to];""", [said(1)])
        self.assertFalse(shown)
        self.assertEqual(to, ["peach"])

    def test_the_chat_before_is_gone_while_the_next_one_loads(self):
        before, while_loading, after = self.open(self.TWO + """
          const before = shownTo(); late('/api/direct/to/lily', 200, lily);
          await go('/chat/lily'); const loading = shownTo(); await release();
          return [before, loading, shownTo().includes('LILY')];""", [said(1)])
        self.assertIn("/u/peach", before)
        self.assertEqual(while_loading, "")
        self.assertTrue(after)

    def test_a_late_refusal_does_not_lead_away_from_the_chat_opened_after_it(self):
        address, went = self.open(self.TWO + """
          late('/api/direct/to/lily', 403, {detail: 'x'});
          await go('/chat/lily'); await go('/chat/peach'); went.length = 0; await release();
          return [location.pathname, went];""", [said(1)])
        self.assertEqual((address, went), ("/chat/peach", []))

    def test_a_chat_that_was_left_before_it_loaded_asks_for_nothing(self):
        asked = self.open(self.TWO + """
          late('/api/direct/to/lily', 200, lily);
          await go('/chat/lily'); await go('/me'); asked.length = 0; await release(); await pass(60);
          return asked;""", [said(1)])
        self.assertEqual(asked, [])

    def test_only_the_chat_that_was_shown_counts_as_visited(self):
        seen = self.open(self.TWO + """
          late('/api/direct/to/lily', 200, lily); b.calls.length = 0;
          await go('/chat/lily'); await go('/chat/peach'); await release();
          return b.calls.filter(call => call.key.endsWith('/social/seen')).map(call => call.body.slug);""", [said(1)])
        self.assertEqual(seen, ["peach"])

    def test_an_uploaders_page_that_loads_late_does_not_take_the_place_of_the_next_one(self):
        shown = self.open(self.TWO + """
          late('/api/social/uploaders/lily', 200, {...data.page, name: 'LILY', slug: 'lily'});
          await go('/u/lily'); await go('/u/peach'); await release();
          return b.find('#uploader').innerHTML;""")
        self.assertNotIn("LILY", shown)
        self.assertIn("/c/peach", shown)

    def test_a_row_shows_the_last_message_and_its_own_number(self):
        her = {**HER, "signature": "签名<i>", "background": None, "chat": None, "talk": "/chat/peach", "last": None, "unread": 0, "has": True}
        shown = view("return [data.her, {...data.her, last: '<b>晚点见', unread: 120}].map(her => V.uploaders({subscribed: [her], more: []}));", her=her)
        self.assertIn("签名&lt;i&gt;", shown[0])
        self.assertNotIn("s-unread", shown[0])
        self.assertIn("&lt;b&gt;晚点见", shown[1])
        self.assertNotIn("签名", shown[1])
        self.assertIn(">99+</b>", shown[1])
        self.assertIn(WORDS["unread"].replace("{数量}", "120"), shown[1])

    def test_who_wrote_without_a_subscription_is_not_counted_as_subscribed(self):
        her = {**HER, "signature": "", "background": None, "chat": None, "talk": "/chat/peach", "last": "在吗", "unread": 1}
        shown = view("return V.uploaders({subscribed: [{...data.her, has: true}, {...data.her, has: false}], more: []});", her=her)
        self.assertIn(WORDS["subscribed_count"].replace("{人数}", "1"), shown)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class InboxPageTests(unittest.TestCase):
    NOW = 1798200000

    def row(self, n=1, **more):
        return {"id": f"c{n}", "her": TAO, "fan": {"nickname": "糖糖"}, "last": "在吗", "mine": False, "at": self.NOW, "waiting_since": self.NOW - 60, **more}

    def draw(self, *rows, more=False):
        return view("return V.inbox({waiting: 1, more: data.more, conversations: data.rows}, data.now);", rows=rows, now=self.NOW, more=more)

    def test_each_row_says_who_to_whom_what_and_how_long_it_waits(self):
        shown = self.draw(self.row(last="<u>在吗", waiting_since=self.NOW - 5 * 60), self.row(2, waiting_since=self.NOW - 3 * 3600 - 5), self.row(3, waiting_since=self.NOW - 2 * 86400), self.row(4, mine=True, waiting_since=None))
        for words in ("糖糖", "桃桃&lt;b&gt;", "&lt;u&gt;在吗", 'href="/inbox/c1"', WORDS["waited_minutes"].replace("{数量}", "5"), WORDS["waited_hours"].replace("{数量}", "3"), WORDS["waited_days"].replace("{数量}", "2")):
            self.assertIn(words, shown)
        self.assertEqual(shown.count("is-waiting"), 3)

    def test_an_empty_inbox_says_so_and_a_long_one_goes_on(self):
        self.assertIn(WORDS["inbox_empty"], self.draw())
        self.assertIn('data-do="inbox-more"', self.draw(self.row(), more=True))

    def test_the_way_in_is_on_the_own_page_of_an_uploader_account_only(self):
        mine = {"user": {"username": "a", "nickname": "b", "email": None}, "pages": [], "subscriptions": []}
        shown = view("return [null, 0, 3].map(inbox => V.me({...data.mine, inbox}));", mine=mine)
        self.assertEqual(['href="/inbox"' in page for page in shown], [False, True, True])
        self.assertIn(WORDS["inbox_waiting"].replace("{数量}", "3"), shown[2])

    def visit(self, path, script="", status=200, before=""):
        return run(before + """
          globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} }; globalThis.matchMedia = () => ({matches: true});
          b.find('#sTrack').parentElement = {clientWidth: 366}; b.find('#tabs').children = [];
          const went = [], asked = []; location.assign = path => went.push(path); history.replaceState = (a, c, path) => { went.push(path); location.pathname = path; };
          location.pathname = data.path;
          b.serve({'GET /api/social': {csrf_token: 'c', words: data.words, demo: true}, 'POST /api/social/seen': {}, 'POST /api/social/stay': {}, 'GET /api/social/me': {user: null, subscriptions: [], pages: [], inbox: null},
            'GET /api/social/posts': {posts: [], next: null}});
          const usual = globalThis.fetch;
          globalThis.fetch = async (path, options = {}) => {
            if (!path.includes('/direct/')) return usual(path, options);
            asked.push([options.method || 'GET', path.replace('/api', ''), options.body ? JSON.parse(options.body).text : null]);
            const body = options.method === 'POST' ? {id: 9, mine: true, text: 'x', at: 1798200000} : path.includes('inbox') ? {waiting: 1, more: !path.includes('offset=1'), conversations: [path.includes('offset=1') ? data.rows[1] : data.rows[0]]}
              : {me: data.her, other: {nickname: '糖糖', days_left: null}, longest: 500, messages: [], more: false};
            return {ok: data.status === 200, status: data.status, json: async () => structuredClone(data.status === 200 ? body : {detail: 'x'})};
          };
          await b.load(...['render', 'subscribe', 'visits', 'phone', 'social_view', 'social_poll', 'social_talk', 'social'].map(name => `${data.dir}/${name}.js`));
          """ + script + """ return {went, asked, told: b.calls.filter(c => c.key.includes('/seen')).map(c => c.body.step), inbox: b.find('#inbox').innerHTML, hidden: b.find('#tabs').hidden};""",
                   path=path, words=WORDS, dir=str(STATIC), status=status, her=TAO, rows=[self.row(1), self.row(2)])

    def test_an_answer_goes_to_the_conversation_that_is_open(self):
        got = self.visit("/inbox/c1", "b.find('#sWrite').value = '来了'; await b.fire(document, 'submit', {target: {dataset: {form: 'talk'}, elements: {text: b.find('#sWrite')}}});")
        self.assertEqual(got["asked"], [["GET", "/direct/c1/messages", None], ["POST", "/direct/c1/messages", "来了"]])

    def test_the_rest_of_the_inbox_is_added_below(self):
        got = self.visit("/inbox", "await b.click('do', {do: 'inbox-more'});")
        self.assertEqual([path for _, path, _ in got["asked"]], ["/direct/inbox", "/direct/inbox?offset=1"])
        self.assertLess(got["inbox"].index("/inbox/c1"), got["inbox"].index("/inbox/c2"))
        self.assertTrue(got["hidden"])

    def test_the_inbox_looks_again_every_half_minute(self):
        got = self.visit("/inbox", "await new Promise(r => r()); globalThis.fast.forEach(fn => fn()); await b.settle();", before="globalThis.fast = []; globalThis.setTimeout = (fn, ms) => { if (ms === 30000) fast.push(fn); return 1; }; globalThis.clearTimeout = () => {};")
        self.assertEqual([path for _, path, _ in got["asked"]], ["/direct/inbox", "/direct/inbox"])

    def test_who_may_be_in_danger_is_marked(self):
        shown = self.draw(self.row(urgent=True), self.row(2, urgent=False))
        self.assertEqual(shown.count(WORDS["inbox_urgent"]), 1)

    def test_a_closed_conversation_has_no_field_to_answer_in(self):
        shown = view("return V.talk({other: {nickname: '糖糖', days_left: null}, me: data.her, longest: 500, messages: [], closed: true});", her=TAO)
        self.assertIn(WORDS["refused_minor"], shown)
        self.assertNotIn("sWrite", shown)

    def test_a_row_of_the_inbox_shows_what_was_not_seen(self):
        shown = self.draw(self.row(unread=3), self.row(2, unread=0))
        self.assertEqual(shown.count("s-unread"), 1)
        self.assertIn(">3</b>", shown)

    def test_who_has_no_inbox_is_led_away_and_who_is_not_logged_in_logs_in(self):
        self.assertEqual(self.visit("/inbox", status=403)["went"], ["/me"])
        self.assertEqual(self.visit("/inbox/c1", status=404)["went"][0], "/inbox")
        self.assertEqual(self.visit("/inbox", status=401)["went"], ["/account?next=%2Finbox"])

    def test_the_work_of_uploaders_is_no_visit_in_the_statistics(self):
        self.assertEqual([self.visit(path)["told"] for path in ("/inbox", "/inbox/c1")], [[], []])


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class RedNumberTests(unittest.TestCase):
    """The number on 「聊天」 while someone is anywhere in the app."""
    def visit(self, script, path="/", asks=True, unread=1):
        her = {**HER, "signature": "签名", "background": None, "chat": None, "talk": "/chat/peach", "last": "旧的", "unread": 0, "has": True}
        return run("""
          globalThis.innerWidth = 390; globalThis.IntersectionObserver = class { observe() {} };
          b.find('#sTrack').parentElement = {clientWidth: 366}; b.find('#tabs').children = [];
          let clock = 1798200000000; const timers = []; Date.now = () => clock;
          globalThis.setTimeout = (fn, ms) => { const timer = {at: clock + ms, fn}; timers.push(timer); return timer; };
          globalThis.clearTimeout = timer => { const at = timers.indexOf(timer); if (at >= 0) timers.splice(at, 1); };
          const pass = async seconds => { const end = clock + seconds * 1000; for (;;) { const [next] = timers.filter(x => x.at <= end).sort((one, two) => one.at - two.at); if (!next) break; clearTimeout(next); clock = next.at; next.fn(); await b.settle(); } clock = end; };
          const go = async path => { location.pathname = path; for (const fn of listeners.popstate) fn(); await b.settle(); };
          location.pathname = data.path;
          const replies = {'GET /api/social': {csrf_token: 'c', words: data.words, demo: true, unread: data.unread, asks: data.asks}, 'POST /api/social/seen': {}, 'POST /api/social/stay': {}, 'GET /api/social/posts': {posts: [], next: null},
            'GET /api/social/me': {user: null, subscriptions: [], pages: [], inbox: null}, 'GET /api/social/uploaders': {subscribed: [data.her], more: []}, 'GET /api/direct/unread': {unread: 0, by: {peach: {last: '旧的', unread: 0}}}};
          b.serve(replies);
          await b.load(...['render', 'subscribe', 'visits', 'phone', 'social_view', 'social_poll', 'social_talk', 'social'].map(name => `${data.dir}/${name}.js`));
          const number = () => b.find('#sUnread').hidden ? '' : b.find('#sUnread').textContent, asked = () => b.calls.filter(c => c.key === 'GET /api/direct/unread').length;
          const says = (unread, last) => { replies['GET /api/direct/unread'] = {unread, by: {peach: {last, unread}}}; };
        """ + script, words=WORDS, dir=str(STATIC), path=path, asks=asks, unread=unread, her=her)

    def test_it_changes_by_itself_on_the_main_pages(self):
        for path in ("/", "/me", "/chat"):
            with self.subTest(path=path):
                self.assertEqual(self.visit("says(3, '新的'); await pass(30); return number();", path), "3")

    def test_the_list_follows_the_number(self):
        shown = self.visit("says(2, '晚点<b>见'); await pass(30); return b.find('#chat').innerHTML;", "/chat")
        self.assertIn("晚点&lt;b&gt;见", shown)
        self.assertIn(">2</b>", shown)

    def test_opening_the_list_brings_the_number_up_to_date(self):
        self.assertEqual(self.visit("return number();", "/chat", unread=5), "")

    def test_moving_between_the_pages_does_not_put_the_question_off(self):
        self.assertEqual(self.visit("for (const path of ['/me', '/', '/me', '/']) { await pass(20); await go(path); } return asked();"), 2)

    def test_who_has_no_conversation_asks_nothing(self):
        self.assertEqual(self.visit("await pass(300); return asked();", asks=False), 0)


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class PortalTabTests(ChatHarness):
    def tab(self, script):
        return run("""b.serve({}); await b.load(data.files.render, data.direct); const calls = [], said = [];
          const api = async (path, options = {}) => { calls.push([options.method || 'GET', path, options.body ?? null]); return structuredClone(data.overview); };
          await PDDirect.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); await b.settle(); const html = () => ['Uploaders', 'Stage', 'Testers', 'Cases', 'People', 'Limits', 'Banned', 'Terms'].map(name => b.find('#ds' + name).innerHTML).join('');
          const submit = (id, values) => b.fire(document, 'submit', {target: {id, elements: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, {value: v}]))}});""" + script,
                   overview=self.ok(self.desk("GET")), direct=str(STATIC.parent / "admin_static/direct.js"))

    def test_it_shows_the_switch_and_who_tests(self):
        self.joined("小糖")
        shown = self.tab("return html();")
        for words in ("未开放", "小糖", 'data-di="test"', 'value="500"', 'value="30"'):
            self.assertIn(words, shown)
        self.begin_test()
        self.assertIn('data-di="off"', self.tab("return html();"))

    def test_the_switch_the_names_and_the_limits_are_sent(self):
        self.joined("小糖")
        sent = self.tab("await b.click('di', {di: 'test'}); await submit('diTester', {username: ' 小明 '}); await b.click('di', {di: 'remove', id: 'u1'}); await submit('diLimits', {longest: '300', a_minute: '5', a_day: '20'}); return calls.slice(1);")
        self.assertEqual(sent, [["PUT", "/api/direct/stage", {"stage": "test"}], ["POST", "/api/direct/testers", {"username": "小明"}],
                                ["DELETE", "/api/direct/testers/u1", None], ["PUT", "/api/direct/limits", {"longest": 300, "a_minute": 5, "a_day": 20}]])

    CASE = "data.overview.cases = [{id: 'k1', kind: 'report', by_side: 'fan', reason: '<u>骂人', created_at: 1798200000, user_id: 'u9', username: '小糖', uploader: '桃桃'}, {id: 'k2', kind: 'crisis', reason: '', created_at: 1798200000, user_id: 'u8', username: '小明', uploader: '桃桃'}];"

    def test_what_has_to_be_looked_at_is_listed_and_its_words_come_only_after_a_tap(self):
        got = self.tab(self.CASE + "await PDDirect.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); const before = b.find('#dsCases').innerHTML; data.overview.messages = [{id: 5, side: 'uploader', author: 'taotao', text: '<b>你真烦', at: 1798200000, removed: false, about: true}];"
                       "await b.click('di', {di: 'look', id: 'k1'}); return [before, b.find('#dsCases').innerHTML, calls.at(-1)];")
        for words in ("&lt;u&gt;骂人", "小糖", "桃桃", "伤害自己"):
            self.assertIn(words, got[0])
        self.assertNotIn("你真烦", got[0])
        self.assertIn("&lt;b&gt;你真烦", got[1])
        self.assertEqual(got[2], ["POST", "/api/direct/cases/k1/look", None])

    def test_only_a_fan_who_was_reported_can_be_muted_from_the_case(self):
        show = "await PDDirect.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); return b.find('#dsCases').innerHTML;"
        self.assertNotIn('data-di="mute"', self.tab(self.CASE + show))      # a fan reported her; another may be in danger
        self.assertIn('data-di="mute"', self.tab(self.CASE + "data.overview.cases[0].by_side = 'uploader';" + show))

    def test_removing_muting_and_closing_take_two_taps(self):
        got = self.tab(self.CASE + "await PDDirect.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); b.find('#diWhy').value = '骚扰'; const sent = [];"
                       "for (const more of [{di: 'message', id: 'k1', message: '5'}, {di: 'mute', id: 'u9'}, {di: 'close', id: 'k1'}, {di: 'unmute', id: 'u9'}, {di: 'adult', id: 'u9'}]) { const n = calls.length; await b.click('di', more); const once = calls.length - n; await b.click('di', more); sent.push([once, calls.slice(n)[0]]); } return sent;")
        self.assertEqual(got, [[0, ["POST", "/api/direct/cases/k1/remove", {"message_id": 5}]], [0, ["POST", "/api/direct/people/u9/mute", {"reason": "骚扰"}]], [0, ["POST", "/api/direct/cases/k1/close", None]],
                               [0, ["DELETE", "/api/direct/people/u9/mute", None]], [0, ["POST", "/api/direct/people/u9/adult", None]]])

    def test_each_uploader_is_switched_here_and_shows_how_long_fans_wait(self):
        got = self.tab("data.overview.uploaders = [{id: 'x', name: '桃桃<i>', on: true, answering: 1, waiting: 3, long: 2, talking: 9, usual_wait: 5400, subscribers: 12, plans: 1}, {id: 'y', name: '乙', on: false, answering: 0, waiting: 0, long: 0, talking: 0, usual_wait: null, subscribers: 0, plans: 0}];"
                       "await PDDirect.open(b.find('#app'), {api, toast: text => said.push(text), active: () => true}); const shown = b.find('#dsUploaders').innerHTML; await b.click('di', {di: 'join', id: 'y'}); await b.click('di', {di: 'leave', id: 'x'}); const once = calls.filter(c => c[0] === 'PUT').length; await b.click('di', {di: 'leave', id: 'x'}); return [shown, once, calls.filter(c => c[0] === 'PUT')];")
        for words in ("桃桃&lt;i&gt;", "1.5 小时", "2 人超过一天", "没有人回复"):
            self.assertIn(words, got[0])
        self.assertEqual(got[1], 1)
        self.assertEqual(got[2], [["PUT", "/api/direct/uploaders/y", {"on": True}], ["PUT", "/api/direct/uploaders/x", {"on": False}]])

    def test_the_notice_and_the_words_are_saved(self):
        terms = self.ok(self.desk("GET"))["terms"]
        got = self.tab("const fields = Object.fromEntries(data.overview.fields.map(f => [f.name, data.overview.terms[f.name]])); await submit('diTerms', {...fields, keep_days: '200'}); await submit('diBanned', {words: '某某'}); return [html(), ...calls.slice(1)];")
        self.assertIn("365", got[0])
        self.assertEqual(got[1], ["PUT", "/api/direct/terms", {**{k: v for k, v in terms.items() if k != "id"}, "keep_days": 200}])
        self.assertEqual(got[2], ["PUT", "/api/direct/banned", {"words": "某某"}])

    def test_the_portal_has_the_tab(self):
        self.assertIn('data-view="direct"', self.client.get(ADMIN).text)
        self.assertIn("PDDirect", self.client.get(ADMIN + "/direct.js").text)


if __name__ == "__main__":
    unittest.main()
