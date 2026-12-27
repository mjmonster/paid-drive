"""「聊什么」: which topics fans talk about, and which of them they like. Only a topic from a fixed list is ever kept, never
a word of the conversation, and only for fans who agreed to it.
"""
import json
import unittest

from app import chat_terms
from test_companion_public import PublicHarness
from test_page_admin import ADMIN
import test_page_scripts as scripts


class TopicTests(PublicHarness):
    def about(self, topic, **more):
        self.learnt = {"facts": [], "followups": [], "topic": topic, **more}

    def talker(self, topic="her_life", text="你的猫还好吗", times=1):
        customer = self.customer()
        self.assertEqual(customer.unlock().status_code, 200)
        self.about(topic)
        for _ in range(times):
            said = customer.say(text)
            self.assertEqual(said.status_code, 200, said.text)
        customer.last = said.json()["id"]
        return customer

    def topics(self, **params):
        response = self.client.get(ADMIN + "/api/companion/stats", params={"audience": "customer", **params})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["topics"]

    def crowd(self, count=10, topic="her_life", **more):
        return [self.talker(topic, **more) for _ in range(count)]

    def test_a_topic_says_how_many_fans_how_much_who_came_back_who_bought_and_who_liked_it(self):
        fans = self.crowd(times=2)
        for customer, vote in zip(fans, ("up", "up", "up", "down")):
            self.assertEqual(customer.ask("PUT", f"/messages/{customer.last}/rating", {"vote": vote}).status_code, 200)
        pack = self.companion()["tuning"]["packs"][0]
        fan = fans[0].enter()["fan"]["id"]
        self.assertEqual(fans[0].ask("POST", f"/fans/{fan}/orders", {**pack, "id": "f" * 32}).status_code, 200)
        self.execute("INSERT INTO companion_activity(day,mode,audience,creator_id,fan_id,kind,visitor,n) SELECT date(day,'-1 day'),mode,audience,creator_id,fan_id,kind,visitor,1 "
                     "FROM companion_activity WHERE kind='chatted' LIMIT 3")
        self.assertEqual(self.topics(), {"least": 10, "hidden": 0, "other": 0.0, "missing": [], "shown": [
            {"id": "her_life", "label": "她的生活", "people": 10, "replies": 2, "returned": 3, "paid": 1, "up": 3, "votes": 4}]})
        self.assertEqual(self.topics(slug="beta-collection")["shown"], [])

    def test_a_topic_of_a_few_people_is_only_counted_as_hidden(self):
        self.crowd(9)
        self.talker("feelings")
        self.assertEqual(self.topics(), {"least": 10, "hidden": 2, "other": 0.0, "missing": [], "shown": []})

    def test_nothing_but_a_topic_of_the_list_is_kept(self):
        for answer in ("她的猫叫年糕", {"x": 1}, ["her_life"], None, 3):
            with self.subTest(answer):
                self.talker(answer)
        self.assertEqual((self.topics()["shown"], self.topics()["hidden"]), ([], 0))

    def test_only_what_was_said_after_agreeing_to_it_counts(self):
        customer = self.talker()
        asked = json.loads(self.noted[-1].content)["messages"][0]["content"]
        self.assertIn("topic", asked)
        self.assertEqual(self.topics()["hidden"], 1)
        # Someone whose accepted policy did not say so: nothing is asked and nothing is counted.
        self.execute("UPDATE companion_activity SET kind='gone' WHERE kind LIKE 'topic:%'")
        self.execute("UPDATE chat_terms_versions SET content_json=json_set(content_json,'$.privacy','旧的隐私政策')")
        customer.say("还在吗")
        self.assertNotIn("topic", json.loads(self.noted[-1].content)["messages"][0]["content"])
        self.assertEqual(self.topics()["hidden"], 0)

    def test_words_from_before_agreeing_are_never_given_a_topic(self):
        customer = self.talker()
        self.execute("UPDATE companion_activity SET kind='gone' WHERE kind LIKE 'topic:%'")
        self.execute("UPDATE companion_fans SET learned_to=0")   # an earlier message still waits to be learnt from
        self.execute("UPDATE companion_messages SET created_at=created_at-100")
        customer.say("还在吗")
        self.assertEqual(self.topics()["hidden"], 0)

    def asked(self):
        return json.loads(json.loads(self.noted[-1].content)["messages"][1]["content"])

    def test_a_short_answer_is_labelled_with_the_lines_before_it(self):
        customer = self.talker(text="你的猫还好吗")
        customer.say("嗯嗯")
        self.assertEqual([line["说"] for line in self.asked()["聊天记录"] if line["谁"] == "粉丝"], ["嗯嗯"])
        self.assertIn("你的猫还好吗", [line["说"] for line in self.asked()["前文"]])

    def test_lines_from_before_agreeing_or_already_forgotten_are_not_sent_as_context(self):
        for change in ("UPDATE companion_messages SET created_at=created_at-100", "UPDATE companion_fans SET settled_to=(SELECT MAX(id) FROM companion_messages)"):
            with self.subTest(change):
                customer = self.talker(text="你的猫还好吗")
                self.execute(change)
                customer.say("嗯嗯")
                self.assertEqual(self.asked()["前文"], [])

    def test_too_much_other_is_measured_and_the_missing_topics_are_named(self):
        for _ in range(3):
            self.name_it("星座运势")
        self.name_it("我住在桃园路")      # only one person: never shown
        self.crowd(8)
        found = self.topics()
        self.assertEqual((found["other"], found["missing"]), (round(4 / 12, 4), ["星座运势"]))

    def test_a_name_that_could_carry_something_private_is_not_kept(self):
        for name in ("13800138000", "微信号abc", "这是一个特别特别长的名字啊", "a b", 3, None, {"x": 1}):
            with self.subTest(name):
                self.name_it(name)
        self.assertEqual(self.rows("SELECT kind FROM companion_activity WHERE kind LIKE 'topic?%'"), [])

    def test_the_share_of_other_waits_for_enough_people(self):
        self.name_it("星座运势")
        self.assertIsNone(self.topics()["other"])

    def name_it(self, name):
        customer = self.customer()
        self.assertEqual(customer.unlock().status_code, 200)
        self.about("other", topic_name=name)
        self.assertEqual(customer.say("你信这个吗").status_code, 200)

    def test_someone_under_age_is_left_out(self):
        customer = self.talker()
        self.execute("UPDATE companion_activity SET kind='gone' WHERE kind LIKE 'topic:%'")
        customer.say("我今年15岁")
        self.assertEqual(self.topics()["hidden"], 0)

    def test_erasing_a_customer_keeps_the_count_and_leads_to_nobody(self):
        customer = self.talker()
        visitor = lambda: self.rows("SELECT visitor FROM companion_activity WHERE kind LIKE 'topic:%'")[0]["visitor"]
        before = visitor()
        reference = self.rows("SELECT reference FROM pack_orders")[0]["reference"]
        self.assertEqual(self.call("DELETE", f"/api/companion/orders/{reference}/person").status_code, 200)
        self.assertEqual(self.topics()["hidden"], 1)
        self.assertNotEqual(visitor(), before)

    def test_facts_are_still_learnt_when_the_topic_is_missing(self):
        customer = self.talker()
        self.learnt = {"facts": ["喜欢爬山"], "followups": []}
        customer.say("我喜欢爬山")
        self.assertIn("喜欢爬山", str(self.rows("SELECT text FROM companion_memories")[0]["text"]))


