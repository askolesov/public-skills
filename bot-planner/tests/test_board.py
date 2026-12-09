import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import board  # noqa: E402


def item(id, title, band="today", rank=1, goal="g1", parent=None, due=None, **kw):
    base = {"id": id, "title": title, "goal": goal, "parent": parent, "status": "todo", "waiting_on": None,
            "due": due, "size": "S", "next": "", "band": band, "rank": rank, "reason": f"why {id}", "links": []}
    base.update(kw)
    return base


def sample():
    return {"built": "2026-12-06T17:00:00+04:00", "notes": "",
            "goals": [{"id": "g1", "title": "Beta launch 01-15", "why": "first paying customers",
                       "due": "2026-12-09", "status": "active", "links": []}],
            "items": [item("t1", "caps on 4 tenants", rank=2),
                      item("t2", "quota 429s", rank=1, due="2026-12-07"),
                      item("t3", "subtask of t1", band="week", rank=1, parent="t1", due="2026-12-05"),
                      item("t4", "orphan", band="later", goal="nope"),
                      item("t5", "loose", band="today", rank=3, goal=None)]}


class BoardTest(unittest.TestCase):
    def test_check_valid_board_empty(self):
        self.assertEqual(board.check(sample()), [])

    def test_check_ids_safe_for_command_lines(self):
        for good in ("ABC-12", "pr:acme/repo#2", "ops#2757", "x.y_z@1"):
            b = sample()
            b["items"][0]["id"] = good
            b["items"][2]["parent"] = good
            self.assertEqual(board.check(b), [], good)
        for bad in ("a b", "x'y", "$(rm)", "#1", "a`b`", ""):
            b = sample()
            b["items"][4]["id"] = bad
            self.assertTrue(any("id must" in p for p in board.check(b)), bad)

    def test_check_reports_bad_band_and_dup_id(self):
        b = sample()
        b["items"][0]["band"] = "soon"
        b["items"][1]["id"] = "t1"
        problems = board.check(b)
        self.assertTrue(any("band" in p for p in problems), problems)
        self.assertTrue(any("duplicate" in p for p in problems), problems)
        b = sample()
        del b["items"][0]["reason"]
        self.assertTrue(board.check(b))

    def test_load_invalid_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "board.json")
            self.assertIsNone(board.load(p))
            open(p, "w").write('{"built": "x", "goals": [')
            self.assertIsNone(board.load(p))
            json.dump(sample(), open(p, "w"))
            self.assertEqual(board.load(p)["built"], "2026-12-06T17:00:00+04:00")

    def test_save_refuses_invalid_and_keeps_prev(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "board.json")
            board.save(p, sample())
            second = sample()
            second["built"] = "2026-12-06T18:00:00+04:00"
            board.save(p, second)
            self.assertEqual(json.load(open(os.path.join(d, "board.prev.json")))["built"], "2026-12-06T17:00:00+04:00")
            bad = copy.deepcopy(second)
            bad["items"][0]["band"] = "soon"
            with self.assertRaises(ValueError):
                board.save(p, bad)
            self.assertEqual(board.load(p)["built"], "2026-12-06T18:00:00+04:00")

    def test_now_view_order_and_breadcrumb(self):
        view = board.now_view(sample())
        self.assertEqual([v["id"] for v in view], ["t2", "t1", "t5", "t3"])
        self.assertEqual(view[3]["breadcrumb"], "Beta launch 01-15 › caps on 4 tenants")
        self.assertEqual(view[2]["breadcrumb"], "")

    def test_tree_unknown_goal_goes_to_no_goal(self):
        tree = board.tree(sample())
        self.assertEqual([g["goal"]["title"] for g in tree], ["Beta launch 01-15", "No goal"])
        top = [n["item"]["id"] for n in tree[0]["items"]]
        self.assertEqual(top, ["t2", "t1"])
        self.assertEqual([c["item"]["id"] for c in tree[0]["items"][1]["children"]], ["t3"])
        self.assertEqual(sorted(n["item"]["id"] for n in tree[1]["items"]), ["t4", "t5"])

    def test_timeline_sorted(self):
        self.assertEqual([(d, [i["id"] for i in its]) for d, its in board.timeline(sample())],
                         [("2026-12-05", ["t3"]), ("2026-12-07", ["t2"])])

    def test_has_open_proposal(self):
        self.assertFalse(board.has_open_proposal([{"kind": "rebuild"}, {}]))
        self.assertTrue(board.has_open_proposal([{"kind": "proposal"}]))

    def test_check_types(self):
        for mutate in (lambda b: b.update(items=None), lambda b: b.update(built=1),
                       lambda b: b["items"][0].update(waiting_on=["Alice"]),
                       lambda b: b["items"][0].update(due=20261209),
                       lambda b: b["items"][0].update(due="12-09"),
                       lambda b: b["items"][0].update(rank=True),
                       lambda b: b["items"][0].update(links=[{"kind": "jira", "url": 5}]),
                       lambda b: b["items"][0].update(links=[{"kind": "Not A Kind"}]),
                       lambda b: b["items"][0].update(links="ABC-1"),
                       lambda b: b["goals"].append("nope")):
            b = sample()
            mutate(b)
            self.assertTrue(board.check(b), b)

    def test_load_falls_back_to_prev(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "board.json")
            board.save(p, sample())
            second = sample()
            second["built"] = "2026-12-06T18:00:00+04:00"
            board.save(p, second)
            open(p, "w").write('{"built": 1, "goals": [], "items": null}')
            self.assertEqual(board.load(p)["built"], "2026-12-06T17:00:00+04:00")

    def test_save_cli_refuses_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            dst, src = os.path.join(d, "board.json"), os.path.join(d, "new.json")
            json.dump(sample(), open(src, "w"))
            self.assertEqual(board.main(["save", src, dst]), 0)
            bad = sample()
            bad["items"][0]["band"] = "soon"
            json.dump(bad, open(src, "w"))
            self.assertEqual(board.main(["save", src, dst]), 1)
            self.assertEqual(board.load(dst)["items"][0]["band"], "today")


if __name__ == "__main__":
    unittest.main()
