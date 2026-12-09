import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import asks  # noqa: E402
import common  # noqa: E402
import notify  # noqa: E402
import wait  # noqa: E402


class EscalationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for obj, name, val in ((asks, "FILE", os.path.join(self.tmp.name, "asks.jsonl")),
                               (common, "DATA", self.tmp.name)):
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.pushes = []
        p = mock.patch.object(notify, "push", side_effect=lambda text, **kw: self.pushes.append(text))
        p.start()
        self.addCleanup(p.stop)

    def test_pushes_once_after_the_wait(self):
        state = {}
        a = asks.add({"key": "k1", "title": "x"})
        t0 = wait.parse_iso(a["created"])
        wait.escalate(state, t0 + 14 * 60, after_min=15)
        self.assertEqual(self.pushes, [])
        wait.escalate(state, t0 + 16 * 60, after_min=15)
        wait.escalate(state, t0 + 17 * 60, after_min=15)
        self.assertEqual(len(self.pushes), 1)
        self.assertIn("1 thing", self.pushes[0])

    def test_not_when_panel_seen_recently(self):
        a = asks.add({"key": "k1", "title": "x"})
        t0 = wait.parse_iso(a["created"])
        common.save(wait.seen_path(), {"at": t0 + 10 * 60})
        wait.escalate({}, t0 + 16 * 60, after_min=15)
        self.assertEqual(self.pushes, [])

    def test_zero_switches_it_off(self):
        a = asks.add({"key": "k1", "title": "x"})
        wait.escalate({}, wait.parse_iso(a["created"]) + 99999, after_min=0)
        self.assertEqual(self.pushes, [])

    def test_builtin_sources(self):
        self.assertEqual(sorted(m.NAME for m in wait.BUILTIN), ["github", "panel", "slack", "tick"])


if __name__ == "__main__":
    unittest.main()
