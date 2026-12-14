import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402
from sources import panel  # noqa: E402

T0 = datetime(2026, 12, 14, 12, 0, 0).astimezone()


def at(sec):
    return datetime.fromtimestamp(T0.timestamp() + sec).astimezone().isoformat(timespec="seconds")


class PanelSourceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(panel, "FILE", os.path.join(tmp.name, "answers.jsonl"))
        p.start()
        self.addCleanup(p.stop)

    def add(self, row):
        common.append_jsonl(panel.FILE, row)

    def poll(self, sub, sec):
        return panel.poll(sub, now=T0.timestamp() + sec, hold=30)

    def test_click_waits_for_the_undo_window(self):
        sub = {}
        self.add({"ask_id": "a-1", "choice": "send", "at": at(0)})
        self.assertEqual(self.poll(sub, 10), [])
        self.assertEqual(sub["read"], 0)  # not read yet: the panel still offers Undo
        rows = self.poll(sub, 31)
        self.assertEqual([(r["ask_id"], r["key"]) for r in rows], [("a-1", "panel:0")])
        self.assertEqual(sub["read"], 1)

    def test_undone_click_never_goes_out(self):
        sub = {}
        self.add({"ask_id": "a-1", "choice": "send", "at": at(0)})
        self.add({"ask_id": "a-1", "undo": True, "at": at(5)})
        self.add({"ask_id": "a-1", "choice": "free", "text": "send, cc Mike", "at": at(20)})
        self.assertEqual(self.poll(sub, 31), [])  # the undone click and its undo are dropped, the new one waits
        rows = self.poll(sub, 51)
        self.assertEqual([r["text"] for r in rows], ["send, cc Mike"])

    def test_undo_after_read_goes_out(self):
        sub = {}
        self.add({"ask_id": "a-1", "choice": "send", "at": at(0)})
        self.poll(sub, 31)
        panel.ack(sub, "1")
        self.add({"ask_id": "a-1", "undo": True, "at": at(32)})
        rows = self.poll(sub, 70)
        self.assertEqual([(r["ask_id"], r.get("undo")) for r in rows], [("a-1", True)])


if __name__ == "__main__":
    unittest.main()
