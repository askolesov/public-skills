#!/usr/bin/env python3
"""The board: the user's big picture as one JSON file, and the views the panel shows of it.

board.json = {"built": iso, "goals": [goal], "items": [item], "notes": str}
  goal = {id, title, why, due|null, status: active|done|parked, links: [link]}
  item = {id, title, goal|null, parent|null, status: todo|doing|waiting|parked|done, waiting_on|null, due|null,
          size: S|M|L|null, next, band: today|week|later|dormant, rank: int, reason, links: [link]}
  link = {kind, ref, url, title} — kind is a short lowercase word: jira, linear, issue, pr, slack, doc, tasks,
         tab (a claude-mux tab, ref = its name), or whatever a local source links to

  python3 board.py check <path>          print problems; exit 1 if any
  python3 board.py save <src> [<dst>]    check src and save it as the board (default DATA/board.json), keeping
                                         the previous one as board.prev.json; exit 1 and change nothing if invalid
"""
import json
import os
import re
import shutil
import sys

GOAL_KEYS = ("id", "title", "why", "due", "status", "links")
ITEM_KEYS = ("id", "title", "goal", "parent", "status", "waiting_on", "due", "size", "next", "band", "rank",
             "reason", "links")
GOAL_STATUS = {"active", "done", "parked"}
ITEM_STATUS = {"todo", "doing", "waiting", "parked", "done"}
BANDS = ("today", "week", "later", "dormant")
SIZES = {"S", "M", "L", None}
LINK_KIND = re.compile(r"^[a-z][a-z0-9-]{0,19}$")
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/#@-]{0,119}$")  # quoted on command lines: no quotes, $ or spaces
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STR_KEYS = {"goal": ("id", "title", "why"), "item": ("id", "title", "next", "reason")}
OPT_STR_KEYS = {"goal": (), "item": ("goal", "parent", "waiting_on")}
NO_GOAL = {"id": None, "title": "No goal", "why": "", "due": None, "status": "active", "links": []}


def check(b):
    """Problems with a board, empty when valid. Checks types too: a board that passes renders without errors."""
    if not isinstance(b, dict):
        return ["board is not an object"]
    problems = [f"missing {k}" for k in ("built", "goals", "items") if k not in b]
    if problems:
        return problems
    if not isinstance(b["built"], str):
        problems.append("built must be a string")
    for key in ("goals", "items"):
        if not isinstance(b[key], list) or not all(isinstance(r, dict) for r in b[key]):
            problems.append(f"{key} must be a list of objects")
    if problems:
        return problems
    ids = set()
    for kind, rows, keys in (("goal", b["goals"], GOAL_KEYS), ("item", b["items"], ITEM_KEYS)):
        for r in rows:
            name = f"{kind} {r.get('id', '?')}"
            problems += [f"{name}: missing {k}" for k in keys if k not in r]
            problems += [f"{name}: {k} must be a string" for k in STR_KEYS[kind] if not isinstance(r.get(k), str)]
            problems += [f"{name}: {k} must be a string or null" for k in OPT_STR_KEYS[kind]
                         if r.get(k) is not None and not isinstance(r.get(k), str)]
            if r.get("due") is not None and not (isinstance(r["due"], str) and DATE.match(r["due"])):
                problems.append(f"{name}: due must be YYYY-MM-DD or null")
            if not (isinstance(r.get("id"), str) and SAFE_ID.match(r["id"])):
                problems.append(f"{name}: id must start with a letter or digit and hold only letters, digits and . _ : / # @ - (it goes on command lines)")
            if r.get("id") in ids:
                problems.append(f"{name}: duplicate id")
            ids.add(r.get("id"))
            links = r.get("links")
            if not isinstance(links, list) or not all(isinstance(x, dict) for x in links):
                problems.append(f"{name}: links must be a list of objects")
                continue
            for link in links:
                if not isinstance(link.get("kind"), str) or not LINK_KIND.match(link["kind"]):
                    problems.append(f"{name}: link kind {link.get('kind')!r}")
                for k in ("ref", "url", "title"):
                    if link.get(k) is not None and not isinstance(link[k], str):
                        problems.append(f"{name}: link {k} must be a string")
    for g in b["goals"]:
        if g.get("status") not in GOAL_STATUS:
            problems.append(f"goal {g.get('id')}: status {g.get('status')!r}")
    for i in b["items"]:
        if i.get("status") not in ITEM_STATUS:
            problems.append(f"item {i.get('id')}: status {i.get('status')!r}")
        if i.get("band") not in BANDS:
            problems.append(f"item {i.get('id')}: band {i.get('band')!r}")
        if i.get("size") not in SIZES:
            problems.append(f"item {i.get('id')}: size {i.get('size')!r}")
        if not isinstance(i.get("rank"), int) or isinstance(i.get("rank"), bool):
            problems.append(f"item {i.get('id')}: rank must be an int")
    return problems


