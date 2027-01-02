"""The admin's own notes for link tags: what ?src=01 stands for, shown wherever the channel is."""
import unittest

from test_page_admin import ADMIN
from test_page_scripts import NODE, StatsScriptTests as Tab
from test_stats import StatsHarness


class SourceNoteTests(StatsHarness):
    def note(self, source, note, status=200):
        self.report()   # logs in
        csrf = self.client.get(ADMIN + "/api/me").json()["csrf_token"]
        response = self.client.put(ADMIN + "/api/sources/note", json={"source": source, "note": note},
                                   headers={"X-CSRF-Token": csrf, "Origin": self.settings.app_url})
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def arrive(self, src):
        visitor = self.other_client()
        self.assertEqual(self.post("/api/stats/event", {"collection_id": "alpha", "kind": "view", "src": src}, visitor).status_code, 204)
        return visitor

    def labels(self):
        return {s["source"]: s["label"] for s in self.report()["sources"]}

    def test_a_note_is_shown_next_to_the_tag_and_can_be_changed_or_cleared(self):
        self.arrive("01")
        self.assertEqual(self.labels(), {"01": "01"})
        self.note(" 01 ", " 小红书 第一篇笔记 ")
        self.assertEqual(self.labels(), {"01": "01（小红书 第一篇笔记）"})
        self.assertEqual(self.report()["source_notes"], {"01": "小红书 第一篇笔记"})
        self.note("01", "置顶笔记")
        self.assertEqual(self.labels(), {"01": "01（置顶笔记）"})
        self.note("01", "  ")
        self.assertEqual((self.labels(), self.report()["source_notes"]), ({"01": "01"}, {}))

    def test_a_note_can_be_written_before_the_first_visitor_and_capitals_do_not_matter(self):
        self.note("Note-A", "群公告")
        self.arrive("note-a")
        self.assertEqual(self.labels(), {"note-a": "note-a（群公告）"})

    def test_a_known_channel_and_a_linking_site_can_have_a_note_too(self):
        self.arrive("douyin")
        self.note("douyin", "主号简介")
        self.note("blog.example.org", "朋友的博客")
        self.assertEqual(self.labels(), {"douyin": "抖音（主号简介）"})

    def test_an_order_shows_the_note_of_its_channel(self):
        visitor = self.arrive("01")
        self.buy_demo(client=visitor)
        self.note("01", "置顶笔记")
        csrf = self.client.get(ADMIN + "/api/me").json()["csrf_token"]
        found = self.client.post(ADMIN + "/api/orders/search", json={}, headers={"X-CSRF-Token": csrf, "Origin": self.settings.app_url}).json()
        order = self.client.get(f"{ADMIN}/api/orders/{found['orders'][0]['reference']}").json()
        self.assertEqual(order["customer"]["source"], "01（置顶笔记）")

    def test_a_tag_no_link_can_carry_is_refused(self):
        for source in ("", "a b", "direct", "unrecorded", "x" * 101):
            with self.subTest(source=source):
                self.note(source, "x", 422)
        self.note("01", "x" * 61, 422)
        self.assertEqual(self.report()["source_notes"], {})

    def test_only_the_admin_can_write_notes(self):
        response = self.client.put(ADMIN + "/api/sources/note", json={"source": "01", "note": "x"}, headers={"Origin": self.settings.app_url})
        self.assertIn(response.status_code, (401, 403))


@unittest.skipUnless(NODE, "Node is needed to run the browser scripts")
class SourceNoteTabTests(StatsHarness):
    OPEN, open = Tab.OPEN, Tab.open

    def test_the_tab_lists_the_notes_and_saves_one(self):
        self.post("/api/stats/event", {"collection_id": "alpha", "kind": "view", "src": "01"}, self.other_client())
        stats = {**self.report(), "source_notes": {"02": "<img src=x>"}}
        result = self.open("""
          const html = b.find('#app').innerHTML;
          b.serve({[`PUT ${data.base}/api/sources/note`]: {source_notes: {}}, [`GET ${data.base}/api/stats`]: data.stats});
          const form = b.find('#sourceNote');
          form.elements = {source: {value: '01'}, note: {value: '置顶笔记'}};
          form.closest = s => s === '#sourceNote' ? form : null;
          await b.fire(document, 'submit', {target: form});
          return {html, sent: b.calls.filter(c => c.key.startsWith('PUT')).map(c => [c.key, c.body])};
        """, stats=stats)
        for part in ('data-source-note="01"', 'data-source-note="02"', "&lt;img src=x&gt;"):
            self.assertIn(part, result["html"])
        self.assertNotIn("<img src=x>", result["html"])
        self.assertEqual(result["sent"], [[f"PUT {ADMIN}/api/sources/note", {"source": "01", "note": "置顶笔记"}]])


del Tab   # or its own tests would run here again
