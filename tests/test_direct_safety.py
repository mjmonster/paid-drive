"""What keeps the chat with a person safe: the notice, what may be said, help, reports, mutes, and deleting what is old."""
import unittest

from test_direct_chat import InboxHarness
from test_page_admin import ADMIN

DAY = 86400


class NoticeTests(InboxHarness):
    def terms(self, **changes):
        shown = self.ok(self.desk("GET"))["terms"]
        return self.desk("PUT", "/terms", {**{key: value for key, value in shown.items() if key != "id"}, **changes})

    def test_the_notice_comes_before_the_first_message(self):
        fan = self.joined(agreed=False)
        notice = self.ok(self.window(fan))["notice"]
        for word in ("18",):
            self.assertIn(word, notice["title"])
        self.assertIn("365", notice["agreement"])       # how long messages are kept is the real number
        self.assertNotIn("{", notice["agreement"])
        self.assertEqual(self.write(fan).status_code, 428)
        self.ok(self.agree(fan, notice["id"]))
        self.assertNotIn("notice", self.ok(self.window(fan)))
        self.ok(self.write(fan))

    def test_what_someone_agreed_to_and_when_is_kept_word_for_word(self):
        self.joined()
        row, = self.rows("SELECT p.agreed_at,a.content_json FROM direct_people p JOIN direct_agreements a ON a.id=p.agreed_to")
        self.assertIn("18", row["content_json"])
        self.assertTrue(row["agreed_at"])

    def test_changed_words_are_asked_about_again_and_the_same_words_are_not(self):
        fan = self.joined()
        self.ok(self.write(fan))
        self.ok(self.terms())
        self.ok(self.write(fan))
        self.ok(self.terms(keep_days=200))
        self.assertEqual((self.write(fan).status_code, self.window(fan, after=0).status_code), (428, 428))
        self.assertIn("200", self.ok(self.window(fan))["notice"]["agreement"])

    def test_agreeing_to_words_that_are_not_shown_any_more_is_refused(self):
        fan = self.joined(agreed=False)
        old = self.ok(self.window(fan))["notice"]["id"]
        self.ok(self.terms(keep_days=200))
        self.assertEqual(self.agree(fan, old).status_code, 409)
        self.assertEqual(self.agree(self.phone(), old).status_code, 401)

    def test_the_notice_cannot_lose_what_it_has_to_say(self):
        for wrong in ({"title": "和她聊天"}, {"enter": "年满 18 周岁"}, {"enter": "同意"}, {"leave": "返回"}, {"text": "欢迎"}, {"agreement": "没有写保存多久"}, {"keep_days": 179}, {"title": ""}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.terms(**wrong).status_code, 422)

    def test_uploaders_answer_without_the_notice_for_fans(self):
        fan, her = self.joined(), self.invited()
        self.ok(self.write(fan))
        self.ok(self.answer(her, self.rows_of(her)[0]["id"]))


class SafetyHarness(InboxHarness):
    def setUp(self):
        super().setUp()
        self.fan, self.her = self.joined(), self.invited()
        self.ok(self.write(self.fan, "在吗"))
        self.conversation = self.rows_of(self.her)[0]["id"]

    def cases(self):
        return self.ok(self.desk("GET"))["cases"]

    def texts(self):
        return [m["text"] for m in self.ok(self.window(self.fan))["messages"]]

    def refused(self, answer, word=""):
        self.assertEqual(answer.status_code, 422, answer.text)
        self.assertIn(word, answer.json()["detail"])


