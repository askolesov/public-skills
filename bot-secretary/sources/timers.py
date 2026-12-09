"""Timers as events, local time, from the config's `schedule`:

  {"hourly": true,                                   {"kind":"tick","name":"hourly"} each hour
   "weekly_review": {"weekday": 0, "from": "10:00"}, "weekly-review" once a week (0 = Monday), from that hour
   "slots": {"rebuild": ["09:30", "13:30"]},         a tick named after the slot at each time
   "on_start": ["rebuild"]}                          these slots also fire on the very first poll

A slot missed while the waiter was down fires once on the next poll (not once per missed slot).
"""
import time
from datetime import datetime, timedelta

import common

NAME = "tick"
EVERY = 30


class LoginNeeded(Exception):
    pass


def login():
    pass


def last_slot(now, times):
    """The latest slot time at or before now (today or yesterday)."""
    d = datetime.fromtimestamp(now)
    cands = []
    for back in (0, 1):
        day = (d - timedelta(days=back)).date()
        for t in times:
            h, m = map(int, t.split(":"))
            ts = datetime(day.year, day.month, day.day, h, m).timestamp()
            if ts <= now:
                cands.append(ts)
    return max(cands) if cands else None


def poll(sub, clock=time.time, schedule=None):
    sched = (common.setting("schedule", {}) if schedule is None else schedule) or {}
    now = clock()
    rows = []
    last = sub.setdefault("last", {})

    def emit(name, stamp):
        rows.append({"kind": "tick", "source": NAME, "name": name, "topics": [],
                     "key": f"tick:{name}:{time.strftime('%Y-%m-%dT%H:%M', time.localtime(stamp))}"})

    first = "hour" not in sub and not last
    for name, times in (sched.get("slots") or {}).items():
        slot = last_slot(now, times or [])
        if first or name not in last:
            last[name] = now
            if name in (sched.get("on_start") or []):
                emit(name, now)
        elif slot is not None and slot > last[name]:
            last[name] = now
            emit(name, slot)
    hour = int(now // 3600)
    if "hour" in sub and hour != sub["hour"]:
        if sched.get("hourly", True):
            emit("hourly", now)
        weekly = sched.get("weekly_review")
        if weekly:
            lt = time.localtime(now)
            week = time.strftime("%G-W%V", lt)
            h, m = map(int, weekly.get("from", "10:00").split(":"))
            if (lt.tm_wday == int(weekly.get("weekday", 0)) and (lt.tm_hour, lt.tm_min) >= (h, m)
                    and sub.get("week") != week):
                sub["week"] = week
                emit("weekly-review", now)
    sub["hour"] = hour
    sub.setdefault("pending", {}).update({r["key"]: r for r in rows})
    return rows


def cursor_of(rows, sub=None):
    return str(len(rows))


def ack(sub, cursor):
    sub["pending"] = {}
