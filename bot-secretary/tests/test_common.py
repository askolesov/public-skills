import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

import common  # noqa: E402


class CommonTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, "bot")

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_load_roundtrip_mode_0600(self):
        path = os.path.join(self.dir, "state.json")
        common.save(path, {"a": 1})
        self.assertEqual(common.load(path, None), {"a": 1})
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.dir).st_mode), 0o700)

    def test_load_missing_returns_default(self):
        self.assertEqual(common.load(os.path.join(self.dir, "nope.json"), {"x": 2}), {"x": 2})

    def test_read_jsonl_skips_bad_line(self):
        path = os.path.join(self.dir, "log.jsonl")
        os.makedirs(self.dir)
        with open(path, "w") as f:
            f.write('{"a":1}\n{bad\n{"b":2}\n')
        self.assertEqual(common.read_jsonl(path), [{"a": 1}, {"b": 2}])

    def test_append_jsonl(self):
        path = os.path.join(self.dir, "log.jsonl")
        common.append_jsonl(path, {"a": "ж"})
        common.append_jsonl(path, {"b": 2})
        self.assertEqual(common.read_jsonl(path), [{"a": "ж"}, {"b": 2}])
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_read_jsonl_missing_is_empty(self):
        self.assertEqual(common.read_jsonl(os.path.join(self.dir, "none.jsonl")), [])


class ConfigTest(unittest.TestCase):
    def test_name_from_folder(self):
        self.assertTrue(common.BOT.startswith("bot-"))
        self.assertEqual(common.NAME, common.BOT[4:])

    def test_tests_never_see_the_real_config(self):
        self.assertNotEqual(common.CONF, os.path.expanduser(f"~/.config/bot/{common.NAME}"))
        self.assertNotEqual(common.DATA, os.path.expanduser(f"~/bots/{common.NAME}"))

    def test_merge_is_deep_and_copies(self):
        base = {"a": {"b": 1, "c": [1]}, "d": 1}
        out = common.merge(base, {"a": {"b": 2}, "e": 3})
        self.assertEqual(out, {"a": {"b": 2, "c": [1]}, "d": 1, "e": 3})
        out["a"]["c"].append(2)
        self.assertEqual(base["a"]["c"], [1])

    def test_config_is_defaults_under_user_settings(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "config.json")
            with open(path, "w") as f:
                json.dump({"panel": {"key": "k"}}, f)
            c = common.config(path, os.path.join(d, "none.json"))
            self.assertEqual(c["panel"]["key"], "k")
            self.assertEqual(c["panel"]["port"], common.defaults()["panel"]["port"])
            self.assertNotIn("_required", c)

    def test_secrets_split_and_layered_on_top(self):
        plain, secret = common.split_secrets({"panel": {"key": "k", "port": 1}, "a": {"token": "t"},
                                              "topics": {"patterns": [{"key": "x"}]}})
        self.assertEqual(plain, {"panel": {"port": 1}, "topics": {"patterns": [{"key": "x"}]}})
        self.assertEqual(secret, {"panel": {"key": "k"}, "a": {"token": "t"}})
        with tempfile.TemporaryDirectory() as d:
            cp, sp = os.path.join(d, "config.json"), os.path.join(d, ".secrets.json")
            common.save(cp, plain)
            common.save(sp, secret)
            c = common.config(cp, sp)
        self.assertEqual((c["panel"]["key"], c["panel"]["port"], c["a"]["token"]), ("k", 1, "t"))

    def test_setting_by_dotted_path(self):
        conf = {"sources": {"slack": {"client_id": "x"}}}
        self.assertEqual(common.setting("sources.slack.client_id", conf=conf), "x")
        self.assertEqual(common.setting("sources.nope.x", "d", conf=conf), "d")

    def test_now_iso_has_offset(self):
        self.assertRegex(common.now_iso(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")


if __name__ == "__main__":
    unittest.main()
