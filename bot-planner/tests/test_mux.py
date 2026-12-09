import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import mux  # noqa: E402

HELP = """claude-mux-backend tab: the tabs of this environment, from inside one.

  tab list [--json]                       the groups and tabs
  tab new [claude|terminal|browser]       a new tab
  tab info [TAB] [--json]                 everything about one tab
  tab note TAB TEXT…                      text shown after the tab's name
  tab rename TAB NAME                     rename a tab
  tab move TAB|GROUP [--group GROUP | --top] [--before REF | --after REF]
  tab set TAB [--url URL]
  tab activate TAB                        show a tab
  tab send TAB TEXT [--no-enter]          type TEXT into a tab
  tab group new NAME [--group GROUP | --top]
"""
CONF = {"panel": {"port": 8999, "key": "K"}, "mux": {"name": "secretary", "panel_tab": "secretary panel"}}


class Mux:
    def __init__(self, help_text=HELP, tabs=(), me_name="claude"):
        self.help, self.tabs, self.me_name, self.calls = help_text, list(tabs), me_name, []

    def __call__(self, args, **kw):
        self.calls.append(args[1:])
        cmd = args[2] if len(args) > 2 else ""
        out = ""
        if args[1:] == ["tab", "--help"]:
            out = self.help
        elif cmd == "info":
            out = json.dumps({"id": "me1", "name": self.me_name})
        elif cmd == "list":
            out = json.dumps({"tabs": self.tabs})
        elif cmd == "new":
            out = "pn1\tbrowser\tsecretary panel\n"
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")


class MuxTest(unittest.TestCase):
    def setUp(self):
        self.bin = tempfile.NamedTemporaryFile()
        self.addCleanup(self.bin.close)
        p = mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": self.bin.name})
        p.start()
        self.addCleanup(p.stop)

    def test_caps_from_help(self):
        c = mux.caps(Mux())
        for cmd in ("list", "new", "info", "note", "rename", "move", "activate", "send", "group new"):
            self.assertIn(cmd, c["commands"])
        self.assertTrue(c["move_after"])

    def test_outside_mux_only_url(self):
        with mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": ""}):
            r = mux.start(run=Mux(), conf=CONF)
        self.assertEqual(r, {"panel_url": "http://127.0.0.1:8999/?k=K", "mux": False, "why": "not in claude-mux"})

    def test_old_mux_without_move_skips(self):
        m = Mux(help_text="  tab list\n  tab new\n  tab info\n  tab rename\n")
        r = mux.start(run=m, conf=CONF)
        self.assertFalse(r["mux"])
        self.assertEqual([c for c in m.calls if c[1] != "--help"], [])

    def test_renames_opens_and_places_the_panel(self):
        m = Mux()
        r = mux.start(run=m, conf=CONF)
        self.assertEqual(r["renamed"], "secretary")
        self.assertIn(["tab", "rename", "me1", "secretary"], m.calls)
        new = next(c for c in m.calls if c[1] == "new")
        self.assertEqual(new[2], "browser")
        self.assertEqual(new[new.index("--url") + 1], "http://127.0.0.1:8999/?k=K")
        self.assertEqual(m.calls[-1], ["tab", "move", "pn1", "--after", "me1"])

    def test_reuses_the_open_panel_and_keeps_the_name(self):
        m = Mux(me_name="secretary", tabs=[{"id": "old", "kind": "browser", "url": "http://127.0.0.1:8999/?k=K"}])
        r = mux.start(run=m, conf=CONF)
        self.assertNotIn("renamed", r)
        self.assertFalse([c for c in m.calls if c[1] in ("new", "rename", "set")])
        self.assertEqual(m.calls[-1], ["tab", "move", "old", "--after", "me1"])

    def test_new_key_updates_the_panel_tab(self):
        m = Mux(tabs=[{"id": "old", "kind": "browser", "url": "http://127.0.0.1:8999/?k=OLD"}])
        mux.start(run=m, conf=CONF)
        self.assertIn(["tab", "set", "old", "--url", "http://127.0.0.1:8999/?k=K"], m.calls)


if __name__ == "__main__":
    unittest.main()
