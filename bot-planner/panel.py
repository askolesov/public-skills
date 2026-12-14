#!/usr/bin/env python3
"""bot-planner's panel — the big picture. Stdlib only, rendered fresh on every request.

  panel.py serve       serve on 127.0.0.1:<config panel.port, default 8772>; every request needs ?k=<panel.key>
  panel.py render      print the page (for checking)

Views (?view=): now (today / this week, ranked, each with its goal breadcrumb and the reason), tree (goals →
tasks → subtasks), timeline (by due date), item (&id=: one item and everything under it — what is left of it).
On top: the one open proposal, and a "rebuild now" button. Every open item has "Hand to agent" with a ticket box
(ticked when the item has no ticket link) and a line for instructions; it posts ask_id `item:<id>`, choice
`agent`. Clicks go to panel/answers.jsonl, which the waiter hands to the session. An item an agent tab already
owns (a handoff in handoffs.jsonl, or a `tab` link naming a live claude-mux tab) shows "with agent" and a
"Go to tab" button instead: POST /goto runs `claude-mux tab activate <tab>` right here, no session involved.
A click the session has not handled yet locks its card ("⏳ Planner is working on: <choice> · since hh:mm", a
second click ignored): a proposal until it closes, "Hand to agent" until handoffs.jsonl records the handoff (or
its error), "Rebuild now" until a newer board is built. The look and the behaviour (header, cards, the lock,
live refresh, seen, the tab note) come from panelkit.py, shared byte for byte with bot-secretary. "Hand to
agent" and "Go to tab" show only with handoffs on (config handoff.enabled) and claude-mux there.
"""
import json
import os
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import asks  # noqa: E402
import board as boardlib  # noqa: E402
import common  # noqa: E402
import panelkit as pk  # noqa: E402
from common import DATA, append_jsonl, config, load, now_iso, read_jsonl  # noqa: E402

ANSWERS = os.path.join(DATA, "panel", "answers.jsonl")
SEEN = os.path.join(DATA, "panel", "seen.json")
BOARD = os.path.join(DATA, "board.json")
VIEWS = ("now", "tree", "timeline")
STATUS = os.path.join(DATA, "status.json")
HANDOFFS = os.path.join(DATA, "handoffs.jsonl")
CURSORS = os.path.join(DATA, "cursors.json")
BOT = "planner"
E = pk.E
_flash = pk._flash

CSS = """
.tabs{display:flex;gap:6px;margin:14px 0 4px}
.tab{border:1px solid var(--line);border-radius:999px;padding:4px 12px;text-decoration:none}
.tab.on{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.row{display:grid;grid-template-columns:28px 1fr;gap:4px 10px;padding:8px 0;border-bottom:1px solid var(--line)}
.rank{font-weight:800;color:var(--red)}
.crumb{color:var(--mute);font-size:12px}
.reason{font-size:13px}
.goal{margin:18px 0 6px;font-size:17px}
.kids{margin-left:20px;border-left:2px solid var(--line);padding-left:10px}
.st{font-size:11px;border:1px solid var(--line);border-radius:999px;padding:0 7px;margin-left:6px}
.st.agent{background:var(--ink);color:var(--bg);border-color:var(--ink)}
"""

ITEM_WAIT = 20 * 60  # an unhandled "Hand to agent" stops locking after 20 min (the session may be gone)
REBUILD_WAIT = 2 * 3600


def pending(b=None):
    """Clicks the session has not handled yet: {ask_id: the answer row}. A proposal's answer counts while the
    proposal is open; an item's "Hand to agent" until handoffs.jsonl has a row for it from after the click (or
    20 min pass); "Rebuild now" until the board was built after the click (or 2 h pass)."""
    answers = read_jsonl(ANSWERS)
    out = pk.pending_asks(asks.open_asks(), answers)
    logged = {}
    for r in read_jsonl(HANDOFFS):
        if r.get("item"):
            logged[r["item"]] = max(logged.get(r["item"], ""), r.get("at", ""))
    built = (b or {}).get("built", "")
    for r in pk.live(answers):
        aid, at = r.get("ask_id", ""), r.get("at", "")
        if aid.startswith("item:"):
            if logged.get(aid[5:], "") < at and pk.age(at) < ITEM_WAIT:
                out[aid] = r
        elif aid == "rebuild":
            if _before(built, at) and pk.age(at) < REBUILD_WAIT:
                out[aid] = r
    return out


