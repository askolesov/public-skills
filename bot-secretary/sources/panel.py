"""The user's clicks on the panel: new lines of panel/answers.jsonl (written by panel.py).

A click is handed out only after it is `panel.undo_seconds` old (default 30): until the waiter reads it, the
card shows Undo, and an Undo row ({"ask_id", "undo": true}) cancels the click before it, so neither goes out.
An Undo that comes after its click was already handed out (the two crossed) goes out as an event with
`undo: true`: the session tells the user whether it was in time.
"""
import os
from datetime import datetime

import common
from common import DATA, read_jsonl

NAME = "panel"
EVERY = 2
FILE = os.path.join(DATA, "panel", "answers.jsonl")


class LoginNeeded(Exception):
    pass


def login():
    pass


def _age(at, now):
    try:
        return now - datetime.fromisoformat(at).timestamp()
    except (TypeError, ValueError):
        return float("inf")


def poll(sub, now=None, hold=None):
    now = datetime.now().timestamp() if now is None else now
    hold = int(common.setting("panel.undo_seconds", 30)) if hold is None else hold
    lines = read_jsonl(FILE)
    start = sub.get("read", sub.get("offset", 0))
    end = start
    while end < len(lines) and _age(lines[end].get("at"), now) >= hold:
        end += 1
    rows = []
    quiet = set(sub.get("quiet", []))  # Undo rows whose click was dropped, not handed out
    for i in range(start, end):
        r = lines[i]
        if r.get("undo"):
            if i in quiet:
                quiet.discard(i)
                continue  # it cancelled a click that never went out
        else:
            undo = next((j for j in range(i + 1, len(lines)) if lines[j].get("ask_id") == r.get("ask_id")), None)
            if undo is not None and lines[undo].get("undo"):
                quiet.add(undo)
                continue  # undone before the waiter read it
        rows.append({**r, "kind": NAME, "source": NAME, "key": f"panel:{i}", "topics": []})
    sub["quiet"] = sorted(quiet)
    sub["read"] = end
    sub.setdefault("pending", {}).update({r["key"]: r for r in rows})
    return rows


def cursor_of(rows, sub):
    return str(sub["read"])


def ack(sub, cursor):
    sub["offset"] = int(cursor)
    sub["read"] = sub["offset"]
    sub["pending"] = {}
