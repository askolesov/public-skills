"""What bot-secretary did, read from its data folder (read-only): new lines in handled / digest / asks.

One event per poll with up to 50 lines, so a task that just got a reply or a merged PR can move on the board
without waiting for the next rebuild. A missing folder (the secretary does not run here) is quiet.
Config `sources.secretary`: data (the secretary's data folder, default ~/bots/secretary), every (300), enabled.
"""
import os

import common
from common import read_jsonl

NAME = "secretary"
EVERY = int(common.source_config("secretary").get("every") or 300)
ROOT = os.path.expanduser(common.source_config("secretary").get("data") or "~/bots/secretary")
FILES = ("handled", "digest", "asks")
MAX_LINES = 50


class LoginNeeded(Exception):
    pass


def login():
    pass


def poll(sub):
    if not os.path.isdir(ROOT):
        return []
    offsets = sub.setdefault("offsets", {})
    first = not offsets
    lines, read = [], {}
    for f in FILES:
        rows = read_jsonl(os.path.join(ROOT, f + ".jsonl"))
        start = offsets.get(f, len(rows) if first else 0)
        read[f] = len(rows)
        lines += [{"file": f, **r} for r in rows[start:]]
    sub["read"] = read
    if first:
        sub["offsets"] = dict(read)
        return []
    if not lines:
        return []
    key = "sec:" + ",".join(f"{f}={read[f]}" for f in FILES)
    row = {"kind": NAME, "source": NAME, "lines": lines[-MAX_LINES:], "more": max(0, len(lines) - MAX_LINES),
           "key": key, "topics": []}
    sub.setdefault("pending", {})[key] = row
    return [row]


def cursor_of(rows, sub):
    # Shell-safe and free of the , and = that wait.parse_ack splits on: handled.3+digest.2+asks.5
    return "+".join(f"{f}.{sub['read'][f]}" for f in FILES)


def ack(sub, cursor):
    for part in cursor.split("+"):
        f, n = part.rsplit(".", 1)
        sub.setdefault("offsets", {})[f] = int(n)
    sub["pending"] = {}
