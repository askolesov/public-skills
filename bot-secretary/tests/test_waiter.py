import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402
import sources  # noqa: E402
import waiter  # noqa: E402
from sources import panel as panel_source  # noqa: E402

EXT = '''
NAME = "board"
EVERY = 0


class LoginNeeded(Exception):
    pass


def login():
    pass


def poll(sub):
    rows = [{"kind": NAME, "source": NAME, "key": "b1", "topics": []}]
    sub.setdefault("pending", {}).update({r["key"]: r for r in rows})
    return rows


def cursor_of(rows, sub):
    return "1"


def ack(sub, cursor):
    sub["pending"] = {}
'''


class Fake:
    """A source stand-in: poll() pops scripted results (a list of rows, or an exception)."""

    class LoginNeeded(Exception):
        pass

    def __init__(self, name, every, script):
        self.NAME, self.EVERY, self.script, self.acked = name, every, list(script), []

    def poll(self, sub):
        step = self.script.pop(0) if self.script else []
        if isinstance(step, BaseException):
            raise step
        if step:
            sub.setdefault("pending", {}).update({r["key"]: r for r in step})
        return step

    def cursor_of(self, rows, sub):
        return max(r["c"] for r in rows)

    def ack(self, sub, cursor):
        self.acked.append(cursor)
        sub["pending"] = {}


def row(source, key, c):
    return {"source": source, "key": key, "c": c}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state_path = os.path.join(self.tmp.name, "data", "cursors.json")
        p = mock.patch.object(common, "CONF", os.path.join(self.tmp.name, "conf"))
        p.start()
        self.addCleanup(p.stop)

    def run_watch(self, srcs, state=None, ack=None, **kw):
        state = state if state is not None else {s.NAME: {} for s in srcs}
        return waiter.run(srcs, state, self.state_path, "/skill/wait.py", "handle per SKILL.md", ack=ack, tick=0,
                          sleep=lambda s: None, **kw)


class RunTest(Base):
    def test_exits_on_first_rows_merged_cursor(self):
        slack = Fake("slack", 0, [[], [row("slack", "s1", "5.0")]])
        board = Fake("board", 0, [[row("board", "o1", "42")], []])
        line, code = self.run_watch([slack, board])
        self.assertEqual(code, 0)
        self.assertEqual([r["key"] for r in line["events"]], ["o1"])
        self.assertEqual(line["cursor"], "board=42")
        self.assertIn("--ack 'board=42'", line["next"])
        self.assertIn("SKILL.md", line["next"])

    def test_ack_parses_and_routes_per_source(self):
        self.assertEqual(waiter.parse_ack("slack=1793.5,board=42"), {"slack": "1793.5", "board": "42"})
        slack = Fake("slack", 0, [[row("slack", "s1", "9.0")]])
        board = Fake("board", 0, [[]])
        state = {"slack": {"pending": {"old": {}}}, "board": {"pending": {"o": {}}}}
        self.run_watch([slack, board], state=state, ack="slack=1793.5,board=42")
        self.assertEqual(slack.acked, ["1793.5"])
        self.assertEqual(board.acked, ["42"])

    def test_login_needed_others_still_delivered(self):
        slack = Fake("slack", 0, [Fake.LoginNeeded()])
        board = Fake("board", 0, [[row("board", "o1", "42")]])
        line, code = self.run_watch([slack, board])
        self.assertEqual(code, 0)
        self.assertEqual(line["login"], ["slack"])

    def test_login_needed_alone_exits_2(self):
        line, code = self.run_watch([Fake("slack", 0, [Fake.LoginNeeded()]), Fake("board", 0, [[]])])
        self.assertEqual(code, 2)
        self.assertIn("login slack", line["next"])

    def test_not_configured_is_down_at_once(self):
        line, code = self.run_watch([Fake("slack", 0, [common.NotConfigured("client_id")]), Fake("b", 0, [[]])])
        self.assertEqual(code, 1)
        self.assertEqual(line["down"], {"slack": "not configured: client_id"})

    def test_all_down_exits_1(self):
        boom = [RuntimeError("x")] * waiter.FAILURES_BEFORE_DOWN
        line, code = self.run_watch([Fake("slack", 0, list(boom)), Fake("board", 0, list(boom))])
        self.assertEqual(code, 1)
        self.assertEqual(sorted(line["down"]), ["board", "slack"])

    def test_restart_without_ack_replays_pending(self):
        state = {"slack": {"pending": {"s1": row("slack", "s1", "5.0")}}, "board": {}}
        line, code = self.run_watch([Fake("slack", 0, []), Fake("board", 0, [])], state=state)
        self.assertEqual([r["key"] for r in line["events"]], ["s1"])
        self.assertEqual(line["cursor"], "slack=5.0")

    def test_state_saved_between_polls(self):
        self.run_watch([Fake("slack", 0, []), Fake("board", 0, [[row("board", "o1", "42")]])])
        self.assertIn("o1", common.load(self.state_path, {})["board"]["pending"])

    def test_reported_source_does_not_stop_the_others(self):
        state = {"slack": {}, "board": {}, "reported": {"slack": "login"}}
        line, code = self.run_watch([Fake("slack", 0, [Fake.LoginNeeded()] * 5),
                                     Fake("board", 0, [[], [row("board", "o1", "42")]])], state=state)
        self.assertEqual([r["key"] for r in line["events"]], ["o1"])

    def test_source_recovering_clears_reported(self):
        state = {"slack": {}, "board": {}, "reported": {"slack": "login"}}
        self.run_watch([Fake("slack", 0, [[row("slack", "s1", "5.0")]]), Fake("board", 0, [])], state=state)
        self.assertEqual(common.load(self.state_path, {})["reported"], {})

    def test_ack_routed_to_source_left_out_by_only(self):
        slack = Fake("slack", 0, [[row("slack", "s1", "5.0")]])
        board = Fake("board", 0, [])
        self.run_watch([slack], state={"slack": {}, "board": {"pending": {"o": {}}}}, ack="board=42",
                       all_sources=[slack, board])
        self.assertEqual(board.acked, ["42"])

    def test_idle_runs_between_polls_and_may_fail(self):
        calls = []

        def idle(state, now):
            calls.append(now)
            raise RuntimeError("push channel away")
        self.run_watch([Fake("slack", 0, [[], [row("slack", "s1", "1")]])], idle=idle)
        self.assertEqual(len(calls), 1)

    def test_broken_extension_reported_once(self):
        state = {"slack": {}}
        line, _ = self.run_watch([Fake("slack", 0, [[row("slack", "s1", "1")]])], state=state,
                                 broken={"board": "SyntaxError: x"})
        self.assertEqual(line["down"], {"load:board": "SyntaxError: x"})
        line, _ = self.run_watch([Fake("slack", 0, [[row("slack", "s2", "2")]])], state=state,
                                 broken={"board": "SyntaxError: x"})
        self.assertNotIn("down", line)
        self.run_watch([Fake("slack", 0, [[row("slack", "s3", "3")]])], state=state, broken={})
        self.assertNotIn("load:board", state["reported"])


