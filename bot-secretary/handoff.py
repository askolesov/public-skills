#!/usr/bin/env python3
"""Hand an answered ask to a new Claude tab in claude-mux: the tab owns the work from then on.

  python3 handoff.py <ask_id> --name "<tab name>" [--group <group>] <<'BRIEF' … BRIEF

The brief comes on stdin and is kept in handoffs/<ask_id>.md. Opens the tab (config handoff.group, in
handoff.cwd when set) and types one line into it pointing at the brief — asking it first to load the `tab-state`
skill when handoff.ask_tab_state is on (recommended) and claude-mux has `tab note` — re-sending once if the tab
has not started working; then logs `handed <ask> to tab <name> (<id>)` in handled.jsonl. Prints {"tab": id,
"name": name, "brief": path}. The secretary never implements: it only writes the brief and opens the tab.
Without claude-mux (or with handoff.enabled off) it refuses, and the brief is still kept for the user to start a
session with.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import asks  # noqa: E402
import common  # noqa: E402
import panelkit as pk  # noqa: E402
from common import DATA, append_jsonl, flag, now_iso, out  # noqa: E402

HANDLED = os.path.join(DATA, "handled.jsonl")
BRIEFS = os.path.join(DATA, "handoffs")


def conf():
    return common.setting("handoff", {}) or {}


def workdir():
    """Where the tab starts: handoff.cwd, else claude-mux's default."""
    return os.path.expanduser(conf().get("cwd") or "") or None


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


def find(ask_id):
    return asks._all().get(ask_id)


def handoff(ask_id, name, brief, group=None, run=subprocess.run, sleep=time.sleep):
    if not brief.strip():
        raise ValueError("an empty brief: write what the agent should do")
    a = find(ask_id)
    if not a:
        raise ValueError(f"no ask {ask_id}")
    os.makedirs(BRIEFS, exist_ok=True)
    path = os.path.join(BRIEFS, f"{ask_id}.md")
    with open(path, "w") as f:
        f.write(brief)
    if not conf().get("enabled") or not os.environ.get("CLAUDE_MUX_BIN"):
        raise RuntimeError(f"handoffs need claude-mux (and handoff.enabled); the brief is kept in {path}")
    tab = open_tab(name, group or conf().get("group") or "now", pointer(path), run, sleep)
    append_jsonl(HANDLED, {"at": now_iso(), "what": f"handed {ask_id} ({a.get('title', '')}) to tab {name} ({tab})",
                           "link": a.get("url") or ""})
    return {"tab": tab, "name": name, "brief": path}


def main(argv):
    if not argv or argv[0].startswith("-") or not flag("name"):
        print(__doc__, file=sys.stderr)
        return 1
    try:
        result = handoff(argv[0], flag("name"), sys.stdin.read(), flag("group"))
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        out({"error": str(e)}, 1)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
