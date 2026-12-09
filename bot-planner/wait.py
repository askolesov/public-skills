#!/usr/bin/env python3
"""bot-planner's waiter: wait on its sources at once, with no model in the loop.

Built-in sources: panel (clicks, every 2 s), tick (rebuild / propose slots, hourly, weekly review) and secretary
(new lines in bot-secretary's logs, if it runs here) — plus the local ones in ~/.config/bot/planner/sources/
(waiter.py). Exits with one JSON line {"events": [...], "cursor": "...", "next": "...", "notes": [...]} as soon
as any has something. On start it commits the data folder and bundles it to the backup folder. The planner never
pushes on its own. Standard library only.

  python3 wait.py [--ack "tick=<n>,panel=<n>,..."] [--only tick,panel] [--tick 1]
  python3 wait.py login <source>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import waiter  # noqa: E402
from sources import panel, secretary, timers  # noqa: E402

BUILTIN = (panel, timers, secretary)
HERE = os.path.abspath(__file__)
SKILL = os.path.join(os.path.dirname(HERE), "SKILL.md")
HINT = (f"handle every event per {SKILL} (Handling an event): rebuild / propose / answers / secretary lines; "
        "no dialogs; log answers with ledger.py")

if __name__ == "__main__":
    waiter.main(BUILTIN, HERE, HINT)
