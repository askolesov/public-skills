import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import asks  # noqa: E402
import common  # noqa: E402
import notify  # noqa: E402


def at(hhmm):
    return time.mktime(time.strptime(f"2026-01-05 {hhmm}", "%Y-%m-%d %H:%M"))


class NotifyTest(unittest.TestCase):
    def conf(self, **kw):
        p = mock.patch.object(notify, "conf", lambda: kw)
        p.start()
        self.addCleanup(p.stop)

    def test_banner_and_push_from_stdin(self):
        import json
        got = {}
        with mock.patch.object(notify, "banner", lambda t, m, persistent=False, url=None: got.update(t=t, m=m, u=url) or "x"), \
                mock.patch.object(notify, "push", lambda text, urgent=False: got.update(p=text) or "id-1"), \
                mock.patch("sys.stdin", io.StringIO(json.dumps({"title": "Bob $(x)", "message": "it's `y`", "url": "http://u"}))), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(notify.main(["banner", "-"]), 0)
        self.assertEqual((got["t"], got["m"], got["u"]), ("Bob $(x)", "it's `y`", "http://u"))
        with mock.patch.object(notify, "push", lambda text, urgent=False: got.update(p=text) or "id-1"), \
                mock.patch("sys.stdin", io.StringIO(json.dumps({"text": "a-1: \"q\""}))), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(notify.main(["push", "-"]), 0)
        self.assertEqual(got["p"], 'a-1: "q"')
        self.assertEqual(out.getvalue().strip(), "id-1")

    def test_banner_terminal_notifier_opens_the_panel(self):
        self.conf(banner="terminal-notifier", terminal_notifier="/x/terminal-notifier")
        run = mock.Mock()
        self.assertEqual(notify.banner("Alice", "ship today?", url="http://127.0.0.1:1/?k=x", run=run),
                         "terminal-notifier")
        args = run.call_args[0][0]
        self.assertEqual(args[0], "/x/terminal-notifier")
        self.assertEqual(args[args.index("-open") + 1], "http://127.0.0.1:1/?k=x")
        self.assertIn(common.BOT, args)

    def test_banner_off(self):
        self.conf(banner="none")
        run = mock.Mock()
        self.assertIsNone(notify.banner("a", "b", run=run))
        run.assert_not_called()

    def test_osascript_quotes(self):
        self.conf(banner="osascript")
        run = mock.Mock()
        notify.banner('say "hi"', "it's", run=run)
        self.assertIn('\\"hi\\"', run.call_args[0][0][2])

    def test_push_command_template(self):
        self.conf(push_command=["mycli", "send", "--text={text}"])
        run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, stdout="m-42\nmore\n"))
        self.assertEqual(notify.push("a-3: x", run=run), "m-42")
        self.assertEqual(run.call_args[0][0], ["mycli", "send", "--text=a-3: x"])

    def test_no_push_channel(self):
        self.conf(push_command=[])
        run = mock.Mock()
        self.assertIsNone(notify.push("x", run=run))
        run.assert_not_called()

    def test_quiet_hours_wrap_midnight(self):
        self.assertTrue(notify.quiet(at("23:30"), ["22:00", "08:00"]))
        self.assertTrue(notify.quiet(at("07:59"), ["22:00", "08:00"]))
        self.assertFalse(notify.quiet(at("12:00"), ["22:00", "08:00"]))
        self.assertTrue(notify.quiet(at("13:00"), ["12:00", "14:00"]))
        self.assertFalse(notify.quiet(at("13:00"), []))

    def test_quiet_hours_hold_back_all_but_urgent(self):
        self.conf(banner="osascript", push_command=["p", "{text}"], quiet_hours=["00:00", "23:59"])
        run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, stdout="id\n"))
        with mock.patch.object(notify, "quiet", return_value=True):
            self.assertIsNone(notify.banner("a", "b", run=run))
            self.assertIsNone(notify.push("x", run=run))
            self.assertEqual(notify.push("x", urgent=True, run=run), "id")

    def test_face_writes_status(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(common, "DATA", d), \
                mock.patch.object(asks, "FILE", os.path.join(d, "asks.jsonl")):
            asks.add({"key": "1", "title": "x"})
            self.assertEqual(notify.face("did a thing"), {"open": 1})
            st = common.load(os.path.join(d, "status.json"), {})
        self.assertEqual(st["summary"], "1 open · did a thing")
        self.assertTrue(st["attention"])

    def test_cli(self):
        with mock.patch.object(notify, "banner", return_value=None) as b, \
                contextlib.redirect_stdout(io.StringIO()):
            notify.main(["banner", "--title", "Alice's DM", "--message", "don't 'quote'", "--urgent", "--url", "http://x"])
        b.assert_called_once_with("Alice's DM", "don't 'quote'", persistent=True, url="http://x")


if __name__ == "__main__":
    unittest.main()
