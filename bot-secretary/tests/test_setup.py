import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402
import setup  # noqa: E402


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        conf = os.path.join(self.tmp.name, "conf")
        for name, val in (("CONF", conf), ("CONFIG", os.path.join(conf, "config.json")),
                          ("SECRETS", os.path.join(conf, ".secrets.json"))):
            p = mock.patch.object(common, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_no_config_is_not_ok(self):
        r = setup.check()
        self.assertFalse(r["ok"])
        self.assertIn("(no config yet)", r["missing"])

    def test_defaults_name_what_setup_must_ask(self):
        req = setup.required()
        self.assertIn("panel.key", req)
        self.assertIn("sources", req)

    def test_write_makes_key_mode_600_and_check_passes(self):
        patch = {}
        for dotted in setup.required():
            cur = patch
            parts = dotted.split(".")
            for p in parts[:-1]:
                cur = cur.setdefault(p, {})
            cur.setdefault(parts[-1], {} if parts[-1] == "sources" else "x")
        patch["panel"].pop("key")
        r = setup.write(patch)
        self.assertTrue(r["ok"], r)
        raw = common.raw_config()
        self.assertNotIn("key", raw["panel"])  # config.json stays free of secrets
        self.assertGreater(len(common.secrets()["panel"]["key"]), 16)
        self.assertEqual(common.config()["panel"]["key"], common.secrets()["panel"]["key"])
        self.assertEqual(raw["panel"]["port"], common.defaults()["panel"]["port"])
        self.assertEqual(stat.S_IMODE(os.stat(common.SECRETS).st_mode), 0o600)

    def test_write_merges_and_keeps_key(self):
        setup.write({"sources": {"github": {"enabled": True}}})
        key = common.secrets()["panel"]["key"]
        setup.set_one("sources.github.repos", ["acme/*"])
        raw = common.raw_config()
        self.assertEqual(common.secrets()["panel"]["key"], key)
        self.assertEqual(raw["sources"]["github"], {"enabled": True, "repos": ["acme/*"]})

    def test_secrets_in_a_patch_go_to_the_secrets_file(self):
        setup.write({"sources": {"x": {"token": "t0k", "url": "https://x"}}, "panel": {"key": "given"}})
        self.assertEqual(common.raw_config()["sources"]["x"], {"url": "https://x"})
        self.assertEqual(common.secrets(), {"sources": {"x": {"token": "t0k"}}, "panel": {"key": "given"}})
        self.assertEqual(common.source_config("x")["token"], "t0k")
        with open(common.CONFIG) as f:
            self.assertNotIn("t0k", f.read())

    def test_show_hides_the_key(self):
        self.assertEqual(setup.hide({"panel": {"key": "s3cret", "port": 1}, "x": {"token": "t"}}),
                         {"panel": {"key": "…", "port": 1}, "x": {"token": "…"}})

    def test_detect_lists_local_sources(self):
        os.makedirs(os.path.join(common.CONF, "sources"))
        for fn in ("board.py", "board.md", "_skip.py"):
            open(os.path.join(common.CONF, "sources", fn), "w").close()
        with mock.patch.dict(os.environ, {"CLAUDE_MUX_BIN": ""}):
            d = setup.detect(run=mock.Mock(return_value=mock.Mock(returncode=1)))
        self.assertEqual(d["local_sources"], ["board.py"])
        self.assertEqual(d["local_notes"], ["board.md"])
        self.assertIsNone(d["claude_mux"])
        json.dumps(d)


if __name__ == "__main__":
    unittest.main()
