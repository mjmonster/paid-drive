"""How an uploader's AI chat looks and what its page says: set per uploader in the portal, seen only by an admin."""
from copy import deepcopy

from test_companion import TuningHarness
from test_page_admin import ADMIN


class LookHarness(TuningHarness):
    def look(self, slug="alpha-collection"):
        return self.companion(slug)["look"]

    def restyle(self, change, slug="alpha-collection", **options):
        look = deepcopy(self.look(slug))
        change(look)
        return self.call("PUT", f"/api/companion/look?slug={slug}", look, **options)

    def picture(self, slug="alpha-collection"):
        response = self.upload(self.csrf, kind="private") if slug == "alpha-collection" else self.client.post(
            ADMIN + f"/api/uploads?slug={slug}&kind=private", content=PICTURE, headers={"X-CSRF-Token": self.csrf, "Origin": self.settings.app_url})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]


from test_page_admin import PNG as PICTURE   # noqa: E402  (read by picture() above)


class LookTests(LookHarness):
    def test_nobody_has_to_set_anything(self):
        look = self.look()
        self.assertEqual((look["background"]["source"], look["box"]["source"]), ("cover", "cover"))
        self.assertFalse(look["box"]["on"])
        self.assertIn("AI", look["texts"]["lines"][0])
        self.assertIn("法律", look["texts"]["lines"][2])

    def test_each_uploader_has_their_own(self):
        self.save_persona("beta-collection")
        def change(look):
            look["background"].update(source="gradient", gradient="pine", dim=30)
            look["box"].update(on=True, title="来聊聊", x=10, y=300, w=200, h=80)
            look["texts"]["placeholder"] = "跟我说说"
        self.assertEqual(self.restyle(change).status_code, 200)
        mine, other = self.look(), self.look("beta-collection")
        self.assertEqual((mine["background"]["gradient"], mine["box"]["title"], mine["box"]["x"], mine["texts"]["placeholder"]), ("pine", "来聊聊", 10, "跟我说说"))
        self.assertEqual((other["background"]["source"], other["box"]["on"], other["texts"]["placeholder"]), ("cover", False, "说点什么…"))
        self.save_persona(style="更短")
        self.assertEqual(self.look(), mine)

    def test_an_uploaded_picture_must_be_hers(self):
        mine, theirs = self.picture(), self.picture("beta-collection")
        for part in ("background", "box"):
            with self.subTest(part=part):
                self.assertEqual(self.restyle(lambda l: l[part].update(source="upload", media=mine)).status_code, 200)
                for wrong in (theirs, None, "missing"):
                    self.assertEqual(self.restyle(lambda l: l[part].update(source="upload", media=wrong)).status_code, 422)

    def test_values_that_make_no_sense_are_refused(self):
        for part, change in (("background", {"dim": 71}), ("background", {"blur": -1}), ("background", {"x": 101}), ("background", {"gradient": "red;"}),
                             ("background", {"source": "https://x"}), ("background", {"bubbles": "pink"}), ("box", {"w": 123}), ("box", {"h": 161}),
                             ("box", {"x": 300, "w": 170}), ("box", {"y": 700, "h": 100}), ("box", {"title": ""}), ("box", {"title": "长" * 31}), ("texts", {"lines": ["只有一条"]})):
            with self.subTest(change=change):
                self.assertEqual(self.restyle(lambda l: l[part].update(change)).status_code, 422)

    def test_the_notice_always_says_it_is_an_ai_and_mentions_the_law(self):
        def line(number, text):
            return self.restyle(lambda l: l["texts"]["lines"].__setitem__(number, text))
        self.assertIn("AI", line(0, "和你聊天的是她").json()["detail"])
        self.assertIn("法律", line(2, "随便聊").json()["detail"])
        self.assertEqual(line(0, "对面是 AI，不是真人").status_code, 200)

    def test_what_is_said_about_the_ai_can_be_edited_but_must_say_it_is_one(self):
        self.assertIn("AI", self.look()["texts"]["about"])
        self.assertEqual(self.restyle(lambda l: l["texts"].update(about="她是 AI，不是真人。")).status_code, 200)
        self.assertIn("AI", self.restyle(lambda l: l["texts"].update(about="她是我本人的朋友")).json()["detail"])

    def test_a_look_saved_with_the_old_agree_button_still_loads_and_saves(self):
        self.restyle(lambda l: None)
        self.execute("UPDATE personas SET look_json=json_set(look_json,'$.texts.button','同意并开始')")
        self.assertNotIn("button", self.look()["texts"])
        self.assertEqual(self.restyle(lambda l: None).status_code, 200)

    def test_the_texts_never_claim_to_be_her_or_give_away_what_is_sold(self):
        self.edit("alpha-collection", lambda c: c["contact"].update(wechat_id="wx-alpha-88"))
        for text in ("我就是本人哦", "加我 wx-alpha-88", "别离开我"):
            with self.subTest(text=text):
                self.assertEqual(self.restyle(lambda l: l["box"].update(text=text)).status_code, 422)
                self.assertEqual(self.restyle(lambda l: l["texts"].update(ended=text)).status_code, 422)

    def test_it_needs_a_saved_persona_and_a_logged_in_admin(self):
        self.assertEqual(self.restyle(lambda l: None, "beta-collection").status_code, 409)
        self.assertEqual(self.restyle(lambda l: None, client=self.other_client()).status_code, 401)
        self.assertEqual(self.restyle(lambda l: None, csrf="wrong").status_code, 403)


