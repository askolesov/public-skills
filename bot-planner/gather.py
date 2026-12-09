#!/usr/bin/env python3
"""The local half of a rebuild, no model: the user's planning files, their open PRs and the claude-mux tabs,
written as one JSON for the rebuild subagent. Trackers (Jira, Linear, …) and anything behind MCP tools are read
by the session.

  python3 gather.py [--out PATH]        default DATA/cache/local.json

Config `planning` (every part optional; a missing file is skipped):
  root         the folder the paths below are relative to
  tasks_file   a Markdown task list: "## Section" headings with "- " lines (sub-bullets kept)
  log_file     a Markdown work log: "## YYYY-MM-DD …" headings with "- " lines; the last `log_days` days are read
  notes_glob   per-project state notes, read whole (e.g. "projects/*/state.md"); folders in `notes_skip` left out
Config `github.enabled`: the user's open PRs through `gh`.
"""
import glob
import json
import os
import re
import subprocess
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402
from common import DATA, flag, now_iso, save  # noqa: E402

PR_URL = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")


def parse_tasks(md):
    rows, section = [], None
    for line in md.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif section and line.startswith("- "):
            rows.append({"section": section, "text": line[2:].strip(), "sub": []})
        elif section and rows and rows[-1]["section"] == section and re.match(r"^\s+- ", line):
            rows[-1]["sub"].append(line.strip()[2:].strip())
    return rows


def parse_log(md, days=7, today=None):
    today = date.fromisoformat(today) if today else date.today()
    cutoff = (today - timedelta(days=days - 1)).isoformat()
    out, cur = [], None
    for line in md.splitlines():
        m = re.match(r"^## (\d{4}-\d{2}-\d{2})", line)
        if m:
            cur = {"day": m.group(1), "items": []} if m.group(1) >= cutoff else None
            if cur:
                out.append(cur)
        elif cur is not None and line.startswith("- "):
            cur["items"].append(line[2:].strip())
    return out


def notes(root, pattern, skip=("done",)):
    """Every file matching pattern under root, read whole; named by its folder (or file) name."""
    rows = []
    for path in sorted(glob.glob(os.path.join(root, pattern))):
        rel = os.path.relpath(path, root)
        if any(part in skip for part in rel.split(os.sep)[:-1]):
            continue
        folder = os.path.basename(os.path.dirname(path))
        with open(path) as f:
            rows.append({"name": folder if folder and os.path.dirname(rel) else rel, "path": rel, "text": f.read()})
    return rows


def gh(args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60, check=True).stdout


def my_prs(run=gh):
    items = json.loads(run(["api", "search/issues?q=is:pr+is:open+author:@me&per_page=100"]))["items"]
    rows = []
    for i in items:
        owner, repo, n = PR_URL.search(i["html_url"]).groups()
        rows.append({"pr": f"{owner.lower()}/{repo.lower()}#{n}", "title": i["title"], "url": i["html_url"],
                     "updated": i["updated_at"]})
    return rows


def mux(args):
    return subprocess.run([os.environ["CLAUDE_MUX_BIN"], *args], capture_output=True, text=True, timeout=30,
                          check=True).stdout


def mux_tabs(run=mux):
    """Claude tabs with their group: what the user is actually working on now."""
    if not os.environ.get("CLAUDE_MUX_BIN"):
        return []
    d = json.loads(run(["tab", "list", "--json"]))
    groups = {g["id"]: g["name"] for g in d.get("groups", [])}
    return [{"name": t["name"], "group": groups.get(t.get("parent"), ""), "status": t.get("status"),
             "note": t.get("note"), "cwd": t.get("cwd")} for t in d.get("tabs", []) if t.get("kind") == "claude"]


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except (FileNotFoundError, IsADirectoryError, TypeError):
        return ""


def snapshot(conf=None):
    conf = common.config() if conf is None else conf
    p = conf.get("planning") or {}
    root = os.path.expanduser(p.get("root") or "~")

    def path(key):
        return os.path.join(root, p[key]) if p.get(key) else None

    snap = {"at": now_iso(), "tasks": parse_tasks(_read(path("tasks_file"))),
            "log": parse_log(_read(path("log_file")), int(p.get("log_days") or 7)),
            "notes": notes(root, p["notes_glob"], tuple(p.get("notes_skip") or ())) if p.get("notes_glob") else [],
            "prs": [], "tabs": [], "errors": []}
    fetch = [("tabs", mux_tabs)]
    if (conf.get("github") or {}).get("enabled", True):
        fetch.insert(0, ("prs", my_prs))
    for key, fn in fetch:
        try:
            snap[key] = fn()
        except Exception as err:  # gh or claude-mux away: the rebuild works with what there is
            snap["errors"].append(f"{key}: {type(err).__name__}: {err}")
    return snap


def main():
    path = flag("out") or os.path.join(DATA, "cache", "local.json")
    snap = snapshot()
    save(path, snap)
    print(json.dumps({"out": path, "tasks": len(snap["tasks"]), "notes": len(snap["notes"]),
                      "log_days": len(snap["log"]), "prs": len(snap["prs"]), "tabs": len(snap["tabs"]),
                      "errors": snap["errors"]}))


if __name__ == "__main__":
    main()