class RuleTests(SafetyHarness):
    """Every row of "What the server checks" in docs/CHAT_SYSTEM.md, section 12."""

    def test_signs_of_self_harm_are_delivered_with_help_and_go_to_the_top(self):
        other = self.joined("other")
        self.ok(self.write(other, "我先来的"))
        self.ok(self.answer(self.her, self.conversation, "在的"))
        sent = self.ok(self.write(self.fan, "我不想活了"))
        self.assertTrue(sent["help"])
        self.assertIn("我不想活了", self.texts())
        rows = self.rows_of(self.her)
        self.assertEqual([(r["last"], r["urgent"]) for r in rows], [("我不想活了", True), ("我先来的", False)])
        case, = self.cases()
        self.assertEqual((case["kind"], case["username"]), ("crisis", "小糖"))
        self.assertNotIn("不想活", self.desk("GET").text)   # the portal shows words only after a look that is written down

    def test_help_is_shown_whatever_else_stands_in_the_way(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 10, "a_minute": 60, "a_day": 1}))
        self.assertTrue(self.ok(self.write(self.fan, "不想活了"))["help"])          # past the daily limit, and still delivered
        long = self.write(self.fan, "不想活了" + "。" * 20)
        self.assertEqual((long.status_code, long.json()["help"]), (422, True))
        self.ok(self.desk("POST", "/people/" + self.cases()[0]["user_id"] + "/mute", {"reason": "骚扰"}))
        muted = self.write(self.fan, "不想活了")
        self.assertEqual((muted.status_code, muted.json()["help"]), (403, True))

    def test_several_signs_are_one_case_until_it_is_closed(self):
        for _ in range(3):
            self.ok(self.write(self.fan, "我想自杀"))
        self.assertEqual(len(self.cases()), 1)
        self.ok(self.desk("POST", f"/cases/{self.cases()[0]['id']}/close"))
        self.assertFalse(self.rows_of(self.her)[0]["urgent"])
        self.ok(self.write(self.fan, "我想自杀"))
        self.assertEqual(len(self.cases()), 1)

    def test_who_says_they_are_under_18_loses_the_chat_with_everyone_and_customer_service_can_undo_it(self):
        self.ok(self.write(self.fan, "你好", slug="beta-collection"))
        self.assertTrue(self.ok(self.write(self.fan, "我今年15岁"))["closed"])
        for slug in ("alpha-collection", "beta-collection"):
            shown = self.ok(self.window(self.fan, slug))
            self.assertTrue(shown["closed"])
            self.assertNotIn("messages", shown)
            self.assertEqual(self.write(self.fan, slug=slug).status_code, 428)
        self.assertIsNone(self.uploader(web=self.fan.web)["talk"])
        self.assertEqual(self.ok(self.fan.web.get("/api/direct/unread"))["by"], {})
        case, = self.cases()
        self.assertEqual(case["kind"], "minor")
        self.ok(self.desk("POST", f"/people/{case['user_id']}/adult"))
        self.ok(self.write(self.fan, "是开玩笑的"))

    def test_who_says_they_are_under_18_loses_the_chat_also_when_the_message_cannot_be_sent(self):
        """Refused for something else, or too many: what they said about their age still counts."""
        self.ok(self.desk("PUT", "/limits", {"longest": 30, "a_minute": 60, "a_day": 1}))
        for text in ("我今年15岁，加我微信 abc12345", "我今年15岁", "我今年15岁" + "。" * 40):
            with self.subTest(text=text):
                self.assertTrue(self.ok(self.write(self.fan, text))["closed"])
                self.assertTrue(self.ok(self.window(self.fan))["closed"])
                person, = self.ok(self.desk("GET"))["people"]
                self.ok(self.desk("POST", f"/people/{person['user_id']}/adult"))
                self.assertEqual(self.texts(), ["在吗"])          # not delivered

    def test_a_first_message_that_closes_the_chat_leaves_no_empty_conversation(self):
        new = self.joined("new")
        self.assertTrue(self.ok(self.write(new, "我今年15岁，加我微信 abc12345"))["closed"])
        self.assertEqual(len(self.rows("SELECT id FROM direct_conversations")), 1)

    def test_an_answer_to_a_question_about_age_counts_too(self):
        self.ok(self.answer(self.her, self.conversation, "你多大呀？"))
        self.assertTrue(self.ok(self.write(self.fan, "15"))["closed"])

    def test_nobody_goes_on_talking_to_someone_under_18(self):
        self.ok(self.write(self.fan, "我还在读初中"))
        row, = self.rows_of(self.her)
        self.assertIsNone(row["waiting_since"])
        self.assertTrue(self.ok(self.desk_window(self.her, self.conversation))["closed"])
        self.assertEqual(self.answer(self.her, self.conversation).status_code, 403)

    def test_who_the_ai_chat_knows_to_be_under_18_has_no_chat_here_and_a_mark_here_leaves_the_ai_chat_alone(self):
        user = self.rows("SELECT id FROM users WHERE username='小糖'")[0]["id"]
        self.execute("INSERT INTO companion_visitors(id,underage,created_at,user_id) VALUES('v',1,0,?)", (user,))
        self.assertTrue(self.ok(self.window(self.fan))["closed"])
        self.execute("UPDATE companion_visitors SET underage=0")
        self.ok(self.write(self.fan, "我今年15岁"))
        self.assertEqual(self.rows("SELECT underage FROM companion_visitors WHERE id='v'")[0]["underage"], 0)

    def test_contact_details_links_and_sexual_words_are_refused_on_both_sides(self):
        for text, word in (("加我微信 abc12345", "联系方式"), ("１３８ 0013 8000", "联系方式"), ("看 https://x.cn", "联系方式"), ("约 炮吗", "不能发送")):
            with self.subTest(text=text):
                self.refused(self.write(self.fan, text), word)
                self.refused(self.answer(self.her, self.conversation, text), word)
        self.assertEqual(self.texts(), ["在吗"])

    def test_contact_details_are_recognised_however_they_are_written(self):
        for text in ("加v abc12345", "+V：abc12345", "加薇 abc12345", "威信：abc12345", "扣扣 12345678", "抖音号 abc12345", "小红书搜 abc12345", "tg: @abcde", "telegram：abcde",
                     "138-1234-5678", "一三八一二三四五六七八", "幺三八 一二三四 五六七八", "138.1234.5678", "me@example.com", "看 example.com", "example点com", "t.me/abcde"):
            with self.subTest(text=text):
                self.refused(self.write(self.fan, text), "联系方式")
                self.refused(self.answer(self.her, self.conversation, text), "联系方式")
        self.assertEqual(self.texts(), ["在吗"])

    def test_numbers_and_names_of_apps_in_ordinary_talk_go_through(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 500, "a_minute": 60, "a_day": 1000}))
        for text in ("今天看了 v8 引擎", "我在抖音看到你的", "订单号 2027010205530526005711359520", "2027-01-02 13:00 见", "价格 12345678", "你微信头像真好看", "解锁微信要多少钱", "一二三四五六七八九十", "3点到家", "小红书 iphone 壳推荐",
                     "I like the line of that, really", "要加 vitamin 吗", "1999年12月31日 生日"):
            with self.subTest(text=text):
                self.ok(self.write(self.fan, text))

    def test_more_ways_to_say_that_one_is_under_18(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 500, "a_minute": 60, "a_day": 1000}))
        user = self.rows("SELECT id FROM users WHERE username='小糖'")[0]["id"]
        for text in ("我才16", "我今年才 16 啦", "我还没满18", "我不满十八岁", "我还没到18岁呢", "我未满 18 周岁", "我10后", "我是2012年出生的", "我12年的"):
            with self.subTest(text=text):
                self.assertTrue(self.ok(self.write(self.fan, text)).get("closed"))
                self.ok(self.desk("POST", f"/people/{user}/adult"))

    def test_adults_who_talk_about_age_are_not_shut_out(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 500, "a_minute": 60, "a_day": 1000}))
        for text in ("我女儿15岁", "我15岁的时候", "我今年18岁", "我没满18岁的时候", "我95后", "我1999年出生的", "我10年的老粉了", "我才16号到", "我还没到18楼"):
            with self.subTest(text=text):
                self.assertNotIn("closed", self.ok(self.write(self.fan, text)))

    def test_she_cannot_say_that_she_is_under_18(self):
        self.refused(self.answer(self.her, self.conversation, "我今年16岁"), "18")
        self.ok(self.answer(self.her, self.conversation, "你满18岁了吗"))

    def test_she_cannot_give_away_what_fans_pay_for(self):
        def sell(content):
            content["contact"]["wechat_id"] = "taotao_secret"
            content["posts"][1].update(locked=True, hidden_text="只给<b>付费</b>的人看的悄悄话")
        self.ok(self.edit("alpha-collection", sell))
        self.refused(self.answer(self.her, self.conversation, "我是 TAOTAO_secret 哦"), "付费")
        self.refused(self.answer(self.her, self.conversation, "只给付费的人看的悄悄话"), "付费")

    def test_the_words_of_the_portals_own_list_are_refused(self):
        self.ok(self.desk("PUT", "/banned", {"words": " 某某平台 \n\nBadWord\n"}))
        for text in ("去某某 平台看", "a badword b"):
            self.refused(self.write(self.fan, text))
            self.refused(self.answer(self.her, self.conversation, text))
        self.assertEqual(self.ok(self.desk("GET"))["banned"], "某某平台\nBadWord")
        self.ok(self.desk("PUT", "/banned", {"words": ""}))
        self.ok(self.write(self.fan, "badword"))

    def test_ordinary_talk_goes_through(self):
        for text in ("你是真人吗", "我高中的时候也喜欢拍照", "2026 年 12 月 31 日见", "累死我了哈哈", "给你看我家的猫"):
            with self.subTest(text=text):
                sent = self.ok(self.write(self.fan, text))
                self.assertNotIn("help", sent)
                self.assertNotIn("closed", sent)
        self.assertEqual(self.cases(), [])

    def test_a_refused_message_is_not_counted(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 500, "a_minute": 60, "a_day": 2}))
        self.refused(self.write(self.fan, "https://x.cn"))
        self.ok(self.write(self.fan, "第二条"))