class ExtensionTest(Base):
    def setUp(self):
        super().setUp()
        self.ext = os.path.join(common.CONF, "sources")
        os.makedirs(self.ext)
        self.addCleanup(self.forget)

    def forget(self):
        for k in [k for k in sys.modules if k.startswith("sources.") and k[8:] in ("board", "bad", "panel2", "uses")]:
            del sys.modules[k]
        if self.ext in sources.__path__:
            sources.__path__.remove(self.ext)

    def write(self, name, text):
        with open(os.path.join(self.ext, name), "w") as f:
            f.write(text)

    def test_local_source_loaded_with_its_note(self):
        self.write("board.py", EXT)
        self.write("board.md", "# how board events are handled")
        srcs, broken = waiter.all_sources([panel_source], conf={"sources": {}})
        self.assertEqual(broken, {})
        self.assertEqual(sorted(m.NAME for m in srcs), ["board", "panel"])
        board = next(m for m in srcs if m.NAME == "board")
        line, _ = self.run_watch([board])
        self.assertEqual(line["notes"], [os.path.join(self.ext, "board.md")])

    def test_local_source_can_import_another(self):
        self.write("board.py", EXT)
        self.write("uses.py", EXT.replace('NAME = "board"', 'from sources import board\nNAME = "uses"'))
        srcs, broken = waiter.all_sources([], conf={"sources": {}})
        self.assertEqual(broken, {})
        self.assertEqual(sorted(m.NAME for m in srcs), ["board", "uses"])

    def test_broken_or_incomplete_files_reported_not_fatal(self):
        self.write("bad.py", "def (:\n")
        self.write("panel2.py", "NAME = 'x'\n")
        srcs, broken = waiter.all_sources([panel_source], conf={"sources": {}})
        self.assertEqual([m.NAME for m in srcs], ["panel"])
        self.assertIn("SyntaxError", broken["bad"])
        self.assertIn("missing EVERY", broken["panel2"])

    def test_same_file_name_as_builtin_refused(self):
        self.write("panel.py", EXT)
        _, broken = waiter.all_sources([panel_source], conf={"sources": {}})
        self.assertIn("rename it", broken["panel"])

    def test_same_name_replaces_builtin_and_switch_off(self):
        self.write("board.py", EXT.replace('NAME = "board"', 'NAME = "panel"'))
        srcs, _ = waiter.all_sources([panel_source], conf={"sources": {}})
        self.assertEqual(len(srcs), 1)
        self.assertNotEqual(srcs[0], panel_source)
        srcs, _ = waiter.all_sources([panel_source], conf={"sources": {"panel": {"enabled": False}}})
        self.assertEqual(srcs, [])


class PanelSourceTest(unittest.TestCase):
    def test_panel_source_reads_new_lines_only(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(panel_source, "FILE", os.path.join(d, "answers.jsonl")):
            common.append_jsonl(panel_source.FILE, {"ask_id": "a-1", "choice": "send", "at": "t1"})
            sub = {}
            rows = panel_source.poll(sub)
            self.assertEqual([(r["kind"], r["ask_id"]) for r in rows], [("panel", "a-1")])
            panel_source.ack(sub, panel_source.cursor_of(rows, sub))
            self.assertEqual(panel_source.poll(sub), [])
            common.append_jsonl(panel_source.FILE, {"ask_id": "a-2", "choice": "no", "at": "t2"})
            self.assertEqual([r["ask_id"] for r in panel_source.poll(sub)], ["a-2"])


if __name__ == "__main__":
    unittest.main()
