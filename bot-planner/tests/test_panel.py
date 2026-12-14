import json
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
from tests.test_board import sample  # noqa: E402

KEY = "k3y"


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        for obj, name, path in ((asks, "FILE", "asks.jsonl"), (panel, "ANSWERS", "panel/answers.jsonl"),
                                (panel, "SEEN", "panel/seen.json"), (panel, "BOARD", "board.json"),
                                (panel, "STATUS", "status.json"), (panel, "HANDOFFS", "handoffs.jsonl")):
            p = mock.patch.object(obj, name, os.path.join(d, path))
            p.start()
            self.addCleanup(p.stop)
        self.tabs = {}
        p = mock.patch.object(panel, "live_tabs", lambda run=None: self.tabs)
        p.start()
        self.addCleanup(p.stop)
        real = panel.common.setting
        self.hand = True
        p = mock.patch.object(panel.common, "setting",
                              lambda k, d=None, conf=None: self.hand if k == "handoff.enabled" else real(k, d, conf))
        p.start()
        self.addCleanup(p.stop)
        panel._flash.update(at=0, text="")

    def put_board(self, b=None):
        with open(panel.BOARD, "w") as f:
            json.dump(b or sample(), f)

    def test_wrong_key_403(self):
        self.assertEqual(panel.handle_get("/?k=no", KEY)[0], 403)
        self.assertEqual(panel.handle_post("/answer?k=no", "ask_id=rebuild", KEY)[0], 403)
        self.assertEqual(common.read_jsonl(panel.ANSWERS), [])

    def test_no_board_message(self):
        code, html = panel.handle_get(f"/?k={KEY}", KEY)
        self.assertEqual(code, 200)
        self.assertIn("first rebuild is running", html)

    def test_now_shows_reason_and_breadcrumb(self):
        self.put_board()
        html = panel.render(KEY, view="now")
        self.assertIn("why t2", html)
        self.assertIn("Beta launch 01-15 › caps on 4 tenants", html)
        self.assertLess(html.index("quota 429s"), html.index("caps on 4 tenants"))

    def test_tree_has_no_goal_group(self):
        self.put_board()
        html = panel.render(KEY, view="tree")
        self.assertIn("No goal", html)
        self.assertIn("orphan", html)

    def test_timeline(self):
        self.put_board()
        html = panel.render(KEY, view="timeline")
        self.assertLess(html.index("2026-12-05"), html.index("2026-12-07"))

    def test_proposal_card_rendered(self):
        self.put_board()
        asks.add({"key": "p:1", "kind": "proposal", "title": "Create a ticket for the mux work?",
                  "options": [{"label": "Create", "action": "create"}, {"label": "No", "action": "no"}],
                  "recommended": 0})
        html = panel.render(KEY, view="now")
        self.assertIn("Create a ticket for the mux work?", html)
        self.assertIn('value="create"', html)

    def test_rebuild_button_posts_answer(self):
        self.put_board()
        self.assertIn('name="ask_id" value="rebuild"', panel.render(KEY, view="now"))
        code, _ = panel.handle_post(f"/answer?k={KEY}", "ask_id=rebuild&choice=rebuild", KEY)
        self.assertEqual(code, 303)
        self.assertEqual(common.read_jsonl(panel.ANSWERS)[0]["ask_id"], "rebuild")

    def test_escapes_titles(self):
        b = sample()
        b["items"][0]["title"] = "<img src=x onerror=alert(1)>"
        self.put_board(b)
        html = panel.render(KEY, view="now")
        self.assertNotIn("<img src=x", html)

    def test_view_param(self):
        self.put_board()
        code, html = panel.handle_get(f"/?k={KEY}&view=tree", KEY)
        self.assertIn('class="tab on" href="/?view=tree', html)

    def test_no_hand_to_agent_when_handoffs_are_off(self):
        self.put_board()
        self.hand = False
        html = panel.render(KEY, view="now")
        self.assertNotIn("Hand to agent", html)
        self.assertIn("quota 429s", html)

    def test_hand_to_agent_ticket_box_ticked_without_jira(self):
        b = sample()
        b["items"][1]["links"] = [{"kind": "jira", "ref": "ABC-1", "url": "", "title": ""}]
        self.put_board(b)
        html = panel.render(KEY, view="now")
        self.assertIn('value="item:t1"', html)
        t1 = html[html.index('value="item:t1"'):]
        t2 = html[html.index('value="item:t2"'):]
        self.assertTrue(t1[:t1.index("</form>")].count(" checked") == 1)
        self.assertNotIn(" checked", t2[:t2.index("</form>")])

    def test_hand_to_agent_posts_ticket_and_returns_to_view(self):
        self.put_board()
        code, loc = panel.handle_post(f"/answer?k={KEY}", "ask_id=item%3At1&choice=agent&ticket=1&text=go",
                                      KEY, referer=f"http://127.0.0.1:8772/?view=item&id=t1&k={KEY}")
        self.assertEqual(code, 303)
        self.assertEqual(loc, f"/?view=item&id=t1&k={KEY}")
        row = common.read_jsonl(panel.ANSWERS)[0]
        self.assertEqual((row["ask_id"], row["choice"], row["ticket"], row["text"]), ("item:t1", "agent", True, "go"))
        panel.handle_post(f"/answer?k={KEY}", "ask_id=item%3At2&choice=agent", KEY)
        self.assertFalse(common.read_jsonl(panel.ANSWERS)[1]["ticket"])

    def test_item_view_lists_what_is_left(self):
        b = sample()
        b["items"].append(dict(b["items"][2], id="t6", title="finished kid", status="done"))
        self.put_board(b)
        code, html = panel.handle_get(f"/?k={KEY}&view=item&id=t1", KEY)
        self.assertEqual(code, 200)
        self.assertIn("caps on 4 tenants", html)
        self.assertIn("subtask of t1", html)
        self.assertIn("Left: 1", html)
        self.assertNotIn("finished kid", html)
        self.assertIn("No such item", panel.render(KEY, "item", {"id": ["zzz"]}))

    def test_handed_item_shows_agent_and_go_to_tab(self):
        self.put_board()
        common.append_jsonl(panel.HANDOFFS, {"item": "t1", "tab": "ab12", "name": "caps"})
        self.tabs = {"ab12": {"id": "ab12", "name": "caps", "status": "working"}}
        html = panel.render(KEY, view="now")
        t1 = html[html.index("caps on 4 tenants"):]
        t1 = t1[:t1.index('class="row"') if 'class="row"' in t1 else len(t1)]
        self.assertIn("with agent · caps · working", t1)
        self.assertIn('name="tab" value="ab12"', t1)
        self.assertNotIn('value="item:t1"', html)
        self.assertIn('value="item:t2"', html)

    def test_tab_link_to_a_live_tab_counts_and_exited_does_not(self):
        b = sample()
        b["items"][1]["links"] = [{"kind": "tab", "ref": "quota tab", "url": "", "title": ""}]
        self.put_board(b)
        self.tabs = {"cd34": {"id": "cd34", "name": "quota tab", "status": "ready"}}
        self.assertIn('name="tab" value="cd34"', panel.render(KEY, view="now"))
        self.tabs["cd34"]["status"] = "exited"
        self.assertIn('value="item:t2"', panel.render(KEY, view="now"))

    def test_goto_activates_tab_or_says_why_not(self):
        self.put_board()
        self.tabs = {"ab12": {"id": "ab12", "name": "caps", "status": "ready"}}
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0 if len(calls) == 1 else 2, stdout="", stderr="unknown command activate")
        self.assertTrue(panel.goto("ab12", run=run))
        self.assertEqual(calls[0][1:], ["tab", "activate", "ab12"])
        self.assertFalse(panel.goto("ab12", run=run))
        self.assertIn("tab activate", panel.render(KEY, view="now"))
        self.assertFalse(panel.goto("zz", run=run))
        code, _ = panel.handle_post(f"/goto?k={KEY}", "tab=zz", KEY)
        self.assertEqual(code, 303)
        self.assertEqual(panel.handle_post("/goto?k=bad", "tab=ab12", KEY)[0], 403)

    def test_page_updates_in_place(self):
        self.put_board()
        html = panel.render(KEY, view="now")
        self.assertIn('<div id="live">', html)
        self.assertNotIn("location.replace", html)

    def test_item_click_locks_card_until_handoff_logged(self):
        self.put_board()
        panel.handle_post(f"/answer?k={KEY}", "ask_id=item%3At1&choice=agent&ticket=1", KEY)
        html = panel.render(KEY, view="now")
        self.assertNotIn('value="item:t1"><input type="text"', html)  # no Hand to agent form, only the lock
        self.assertIn("Planner is working on: <b>Hand to agent · with ticket</b>", html)
        self.assertIn('action="/undo?k=', html)  # the waiter has not read it yet
        panel.handle_post(f"/answer?k={KEY}", "ask_id=item%3At1&choice=agent", KEY)  # a second click
        self.assertEqual(len(common.read_jsonl(panel.ANSWERS)), 1)
        common.append_jsonl(panel.HANDOFFS, {"item": "t1", "at": "2099-01-01T00:00:00+04:00", "error": "tab died"})
        html = panel.render(KEY, view="now")
        self.assertIn('value="item:t1"', html)
        self.assertIn("Last handoff failed: tab died", html)

    def test_item_click_undone_before_read(self):
        self.put_board()
        panel.handle_post(f"/answer?k={KEY}", "ask_id=item%3At1&choice=agent&text=use+staging", KEY)
        panel.handle_post(f"/undo?k={KEY}", "ask_id=item%3At1", KEY)
        html = panel.render(KEY, view="now")
        self.assertIn('value="item:t1"><input type="text"', html)  # the form is back
        self.assertNotIn("Planner is working on", html)

    def test_proposal_click_locks_card_while_open(self):
        self.put_board()
        a = asks.add({"key": "p:1", "kind": "proposal", "title": "Park it?",
                      "options": [{"label": "Park", "action": "park"}, {"label": "No", "action": "no"}],
                      "recommended": 0})
        panel.handle_post(f"/answer?k={KEY}", f"ask_id={a['id']}&choice=park&text=why", KEY)
        html = panel.render(KEY, view="now")
        self.assertIn("Planner is working on: <b>Park — “why”</b>", html)
        self.assertNotIn('value="park"', html)
        panel.handle_post(f"/answer?k={KEY}", f"ask_id={a['id']}&choice=no", KEY)
        self.assertEqual(len(common.read_jsonl(panel.ANSWERS)), 1)
        asks.answer(a["id"], {"choice": "park"})
        panel.handle_post(f"/answer?k={KEY}", f"ask_id={a['id']}&choice=no", KEY)  # closed: ignored
        self.assertEqual(len(common.read_jsonl(panel.ANSWERS)), 1)

    def test_rebuild_click_locks_until_newer_board(self):
        self.put_board()
        panel.handle_post(f"/answer?k={KEY}", "ask_id=rebuild&choice=rebuild", KEY)
        self.assertIn("Planner is working on: <b>Rebuild now</b>", panel.render(KEY, view="now"))
        b = sample()
        b["built"] = "2099-01-01T00:00:00+04:00"
        self.put_board(b)
        self.assertIn('value="rebuild"', panel.render(KEY, view="now"))


if __name__ == "__main__":
    unittest.main()
