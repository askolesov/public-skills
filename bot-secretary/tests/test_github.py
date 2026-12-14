import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

from sources import github  # noqa: E402

NOW = "2026-12-06T12:00:00Z"


def item(repo, n, title="t", updated="2026-12-06T11:00:00Z", user="alice"):
    return {"html_url": f"https://github.com/acme/{repo}/pull/{n}", "title": title, "updated_at": updated,
            "user": {"login": user}}


class FakeGh:
    """Answers gh calls from a dict: search query fragment → items; 'view <url>' → pr json."""


    def __init__(self, requested=(), mine_user=(), own=(), views=None):
        self.requested, self.mine_user, self.own, self.views = list(requested), list(mine_user), list(own), views or {}

    def __call__(self, args):
        joined = " ".join(args)
        if "user-review-requested" in joined:
            return json.dumps({"items": self.mine_user})
        if "review-requested" in joined:
            return json.dumps({"items": self.requested})
        if "author" in joined:
            return json.dumps({"items": self.own})
        if args[:2] == ["pr", "view"]:
            return json.dumps(self.views[args[2]])
        raise AssertionError(joined)


def view(ci=("SUCCESS",), reviews=()):
    return {"statusCheckRollup": [{"conclusion": c, "status": "COMPLETED" if c else "IN_PROGRESS"} for c in ci],
            "reviews": [{"author": {"login": a}, "state": s, "submittedAt": NOW} for a, s in reviews]}


class GithubTest(unittest.TestCase):
    def test_ci_state_reads_commit_statuses(self):
        run = {"__typename": "CheckRun", "conclusion": "SUCCESS"}
        st = lambda state: {"__typename": "StatusContext", "conclusion": None, "state": state}
        self.assertEqual(github.ci_state([run, st("SUCCESS")]), "passed")
        self.assertEqual(github.ci_state([run, st("FAILURE")]), "failed")
        self.assertEqual(github.ci_state([run, st("ERROR")]), "failed")
        self.assertEqual(github.ci_state([run, st("PENDING")]), "pending")

    def poll(self, sub, fake):
        return github.poll(sub, run=fake, now=lambda: NOW, conf=self.conf)

    conf = {}

    def test_review_request_event(self):
        sub = {"seeded": True}
        rows = self.poll(sub, FakeGh(requested=[item("x", 1)], mine_user=[item("x", 1)]))
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["kind"], r["what"], r["pr"]), ("github", "review_requested", "acme/x#1"))
        self.assertEqual(r["topics"], ["pr:acme/x#1"])
        self.assertEqual(r["key"], "gh:rr:acme/x#1:2026-12-06T11:00:00Z")
        self.assertEqual(self.poll(sub, FakeGh(requested=[item("x", 1)], mine_user=[item("x", 1)])), [])

    def test_team_only_request_marked(self):
        rows = self.poll({"seeded": True}, FakeGh(requested=[item("x", 2)]))
        self.assertEqual(rows[0]["what"], "team_review_requested")

    def test_team_request_once_per_day(self):
        sub = {"seeded": True}
        self.assertEqual(len(self.poll(sub, FakeGh(requested=[item("x", 2)]))), 1)
        # a push re-sends the team request: updated_at moves, but it is the same PR within 24 h
        again = FakeGh(requested=[item("x", 2, updated="2026-12-06T11:30:00Z")])
        self.assertEqual(self.poll(sub, again), [])
        # a day later it comes once more
        later = FakeGh(requested=[item("x", 2, updated="2026-12-07T12:30:00Z")])
        rows = github.poll(sub, run=later, now=lambda: "2026-12-07T12:30:00Z", conf=self.conf)
        self.assertEqual([r["what"] for r in rows], ["team_review_requested"])

    def test_direct_request_not_deduped_by_team_rule(self):
        sub = {"seeded": True}
        self.poll(sub, FakeGh(requested=[item("x", 2)]))
        upd = item("x", 2, updated="2026-12-06T11:30:00Z")
        rows = self.poll(sub, FakeGh(requested=[upd], mine_user=[upd]))
        self.assertEqual([r["what"] for r in rows], ["review_requested"])

    def test_first_poll_seeds_old_requests_silently(self):
        old = item("x", 3, updated="2026-11-01T00:00:00Z")
        fresh = item("x", 4, updated="2026-12-05T00:00:00Z")
        rows = self.poll({}, FakeGh(requested=[old, fresh], mine_user=[old, fresh]))
        self.assertEqual([r["pr"] for r in rows], ["acme/x#4"])

    def test_first_poll_silent_for_own_prs(self):
        url = item("mine", 5)["html_url"]
        rows = self.poll({}, FakeGh(own=[item("mine", 5, user="me")], views={url: view(ci=("FAILURE",))}))
        self.assertEqual(rows, [])

    def test_ci_turning_red_emits_once(self):
        url = item("mine", 5)["html_url"]
        sub = {}
        self.poll(sub, FakeGh(own=[item("mine", 5)], views={url: view(ci=(None,))}))
        red = FakeGh(own=[item("mine", 5)], views={url: view(ci=("SUCCESS", "FAILURE"))})
        rows = self.poll(sub, red)
        self.assertEqual([(r["what"], r["pr"]) for r in rows], [("ci_failed", "acme/mine#5")])
        self.assertEqual(self.poll(sub, red), [])

    def test_new_review_emits(self):
        url = item("mine", 5)["html_url"]
        sub = {}
        self.poll(sub, FakeGh(own=[item("mine", 5)], views={url: view()}))
        rows = self.poll(sub, FakeGh(own=[item("mine", 5)],
                                     views={url: view(reviews=[("bob", "APPROVED")])}))
        self.assertEqual([(r["what"], r["state"], r["by"]) for r in rows], [("review", "APPROVED", "bob")])

    def test_rows_pending_until_ack(self):
        sub = {"seeded": True}
        rows = self.poll(sub, FakeGh(requested=[item("x", 1)], mine_user=[item("x", 1)]))
        self.assertEqual(list(sub["pending"]), [rows[0]["key"]])
        github.ack(sub, github.cursor_of(rows, sub))
        self.assertEqual(sub["pending"], {})

    def test_repos_filter(self):
        self.conf = {"repos": ["acme/x"]}
        try:
            rows = self.poll({"seeded": True}, FakeGh(requested=[item("x", 1), item("y", 2)],
                                                      mine_user=[item("x", 1), item("y", 2)]))
        finally:
            self.conf = {}
        self.assertEqual([r["pr"] for r in rows], ["acme/x#1"])
        self.assertTrue(github.wanted("acme/z#1", ["acme/*"]))
        self.assertFalse(github.wanted("other/z#1", ["acme/*"]))

    def test_failure_mid_poll_keeps_requests_unseen(self):
        sub = {"seeded": True}
        broken = FakeGh(requested=[item("x", 1)], mine_user=[item("x", 1)], own=[item("mine", 5)], views={})
        with self.assertRaises(KeyError):
            self.poll(sub, broken)
        self.assertEqual(sub, {"seeded": True})
        rows = self.poll(sub, FakeGh(requested=[item("x", 1)], mine_user=[item("x", 1)]))
        self.assertEqual([r["pr"] for r in rows], ["acme/x#1"])


if __name__ == "__main__":
    unittest.main()
