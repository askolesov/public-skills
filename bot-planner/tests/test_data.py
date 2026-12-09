import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402
import data  # noqa: E402


def git(repo, *a):
    return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=True).stdout.strip()


class DataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "data")
        self.dst = os.path.join(self.tmp.name, "nas", "backups", common.NAME)
        for obj, name, val in ((common, "DATA", self.state), (common, "CONF", os.path.join(self.tmp.name, "conf"))):
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)

    def bundle(self):
        return os.path.join(self.dst, "repo.bundle")

    def test_init_idempotent(self):
        data.init()
        data.init()
        self.assertTrue(os.path.isdir(os.path.join(self.state, ".git")))
        self.assertEqual(git(self.state, "config", "user.name"), common.BOT)
        self.assertIn("bot/backup.json", open(os.path.join(self.state, ".gitignore")).read())

    def test_backup_commits_and_bundles(self):
        os.makedirs(os.path.dirname(self.dst))
        data.init()
        open(os.path.join(self.state, "asks.jsonl"), "w").write("{}\n")
        res = data.backup({"dir": self.dst})
        self.assertTrue(res["ok"], res)
        tip = subprocess.run(["git", "bundle", "list-heads", self.bundle()], capture_output=True,
                             text=True).stdout.split()[0]
        self.assertEqual(tip, git(self.state, "rev-parse", "HEAD"))
        self.assertEqual(json.load(open(os.path.join(self.state, "bot/backup.json")))["ok"], True)

    def test_backup_refuses_foreign_bundle(self):
        os.makedirs(self.dst)
        other = os.path.join(self.tmp.name, "other")
        subprocess.run(["git", "init", "-q", other], check=True)
        git(other, "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-q", "--allow-empty", "-m", "x")
        git(other, "bundle", "create", "-q", self.bundle(), "--branches")
        before = open(self.bundle(), "rb").read()
        data.init()
        res = data.backup({"dir": self.dst})
        self.assertFalse(res["ok"])
        self.assertEqual(open(self.bundle(), "rb").read(), before)

    def test_backup_folder_missing(self):
        data.init()
        res = data.backup({"dir": os.path.join(self.tmp.name, "gone", "x")})
        self.assertFalse(res["ok"])
        self.assertIn("not there", res["why"])

    def test_no_backup_configured_still_commits(self):
        data.init()
        open(os.path.join(self.state, "a.jsonl"), "w").write("{}\n")
        res = data.backup({})
        self.assertFalse(res["ok"])
        self.assertTrue(res["head"])

    def test_mount_attempted_at_most_hourly(self):
        data.init()
        with mock.patch.object(data.subprocess, "run") as run:
            dst = os.path.join(self.tmp.name, "nas2", "x", "y")
            data._ready(dst, ["mount-it"], now=1000)
            data._ready(dst, ["mount-it"], now=2000)
            data._ready(dst, ["mount-it"], now=1000 + 3601)
            data._ready(dst, None, now=1000 + 99999)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.kwargs.get("timeout"), 10)


if __name__ == "__main__":
    unittest.main()
