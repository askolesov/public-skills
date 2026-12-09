import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

from sources import slack  # noqa: E402

ME = "U000ME"


def hit(ts, author, text, bot=False, channel="C000CHAN", thread=None):
    link = f"https://x.slack.com/archives/{channel}/p{ts.replace('.', '')}"
    if thread:
        link += f"?thread_ts={thread}&cid={channel}"
    return {"channel_id": channel, "message_ts": ts, "author_user_id": author, "author_name": author,
            "is_author_bot": bot, "content": text, "permalink": link, "channel_name": "infra"}


class FakeSlack:
    """Answers post() the way Slack would, from a list of search hits and later messages."""

    def __init__(self, hits, later=()):
        self.hits, self.later = hits, list(later)

    def __call__(self, method, data, token=None):
        if method == "assistant.search.context":
            if data["query"] == f"<@{ME}>":
                return {"ok": True, "results": {"messages": self.hits}}
            return {"ok": True, "results": {"messages": []}}
        if method in ("conversations.replies", "conversations.history"):
            return {"ok": True, "messages": self.later}
        raise AssertionError(method)


class SlackTest(unittest.TestCase):
    def setUp(self):
        conf = {"client_id": "123.456", "lookback_hours": 24}
        topics_conf = {"issue_projects": ["ABC"]}
        real = slack.common.setting
        for obj, name, val in ((slack, "access_token", lambda: ("tok", ME)),
                               (slack.common, "source_config", lambda n: conf),
                               (slack.common, "setting",
                                lambda k, d=None, conf=None: topics_conf if k == "topics" else real(k, d, conf))):
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)

    def sub(self):
        return {"cursor": 1793180000.0, "seen": [], "pending": {}}

    def test_poll_keeps_bot_and_tags_topics(self):
        relay = hit("1793185743.774049", "U000BOT",
                    f"<@{ME}> assigning it to you. Ticket: <https://acme.atlassian.net/browse/ABC-5496|ABC-5496>",
                    bot=True, thread="1793185723.163389")
        with mock.patch.object(slack, "post", FakeSlack([relay])):
            rows = slack.poll(self.sub())
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["source"], "slack")
        self.assertEqual(row["kind"], "slack")
        self.assertTrue(row["bot"])
        self.assertEqual(row["topics"], ["jira:ABC-5496"])
        self.assertEqual(row["thread_ts"], "1793185723.163389")
        self.assertEqual(row["why"], "mention")

    def test_poll_drops_own_message(self):
        mine = hit("1793185743.1", ME, f"<@{ME}> note to self")
        with mock.patch.object(slack, "post", FakeSlack([mine])):
            self.assertEqual(slack.poll(self.sub()), [])

    def test_poll_drops_answered(self):
        ask = hit("1793185743.2", "U000ALICE", f"<@{ME}> ok?")
        sub = self.sub()
        with mock.patch.object(slack, "post", FakeSlack([ask], later=[{"user": ME, "ts": "1793185800.0"}])):
            self.assertEqual(slack.poll(sub), [])
        self.assertIn("C000CHAN:1793185743.2", sub["seen"])

    def test_poll_skips_seen_and_pending(self):
        ask = hit("1793185743.3", "U000ALICE", f"<@{ME}> ok?")
        sub = self.sub()
        sub["seen"].append("C000CHAN:1793185743.3")
        with mock.patch.object(slack, "post", FakeSlack([ask])):
            self.assertEqual(slack.poll(sub), [])

    def test_ack_moves_pending_to_seen(self):
        sub = self.sub()
        sub["pending"] = {"a": {"key": "a", "ts": "1793185743.0"}, "b": {"key": "b", "ts": "1793185999.0"}}
        slack.ack(sub, "1793185800.000000")
        self.assertEqual(list(sub["pending"]), ["b"])
        self.assertIn("a", sub["seen"])
        self.assertEqual(sub["cursor"], 1793185800.0)

    def test_no_client_id_is_not_configured(self):
        with mock.patch.object(slack.common, "source_config", lambda n: {}):
            with self.assertRaises(slack.common.NotConfigured):
                slack.poll({})

    def test_first_poll_looks_back(self):
        sub = {}
        with mock.patch.object(slack, "post", FakeSlack([])), mock.patch.object(slack.time, "time", return_value=1e9):
            slack.poll(sub)
        self.assertEqual(sub["cursor"], 1e9)  # nothing found: the cursor moves to now

    def test_cursor_of(self):
        self.assertEqual(slack.cursor_of([{"ts": "1.5"}, {"ts": "2.25"}]), "2.250000")


if __name__ == "__main__":
    unittest.main()
