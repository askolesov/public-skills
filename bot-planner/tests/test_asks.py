import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import asks  # noqa: E402


def ask(**kw):
    base = {"key": "slack:1", "from": "person:alice", "title": "Alice: ship today?", "body": "…",
            "options": [{"label": "Send", "action": "send"}], "recommended": 0, "topics": []}
    base.update(kw)
    return base


class AsksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(asks, "FILE", os.path.join(self.tmp.name, "asks.jsonl"))
        p.start()
        self.addCleanup(p.stop)

    def test_add_assigns_id_and_open(self):
        a = asks.add(ask())
        self.assertEqual(a["id"], "a-1")
        self.assertEqual(a["status"], "open")
        self.assertIn("created", a)
        self.assertEqual(asks.add(ask(key="slack:2"))["id"], "a-2")

    def test_add_same_key_returns_existing(self):
        first = asks.add(ask())
        self.assertEqual(asks.add(ask(title="again"))["id"], first["id"])
        asks.close(first["id"], "expired")
        again = asks.add(ask())
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(again["status"], "expired")
        self.assertEqual(len(asks.open_asks()), 0)

    def test_answer_closed_returns_none(self):
        a = asks.add(ask())
        self.assertEqual(asks.answer(a["id"], {"choice": "send"})["status"], "answered")
        self.assertIsNone(asks.answer(a["id"], {"choice": "send"}))
        self.assertIsNone(asks.answer("a-99", {"choice": "send"}))

    def test_by_topic_finds_open_pr_ask(self):
        a = asks.add(ask(key="gh:rr:acme/x#1", topics=["pr:acme/x#1"]))
        asks.add(ask(key="slack:3", topics=["jira:ABC-1"]))
        self.assertEqual([x["id"] for x in asks.by_topic(["pr:acme/x#1"])], [a["id"]])
        asks.close(a["id"], "answered")
        self.assertEqual(asks.by_topic(["pr:acme/x#1"]), [])

    def test_open_asks_reflects_last_line(self):
        a = asks.add(ask())
        b = asks.add(ask(key="slack:2", urgent=True))
        asks.close(a["id"], "auto", "approved")
        self.assertEqual([x["id"] for x in asks.open_asks()], [b["id"]])

    def test_add_without_key_rejected(self):
        with self.assertRaises(ValueError):
            asks.add({"title": "no key"})
        with self.assertRaises(ValueError):
            asks.add({"key": "", "title": "empty key"})

    def test_update_merges_fields_into_open_ask(self):
        a = asks.add(ask())
        self.assertEqual(asks.update(a["id"], {"push_id": "m-7"})["push_id"], "m-7")
        self.assertEqual(asks.open_asks()[0]["push_id"], "m-7")
        self.assertEqual(asks.by_push_id("m-7")["id"], a["id"])

    def test_add_from_stdin(self):
        import io, json
        with mock.patch("sys.stdin", io.StringIO(json.dumps(ask(title="don't break")))), \
                mock.patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(asks.main(["add", "-"]), 0)
        self.assertEqual(json.loads(out.getvalue())["title"], "don't break")

    def test_answer_and_close_from_stdin(self):
        import io, json
        a = asks.add(ask())
        text = "no $(touch /tmp/x) 'wait' for Bob"
        with mock.patch("sys.stdin", io.StringIO(json.dumps({"choice": "free", "text": text}))), \
                mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(asks.main(["answer", a["id"], "-"]), 0)
        self.assertEqual(asks._all()[a["id"]]["answer"]["text"], text)
        b = asks.add(ask(key="k2"))
        with mock.patch("sys.stdin", io.StringIO("gone: it's done\n")), mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(asks.main(["close", b["id"], "expired", "-"]), 0)
        self.assertEqual(asks._all()[b["id"]]["status"], "expired")


if __name__ == "__main__":
    unittest.main()
