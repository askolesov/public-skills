#!/usr/bin/env python3
"""bot-secretary's waiter: wait on every source at once, with no model in the loop.

Built-in sources: panel (clicks, every 2 s), tick (timers), slack, github — plus the local ones in
~/.config/bot-secretary/sources/ (waiter.py). Exits with one JSON line {"events": [...], "cursor": "...",
"next": "...", "notes": [...]} as soon as any has something, or a source needs a login, keeps failing or is not
configured. On start it commits the data folder and bundles it to the backup folder. While it waits it also
sends the one reminder push when asks have waited unseen (notify.escalate_after_min). Standard library only.

  python3 wait.py [--ack "slack=<ts>,github=<n>,..."] [--only slack,github] [--tick 1]
  python3 wait.py login <source>
"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import asks  # noqa: E402
import common  # noqa: E402
import notify  # noqa: E402
import waiter  # noqa: E402
from common import load  # noqa: E402
from sources import github, panel, slack, timers  # noqa: E402

BUILTIN = (panel, timers, slack, github)
HERE = os.path.abspath(__file__)
SKILL = os.path.join(os.path.dirname(HERE), "SKILL.md")
HINT = (f"handle every event per {SKILL} (Handling an event): no dialogs — every question becomes asks.py add "
        "+ a banner; act on panel answers exactly; log with ledger.py")


def seen_path():
    return os.path.join(common.DATA, "panel", "seen.json")


def parse_iso(text):
    return datetime.fromisoformat(text).timestamp()


def escalate(state, now, after_min=None):
    """One push when asks have waited `escalate_after_min` and the panel was not opened meanwhile."""
    after = 60 * float(common.setting("notify.escalate_after_min", 15) if after_min is None else after_min)
    if after <= 0:
        return
    waiting = [a for a in asks.open_asks() if now - parse_iso(a["created"]) >= after]
    if not waiting:
        return
    if now - load(seen_path(), {}).get("at", 0) < after:
        return
    done = set(state.get("escalated", []))
    if not [a["id"] for a in waiting if a["id"] not in done]:
        return
    n = len(waiting)
    notify.push(f"{n} thing{'s' if n != 1 else ''} wait{'' if n != 1 else 's'} for you on the secretary's panel")
    state["escalated"] = sorted(done | {a["id"] for a in waiting})[-500:]


if __name__ == "__main__":
    waiter.main(BUILTIN, HERE, HINT, idle=escalate)