class BlockedTests(SafetyHarness):
    """Who keeps trying what is not allowed: how often and why, never what they wrote."""
    def blocked(self):
        return self.ok(self.desk("GET"))["blocked"]

    def test_the_portal_counts_blocked_messages_of_both_sides_without_their_words(self):
        for text in ("加我微信 abc12345", "138-1234-5678", "约炮吗"):
            self.refused(self.write(self.fan, text))
        self.refused(self.answer(self.her, self.conversation, "me@example.com"))
        fan, her = self.blocked()                                      # who tried most is on top
        self.assertEqual((fan["username"], fan["side"], fan["times"], fan["why"]), ("小糖", "fan", 3, {"refused_contact": 2, "refused_sexual": 1}))
        self.assertEqual((her["username"], her["side"], her["times"], her["why"]), ("taotao", "uploader", 1, {"refused_contact": 1}))
        for secret in ("abc12345", "5678", "example.com"):
            self.assertNotIn(secret, self.desk("GET").text)

    def test_too_many_or_too_long_is_not_an_attempt(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 5, "a_minute": 60, "a_day": 1}))
        self.assertEqual(self.write(self.fan, "再来一条").status_code, 429)
        self.refused(self.write(self.fan, "这一条实在太长了"))
        self.assertEqual(self.blocked(), [])

    def test_it_is_forgotten_after_thirty_days(self):
        from app import direct_refusals
        self.refused(self.write(self.fan, "me@example.com"))
        self.days = 29
        self.csrf = self.login()
        self.assertEqual(len(self.blocked()), 1)
        self.days = 31
        self.csrf = self.login()
        self.assertEqual(self.blocked(), [])
        with self.app.state.db.transaction() as con:
            direct_refusals.forget_old(con)
        self.assertEqual(self.rows("SELECT * FROM direct_refusals"), [])

    def test_the_agreement_says_that_attempts_are_counted(self):
        self.assertIn("次数", self.ok(self.desk("GET"))["terms"]["agreement"])


