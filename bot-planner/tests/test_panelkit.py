"""panelkit — the panel look and behaviour both bots share. Like panelkit.py, the same file in both skills."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, HERE)
import tests  # noqa: E402,F401  (isolates config and data)

import panelkit as pk  # noqa: E402

class CardTest(unittest.TestCase):
    ASK = {"id": "a-1", "title": "Ship it?", "from": "Alice", "created": "2026-12-07T14:02:00+04:00",
           "body": "<b>x</b>", "options": [{"label": "No", "action": "no"}, {"label": "Yes", "action": "yes"}],
           "recommended": "yes"}

    def test_recommended_first_and_dark_by_index_or_action(self):
        for rec in ("yes", 1):
            html = pk.ask_card(dict(self.ASK, recommended=rec), "k", "secretary")
            self.assertIn('value="yes" class=rec>', html)
            self.assertLess(html.index(">Yes<"), html.index(">No<"))

    def test_enter_in_text_box_submits_answer_not_recommended(self):
        html = pk.ask_card(self.ASK, "k", "secretary")
        first = html.index('<button')
        self.assertTrue(html.startswith('<button name="choice" value="free"', first))

    def test_mermaid_pinned_with_integrity(self):
        self.assertNotIn("mermaid@11/", pk.MERMAID_JS)
        self.assertIn('s.integrity="sha384-', pk.MERMAID_JS)
        self.assertRegex(pk.MERMAID_URL, r"mermaid@\d+\.\d+\.\d+/")

    def test_escapes_and_free_answer_and_handoff(self):
        html = pk.ask_card(self.ASK, "k", "secretary")
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", html)
        self.assertIn('value="free">Answer<', html)
        self.assertIn('value="agent">Hand to agent<', html)
        self.assertNotIn("Hand to agent", pk.ask_card(self.ASK, "k", "planner", handoff=False))

    def test_ticket_box_order_text_ticket_button(self):
        html = pk.hand_form("k", "item:t1", "planner", ticket=True)
        self.assertLess(html.index('name="text"'), html.index('name="ticket" value="1" checked'))
        self.assertLess(html.index('name="ticket"'), html.index('value="agent"'))
        card = pk.ask_card(self.ASK, "k", "secretary")
        self.assertLess(card.index('name="ticket"'), card.index('value="agent"'))

    def test_click_locks_card_with_who_what_and_since(self):
        r = {"ask_id": "a-1", "choice": "yes", "text": "after lunch", "at": "2026-12-07T14:05:09+04:00"}
        html = pk.ask_card(self.ASK, "k", "secretary", sent=r)
        self.assertIn("⏳ Secretary is working on: <b>Yes — “after lunch”</b>", html)
        self.assertIn("· since 14:05", html)
        self.assertNotIn("<button", html)
        self.assertIn("Hand to agent · with ticket", pk.hand_form("k", "item:t", "planner",
                                                                   sent={"choice": "agent", "ticket": True}))
        self.assertIn("Planner is working on: <b>Rebuild now</b>",
                      pk.button_form("k", "rebuild", "rebuild", "Rebuild now", "planner", sent={"choice": "rebuild"}))

    def test_failed_handoff_shown_above_form(self):
        html = pk.hand_form("k", "item:t1", "planner", error="tab died")
        self.assertLess(html.index("Last handoff failed: tab died"), html.index("<form"))

    def test_only_http_links(self):
        self.assertNotIn("javascript", pk.ask_card(dict(self.ASK, url="javascript:alert(1)"), "k", "s"))
        self.assertIn('href="https://x/1"', pk.ask_card(dict(self.ASK, url="https://x/1"), "k", "s"))


class PendingTest(unittest.TestCase):
    def test_answer_counts_while_open_until_reopened(self):
        asks = [{"id": "a-1", "created": "2026-12-07T10:00"}, {"id": "a-2", "created": "2026-12-07T10:00"}]
        answers = [{"ask_id": "a-1", "at": "2026-12-07T11:00"}, {"ask_id": "a-3", "at": "2026-12-07T11:00"}]
        self.assertEqual(list(pk.pending_asks(asks, answers)), ["a-1"])
        asks[0]["reopened"] = "2026-12-07T12:00"
        self.assertEqual(pk.pending_asks(asks, answers), {})

    def test_answer_row_ticket_only_for_agent(self):
        self.assertTrue(pk.answer_row({"ask_id": "a", "choice": "agent", "ticket": "1"})["ticket"])
        self.assertFalse(pk.answer_row({"ask_id": "a", "choice": "agent"})["ticket"])
        self.assertNotIn("ticket", pk.answer_row({"ask_id": "a", "choice": "yes", "ticket": "1"}))


class PageTest(unittest.TestCase):
    def test_title_and_count(self):
        html = pk.page("secretary", "k", 3, "sum", "")
        self.assertIn("<title>secretary · 3</title>", html)
        self.assertIn("<b>3</b> need you", html)
        html = pk.page("planner", "k", 0, "", "")
        self.assertIn("<title>planner</title>", html)
        self.assertNotIn("need you", html)

    def test_live_swap_keeps_view_scroll_and_details(self):
        html = pk.page("planner", "k", 0, "", "")
        self.assertEqual(html.count('id="live"'), 1)
        for bit in ("scrollTo(0,y)", "location.search", "details"):
            self.assertIn(bit, html)
        for bad in ("location.reload", "location.replace", 'http-equiv="refresh"'):
            self.assertNotIn(bad, html)

    def test_needs_you_empty_state(self):
        self.assertIn("Nothing needs you.", pk.needs_you([]))

    def test_flash_shows_for_a_minute(self):
        pk.flash("That tab is gone.")
        self.assertIn("That tab is gone.", pk.page("p", "k", 0, "", ""))
        pk._flash["at"] = 0
        self.assertNotIn("That tab is gone.", pk.page("p", "k", 0, "", ""))

    def test_back_to_keeps_view_and_item_only(self):
        self.assertEqual(pk.back_to("http://h/?view=item&id=t1&k=old&x=1", "K"), "/?view=item&id=t1&k=K")
        self.assertEqual(pk.back_to("", "K"), "/?k=K")

    def test_seen_only_on_a_real_look(self):
        with tempfile.TemporaryDirectory() as d:
            seen = os.path.join(d, "panel", "seen.json")
            pk.get_seen("/?k=x&auto=1", seen)
            self.assertFalse(os.path.exists(seen))
            pk.get_seen("/?k=x", seen)
            self.assertTrue(os.path.exists(seen))

    def test_key(self):
        self.assertTrue(pk.ok_key("/?k=s", "s"))
        self.assertFalse(pk.ok_key("/?k=x", "s"))
        self.assertFalse(pk.ok_key("/?k=", ""))


class MuxTest(unittest.TestCase):
    def test_open_tab_passes_cwd_only_when_given(self):
        calls, sends = [], []

        def run(args, **kw):
            calls.append(args)
            if args[2] == "send":
                sends.append(args)
            out = {"new": "t9\tclaude\n", "list": f"  t9  claude  {'working' if sends else 'ready'}  x\n"}
            return subprocess.CompletedProcess(args, 0, stdout=out.get(args[2], ""), stderr="")
        self.assertEqual(pk.open_tab("x", "now", "go", "/cs", run, lambda s: None), "t9")
        self.assertEqual(calls[0][calls[0].index("--cwd") + 1], "/cs")
        calls.clear()
        sends.clear()
        pk.open_tab("x", "now", "go", None, run, lambda s: None)
        self.assertNotIn("--cwd", calls[0])

    def test_open_tab_without_group_and_makes_a_missing_one(self):
        calls, groups = [], set()

        def run(args, **kw):
            calls.append(args[2:])
            if args[2] == "group":
                groups.add(args[4])
                return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
            if args[2] == "new" and "--group" in args and args[args.index("--group") + 1] not in groups:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr='no group "work"')
            out = {"new": "t9\tclaude\n", "list": "  t9  claude  working  x\n"}
            return subprocess.CompletedProcess(args, 0, stdout=out.get(args[2], ""), stderr="")
        self.assertEqual(pk.open_tab("x", None, "go", None, run, lambda s: None), "t9")
        self.assertNotIn("--group", calls[0])
        calls.clear()
        self.assertEqual(pk.open_tab("x", "work", "go", None, run, lambda s: None), "t9")
        self.assertEqual(calls[1], ["group", "new", "work", "--top"])
        self.assertEqual(groups, {"work"})

    def test_activate_flashes_when_it_cannot(self):
        pk._flash.update(at=0, text="")
        run = mock.Mock(return_value=mock.Mock(returncode=2, stdout="", stderr="unknown command"))
        self.assertFalse(pk.activate("t1", {"t1": {}}, run))
        self.assertIn("tab activate", pk._flash["text"])
        self.assertFalse(pk.activate("zz", {"t1": {}}, run))
        self.assertEqual(pk._flash["text"], "That tab is gone.")


if __name__ == "__main__":
    unittest.main()


class RichTextTest(unittest.TestCase):
    def test_markdown_renders(self):
        h = pk.md("**Advice:** see `a<b` and [PR](https://e.com/1).\n\n1. one\n2. two\n- *x*\n\n```\nx < y\n```")
        for part in ("<b>Advice:</b>", "<code>a&lt;b</code>", '<a href="https://e.com/1" target="_blank">PR</a>',
                     "<ol><li>one</li><li>two</li></ol>", "<ul><li><i>x</i></li></ul>", '<pre class="code">x &lt; y</pre>'):
            self.assertIn(part, h)

    def test_links_bare_and_slack(self):
        h = pk.md_inline("see https://e.com/p/2. and <https://s.com/x|thread>")
        self.assertIn('<a href="https://e.com/p/2" target="_blank">https://e.com/p/2</a>.', h)
        self.assertIn('<a href="https://s.com/x" target="_blank">thread</a>', h)

    def test_never_passes_html_or_other_schemes(self):
        h = pk.md("<script>alert(1)</script> [x](javascript:alert(1)) <img src=x onerror=1>")
        self.assertNotIn("<script", h)
        self.assertNotIn("<img", h)
        self.assertNotIn('href="javascript', h)

    def test_snake_case_is_not_italic(self):
        self.assertNotIn("<i>", pk.md_inline("ws_max_subscriptions_per_connection and a_b_c"))

    def test_card_body_is_rich(self):
        a = {"id": "a-1", "title": "t", "body": "**bold** line\nsecond", "options": []}
        self.assertIn("<p><b>bold</b> line<br>second</p>", pk.ask_card(a, "k", "secretary"))
