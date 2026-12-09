import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402
import wait  # noqa: E402
from sources import secretary  # noqa: E402
import waiter  # noqa: E402


class BuiltinTest(unittest.TestCase):
    def test_builtin_sources(self):
        self.assertEqual(sorted(m.NAME for m in wait.BUILTIN), ["panel", "secretary", "tick"])


class SecretarySourceTest(unittest.TestCase):
    def test_secretary_missing_folder_is_quiet(self):
        with mock.patch.object(secretary, "ROOT", "/nonexistent/secretary"):
            self.assertEqual(secretary.poll({}), [])

    def test_secretary_new_lines_one_event(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(secretary, "ROOT", d):
            common.append_jsonl(os.path.join(d, "handled.jsonl"), {"at": "t", "what": "approved x#1"})
            sub = {}
            self.assertEqual(secretary.poll(sub), [])  # first sight: start from the end
            common.append_jsonl(os.path.join(d, "handled.jsonl"), {"at": "t", "what": "approved x#2"})
            common.append_jsonl(os.path.join(d, "digest.jsonl"), {"at": "t", "text": "merged y#3"})
            rows = secretary.poll(sub)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["kind"], "secretary")
            self.assertEqual([line["file"] for line in rows[0]["lines"]], ["handled", "digest"])
            cursor = secretary.cursor_of(rows, sub)
            self.assertRegex(cursor, r"^[A-Za-z0-9_.+-]+$")  # shell-safe, no , ; = (parse_ack splits on , and =)
            parsed = waiter.parse_ack(f"tick=1,secretary={cursor}")
            secretary.ack(sub, parsed["secretary"])
            self.assertEqual(secretary.poll(sub), [])


if __name__ == "__main__":
    unittest.main()