def _before(a, b):
    """a < b as moments (ISO times in any zone, "Z" too); an unreadable `a` counts as before."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(a.replace("Z", "+00:00")) < datetime.fromisoformat(b.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return True


def failed_handoffs():
    """The latest handoff row per item, when it is an error: {item_id: error text}."""
    last = {}
    for r in read_jsonl(HANDOFFS):
        if r.get("item"):
            last[r["item"]] = r
    return {k: r["error"] for k, r in last.items() if r.get("error")}


def links(item):
    out = []
    for link in item.get("links") or []:
        url = pk.safe_url(link.get("url"))
        label = E(link.get("ref") or link.get("title") or link.get("kind", ""))
        out.append(f'<a href="{E(url)}" target="_blank">{label}</a>' if url else label)
    return " · ".join(out)


def live_tabs(run=None):
    return pk.live_tabs(run) if run else pk.live_tabs()


def handed():
    """The latest handoff per item: {item_id: tab_id}."""
    return {r["item"]: r["tab"] for r in read_jsonl(HANDOFFS) if r.get("item") and r.get("tab")}


def agent_tab(item, tabs, handed_out):
    """The live claude-mux tab that owns the item, or None: its planner handoff, else a `tab` link whose ref is
    the name of exactly one live tab (the secretary's handoffs and work tabs show up that way)."""
    t = tabs.get(handed_out.get(item["id"]))
    if t and t.get("status") != "exited":
        return t
    for link in item.get("links") or []:
        if link.get("kind") == "tab":
            same = [t for t in tabs.values() if t.get("name") == link.get("ref") and t.get("status") != "exited"]
            if len(same) == 1:
                return same[0]
    return None


TICKET_KINDS = {"jira", "linear", "issue"}


def has_ticket(item):
    return any(link.get("kind") in TICKET_KINDS for link in item.get("links") or [])


def can_undo(aid):
    """The click on this card stands and the waiter has not read it yet: the lock offers Undo."""
    return pk.unread(read_jsonl(ANSWERS), aid, pk.panel_read(CURSORS))


def hand_form(i, key, sent=None, error=""):
    """"Hand to agent" for one item (a new Claude tab owns it; the ticket box is ticked when it has no ticket),
    the lock while the click is unhandled, the error after a failed handoff."""
    if not key or i.get("status") == "done":
        return ""
    aid = f"item:{i['id']}"
    return pk.hand_form(key, aid, BOT, not has_ticket(i), sent, error, undo=bool(sent) and can_undo(aid))


def goto_form(tab, key):
    return (f'<form class="hand" method="post" action="/goto?k={E(key)}">'
            f'<input type="hidden" name="tab" value="{E(tab["id"])}">'
            f'<button name="choice" value="goto">Go to tab</button></form>')


def item_line(i, rank=None, key="", ctx=None):
    tabs, handed_out, sent, failed = ctx if ctx and key else ({}, {}, {}, {})
    tab = agent_tab(i, tabs, handed_out) if ctx and key else None
    badge = (f'<span class="st agent">with agent · {E(tab.get("name", ""))} · {E(tab.get("status", ""))}</span>'
             if tab else "")
    mine = sent.get(f"item:{i['id']}")
    action = ("" if not (ctx and key) else goto_form(tab, key) if tab and not mine
              else hand_form(i, key, mine, failed.get(i["id"], "")))
    due = f' · due {E(i["due"])}' if i.get("due") else ""
    wait = f' · waiting on {E(i["waiting_on"])}' if i.get("waiting_on") else ""
    nxt = f'<div class="reason">next: {pk.md_inline(i["next"])}</div>' if i.get("next") else ""
    focus = (f' · <a href="/?view=item&id={E(urllib.parse.quote(i["id"]))}&k={E(key)}">what is left</a>'
             if key else "")
    return (f'<div class="row"><div class="rank">{"" if rank is None else rank}</div><div>'
            f'<b>{E(i["title"])}</b><span class="st">{E(i["status"])}</span>{badge}'
            f'<div class="crumb">{E(i.get("breadcrumb", ""))}{due}{wait}</div>'
            f'<div class="reason">{pk.md_inline(i.get("reason", ""))}</div>{nxt}'
            f'<div class="crumb">{links(i)}{focus}</div>{action}</div></div>')


def view_now(b, key="", q=None, ctx=None):
    rows, band = [], None
    for n, i in enumerate(boardlib.now_view(b), 1):
        if i["band"] != band:
            band = i["band"]
            rows.append(f'<h2>{"Today" if band == "today" else "This week"}</h2>')
        rows.append(item_line(i, n, key, ctx))
    return "".join(rows) or '<p class="meta">Nothing for today or this week.</p>'


def node_html(n, key, ctx=None):
    kids = "".join(node_html(c, key, ctx) for c in n["children"] if c["item"]["status"] != "done")
    return item_line(n["item"], key=key, ctx=ctx) + (f'<div class="kids">{kids}</div>' if kids else "")


def view_tree(b, key="", q=None, ctx=None):
    out = []
    for g in boardlib.tree(b):
        goal = g["goal"]
        due = f' <span class="crumb">due {E(goal["due"])}</span>' if goal.get("due") else ""
        why = f'<div class="crumb">{pk.md_inline(goal.get("why") or "")}</div>'
        out.append(f'<h3 class="goal">{E(goal["title"])}{due}</h3>{why}'
                   + "".join(node_html(n, key, ctx) for n in g["items"]))
    return "".join(out)


def view_timeline(b, key="", q=None, ctx=None):
    return "".join(f'<h2>{E(day)}</h2>' + "".join(item_line(i, key=key, ctx=ctx) for i in items)
                   for day, items in boardlib.timeline(b)) or '<p class="meta">Nothing has a due date.</p>'


def view_item(b, key="", q=None, ctx=None):
    """One item and every open item under it, ranked: what is left of it."""
    n = boardlib.subtree(b, (q or {}).get("id", [""])[0])
    if n is None:
        return '<p class="meta">No such item on the board.</p>'
    kids = [c for c in n["children"] if c["item"]["status"] != "done"]
    return (item_line(n["item"], key=key, ctx=ctx) + f'<h2>Left: {len(kids)}</h2>'
            + "".join(node_html(c, key, ctx) for c in kids))


def render(key, view="now", q=None):
    view = view if view in VIEWS or view == "item" else "now"
    b = boardlib.load(BOARD)
    open_asks = asks.open_asks()
    sent = pending(b)
    tabs = "".join(f'<a class="tab{" on" if v == view else ""}" href="/?view={v}&k={E(key)}">{v.capitalize()}</a>'
                   for v in VIEWS)
    if b is None:
        body, built = '<p class="meta">No board yet — the first rebuild is running.</p>', ""
    else:
        hand = bool(common.setting("handoff.enabled", False))
        ctx = (live_tabs(), handed(), sent, failed_handoffs()) if key and hand else None
        body = {"now": view_now, "tree": view_tree, "timeline": view_timeline, "item": view_item}[view](b, key, q, ctx)
        built = f'<span class="meta">built {E(b["built"][5:16].replace("T", " "))}</span>'
    top = built + pk.button_form(key, "rebuild", "rebuild", "Rebuild now", BOT, sent.get("rebuild"),
                                undo=bool(sent.get("rebuild")) and can_undo("rebuild"))
    answers = read_jsonl(ANSWERS)
    cards = pk.needs_you(pk.ask_card(a, key, BOT, sent.get(a["id"]), handoff=False,
                                     undo=bool(sent.get(a["id"])) and can_undo(a["id"]),
                                     draft=pk.undone_text(answers, a["id"])) for a in open_asks)
    return pk.page(BOT, key, len(open_asks), load(STATUS, {}).get("summary", ""),
                   f'{cards}<nav class="tabs">{tabs}</nav>{body}', top=top, css=CSS)


def handle_get(path, key):
    if not pk.ok_key(path, key):
        return 403, "forbidden"
    q = pk.query(path)
    pk.get_seen(path, SEEN)
    return 200, render(key, q.get("view", ["now"])[0], q)


def handle_post(path, body, key, referer=""):
    route = pk.route(path)
    if not pk.ok_key(path, key) or route not in ("/answer", "/seen", "/goto", "/undo"):
        return 403, "forbidden"
    if route == "/seen":
        pk.mark_seen(SEEN)
        return 204, ""
    form = pk.form(body)
    if route == "/goto":
        goto(form.get("tab", ""))
        return 303, pk.back_to(referer, key)
    if not form.get("ask_id"):
        return 400, "no ask_id"
    aid = form["ask_id"]
    if route == "/undo":
        if can_undo(aid):
            append_jsonl(ANSWERS, {**pk.undo_row(aid), "at": now_iso()})
        else:
            pk.flash("Too late to undo: the planner already read that click.")
        return 303, pk.back_to(referer, key)
    stale = not (aid == "rebuild" or aid.startswith("item:") or any(a["id"] == aid for a in asks.open_asks()))
    if stale or aid in pending(boardlib.load(BOARD)):
        return 303, pk.back_to(referer, key)  # a second click or a stale page: one action per card
    append_jsonl(ANSWERS, {**pk.answer_row(form), "at": now_iso()})
    return 303, pk.back_to(referer, key)


def goto(tab, run=subprocess.run):
    """Switch the claude-mux window to the tab (POST /goto, no session involved); why not, in the flash line."""
    return pk.activate(tab, live_tabs(run), run)


def main(argv):
    c = config().get("panel", {})
    if argv[:1] == ["serve"]:
        key = c.get("key", "")
        if not key:
            print(json.dumps({"error": f"no panel.key in {common.CONFIG}: run setup"}))
            return 1
        pk.serve(c.get("port", 8772), lambda p: handle_get(p, key), lambda p, b, r: handle_post(p, b, key, r))
    elif argv[:1] == ["render"]:
        print(render(c.get("key", "")))
    else:
        print(__doc__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
