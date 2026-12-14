import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import asks  # noqa: E402
import common  # noqa: E402
import panel  # noqa: E402

KEY = "sekret"


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        for obj, name, path in ((asks, "FILE", "asks.jsonl"), (panel, "ANSWERS", "panel/answers.jsonl"),
                                (panel, "SEEN", "panel/seen.json"), (panel, "HANDLED", "handled.jsonl"),
                                (panel, "DIGEST", "digest.jsonl"), (panel, "STATUS", "status.json"),
                                (panel, "CURSORS", "cursors.json")):
            p = mock.patch.object(obj, name, os.path.join(d, path))
            p.start()
            self.addCleanup(p.stop)
        real = panel.common.setting
        p = mock.patch.object(panel.common, "setting",
                              lambda k, d=None, conf=None: True if k == "handoff.enabled" else real(k, d, conf))
        p.start()
        self.addCleanup(p.stop)

    def test_wrong_key_403_nothing_written(self):
        code, _ = panel.handle_post("/answer?k=nope", "ask_id=a-1&choice=send", KEY)
        self.assertEqual(code, 403)
        self.assertEqual(common.read_jsonl(panel.ANSWERS), [])
        code, _ = panel.handle_get("/", KEY)
        self.assertEqual(code, 403)

    def test_post_appends_answer_line(self):
        asks.add({"key": "1", "title": "x"})
        code, _ = panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=send&text=after+16%3A00", KEY)
        self.assertEqual(code, 303)
        rows = common.read_jsonl(panel.ANSWERS)
        self.assertEqual([(r["ask_id"], r["choice"], r["text"]) for r in rows], [("a-1", "send", "after 16:00")])
        self.assertIn("at", rows[0])

    def test_get_updates_seen(self):
        code, _ = panel.handle_get(f"/?k={KEY}", KEY)
        self.assertEqual(code, 200)
        self.assertGreater(common.load(panel.SEEN, {}).get("at", 0), 0)

    def test_render_orders_urgent_first(self):
        asks.add({"key": "1", "title": "Routine thing"})
        asks.add({"key": "2", "title": "Prod is down", "urgent": True})
        html = panel.render(KEY)
        self.assertLess(html.index("Prod is down"), html.index("Routine thing"))

    def test_render_escapes_html(self):
        asks.add({"key": "1", "title": "x", "body": "<script>alert(1)</script>"})
        html = panel.render(KEY)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_mermaid_block_rendered_only_when_present(self):
        asks.add({"key": "1", "title": "plain"})
        self.assertNotIn('class="mermaid"', panel.render(KEY))
        asks.add({"key": "2", "title": "big PR", "mermaid": "graph LR; A-->B"})
        html = panel.render(KEY)
        self.assertIn('class="mermaid"', html)
        self.assertIn("graph LR; A--&gt;B", html)

    def test_buttons_recommended_first(self):
        asks.add({"key": "1", "title": "x", "recommended": 1,
                  "options": [{"label": "Skip", "action": "skip"}, {"label": "Send", "action": "send"}]})
        html = panel.render(KEY)
        self.assertLess(html.index(">Send<"), html.index(">Skip<"))

    def test_recommended_by_action_name(self):
        asks.add({"key": "1", "title": "x", "recommended": "send",
                  "options": [{"label": "Skip", "action": "skip"}, {"label": "Send", "action": "send"}]})
        html = panel.render(KEY)
        self.assertIn('value="send" class=rec>', html)
        self.assertLess(html.index(">Send<"), html.index(">Skip<"))

    def test_no_handoff_button_when_handoffs_are_off(self):
        asks.add({"key": "1", "title": "plain"})
        with mock.patch.object(panel.common, "setting", lambda k, d=None: False):
            self.assertNotIn("Hand to agent", panel.render(KEY))

    def test_tab_note_count_on_page(self):
        asks.add({"key": "1", "title": "x"})
        html = panel.render(KEY)
        self.assertIn('data-open="1"', html)
        self.assertIn("window.claudeMux.can.note", html)

    def test_handoff_button_and_ticket_preset(self):
        asks.add({"key": "1", "title": "plain"})
        html = panel.render(KEY)
        self.assertIn('value="agent">Hand to agent<', html)
        self.assertNotIn("checked", html)
        asks.add({"key": "2", "title": "ends in a PR", "ticket": True})
        self.assertIn('name="ticket" value="1" checked', panel.render(KEY))

    def test_post_agent_records_ticket(self):
        for k in "123":
            asks.add({"key": k, "title": k})
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=agent&text=use+tailnet&ticket=1", KEY)
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-2&choice=agent&text=", KEY)
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-3&choice=send&ticket=1", KEY)
        rows = common.read_jsonl(panel.ANSWERS)
        self.assertEqual([r.get("ticket") for r in rows], [True, False, None])
        self.assertEqual(rows[0]["text"], "use tailnet")

    def test_second_click_ignored(self):
        asks.add({"key": "1", "title": "x"})
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=send", KEY)
        code, _ = panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=skip", KEY)
        self.assertEqual(code, 303)
        self.assertEqual([r["choice"] for r in common.read_jsonl(panel.ANSWERS)], ["send"])

    def test_answer_to_closed_or_unknown_ask_ignored(self):
        a = asks.add({"key": "1", "title": "x"})
        asks.close(a["id"], "expired")
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=send", KEY)
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-9&choice=send", KEY)
        self.assertEqual(common.read_jsonl(panel.ANSWERS), [])

    def test_answered_card_shows_working_without_buttons(self):
        asks.add({"key": "1", "title": "x", "options": [{"label": "Send it", "action": "send"}]})
        asks.add({"key": "2", "title": "y", "options": [{"label": "Skip", "action": "skip"}]})
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=send&text=after+lunch", KEY)
        html = panel.render(KEY)
        self.assertIn("Secretary is working on: <b>Send it — “after lunch”</b>", html)
        self.assertNotIn('value="send"', html)
        self.assertIn('value="skip"', html)  # the other ask keeps its buttons
        asks.update("a-1", {"reopened": "9999"})  # the session asked again
        self.assertIn('value="send"', panel.render(KEY))

    def test_undo_before_the_waiter_reads(self):
        asks.add({"key": "1", "title": "x", "options": [{"label": "Send it", "action": "send"}]})
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=send&text=after+lunch", KEY)
        self.assertIn('action="/undo?k=', panel.render(KEY))
        panel.handle_post(f"/undo?k={KEY}", "ask_id=a-1", KEY)
        html = panel.render(KEY)
        self.assertIn('value="send"', html)  # the buttons are back
        self.assertIn('value="after lunch"', html)  # with the text still typed in
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=send&text=after+lunch+and+cc+Mike", KEY)
        self.assertEqual([r.get("undo", False) for r in common.read_jsonl(panel.ANSWERS)], [False, True, False])

    def test_no_undo_once_the_waiter_read_it(self):
        asks.add({"key": "1", "title": "x", "options": [{"label": "Send it", "action": "send"}]})
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=send", KEY)
        common.save(panel.CURSORS, {"panel": {"read": 1}})
        self.assertNotIn('action="/undo?k=', panel.render(KEY))
        panel.handle_post(f"/undo?k={KEY}", "ask_id=a-1", KEY)
        self.assertEqual(len(common.read_jsonl(panel.ANSWERS)), 1)
        self.assertIn("Too late to undo", panel.render(KEY))

    def test_handoff_label(self):
        asks.add({"key": "1", "title": "x"})
        panel.handle_post(f"/answer?k={KEY}", "ask_id=a-1&choice=agent&ticket=1", KEY)
        self.assertIn("Hand to agent · with ticket", panel.render(KEY))

    def test_auto_refresh_does_not_mark_seen(self):
        code, _ = panel.handle_get(f"/?k={KEY}&auto=1", KEY)
        self.assertEqual(code, 200)
        self.assertEqual(common.load(panel.SEEN, {}), {})

    def test_post_seen_marks_seen(self):
        code, _ = panel.handle_post(f"/seen?k={KEY}", "", KEY)
        self.assertEqual(code, 204)
        self.assertGreater(common.load(panel.SEEN, {}).get("at", 0), 0)

    def test_live_swap_not_reload(self):
        html = panel.render(KEY)
        self.assertEqual(html.count('id="live"'), 1)
        self.assertNotIn("location.replace", html)  # a reload jumps to the top
        self.assertNotIn("location.reload", html)
        self.assertIn("scrollTo(0,y)", html)

    def test_no_meta_refresh(self):
        self.assertNotIn('http-equiv="refresh"', panel.render(KEY))

    def test_only_http_links(self):
        asks.add({"key": "1", "title": "x", "url": "javascript:alert(1)"})
        asks.add({"key": "2", "title": "y", "url": "https://github.com/acme/x/pull/1"})
        html = panel.render(KEY)
        self.assertNotIn("javascript:alert", html)
        self.assertIn('href="https://github.com/acme/x/pull/1"', html)


if __name__ == "__main__":
    unittest.main()
