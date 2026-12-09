"""Getting the user's attention: a banner that opens the panel, an optional push to another device, the face.

  python3 notify.py banner --title T --message M [--urgent] [--url U]
  python3 notify.py push --text T [--urgent]      prints the push id (store it on the ask as push_id)
  python3 notify.py banner|push -                 the same, as JSON on stdin ({"title","message","url","urgent"}
                                                  / {"text","urgent"}): the form for any text from other people
  python3 notify.py face --summary "<last thing done>"   writes status.json
  python3 notify.py face -                        the same, the summary as text on stdin

Config `notify`:
  banner          "terminal-notifier" | "osascript" | "none"   (macOS; setup picks what is installed)
  terminal_notifier   its path (setup fills it in)
  push_command    a command list with "{text}" in it, e.g. ["mycli", "send", "{text}"]; its first output line is
                  the push id. Empty = no push channel.
  quiet_hours     ["22:00", "08:00"] — no banners or pushes in between, except urgent ones. Empty = never quiet.
The panel's own browser tab shows the open count itself (panelkit), so nothing here renames tabs.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402


def conf():
    return common.setting("notify", {}) or {}


def _minutes(hhmm):
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def quiet(now=None, hours=None):
    """Inside the configured quiet hours (which may wrap past midnight)?"""
    hours = conf().get("quiet_hours") if hours is None else hours
    if not hours or len(hours) != 2:
        return False
    lt = time.localtime(time.time() if now is None else now)
    cur, start, end = lt.tm_hour * 60 + lt.tm_min, _minutes(hours[0]), _minutes(hours[1])
    return start <= cur < end if start <= end else cur >= start or cur < end


def banner(title, message, persistent=False, url=None, run=subprocess.run):
    """A banner that opens the panel when clicked (terminal-notifier), or a plain notification (osascript).
    Returns what was used, or None when banners are off or it is quiet hours."""
    c = conf()
    kind = c.get("banner", "none")
    if kind == "none" or (quiet() and not persistent):
        return None
    if kind == "terminal-notifier":
        tn = c.get("terminal_notifier") or shutil.which("terminal-notifier") or "terminal-notifier"
        args = [tn, "-title", title, "-message", message, "-group", common.BOT, "-sound", "Glass"]
        if url:
            args += ["-open", url]
        run(args, capture_output=True)
        return kind
    script = f'display notification {_q(message)} with title {_q(title)} sound name "Glass"'
    run(["osascript", "-e", script], capture_output=True)
    return "osascript"


def _q(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def push_args(text, template=None):
    template = conf().get("push_command") if template is None else template
    if not template:
        return None
    return [os.path.expanduser(a.replace("{text}", text)) if a.startswith("~") else a.replace("{text}", text)
            for a in template]


def push(text, urgent=False, run=subprocess.run):
    """Send to the user's other device through push_command; returns its first output line (the push id) or
    None (no channel, quiet hours, or it failed)."""
    args = push_args(text)
    if not args or (quiet() and not urgent):
        return None
    try:
        res = run(args, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = (res.stdout or "").strip().splitlines()
    return lines[0].strip() if res.returncode == 0 and lines else None


def face(summary):
    """status.json: {summary, updated, attention} — what a hub or a glance reads."""
    import asks
    n = len(asks.open_asks())
    common.save(os.path.join(common.DATA, "status.json"),
                {"summary": f"{n} open · {summary}", "updated": common.now_iso(), "attention": n > 0})
    return {"open": n}


def main(argv):
    if argv == ["face", "-"]:  # the summary as plain text on stdin
        print(json.dumps(face(sys.stdin.read().strip()), ensure_ascii=False))
        return 0
    if len(argv) == 2 and argv[1] == "-" and argv[0] in ("banner", "push"):
        # Text that came from other people goes in as JSON on stdin, never on the command line.
        d = json.loads(sys.stdin.read())
        if argv[0] == "banner":
            print(json.dumps({"banner": banner(d["title"], d["message"], persistent=bool(d.get("urgent")),
                                               url=d.get("url"))}))
        else:
            print(push(d["text"], urgent=bool(d.get("urgent"))) or "")
        return 0
    p = argparse.ArgumentParser(prog="notify.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("banner")
    b.add_argument("--title", required=True)
    b.add_argument("--message", required=True)
    b.add_argument("--urgent", action="store_true")
    b.add_argument("--url")
    q = sub.add_parser("push")
    q.add_argument("--text", required=True)
    q.add_argument("--urgent", action="store_true")
    f = sub.add_parser("face")
    f.add_argument("--summary", required=True)
    a = p.parse_args(argv)
    if a.cmd == "face":
        print(json.dumps(face(a.summary), ensure_ascii=False))
    elif a.cmd == "banner":
        print(json.dumps({"banner": banner(a.title, a.message, persistent=a.urgent, url=a.url)}))
    else:
        print(push(a.text, urgent=a.urgent) or "")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