def _valid(path):
    try:
        with open(path) as f:
            b = json.load(f)
        return b if not check(b) else None
    except Exception:  # missing, half-written, wrong shape: not a board
        return None


def load(path):
    """The board; when it is missing or broken, the previous one; None when neither is valid."""
    return _valid(path) or _valid(os.path.join(os.path.dirname(path), "board.prev.json"))


def save(path, b):
    """Validate and write; `built` is stamped here, in local time like the panel's clicks, whatever the
    rebuild wrote (a UTC `built` kept "Rebuild now" locked for hours east of UTC)."""
    if isinstance(b, dict):
        from common import now_iso
        b["built"] = now_iso()
    problems = check(b)
    if problems:
        raise ValueError("; ".join(problems))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(b, f, ensure_ascii=False, indent=1)
    if _valid(path):  # keep the last good board; board.json is never absent
        shutil.copyfile(path, os.path.join(os.path.dirname(path), "board.prev.json"))
    os.replace(tmp, path)


def _by_id(b):
    return {i["id"]: i for i in b["items"]}, {g["id"]: g for g in b["goals"]}


def breadcrumb(b, item):
    items, goals = _by_id(b)
    parts, seen, cur = [], set(), item.get("parent")
    while cur in items and cur not in seen:
        seen.add(cur)
        parts.append(items[cur]["title"])
        cur = items[cur].get("parent")
    goal = goals.get(item.get("goal"))
    if goal:
        parts.append(goal["title"])
    return " › ".join(reversed(parts))


def now_view(b):
    rows = [i for i in b["items"] if i["band"] in ("today", "week") and i["status"] != "done"]
    rows.sort(key=lambda i: (BANDS.index(i["band"]), i["rank"]))
    return [{**i, "breadcrumb": breadcrumb(b, i)} for i in rows]


def tree(b):
    items, goals = _by_id(b)

    def node(i):
        kids = sorted((c for c in b["items"] if c.get("parent") == i["id"]), key=lambda c: c["rank"])
        return {"item": i, "children": [node(c) for c in kids]}

    def goal_of(i):
        seen, cur = set(), i
        while cur.get("parent") in items and cur["id"] not in seen:  # a subtask belongs to its top task's goal
            seen.add(cur["id"])
            cur = items[cur["parent"]]
        return cur.get("goal") if cur.get("goal") in goals else None

    tops = [i for i in b["items"] if i.get("parent") not in items]
    out = []
    for g in b["goals"] + [NO_GOAL]:
        mine = sorted((i for i in tops if goal_of(i) == g["id"]), key=lambda i: (BANDS.index(i["band"]), i["rank"]))
        if mine or g is not NO_GOAL:
            out.append({"goal": g, "items": [node(i) for i in mine]})
    return out


def subtree(b, item_id):
    """One item as a tree node, {"item", "children"}, its children ranked; None when it is not on the board."""
    items = {i["id"]: i for i in b["items"]}
    if item_id not in items:
        return None

    def node(i):
        kids = sorted((c for c in b["items"] if c.get("parent") == i["id"]), key=lambda c: (BANDS.index(c["band"]), c["rank"]))
        return {"item": i, "children": [node(c) for c in kids]}
    return node(items[item_id])


def timeline(b):
    days = {}
    for i in b["items"]:
        if i.get("due") and i["status"] != "done":
            days.setdefault(i["due"], []).append(i)
    return sorted(days.items())


def has_open_proposal(open_asks):
    return any(a.get("kind") == "proposal" for a in open_asks)


def main(argv):
    if argv[:1] == ["check"] and len(argv) == 2:
        try:
            with open(argv[1]) as f:
                problems = check(json.load(f))
        except (OSError, ValueError) as err:
            problems = [str(err)]
        for p in problems:
            print(p)
        return 1 if problems else 0
    if argv[:1] == ["save"] and len(argv) in (2, 3):
        from common import DATA
        dst = argv[2] if len(argv) == 3 else os.path.join(DATA, "board.json")
        try:
            with open(argv[1]) as f:
                save(dst, json.load(f))
        except (OSError, ValueError) as err:
            print(f"not saved: {err}")
            return 1
        print(f"saved {dst}")
        return 0
    print(__doc__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