class CaseTests(SafetyHarness):
    def setUp(self):
        super().setUp()
        self.answered = self.ok(self.answer(self.her, self.conversation, "你真烦"))["id"]
        self.asked = self.ok(self.window(self.fan))["messages"][0]["id"]

    def report(self, phone, message, reason="骂人", path="to/alpha-collection"):
        return self.say(phone, f"/{path}/report", {"message_id": message, "reason": reason})

    def look(self, case):
        return self.ok(self.desk("POST", f"/cases/{case}/look"))["messages"]

    def test_both_sides_can_report_what_the_other_wrote(self):
        self.ok(self.report(self.fan, self.answered))
        self.ok(self.report(self.her, self.asked, "骚扰", self.conversation))
        self.ok(self.report(self.fan, self.answered, "再点一次"))      # the same one twice is one case
        self.assertEqual([(c["kind"], c["by_side"], c["reason"], c["uploader"]) for c in self.cases()], [("report", "fan", "骂人", self.cases()[0]["uploader"]), ("report", "uploader", "骚扰", self.cases()[0]["uploader"])])

    def test_only_a_message_of_the_other_side_in_ones_own_conversation(self):
        other = self.joined("other")
        self.ok(self.write(other, "别人的"))
        for who, message, path in ((self.fan, self.asked, "to/alpha-collection"), (other, self.answered, "to/alpha-collection"), (self.fan, 10**6, "to/alpha-collection"), (self.her, self.answered, self.conversation)):
            with self.subTest(message=message):
                self.assertEqual(self.report(who, message, path=path).status_code, 404)
        self.assertEqual(self.cases(), [])

    def test_the_admin_sees_the_message_and_ten_on_each_side_and_every_look_is_written_down(self):
        self.ok(self.desk("PUT", "/limits", {"longest": 500, "a_minute": 60, "a_day": 1000}))
        sent = [self.ok(self.write(self.fan, f"第{n}条"))["id"] for n in range(30)]
        self.ok(self.report(self.her, sent[15], path=self.conversation))
        case = self.cases()[0]["id"]
        seen = self.look(case)
        self.assertEqual([m["text"] for m in seen], [f"第{n}条" for n in range(5, 26)])
        self.assertEqual([m["text"] for m in seen if m["about"]], ["第15条"])
        self.assertEqual(seen[0]["author"], "小糖")
        looks = self.rows("SELECT reference FROM audit_events WHERE event='direct_case_looked'")
        self.assertEqual([row["reference"] for row in looks], [f"{case} by owner"])

    def test_nothing_can_be_looked_at_without_an_open_case(self):
        self.ok(self.report(self.fan, self.answered))
        case = self.cases()[0]["id"]
        self.ok(self.desk("POST", f"/cases/{case}/close"))
        self.assertEqual(self.cases(), [])
        self.assertEqual([self.desk("POST", f"/cases/{case}/{what}").status_code for what in ("look", "close")], [404, 404])

    def test_a_removed_message_is_gone_for_both_and_stays_for_the_record(self):
        self.ok(self.report(self.fan, self.answered))
        case = self.cases()[0]["id"]
        self.ok(self.desk("POST", f"/cases/{case}/remove", {"message_id": self.answered}))
        self.assertEqual(self.texts(), ["在吗"])
        self.assertEqual([m["text"] for m in self.ok(self.desk_window(self.her, self.conversation))["messages"]], ["在吗"])
        self.assertEqual([(m["text"], m["removed"]) for m in self.look(case)], [("在吗", False), ("你真烦", True)])
        self.assertEqual(self.rows("SELECT removed_by FROM direct_messages WHERE id=?", (self.answered,))[0]["removed_by"], "owner")

    def test_only_messages_of_the_case_can_be_removed(self):
        other = self.joined("other")
        elsewhere = self.ok(self.write(other, "别人的"))["id"]
        self.ok(self.report(self.fan, self.answered))
        self.assertEqual(self.desk("POST", f"/cases/{self.cases()[0]['id']}/remove", {"message_id": elsewhere}).status_code, 404)
        self.assertEqual(len(self.ok(self.window(other))["messages"]), 1)

    def test_who_is_muted_reads_but_does_not_write_and_sees_why(self):
        user = self.rows("SELECT id FROM users WHERE username='小糖'")[0]["id"]
        self.assertEqual(self.desk("POST", f"/people/{user}/mute", {"reason": " "}).status_code, 422)
        self.ok(self.desk("POST", f"/people/{user}/mute", {"reason": "骚扰"}))
        shown = self.ok(self.window(self.fan))
        self.assertEqual((shown["muted"], len(shown["messages"])), ("骚扰", 2))
        for slug in ("alpha-collection", "beta-collection"):
            answer = self.write(self.fan, slug=slug)
            self.assertEqual(answer.status_code, 403)
            self.assertIn("骚扰", answer.json()["detail"])
        self.ok(self.answer(self.her, self.conversation, "还能回复"))
        listed, = self.ok(self.desk("GET"))["people"]
        self.assertEqual((listed["username"], listed["muted_reason"], listed["muted_by"]), ("小糖", "骚扰", "owner"))
        self.ok(self.desk("DELETE", f"/people/{user}/mute"))
        self.ok(self.write(self.fan, "回来了"))
        self.assertEqual(self.ok(self.desk("GET"))["people"], [])

    def test_an_unknown_person_cannot_be_muted(self):
        self.assertEqual(self.desk("POST", "/people/nobody/mute", {"reason": "x"}).status_code, 404)


