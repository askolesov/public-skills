"""The waiter core both bots share: load the sources (built-in and local), poll each on its own interval, and
exit with one JSON line {"events": [...], "cursor": "...", "next": "..."} as soon as any has something, or a
source needs a login, keeps failing, or is not configured. No model in the loop; standard library only.

A source is a module with:
  NAME          the event kind and its key in cursors.json ("slack")
  EVERY         seconds between polls
  LoginNeeded   an exception class poll() raises when the user must log in
  login()       runs the login (opens the browser); called by `wait.py login <NAME>`
  poll(sub)     -> list of event dicts, each with "kind", "source", "key" (unique, stable) and "topics";
                `sub` is this source's own dict in cursors.json, kept between runs. Put what you hand out in
                sub["pending"] ({key: event}) so an un-acked batch is handed out again after a crash.
  cursor_of(rows, sub) -> a short string without "," "=" or spaces, saying how far this batch goes
  ack(sub, cursor)     everything up to cursor is handled: drop it from sub["pending"]
Raise common.NotConfigured from poll() when a setting is missing: it is reported at once.

Local sources: every `~/.config/bot-<name>/sources/*.py` is loaded as `sources.<file stem>` (so one local source
can import another with `from sources import x`). A local source with the NAME of a built-in replaces it (use a
different file name). `sources.<NAME>.enabled: false` in the config switches any source off. A note
`sources/<NAME>.md` next to it is how the session handles its events: the exit line lists the notes to read.
"""
import importlib
import os
import sys
import time

import common
from common import load, save

FAILURES_BEFORE_DOWN = 5
REQUIRED = ("NAME", "EVERY", "LoginNeeded", "login", "poll", "cursor_of", "ack")


def ext_dir():
    return os.path.join(common.CONF, "sources")


def note_path(name):
    """The handling note for a source: a local one wins over a built-in one."""
    for d in (ext_dir(), os.path.join(common.SKILL, "sources")):
        p = os.path.join(d, f"{name}.md")
        if os.path.exists(p):
            return p
    return None


def load_extensions():
    """(modules, broken): every local source that loads and has the interface; broken = {file: error}."""
    d = ext_dir()
    if not os.path.isdir(d):
        return [], {}
    import sources
    if d not in sources.__path__:
        sources.__path__.append(d)
    mods, broken = [], {}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".py") or fn.startswith(("_", ".")):
            continue
        stem = fn[:-3]
        try:
            m = importlib.import_module(f"sources.{stem}")
            if os.path.dirname(os.path.realpath(m.__file__)) != os.path.realpath(d):
                raise ImportError(f"{fn} has the file name of a built-in source; rename it")
            missing = [a for a in REQUIRED if not hasattr(m, a)]
            if missing:
                raise ImportError("missing " + ", ".join(missing))
            mods.append(m)
        except Exception as err:  # one bad local file must not stop the bot
            broken[stem] = f"{type(err).__name__}: {err}"
    return mods, broken


def enabled(module, conf=None):
    c = common.source_config(module.NAME) if conf is None else conf.get("sources", {}).get(module.NAME, {})
    return c.get("enabled", True) is not False


def all_sources(builtin, conf=None):
    """(sources in force, broken extensions): built-ins, replaced by a local source of the same NAME, plus the
    other local sources; switched-off ones left out."""
    ext, broken = load_extensions()
    by_name = {m.NAME: m for m in builtin}
    for m in ext:
        by_name[m.NAME] = m
    return [m for m in by_name.values() if enabled(m, conf)], broken


def load_state(path, sources):
    state = load(path, None) or {}
    for module in sources:
        state.setdefault(module.NAME, {})
    return state


def parse_ack(text):
    pairs = (part.split("=", 1) for part in text.split(",") if "=" in part)
    return {name.strip(): value.strip() for name, value in pairs}


def exit_line(sources, state, rows_by, login, down, wait_py, hint):
    rows = [r for m in sources for r in rows_by.get(m.NAME, [])]
    line = {"events": rows}
    if rows:
        line["cursor"] = ",".join(f"{m.NAME}={m.cursor_of(rows_by[m.NAME], state[m.NAME])}"
                                  for m in sources if rows_by.get(m.NAME))
        notes = sorted({p for m in sources if rows_by.get(m.NAME) for p in [note_path(m.NAME)] if p})
        if notes:
            line["notes"] = notes
    if login:
        line["login"] = login
    if down:
        line["down"] = down
    steps = []
    if rows:
        steps.append(hint + (" (read the notes listed first)" if line.get("notes") else ""))
    for name in login:
        steps.append(f"run python3 {wait_py} login {name} (it opens the browser); if that fails, an ask with the link")
    if down:
        steps.append("one ask per down source (retry / fix the setting / watch without it), one push at most")
    restart = f"python3 {wait_py}" + (f" --ack '{line['cursor']}'" if rows else "")
    line["next"] = "; ".join(steps) + f"; then restart in the background: {restart}"
    code = 0 if rows else (2 if login else 1)
    return line, code


