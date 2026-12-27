"""Choosing whom to talk to: the shared page with every uploader's card, and each uploader's own introduction."""
from app import chat_terms
from test_companion_look import LookHarness
from test_page_admin import ADMIN


class ChooseHarness(LookHarness):
    def open_up(self, *slugs):
        for slug in slugs or ("alpha-collection", "beta-collection"):
            if not self.companion(slug)["saved"]:
                self.save_persona(slug)
            self.finish_setup(slug)
            self.assertEqual(self.call("PUT", f"/api/companion/stage?slug={slug}", {"stage": "preview"}).status_code, 200)

    def chooser(self):
        return self.client.get(ADMIN + "/api/companion/chooser").json()

    def arrange(self, **changes):
        return self.call("PUT", "/api/companion/chooser", {**self.chooser()["chooser"], **changes})

    def cards(self, slug="alpha-collection"):
        response = self.call("POST", f"/api/companion/choose?slug={slug}")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def ids(self, slug="alpha-collection"):
        return [card["slug"].split("-")[0] for card in self.cards(slug)["cards"]]


class ChooserTests(ChooseHarness):
    def test_only_uploaders_who_are_ready_and_switched_on_can_be_chosen(self):
        self.open_up("alpha-collection")
        self.assertEqual(self.ids(), ["alpha"])
        self.open_up("beta-collection")
        self.assertEqual(self.ids(), ["alpha", "beta"])
        self.call("PUT", "/api/companion/stage?slug=beta-collection", {"stage": "off"})
        self.assertEqual(self.ids(), ["alpha"])

    def test_the_one_whose_page_the_fan_came_from_is_first_then_the_admins_order(self):
        self.open_up()
        self.assertEqual(self.ids("beta-collection"), ["beta", "alpha"])
        self.open_up("gamma-collection") if any(u["id"] == "gamma" for u in self.chooser()["uploaders"]) else None
        self.assertEqual(self.arrange(order=["beta", "alpha"]).status_code, 200)
        self.assertEqual([u["id"] for u in self.chooser()["uploaders"]][:2], ["beta", "alpha"])

    def test_the_admin_can_leave_someone_out_but_her_own_page_still_leads_to_her(self):
        self.open_up()
        self.arrange(hidden=["beta"])
        self.assertEqual(self.ids(), ["alpha"])
        self.assertEqual(self.ids("beta-collection"), ["beta", "alpha"])

    def test_a_card_says_what_unlocking_costs_or_what_is_left(self):
        self.open_up()
        card = self.cards()["cards"][0]
        self.assertEqual((card["unlocked"], card["left"], card["unlock"]["price_cents"], len(card["tags"])), (False, 0, 990, 2))
        fan = self.call("POST", "/api/companion/enter?slug=alpha-collection").json()["fan"]["id"]
        self.call("POST", f"/api/companion/fans/{fan}/orders", {"kind": "unlock", "id": "a" * 32, "replies": 20, "price_cents": 990})
        self.assertEqual([(c["unlocked"], c["left"]) for c in self.cards()["cards"]], [(True, 20), (False, 0)])

    def test_it_starts_from_a_template_and_can_be_changed_or_switched_off(self):
        usual = self.chooser()["chooser"]
        self.assertTrue(usual["on"] and usual["title"] and usual["text"])
        self.open_up()
        self.assertEqual(self.arrange(on=False, title="想和谁聊").status_code, 200)
        shown = self.cards()["chooser"]
        self.assertEqual((shown["on"], shown["title"]), (False, "想和谁聊"))
        for change in ({"title": " "}, {"title": "长" * 13}, {"text": "长" * 81}):
            self.assertEqual(self.arrange(**change).status_code, 422)

    def test_the_admin_sees_who_cannot_be_shown_and_why(self):
        self.open_up("alpha-collection")
        rows = {u["id"]: u for u in self.chooser()["uploaders"]}
        self.assertEqual((rows["alpha"]["open"], rows["alpha"]["unlock_cents"]), (True, 990))
        self.assertFalse(rows["beta"]["open"])
        self.assertIn("人设", rows["beta"]["missing"])

    def test_a_page_that_is_not_public_yet_is_on_nobody_elses_list_and_the_admin_is_told(self):
        self.open_up()
        self.execute("UPDATE creators SET status='removed' WHERE id='beta'")
        self.assertEqual(self.ids(), ["alpha"])
        row = next(u for u in self.chooser()["uploaders"] if u["id"] == "beta")
        self.assertEqual((row["open"], row["missing"]), (False, "公开主页"))

    def test_only_an_admin_with_csrf_can_use_it(self):
        self.assertEqual(self.other_client().get(ADMIN + "/api/companion/chooser").status_code, 401)
        self.assertEqual(self.call("PUT", "/api/companion/chooser", self.chooser()["chooser"], csrf="wrong").status_code, 403)
        self.assertEqual(self.call("POST", "/api/companion/choose?slug=alpha-collection", client=self.other_client()).status_code, 401)


