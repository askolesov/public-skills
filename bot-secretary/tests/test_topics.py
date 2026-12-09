import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

from topics import topics_from  # noqa: E402

CONF = {"default_owner": "acme", "issue_projects": ["ABC", "OPS"],
        "patterns": [{"regex": r"board\.example\.com/tickets/(\d+)", "key": "card:{1}"}]}


def t(*texts, conf=CONF):
    return topics_from(*texts, conf=conf)


class TopicsTest(unittest.TestCase):
    def test_pr_url(self):
        self.assertEqual(t("pls approve https://github.com/acme/api-server/pull/630"), ["pr:acme/api-server#630"])

    def test_pr_two_forms_one_key(self):
        self.assertEqual(t("api-server#630", "github.com/acme/api-server/pull/630"), ["pr:acme/api-server#630"])

    def test_pr_other_owner(self):
        self.assertEqual(t("https://github.com/someone/tool/pull/7"), ["pr:someone/tool#7"])

    def test_short_form_needs_an_owner(self):
        self.assertEqual(t("api-server#630", conf={}), [])
        self.assertEqual(t("acme/api-server#630", conf={}), ["pr:acme/api-server#630"])

    def test_issue_key_in_a_chat_link(self):
        self.assertEqual(t("<https://acme.atlassian.net/browse/ABC-5496|ABC-5496>"), ["jira:ABC-5496"])

    def test_only_configured_projects(self):
        self.assertEqual(t("UTF-8 and SHA-256 and XYZ-1"), [])
        self.assertEqual(t("ABC-1", conf={"issue_projects": ["ABC"], "issue_prefix": "linear"}), ["linear:ABC-1"])

    def test_extra_pattern(self):
        self.assertEqual(t("#2131 decide: <https://board.example.com/tickets/2131>"), ["card:2131"])

    def test_bad_pattern_ignored(self):
        self.assertEqual(t("x", conf={"patterns": [{"regex": "(", "key": "k"}, {"nokey": 1}]}), [])

    def test_issue_deduped(self):
        self.assertEqual(t("ABC-4253 and ABC-4253"), ["jira:ABC-4253"])

    def test_bare_hash_is_not_a_key(self):
        self.assertEqual(t("see issue #12 in the doc"), [])

    def test_none_and_empty(self):
        self.assertEqual(t(None, ""), [])

    def test_pr_hash_is_not_a_repo(self):
        self.assertEqual(t("approve PR#12", "see pr#12"), [])

    def test_repo_case_folded(self):
        self.assertEqual(t("Api-Server#12", "api-server#12"), ["pr:acme/api-server#12"])


if __name__ == "__main__":
    unittest.main()