class TopicPolicyTests(PublicHarness):
    def test_a_new_release_adds_the_topics_to_the_saved_policy_once_and_fans_agree_again(self):
        old = "我自己的开头。\n" + chat_terms.PRIVACY.replace(chat_terms.TOPICS_USE, chat_terms.OLD_USE)
        self.assertNotIn("话题", old)
        self.execute("UPDATE chat_terms SET content_json=json_set(content_json,'$.privacy',?)", (old,))
        self.assertIn("话题", " ".join(self.companion()["advice"]))
        version = lambda: self.rows("SELECT updated_at FROM chat_terms")[0]["updated_at"]
        before = version()
        self.start_app(self.settings)
        self.csrf = self.login()
        after = version()
        self.assertGreater(after, before)
        saved = self.client.get(ADMIN + "/api/companion/terms").json()["privacy"]
        self.assertEqual(saved, old.replace(chat_terms.OLD_USE, chat_terms.TOPICS_USE))
        self.assertNotIn("话题", " ".join(self.companion()["advice"]))
        self.start_app(self.settings)
        self.assertEqual(version(), after)


@unittest.skipUnless(scripts.NODE, "Node is needed to run the page scripts")
class TopicPageTests(unittest.TestCase):
    def page(self, topics):
        from test_companion_stats_page import StatsPageTests
        script = StatsPageTests.OPEN.replace("const ctx =", "report.topics = data.topics; const ctx =")
        return scripts.run(script + "return root.innerHTML;", topics=topics, js=str(scripts.ROOT / "app/admin_static/companion_stats.js"))

    def test_the_screen_shows_each_topic_and_warns_what_it_does_not_prove(self):
        html = self.page({"least": 10, "hidden": 2, "shown": [{"id": "her_life", "label": "她的生活", "people": 64, "replies": 31, "returned": 32, "paid": 16, "up": 9, "votes": 10}]})
        for words in ("聊什么", "她的生活", "64", "31", "50.0%", "25.0%", "90.0%", "2 个话题", "不代表"):
            self.assertIn(words, html)

    def test_the_screen_says_when_the_list_does_not_fit(self):
        shown = [{"id": "other", "label": "其他", "people": 40, "replies": 5, "returned": 1, "paid": 0, "up": 0, "votes": 0}]
        html = self.page({"least": 10, "hidden": 0, "other": 0.45, "missing": ["星座<b>"], "shown": shown})
        for words in ("45.0%", "话题分类不够用", "星座&lt;b&gt;"):
            self.assertIn(words, html)
        self.assertNotIn("话题分类不够用", self.page({"least": 10, "hidden": 0, "other": 0.1, "missing": [], "shown": shown}))

    def test_no_topic_yet_is_said_plainly(self):
        html = self.page({"least": 10, "hidden": 0, "shown": []})
        self.assertIn("还没有话题数据", html)