class IntroTests(ChooseHarness):
    def write(self, slug="alpha-collection", **changes):
        return self.call("PUT", f"/api/companion/intro?slug={slug}", {**self.companion(slug)["intro"], **changes})

    def test_it_starts_from_a_draft_that_can_be_saved_as_it_stands(self):
        self.edit("alpha-collection", lambda c: c["profile"].update(bio="爱散步，<b>也爱拍云</b>。", tags=["#脚控", "#散步"]))
        intro = self.companion()["intro"]
        self.assertIn("也爱拍云", intro["bio"])
        self.assertNotIn("脚控", str(intro))   # her page's tags are for her page
        self.assertEqual(self.write().status_code, 200)

    def test_each_uploader_has_her_own_and_it_is_what_a_fan_sees(self):
        picture = self.picture()
        self.assertEqual(self.write(line="来聊聊云", tags=["爱拍云", "慢热", "散步"], media=picture, y=20).status_code, 200)
        self.open_up()
        shown = self.call("POST", "/api/companion/enter?slug=alpha-collection").json()["intro"]
        self.assertEqual((shown["line"], shown["media"], shown["y"]), ("来聊聊云", picture, 20))
        mine, other = self.cards()["cards"]
        self.assertEqual((mine["line"], mine["tags"], mine["picture"]), ("来聊聊云", ["爱拍云", "慢热"], picture))
        self.assertNotEqual(other["line"], "来聊聊云")

    def test_what_makes_no_sense_or_is_not_hers_is_refused(self):
        theirs = self.picture("beta-collection")
        for change in ({"line": ""}, {"line": "长" * 21}, {"tags": []}, {"tags": ["一", "二", "三", "四", "五", "六"]}, {"tags": ["同", "同"]}, {"bio": "长" * 121}, {"chat": []}, {"chat": [{"me": True, "text": ""}]}, {"chat": [{"me": True, "text": "长" * 41}]}, {"chat": [{"me": True, "text": "一"}] * 7}, {"heading": ""}, {"show": "video"}, {"show": "picture"}, {"note": "长" * 201}, {"show": "picture", "picture": theirs},
                       {"media": theirs}, {"y": 101}, {"button": "长" * 7}, {"bio": "加微信号 abc12345"}, {"line": "我就是本人"}):
            with self.subTest(change=change):
                self.assertEqual(self.write(**change).status_code, 422)

    def test_the_sample_chat_can_be_any_few_messages_or_something_else(self):
        chat = [{"me": False, "text": "你先说"}, {"me": False, "text": "我听着呢"}]
        self.assertEqual(self.write(heading="先听听她怎么说", chat=chat).status_code, 200)
        intro = self.companion()["intro"]
        self.assertEqual((intro["show"], intro["heading"], intro["chat"]), ("chat", "先听听她怎么说", chat))
        picture = self.picture()
        for change in ({"show": "text", "note": "晚上十点后\n聊得最久。"}, {"show": "picture", "picture": picture}, {"show": "none"}):
            self.assertEqual(self.write(**change).status_code, 200)
            self.assertEqual(self.companion()["intro"]["show"], change["show"])
        self.assertEqual(self.companion()["intro"]["note"], "晚上十点后\n聊得最久。")   # kept while something else is shown

    def test_three_messages_saved_before_are_still_there(self):
        self.write()
        self.execute("UPDATE personas SET intro_json=?", ('{"media": null, "y": 40, "line": "旧的", "tags": ["一"], "bio": "旧简介", "talk": ["甲", "乙", "丙"], "button": "解锁"}',))
        intro = self.companion()["intro"]
        self.assertEqual(intro["chat"], [{"me": True, "text": "甲"}, {"me": False, "text": "乙"}, {"me": True, "text": "丙"}])
        self.assertNotIn("talk", intro)
        self.assertEqual(self.write().status_code, 200)

    def test_nothing_may_make_her_sound_underage(self):
        for change in ({"bio": "放学路上看到一只猫"}, {"tags": ["高中生"]}, {"line": "软萌萝莉"}, {"note": "还在上高中"}, {"heading": "放学后聊"}, {"chat": [{"me": False, "text": "刚放学"}]}):
            with self.subTest(change=change):
                refused = self.write(**change)
                self.assertEqual(refused.status_code, 422)
                self.assertIn("未成年", refused.json()["detail"])

    def test_the_draft_leaves_out_talk_about_paying(self):
        self.edit("alpha-collection", lambda c: c["profile"].update(bio="爱散步。私信收不到收款码，所以挪到这儿来～"))
        self.assertEqual(self.companion()["intro"]["bio"], "爱散步。")

    def test_a_page_that_mentions_school_does_not_end_up_in_the_draft(self):
        self.edit("alpha-collection", lambda c: c["profile"].update(bio="放学以后就来这里。"))
        self.assertNotIn("放学", self.companion()["intro"]["bio"])
        self.assertEqual(self.write().status_code, 200)