def run(sources, state, state_path, wait_py, hint, ack=None, tick=1, sleep=time.sleep, all_sources=None,
        idle=None, broken=None):
    """Poll until something is worth a turn; returns (line, exit code).

    A source that needs a login or keeps failing is reported once (state["reported"]). Until it works again it
    is retried once per run and then left alone, so it never stops the others being watched. `idle(state, now)`
    runs between polls (the secretary's reminder push).
    """
    reported = state.setdefault("reported", {})
    if ack:
        for name, cursor in parse_ack(ack).items():
            module = next((m for m in (all_sources or sources) if m.NAME == name), None)
            if module:
                module.ack(state.setdefault(name, {}), cursor)
    save(state_path, state)

    def done(rows_by, login, down):
        return exit_line(sources, state, rows_by, login, down, wait_py, hint)

    for k in [k for k in reported if k.startswith("load:") and k[5:] not in (broken or {})]:
        del reported[k]
    pending = {m.NAME: list(state[m.NAME].get("pending", {}).values()) for m in sources}
    if any(pending.values()):
        # Handed out before but never acked (a compact, a crash): hand them out again.
        return done(pending, [], {})

    first_down = {}
    for stem, err in (broken or {}).items():
        if reported.get(f"load:{stem}") != err:
            first_down[f"load:{stem}"] = err
            reported[f"load:{stem}"] = err
    live = list(sources)
    failures = {m.NAME: 0 for m in sources}
    last = {m.NAME: None for m in sources}
    while True:
        rows_by, login, down = {}, [], dict(first_down)
        first_down = {}
        for module in list(live):
            name = module.NAME
            if last[name] is not None and time.time() - last[name] < module.EVERY:
                continue
            last[name] = time.time()
            problem = None
            try:
                rows_by[name] = module.poll(state[name])
                failures[name] = 0
                reported.pop(name, None)
            except module.LoginNeeded:
                problem = "login"
            except common.NotConfigured as err:
                problem = f"not configured: {err}"
            except Exception as err:  # a network blip, a gateway restart, an unreadable reply
                failures[name] += 1
                if failures[name] >= FAILURES_BEFORE_DOWN:
                    problem = f"{type(err).__name__}: {err}"
            if problem:
                live.remove(module)
                if name not in reported:
                    (login.append(name) if problem == "login" else down.__setitem__(name, problem))
                reported[name] = problem
            save(state_path, state)
        if any(rows_by.values()) or login or down:
            return done(rows_by, login, down)
        if idle:
            try:
                idle(state, time.time())
            except Exception as err:  # a push channel being away must not stop the watching
                print(f"idle work failed: {err}", file=sys.stderr)
        if not live:
            # Everything left is a source already reported: say it again rather than watch nothing.
            again_login = [n for n, p in reported.items() if p == "login"]
            again_down = {n: p for n, p in reported.items() if p != "login"}
            return done({}, again_login, again_down)
        sleep(tick)


def main(builtin, wait_py, hint, idle=None):
    """The waiter's command line: `wait.py [--ack C] [--only a,b] [--tick S]` or `wait.py login <source>`."""
    import data
    import ledger
    sources, broken = all_sources(builtin)
    if sys.argv[1:2] == ["login"]:
        name = sys.argv[2] if len(sys.argv) > 2 else ""
        module = next((m for m in sources if m.NAME == name), None)
        if not module:
            common.out({"error": "usage: python3 wait.py login " + "|".join(m.NAME for m in sources)}, 1)
        module.login()
        common.out({"logged_in": name, "next": f"start the waiter again in the background: python3 {wait_py}"}, 0)

    only = (common.flag("only") or "").split(",")
    chosen = [m for m in sources if not any(only) or m.NAME in only]
    try:
        data.init()
        res = data.backup()
        if not res["ok"]:
            print("backup skipped: " + res.get("why", "?"), file=sys.stderr)
        ledger.prune()
    except Exception as err:  # a stale index.lock, a full disk: report, keep watching
        print(f"data folder housekeeping failed: {type(err).__name__}: {err}", file=sys.stderr)
    state_path = os.path.join(common.DATA, "cursors.json")
    line, code = run(chosen, load_state(state_path, sources), state_path, wait_py, hint, ack=common.flag("ack"),
                     tick=float(common.flag("tick", "1")), all_sources=sources, idle=idle, broken=broken)
    common.out(line, code)
