import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402
import ledger  # noqa: E402


def iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name in ("DECISIONS", "ANSWERS"):
            p = mock.patch.object(ledger, name, os.path.join(self.tmp.name, name.lower() + ".jsonl"))
            p.start()
            self.addCleanup(p.stop)

    def test_decide_fills_at(self):
        ledger.decide({"source": "slack", "topics": ["jira:II-5495"], "answer": "Mark seen"})
        (entry,) = common.read_jsonl(ledger.DECISIONS)
        self.assertTrue(entry["at"].endswith("Z"))

    def test_lookup_by_any_topic(self):
        ledger.decide({"at": iso(2), "topics": ["pr:acme/x#1"], "answer": "approve"})
        ledger.decide({"at": iso(1), "topics": ["jira:ABC-1", "card:7"], "answer": "close"})
        ledger.decide({"at": iso(0), "topics": ["card:8"], "answer": "other"})
        found = ledger.lookup(["card:7", "pr:acme/x#1"])
        self.assertEqual([d["answer"] for d in found], ["close", "approve"])

    def test_lookup_skips_corrupt_line(self):
        ledger.decide({"at": iso(0), "topics": ["card:7"], "answer": "close"})
        with open(ledger.DECISIONS, "a") as f:
            f.write('{"at": "2026-10-29T0')
        self.assertEqual([d["answer"] for d in ledger.lookup(["card:7"])], ["close"])

    def test_prune_drops_older_than_30_days(self):
        ledger.decide({"at": iso(31), "topics": ["card:1"], "answer": "old"})
        ledger.decide({"at": iso(29), "topics": ["card:2"], "answer": "new"})
        ledger.prune()
        self.assertEqual([d["answer"] for d in common.read_jsonl(ledger.DECISIONS)], ["new"])

    def test_misses_selects_only_signal(self):
        base = {"at": iso(0), "followed_recommendation": True, "dismissed": False, "kind": "new", "free_text": None}
        ledger.answer(dict(base, question="fine"))
        ledger.answer(dict(base, question="overridden", followed_recommendation=False))
        ledger.answer(dict(base, question="typed", free_text="handled already"))
        ledger.answer(dict(base, question="dismissed", dismissed=True))
        ledger.answer(dict(base, question="needless", kind="already-handled"))
        ledger.answer(dict(base, question="old miss", at=iso(10), followed_recommendation=False))
        got = [a["question"] for a in ledger.misses(since=iso(5))]
        self.assertEqual(got, ["overridden", "typed", "dismissed", "needless"])

    def test_cli_lookup_prints_json(self):
        ledger.decide({"at": iso(0), "topics": ["card:7"], "answer": "close"})
        with mock.patch("sys.stdout") as stdout:
            ledger.main(["lookup", "card:7"])
        printed = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertEqual(json.loads(printed)[0]["answer"], "close")


if __name__ == "__main__":
    unittest.main()


class LedgerFixTest(LedgerTest):
    def test_lookup_skips_non_object_line(self):
        ledger.decide({"at": iso(0), "topics": ["card:7"], "answer": "close"})
        with open(ledger.DECISIONS, "a") as f:
            f.write("123\n[1,2]\n")
        self.assertEqual([d["answer"] for d in ledger.lookup(["card:7"])], ["close"])