class WordsAboutFreeRepliesTests(ChooseHarness):
    """Texts from before the unlock fee promised free replies. None of that may reach a fan now."""

    def test_the_usual_texts_promise_nothing_free(self):
        self.assertNotIn("免费", str(self.look()) + str(self.client.get(ADMIN + "/api/companion/terms").json()))

    def test_an_old_usual_text_that_was_saved_is_brought_up_to_date_and_the_admins_own_words_stay(self):
        def old(look):
            look["texts"]["ended"] = "免费体验已经用完。想继续聊的话，可以购买回复："
            look["texts"]["lines"][3] = "先免费聊 {免费条数} 条，之后可以购买回复。"
            look["texts"]["lines"][4] = "我自己写的一条"
            look["box"]["text"] = "先免费聊 {免费条数} 条"
        self.assertEqual(self.restyle(old).status_code, 200)
        look = self.look()
        self.assertNotIn("免费", str(look))
        self.assertEqual(look["texts"]["lines"][4], "我自己写的一条")

    def test_an_agreement_that_still_promises_free_replies_must_be_confirmed_again(self):
        self.finish_setup()
        old = chat_terms.AGREEMENT.replace(chat_terms.PAYING, chat_terms.OLD_PAYING)
        self.assertNotEqual(old, chat_terms.AGREEMENT)
        self.execute("UPDATE chat_terms SET content_json=json_set(content_json,'$.agreement',?)", (old,))
        terms = self.client.get(ADMIN + "/api/companion/terms").json()
        self.assertIn(chat_terms.PAYING, terms["agreement"])
        undone = lambda: [i["id"] for i in self.companion()["ready"] if not i["done"]]
        self.assertEqual(undone(), ["terms"])
        self.call("PUT", "/api/companion/terms", terms)
        self.assertEqual(undone(), [])
