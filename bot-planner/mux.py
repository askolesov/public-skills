#!/usr/bin/env python3
"""claude-mux, capability-gated: what the installed claude-mux can do, and the bot's start-up placement.

  python3 mux.py caps     {"bin": …, "commands": [...]} — {} outside claude-mux
  python3 mux.py start    rename this Claude tab to the bot's name, open the panel as a browser tab (or reuse the
                          one already showing it) and move it right after this tab; prints what it did and the
                          panel URL. Outside claude-mux, or on a claude-mux without these tab commands, it only
                          prints the URL.

claude-mux is never required. Its CLI is found through $CLAUDE_MUX_BIN, which claude-mux sets in its tabs; the
commands it offers are read from `<bin> tab --help`. Config `mux`: {"name": "<this tab's name>",
"panel_tab": "<the panel tab's name>", "open_panel": true}.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

NEEDED_START = ("list", "info", "rename", "new", "move")


def bin_path():
    b = os.environ.get("CLAUDE_MUX_BIN") or ""
    return b if b and os.path.exists(b) else None


def caps(run=subprocess.run):
    """{"bin", "commands"}: the tab commands this claude-mux knows; {} when there is no claude-mux."""
    b = bin_path()
    if not b:
        return {}
    try:
        p = run([b, "tab", "--help"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    text = (p.stdout or "") + (p.stderr or "")
    cmds = sorted(set(re.findall(r"^\s+tab (\w+)", text, re.M)))
    if "group" in cmds:
        cmds += [f"group {g}" for g in sorted(set(re.findall(r"^\s+tab group (\w+)", text, re.M)))]
    out = {"bin": b, "commands": cmds}
    if "move" in cmds:
        out["move_after"] = "--after" in text
    return out


def _tab(b, args, run):
    p = run([b, "tab", *args], capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip() or f"tab {args[0]} exited {p.returncode}")
    return p.stdout


def panel_url(conf=None):
    c = (common.config() if conf is None else conf).get("panel", {})
    return f"http://127.0.0.1:{c.get('port')}/?k={c.get('key', '')}"


def start(run=subprocess.run, conf=None):
    conf = common.config() if conf is None else conf
    url = panel_url(conf)
    res = {"panel_url": url, "mux": False}
    c = caps(run)
    if not c or any(cmd not in c["commands"] for cmd in NEEDED_START) or not c.get("move_after"):
        res["why"] = "not in claude-mux" if not c else "this claude-mux lacks tab " + "/".join(NEEDED_START)
        return res
    b, m = c["bin"], conf.get("mux", {})
    res["mux"] = True
    me = json.loads(_tab(b, ["info", "--json"], run))
    name = m.get("name") or common.NAME
    if me.get("name") != name:
        _tab(b, ["rename", me["id"], name], run)
        res["renamed"] = name
    if m.get("open_panel", True) is False:
        return res
    port = conf.get("panel", {}).get("port")
    tabs = json.loads(_tab(b, ["list", "--json"], run)).get("tabs") or []
    panel = next((t for t in tabs if t.get("kind") == "browser" and f"127.0.0.1:{port}/" in (t.get("url") or "")),
                 None)
    if panel:
        res["panel_tab"] = panel["id"]
        if panel.get("url") != url and "set" in c["commands"]:
            _tab(b, ["set", panel["id"], "--url", url], run)  # a new key
    else:
        out = _tab(b, ["new", "browser", "--name", m.get("panel_tab") or f"{name} panel", "--url", url], run)
        res["panel_tab"] = out.strip().split("\t")[0]
        res["opened"] = True
    _tab(b, ["move", res["panel_tab"], "--after", me["id"]], run)
    return res


def main(argv):
    if argv[:1] == ["caps"]:
        print(json.dumps(caps()))
    elif argv[:1] == ["start"]:
        try:
            print(json.dumps(start()))
        except (RuntimeError, ValueError, KeyError, OSError, subprocess.TimeoutExpired) as err:
            print(json.dumps({"panel_url": panel_url(), "mux": False, "error": str(err)}))
    else:
        print(__doc__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
