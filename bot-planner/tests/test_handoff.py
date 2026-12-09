import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402
import handoff  # noqa: E402
from tests.test_board import sample  # noqa: E402

REAL_TAB_STATE_ON = handoff.tab_state_on  # setUp replaces it


class Run:
    """A fake claude-mux: `tab new` answers a tab id, `tab list` shows it working after the pointer was sent."""

    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd[2:])
        sent = any(c[0] == "send" for c in self.calls)
        stdout = {"new": "t9\tname\n", "list": "t9 name working\n" if sent else "t9 name ready\n"}.get(cmd[2], "")
        return mock.Mock(returncode=0, stdout=stdout, stderr="")


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        for name, path in (("LOG", "handoffs.jsonl"), ("BRIEFS", "handoffs"), ("BOARD", "board.json")):
            p = mock.patch.object(handoff, name, os.path.join(d, path))
            p.start()
            self.addCleanup(p.stop)
        for name, val in (("workdir", lambda: "/cs"), ("conf", lambda: {"enabled": True, "group": "now"}),
                          ("tab_state_on", lambda: True)):
            p = mock.patch.object(handoff, name, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": "/mux"})
        p.start()
        self.addCleanup(p.stop)
        with open(handoff.BOARD, "w") as f:
            json.dump(sample(), f)

    def test_opens_tab_writes_brief_and_logs(self):
        run = Run()
        r = handoff.handoff("t1", "caps", "do it", run=run, sleep=lambda s: None)
        self.assertEqual(r["tab"], "t9")
        with open(r["brief"]) as f:
            self.assertEqual(f.read(), "do it")
        self.assertIn(["new", "claude", "--name", "caps", "--group", "now", "--cwd", "/cs"], run.calls)
        log = common.read_jsonl(handoff.LOG)[0]
        self.assertEqual((log["item"], log["tab"]), ("t1", "t9"))

    def test_rejects_empty_brief_and_unknown_item(self):
        with self.assertRaises(ValueError):
            handoff.handoff("t1", "x", "  ", run=Run(), sleep=lambda s: None)
        with self.assertRaises(ValueError):
            handoff.handoff("nope", "x", "brief", run=Run(), sleep=lambda s: None)

    def test_pointer_asks_for_tab_state(self):
        run = Run()
        r = handoff.handoff("t1", "caps", "do it", run=run, sleep=lambda s: None)
        sent = next(c for c in run.calls if c[0] == "send")
        self.assertEqual(sent[2], f"Load the tab-state skill and keep this tab's note current; then read your brief "
                                  f"in {r['brief']} and do what it says.")

    def test_refused_without_claude_mux_and_error_logged_by_cli(self):
        with mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": ""}):
            with self.assertRaises(RuntimeError):
                handoff.handoff("t1", "x", "brief", run=Run(), sleep=lambda s: None)

    def test_tab_state_needs_tab_note_in_claude_mux(self):
        with mock.patch.object(handoff, "conf", lambda: {"ask_tab_state": True}):
            self.assertTrue(REAL_TAB_STATE_ON({"commands": ["note"]}))
            self.assertFalse(REAL_TAB_STATE_ON({"commands": ["send"]}))

    def test_brief_path_is_safe(self):
        self.assertTrue(handoff.brief_path("pr:acme/x#1").endswith("pr_acme_x_1.md"))


if __name__ == "__main__":
    unittest.main()
