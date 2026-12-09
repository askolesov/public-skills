#!/usr/bin/env python3
"""Hand a board item to a new Claude tab in claude-mux: the tab owns the work from then on.

  python3 handoff.py <item_id> --name "<tab name>" [--group <group>] <<'BRIEF' … BRIEF

The brief comes on stdin and is kept in handoffs/<item_id>.md. Opens the tab (config handoff.group, in
handoff.cwd when set) and types one line into it pointing at the brief — asking it first to load the `tab-state`
skill when handoff.ask_tab_state is on (recommended) and claude-mux has `tab note` — re-sending once if the tab
has not started working; then logs `handed <item> to tab <name> (<id>)` in handoffs.jsonl. Prints {"tab": id,
"name": name, "brief": path}. The planner never implements: it only writes the brief and opens the tab (same
mechanics as bot-secretary's handoff.py). Without claude-mux (or with handoff.enabled off) it refuses; the brief
is still kept.
"""
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board as boardlib  # noqa: E402
import common  # noqa: E402
import panelkit as pk  # noqa: E402
from common import DATA, append_jsonl, flag, now_iso, out  # noqa: E402

LOG = os.path.join(DATA, "handoffs.jsonl")
BRIEFS = os.path.join(DATA, "handoffs")
BOARD = os.path.join(DATA, "board.json")


def conf():
    return common.setting("handoff", {}) or {}


def workdir():
    """Where the tab starts: handoff.cwd, else the home folder (a tab opened in the skill's folder may exit at
    once)."""
    return os.path.expanduser(conf().get("cwd") or "~")


def tab_state_on(caps=None):
    """Ask the new tab to load tab-state? handoff.ask_tab_state (recommended, on by default) and a claude-mux
    that has `tab note`."""
    if not conf().get("ask_tab_state", True):
        return False
    import mux
    return "note" in ((mux.caps() if caps is None else caps) or {}).get("commands", [])


def pointer(path, tab_state=None):
    tab_state = tab_state_on() if tab_state is None else tab_state
    first = "Load the tab-state skill and keep this tab's note current; then read" if tab_state else "Read"
    return f"{first} your brief in {path} and do what it says."


def open_tab(name, group, line, run=subprocess.run, sleep=time.sleep):
    return pk.open_tab(name, group, line, workdir(), run, sleep)


def brief_path(item_id):
    return os.path.join(BRIEFS, re.sub(r"[^A-Za-z0-9._-]+", "_", item_id) + ".md")


def handoff(item_id, name, brief, group=None, run=subprocess.run, sleep=time.sleep):
    if not brief.strip():
        raise ValueError("an empty brief: write what the agent should do")
    b = boardlib.load(BOARD)
    item = next((i for i in (b or {}).get("items", []) if i["id"] == item_id), None)
    if not item:
        raise ValueError(f"no item {item_id} on the board")
    os.makedirs(BRIEFS, exist_ok=True)
    path = brief_path(item_id)
    with open(path, "w") as f:
        f.write(brief)
    if not conf().get("enabled") or not os.environ.get("CLAUDE_MUX_BIN"):
        raise RuntimeError(f"handoffs need claude-mux (and handoff.enabled); the brief is kept in {path}")
    tab = open_tab(name, group or conf().get("group") or "now", pointer(path), run, sleep)
    append_jsonl(LOG, {"at": now_iso(), "item": item_id, "tab": tab, "name": name, "brief": path,
                       "what": f"handed {item_id} ({item['title']}) to tab {name} ({tab})"})
    return {"tab": tab, "name": name, "brief": path}


def main(argv):
    if not argv or argv[0].startswith("-") or not flag("name"):
        print(__doc__, file=sys.stderr)
        return 1
    try:
        result = handoff(argv[0], flag("name"), sys.stdin.read(), flag("group"))
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        append_jsonl(LOG, {"at": now_iso(), "item": argv[0], "error": str(e)})  # unlocks the card, shows why
        out({"error": str(e)}, 1)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