class PreviewLookTests(LookHarness):
    def shown(self):
        self.finish_setup()
        self.call("PUT", "/api/companion/stage?slug=alpha-collection", {"stage": "preview"})
        return self.call("POST", "/api/companion/enter?slug=alpha-collection").json()

    def test_the_preview_gets_the_look_and_her_page_as_a_visitor_sees_it(self):
        def page(content):
            content["contact"]["wechat_id"] = "wx-alpha-88"
            content["posts"][1]["hidden_text"] = "付费内容在这里哦哦"
        self.edit("alpha-collection", page)
        self.tune(trial_rounds=7)
        shown = self.shown()
        self.assertEqual(shown["look"], self.look())
        self.assertEqual(shown["trial_rounds"], 7)
        self.assertEqual(shown["model"], "cn-model")
        text = str(shown)
        self.assertNotIn("wx-alpha-88", text)
        self.assertNotIn("付费内容在这里", text)

    def test_customer_service_is_always_there_and_a_missing_qr_code_is_pointed_out(self):
        support = self.shown()["support"]
        self.assertTrue(support["title"] and support["text"])
        self.assertIsNone(support["qr"])
        self.assertIn("二维码", " ".join(self.companion()["advice"]))
        qr = self.upload(self.csrf).json()["id"]
        self.edit("alpha-collection", lambda c: c["support"].update(qr=qr, text="加客服微信"))
        support = self.shown()["support"]
        self.assertIn(qr, support["qr"])
        self.assertEqual((support["text"], self.companion()["advice"]), ("加客服微信", []))

    def test_a_page_saved_before_customer_service_existed_still_opens(self):
        self.edit("alpha-collection", lambda c: None)   # saved once, so there is a stored page
        with self.app.state.db.connection() as con:
            con.execute("UPDATE pages SET content_json=json_remove(content_json, '$.support')")
            self.assertGreater(con.execute("SELECT count(*) FROM pages").fetchone()[0], 0)
        self.assertIn("二维码", " ".join(self.companion()["advice"]))
        self.assertTrue(self.shown()["support"]["text"])

    def test_the_preview_shows_only_the_free_pictures(self):
        items = self.shown()["items"]
        self.assertEqual(len(items), 3)
        self.assertEqual(self.client.get(items[0]["url"]).status_code, 200)

    def test_her_public_page_does_not_change(self):
        visitor = self.other_client()
        seen = lambda: visitor.get("/api/bootstrap", params={"slug": "alpha-collection"}).json()
        before = seen()
        self.restyle(lambda l: l["box"].update(on=True))
        self.shown()
        self.assertEqual(seen(), before)
