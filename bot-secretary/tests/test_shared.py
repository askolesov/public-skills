"""The files both bots share are the same, byte for byte: a fix made in one skill is copied to the other."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, HERE)
import tests  # noqa: E402,F401  (isolates config and data)

OTHER = {"bot-secretary": "bot-planner", "bot-planner": "bot-secretary"}.get(os.path.basename(HERE))
SHARED = ("common.py", "data.py", "asks.py", "ledger.py", "notify.py", "panelkit.py", "setup.py", "mux.py",
          "waiter.py", "sources/__init__.py", "sources/panel.py", "sources/timers.py",
          "tests/__init__.py", "tests/test_shared.py", "tests/test_common.py", "tests/test_data.py",
          "tests/test_asks.py", "tests/test_ledger.py", "tests/test_notify.py", "tests/test_panelkit.py",
          "tests/test_setup.py", "tests/test_mux.py", "tests/test_waiter.py", "tests/test_timers.py")


class SameInBothBots(unittest.TestCase):
    def test_copies_are_identical(self):
        if not OTHER or not os.path.isdir(os.path.join(os.path.dirname(HERE), OTHER)):
            self.skipTest("the other bot is not next to this one")
        for rel in SHARED:
            with open(os.path.join(HERE, rel), "rb") as a, \
                    open(os.path.join(os.path.dirname(HERE), OTHER, rel), "rb") as b:
                self.assertEqual(a.read(), b.read(), f"{rel} differs from {OTHER}'s — copy the fix over")


if __name__ == "__main__":
    unittest.main()
