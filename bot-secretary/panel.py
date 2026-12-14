#!/usr/bin/env python3
"""bot-secretary's panel — the user's control point. Stdlib only, rendered fresh on every request.

  panel.py serve       serve on 127.0.0.1:<config panel.port, default 8771>; every request needs ?k=<panel.key>
  panel.py render      print the page (for checking)

GET / shows: what needs the user (urgent first, then oldest), what the bot handled alone today, the digest.
Every ask also carries "Hand to agent" (choice `agent`) with a ticket checkbox, pre-ticked when the ask has
`ticket: true`. POST /answer (ask_id, choice, text, and `ticket` for `agent`) appends to panel/answers.jsonl,
which the waiter hands to the session. Until the waiter has read a click (it waits `panel.undo_seconds` first),
the card shows Undo: POST /undo (ask_id) appends an undo row and the card comes back with its text typed in. Opening the page records panel/seen.json, which holds back the reminder
push. "Hand to agent" shows only when handoffs are on (config handoff.enabled). The look and the behaviour
(cards, the click lock, live refresh, seen, the tab note) come from panelkit.py, shared byte for byte with
bot-planner.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import asks  # noqa: E402
import common  # noqa: E402
import panelkit as pk  # noqa: E402
from common import DATA, append_jsonl, config, load, now_iso, read_jsonl  # noqa: E402

ANSWERS = os.path.join(DATA, "panel", "answers.jsonl")
SEEN = os.path.join(DATA, "panel", "seen.json")
HANDLED = os.path.join(DATA, "handled.jsonl")
DIGEST = os.path.join(DATA, "digest.jsonl")
STATUS = os.path.join(DATA, "status.json")
CURSORS = os.path.join(DATA, "cursors.json")
BOT = "secretary"
E = pk.E


def pending():
    """Clicks the session has not picked up yet, for asks still open: {ask_id: the answer row}."""
    return pk.pending_asks(asks.open_asks(), read_jsonl(ANSWERS))


def today_rows(path):
    day = time.strftime("%Y-%m-%d")
    return [r for r in read_jsonl(path) if r.get("at", "").startswith(day)]


def entry(r):
    url = pk.safe_url(r.get("link"))
    link = f' <a href="{E(url)}" target="_blank">↗</a>' if url else ""
    return f'<li><span class="meta">{E(r.get("at", "")[11:16])}</span> {E(r.get("what") or r.get("text") or "")}{link}</li>'


def render(key):
    open_asks = asks.open_asks()
    sent = pending()
    answers, read = read_jsonl(ANSWERS), pk.panel_read(CURSORS)
    handled = today_rows(HANDLED)
    digest = today_rows(DIGEST)
    hand = bool(common.setting("handoff.enabled", False))
    body = (pk.needs_you(pk.ask_card(a, key, BOT, sent.get(a["id"]), handoff=hand,
                                          undo=pk.unread(answers, a["id"], read),
                                          draft=pk.undone_text(answers, a["id"]))
                         for a in open_asks)
            + f'<h2>Handled by me · today</h2><ul>{"".join(entry(r) for r in reversed(handled)) or "<li class=meta>nothing yet</li>"}</ul>'
            + f'<details><summary><h2 style="display:inline">Digest · today ({len(digest)})</h2></summary>'
            + f'<ul>{"".join(entry(r) for r in reversed(digest))}</ul></details>')
    return pk.page(BOT, key, len(open_asks), load(STATUS, {}).get("summary", ""), body)


def handle_get(path, key):
    if not pk.ok_key(path, key):
        return 403, "forbidden"
    pk.get_seen(path, SEEN)
    return 200, render(key)


def handle_post(path, body, key, referer=""):
    route = pk.route(path)
    if not pk.ok_key(path, key) or route not in ("/answer", "/seen", "/undo"):
        return 403, "forbidden"
    if route == "/seen":
        pk.mark_seen(SEEN)
        return 204, ""
    form = pk.form(body)
    if not form.get("ask_id"):
        return 400, "no ask_id"
    if route == "/undo":
        if pk.unread(read_jsonl(ANSWERS), form["ask_id"], pk.panel_read(CURSORS)):
            append_jsonl(ANSWERS, {**pk.undo_row(form["ask_id"]), "at": now_iso()})
        else:
            pk.flash("Too late to undo: the secretary already read that click.")
        return 303, pk.back_to(referer, key)
    if form["ask_id"] in pending() or not any(a["id"] == form["ask_id"] for a in asks.open_asks()):
        return 303, pk.back_to(referer, key)  # already answered (a second click, a stale page): one action per ask
    append_jsonl(ANSWERS, {**pk.answer_row(form), "at": now_iso()})
    return 303, pk.back_to(referer, key)


def main(argv):
    c = config().get("panel", {})
    if argv[:1] == ["serve"]:
        key = c.get("key", "")
        if not key:
            print(json.dumps({"error": f"no panel.key in {common.CONFIG}: run setup"}))
            return 1
        pk.serve(c.get("port", 8771), lambda p: handle_get(p, key), lambda p, b, r: handle_post(p, b, key, r))
    elif argv[:1] == ["render"]:
        print(render(c.get("key", "")))
    else:
        print(__doc__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
