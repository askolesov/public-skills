import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import asks  # noqa: E402
import common  # noqa: E402
import handoff  # noqa: E402


REAL_TAB_STATE_ON = handoff.tab_state_on  # setUp replaces it

class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for obj, name, path in ((asks, "FILE", "asks.jsonl"), (handoff, "HANDLED", "handled.jsonl"),
                                (handoff, "BRIEFS", "handoffs")):
            p = mock.patch.object(obj, name, os.path.join(self.tmp.name, path))
            p.start()
            self.addCleanup(p.stop)
        for obj, name, val in ((handoff, "workdir", lambda: None), (handoff, "tab_state_on", lambda: True),
                               (handoff, "conf", lambda: {"enabled": True, "group": "now", "ask_tab_state": True})):
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": "/mux"})
        p.start()
        self.addCleanup(p.stop)
        self.calls = []

    def fake(self, starts_after=1):
        """A claude-mux stand-in: the tab turns `working` after `starts_after` sends."""
        sends = []

        def run(args, **kw):
            self.calls.append(args)
            cmd = args[2]
            out = ""
            if cmd == "new":
                out = "abc123\tclaude\t#41 fix\n"
            elif cmd == "send":
                sends.append(args[4])
            elif cmd == "list":
                st = "working" if len(sends) >= starts_after else "ready"
                out = f"  in progress/  (group 1)\n    abc123  claude  {st}  #41 fix  /x\n"
            return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")
        return run, sends

    def test_opens_tab_sends_pointer_and_logs(self):
        a = asks.add({"key": "k1", "title": "Alice: #41", "url": "https://github.com/acme/x/pull/1"})
        run, sends = self.fake()
        r = handoff.handoff(a["id"], "#41 fix", "Fix the thing.\nLine two", run=run, sleep=lambda s: None)
        self.assertEqual(r["tab"], "abc123")
        new = self.calls[0]
        self.assertEqual(new[1:4], ["tab", "new", "claude"])
        self.assertEqual(new[new.index("--group") + 1], "now")
        self.assertNotIn("--message", new)
        self.assertEqual(open(r["brief"]).read(), "Fix the thing.\nLine two")
        self.assertEqual(sends, [f"Load the tab-state skill and keep this tab's note current; then read your brief in {r['brief']} and do what it says."])
        rows = common.read_jsonl(handoff.HANDLED)
        self.assertIn("handed a-1", rows[0]["what"])
        self.assertEqual(rows[0]["link"], "https://github.com/acme/x/pull/1")

    def test_resends_once_when_tab_does_not_start(self):
        a = asks.add({"key": "k1", "title": "x"})
        run, sends = self.fake(starts_after=2)
        handoff.handoff(a["id"], "x", "do it", run=run, sleep=lambda s: None)
        self.assertEqual(len(sends), 2)

    def test_never_starts_is_an_error_not_logged(self):
        a = asks.add({"key": "k1", "title": "x"})
        run, sends = self.fake(starts_after=99)
        with self.assertRaises(RuntimeError):
            handoff.handoff(a["id"], "x", "do it", run=run, sleep=lambda s: None)
        self.assertEqual(common.read_jsonl(handoff.HANDLED), [])

    def test_empty_brief_refused_nothing_opened(self):
        a = asks.add({"key": "k1", "title": "x"})
        with self.assertRaises(ValueError):
            handoff.handoff(a["id"], "x", "  \n", run=self.fake()[0])
        self.assertEqual(self.calls, [])

    def test_unknown_ask_refused(self):
        with self.assertRaises(ValueError):
            handoff.handoff("a-99", "x", "do it", run=self.fake()[0])

    def test_tab_state_needs_tab_note_in_claude_mux(self):
        with mock.patch.object(handoff, "conf", lambda: {"ask_tab_state": True}):
            self.assertTrue(REAL_TAB_STATE_ON({"commands": ["new", "note", "send"]}))
            self.assertFalse(REAL_TAB_STATE_ON({"commands": ["new", "send"]}))
            self.assertFalse(REAL_TAB_STATE_ON({}))
        with mock.patch.object(handoff, "conf", lambda: {"ask_tab_state": False}):
            self.assertFalse(REAL_TAB_STATE_ON({"commands": ["note"]}))

    def test_pointer_without_tab_state(self):
        self.assertEqual(handoff.pointer("/b.md", tab_state=False), "Read your brief in /b.md and do what it says.")

    def test_refused_without_claude_mux_but_brief_kept(self):
        a = asks.add({"key": "k1", "title": "x"})
        with mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": ""}):
            with self.assertRaises(RuntimeError) as e:
                handoff.handoff(a["id"], "x", "do it", run=self.fake()[0])
        self.assertIn("brief is kept", str(e.exception))
        self.assertEqual(self.calls, [])

    def test_failed_tab_not_logged(self):
        a = asks.add({"key": "k1", "title": "x"})

        def run_fail(args, **kw):
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="no such group")
        with self.assertRaises(RuntimeError):
            handoff.handoff(a["id"], "x", "do it", run=run_fail, sleep=lambda s: None)
        self.assertEqual(common.read_jsonl(handoff.HANDLED), [])


if __name__ == "__main__":
    unittest.main()
