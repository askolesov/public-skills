"""The user's clicks on the panel: new lines of panel/answers.jsonl (written by panel.py)."""
import os

from common import DATA, read_jsonl

NAME = "panel"
EVERY = 2
FILE = os.path.join(DATA, "panel", "answers.jsonl")


class LoginNeeded(Exception):
    pass


def login():
    pass


def poll(sub):
    lines = read_jsonl(FILE)
    start = sub.get("read", sub.get("offset", 0))
    rows = [{**r, "kind": NAME, "source": NAME, "key": f"panel:{start + i}", "topics": []}
            for i, r in enumerate(lines[start:])]
    sub["read"] = len(lines)
    sub.setdefault("pending", {}).update({r["key"]: r for r in rows})
    return rows


def cursor_of(rows, sub):
    return str(sub["read"])


def ack(sub, cursor):
    sub["offset"] = int(cursor)
    sub["read"] = sub["offset"]
    sub["pending"] = {}
