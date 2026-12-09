import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import gather  # noqa: E402

TASKS = """# Tasks

## Now
- **Beta launch 01-15** — [sheet](https://x)
  - SEC-01 due 12-04
    - deeper detail
- plain line without bold
some stray text

## Next
- [ABC-4444](https://acme.atlassian.net/browse/ABC-4444) key activation

## Thoughts
"""

LOG = """# Work Log

intro

## 2026-12-06 Sun
- built the secretary
- decided two bots

## 2026-12-05 Sat
- fixed x

## 2026-11-20 Thu
- old thing
"""


class GatherTest(unittest.TestCase):
    def test_parse_tasks_sections_and_subs(self):
        rows = gather.parse_tasks(TASKS)
        self.assertEqual([(r["section"], r["text"][:20]) for r in rows],
                         [("Now", "**Beta launch 01-15*"), ("Now", "plain line without b"),
                          ("Next", "[ABC-4444](https://a")])
        self.assertEqual(rows[0]["sub"], ["SEC-01 due 12-04", "deeper detail"])

    def test_parse_log_last_7_days(self):
        days = gather.parse_log(LOG, days=7, today="2026-12-06")
        self.assertEqual([d["day"] for d in days], ["2026-12-06", "2026-12-05"])
        self.assertEqual(days[0]["items"], ["built the secretary", "decided two bots"])

    def test_notes_skip_done(self):
        with tempfile.TemporaryDirectory() as d:
            for slug in ("2026-12-a", "done/2026-01-old"):
                os.makedirs(os.path.join(d, "projects", slug))
                open(os.path.join(d, "projects", slug, "state.md"), "w").write(f"# State {slug}\n")
            rows = gather.notes(d, "projects/*/state.md", ("done",))
            rows_all = gather.notes(d, "projects/**/state.md", ())
        self.assertEqual([r["name"] for r in rows], ["2026-12-a"])
        self.assertIn("State 2026-12-a", rows[0]["text"])
        self.assertEqual(len(rows_all), 1)  # ** without recursive=True is one level

    def test_snapshot_from_settings(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "todo.md"), "w").write(TASKS)
            conf = {"planning": {"root": d, "tasks_file": "todo.md", "log_file": "none.md"},
                    "github": {"enabled": False}}
            with mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": ""}):
                snap = gather.snapshot(conf)
        self.assertEqual(len(snap["tasks"]), 3)
        self.assertEqual((snap["log"], snap["notes"], snap["prs"], snap["errors"]), ([], [], [], []))

    def test_mux_tabs_groups_named(self):
        out = json.dumps({"groups": [{"id": "g1", "name": "in progress"}],
                          "tabs": [{"id": "t1", "kind": "claude", "name": "client-x", "parent": "g1",
                                    "status": "ready", "cwd": "/x"},
                                   {"id": "t2", "kind": "browser", "name": "panel", "parent": "g1",
                                    "status": "idle", "cwd": ""}]})
        with mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": "/bin/mux"}):
            rows = gather.mux_tabs(run=lambda args: out)
        self.assertEqual(rows, [{"name": "client-x", "group": "in progress", "status": "ready", "note": None,
                                 "cwd": "/x"}])

    def test_mux_missing_is_empty(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(gather.mux_tabs(run=lambda args: "{}"), [])

    def test_my_prs(self):
        out = json.dumps({"items": [{"html_url": "https://github.com/acme/x/pull/1", "title": "t",
                                     "updated_at": "2026-12-06T00:00:00Z"}]})
        self.assertEqual(gather.my_prs(run=lambda args: out),
                         [{"pr": "acme/x#1", "title": "t", "url": "https://github.com/acme/x/pull/1",
                           "updated": "2026-12-06T00:00:00Z"}])


if __name__ == "__main__":
    unittest.main()