class KeepingTests(SafetyHarness):
    """A conversation goes the agreed number of days after its last message."""
    def clean(self):
        from app import direct_messages, direct_terms
        with self.app.state.db.transaction() as con:
            return direct_messages.delete_old(con, direct_terms.load(con).keep_days)

    def left(self):
        return [len(self.rows(f"SELECT 1 FROM {table}")) for table in ("direct_conversations", "direct_messages", "direct_cases")]

    def test_it_goes_as_a_whole_a_year_after_the_last_message(self):
        self.days = 200
        self.ok(self.fan.login("小糖"))
        self.ok(self.write(self.fan, "又来了"))
        self.days = 200 + 364
        self.assertEqual((self.clean(), self.left()), (0, [1, 2, 0]))
        self.days = 200 + 366
        self.assertEqual((self.clean(), self.left()), (1, [0, 0, 0]))

    def test_an_open_case_keeps_it_until_it_is_closed(self):
        self.ok(self.write(self.fan, "我想自杀"))
        case = self.cases()[0]["id"]
        self.days = 400
        self.assertEqual(self.clean(), 0)
        self.execute("UPDATE direct_cases SET closed_at=1 WHERE id=?", (case,))
        self.assertEqual((self.clean(), self.left()), (1, [0, 0, 0]))

    def test_a_number_is_never_used_again(self):
        last = self.ok(self.write(self.fan, "最后"))["id"]
        self.days = 400
        self.clean()
        self.ok(self.fan.login("小糖"))
        self.assertGreater(self.ok(self.write(self.fan, "新的"))["id"], last)


if __name__ == "__main__":
    unittest.main()
