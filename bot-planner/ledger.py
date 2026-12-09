#!/usr/bin/env python3
"""What the user decided, and how each question went. JSON in, JSON out; the session calls it.

  python3 ledger.py decide -                 one decision: source, where, topics, who, ask, answer, said
  python3 ledger.py answer -                 one question: source, kind, question, options, recommended,
                                             chosen, free_text, followed_recommendation, dismissed, acted
  python3 ledger.py lookup <topic> [...]     decisions touching any of the topics, newest first
  python3 ledger.py prune                    keep the last 30 days of decisions
  python3 ledger.py misses [--since <iso>]   answers worth learning from, for the weekly review
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import DATA, append_jsonl, read_jsonl  # noqa: E402

DECISIONS = os.path.join(DATA, "decisions.jsonl")
ANSWERS = os.path.join(DATA, "answers.jsonl")
KEEP_DAYS = 30


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def decide(entry):
    append_jsonl(DECISIONS, {"at": now(), **entry})


def answer(entry):
    append_jsonl(ANSWERS, {"at": now(), **entry})


def lookup(topics):
    wanted = set(topics)
    found = [d for d in read_jsonl(DECISIONS) if wanted & set(d.get("topics") or [])]
    return sorted(found, key=lambda d: d.get("at", ""), reverse=True)


def prune():
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    kept = [d for d in read_jsonl(DECISIONS) if d.get("at", "") >= cutoff]
    tmp = DECISIONS + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    for d in kept:
        append_jsonl(tmp, d)
    if kept:
        os.replace(tmp, DECISIONS)
    elif os.path.exists(DECISIONS):
        os.remove(DECISIONS)


def misses(since=None):
    def signal(a):
        return (a.get("followed_recommendation") is False or a.get("free_text") or a.get("dismissed")
                or a.get("kind") == "already-handled")
    return [a for a in read_jsonl(ANSWERS) if signal(a) and (not since or a.get("at", "") >= since)]


def main(argv):
    command, args = (argv[0], argv[1:]) if argv else ("", [])
    if command == "decide" and args:
        decide(json.loads(sys.stdin.read() if args[0] == "-" else args[0]))
        result = {"ok": True}
    elif command == "answer" and args:
        answer(json.loads(sys.stdin.read() if args[0] == "-" else args[0]))
        result = {"ok": True}
    elif command == "lookup" and args:
        result = lookup(args)
    elif command == "prune":
        prune()
        result = {"ok": True}
    elif command == "misses":
        result = misses(args[args.index("--since") + 1] if "--since" in args[:-1] else None)
    else:
        print(__doc__, file=sys.stderr)
        return 1
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
