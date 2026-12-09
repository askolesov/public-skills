#!/usr/bin/env python3
"""The decision stream: one thing needed from the user, shown on the panel until it is answered or closed.

`asks.jsonl` is append-only; an ask's current state is its last line. Record:
id, key, from, task, topics, title, body, options [{label, action}], recommended, urgent, tier, auto_at,
status (open|answered|auto|expired), answer, reply_to, mermaid, ticket, push_id, created, closed.

  python3 asks.py add - <<'EOF' … EOF       add (JSON on stdin; idempotent on key); prints the ask
  python3 asks.py update <id> -              merge JSON fields from stdin into an open ask
  python3 asks.py answer <id> -              record the user's answer; prints the ask, or null if not open
  python3 asks.py close <id> <status> [-]    note on stdin; auto | expired | answered
  python3 asks.py open                       open asks, urgent first, then oldest
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import DATA, append_jsonl, now_iso, read_jsonl  # noqa: E402

FILE = os.path.join(DATA, "asks.jsonl")


def _all():
    current = {}
    for row in read_jsonl(FILE):
        if "id" in row:
            current[row["id"]] = row
    return current


def _write(a):
    append_jsonl(FILE, a)
    return a


def add(ask):
    if not ask.get("key"):
        raise ValueError("an ask needs a key (the event key, or a dated one like down:slack:2026-12-06)")
    current = _all()
    for a in current.values():
        if a.get("key") == ask.get("key"):
            return a
    n = 1 + max((int(i.split("-")[1]) for i in current if i.startswith("a-")), default=0)
    a = {"tier": "user", "urgent": False, "answer": None, **ask,
         "id": f"a-{n}", "status": "open", "created": now_iso()}
    return _write(a)


def answer(ask_id, ans):
    a = _all().get(ask_id)
    if not a or a["status"] != "open":
        return None
    return _write({**a, "status": "answered", "answer": ans, "closed": now_iso()})


def close(ask_id, status, note=""):
    a = _all().get(ask_id)
    if not a or a["status"] != "open":
        return None
    return _write({**a, "status": status, "note": note, "closed": now_iso()})


def update(ask_id, fields):
    """Merge fields into an open ask (e.g. push_id, the id notify.py push printed)."""
    a = _all().get(ask_id)
    if not a or a["status"] != "open":
        return None
    return _write({**a, **fields})


def by_push_id(msg_id):
    """The open ask whose push a reply on the push channel answers."""
    return next((a for a in open_asks() if msg_id and a.get("push_id") == msg_id), None)


def open_asks():
    rows = [a for a in _all().values() if a["status"] == "open"]
    return sorted(rows, key=lambda a: (not a.get("urgent"), a.get("created", "")))


def by_topic(topics):
    wanted = set(topics)
    return [a for a in open_asks() if wanted & set(a.get("topics") or [])]


def main(argv):
    cmd, args = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "add" and args:
        result = add(json.loads(sys.stdin.read() if args[0] == "-" else args[0]))
    elif cmd == "update" and len(args) == 2:
        result = update(args[0], json.loads(sys.stdin.read() if args[1] == "-" else args[1]))
    elif cmd == "answer" and len(args) == 2:
        result = answer(args[0], json.loads(sys.stdin.read() if args[1] == "-" else args[1]))
    elif cmd == "close" and len(args) >= 2:
        result = close(args[0], args[1], sys.stdin.read().strip() if args[2:] == ["-"] else " ".join(args[2:]))
    elif cmd == "open":
        result = open_asks()
    else:
        print(__doc__, file=sys.stderr)
        return 1
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
