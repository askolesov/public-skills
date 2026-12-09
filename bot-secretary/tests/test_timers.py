import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (isolates config and data)

from sources import timers  # noqa: E402

PLANNER = {"hourly": True, "weekly_review": {"weekday": 0, "from": "10:00"},
           "slots": {"rebuild": ["09:30", "13:30", "17:30"], "propose": ["11:00", "15:00"]}, "on_start": ["rebuild"]}
PLAIN = {"hourly": True, "weekly_review": {"weekday": 0, "from": "10:00"}}


def at(hhmm, day="2026-01-07"):
    return datetime.strptime(f"{day} {hhmm}", "%Y-%m-%d %H:%M").timestamp()


def names(rows):
    return [r["name"] for r in rows]


def poll(sub, hhmm, sched=PLANNER, day="2026-01-07"):
    return names(timers.poll(sub, clock=lambda: at(hhmm, day), schedule=sched))


class TimersTest(unittest.TestCase):
    def test_hourly_tick_and_quiet_first_sight(self):
        sub = {}
        self.assertEqual(poll(sub, "10:00", PLAIN), [])
        self.assertEqual(poll(sub, "11:01", PLAIN), ["hourly"])
        self.assertEqual(poll(sub, "11:50", PLAIN), [])

    def test_weekly_review_once_on_its_day(self):
        sub = {}
        poll(sub, "08:00", PLAIN, day="2026-01-05")  # a Monday
        self.assertEqual(poll(sub, "09:01", PLAIN, day="2026-01-05"), ["hourly"])
        self.assertEqual(poll(sub, "10:01", PLAIN, day="2026-01-05"), ["hourly", "weekly-review"])
        self.assertEqual(poll(sub, "11:01", PLAIN, day="2026-01-05"), ["hourly"])

    def test_first_start_emits_on_start_slots(self):
        sub = {}
        self.assertEqual(poll(sub, "08:00"), ["rebuild"])
        self.assertEqual(poll(sub, "08:01"), [])

    def test_slots_fire_once_each(self):
        sub = {}
        poll(sub, "08:00")
        got = []
        for hhmm in ("09:29", "09:31", "09:40", "13:31", "17:31", "17:45"):
            got += [n for n in poll(sub, hhmm) if n == "rebuild"]
        self.assertEqual(got, ["rebuild", "rebuild", "rebuild"])
        sub, got = {}, []
        poll(sub, "08:00")
        for hhmm in ("11:01", "11:30", "15:01"):
            got += [n for n in poll(sub, hhmm) if n == "propose"]
        self.assertEqual(got, ["propose", "propose"])

    def test_missed_slot_fires_once_after_downtime(self):
        sub = {}
        poll(sub, "08:00")
        rows = poll(sub, "18:00")
        self.assertEqual(rows.count("rebuild"), 1)
        self.assertEqual(rows.count("propose"), 1)

    def test_a_slot_added_later_starts_quietly(self):
        sub = {}
        poll(sub, "08:00", PLAIN)
        self.assertEqual(poll(sub, "08:10", {"slots": {"x": ["08:05"]}, "on_start": []}), [])
        self.assertEqual(poll(sub, "09:10", {"slots": {"x": ["09:05"]}, "hourly": False}), ["x"])


if __name__ == "__main__":
    unittest.main()
