#!/usr/bin/env python3
"""First-run setup and later changes to the bot's settings: `~/.config/bot/<name>/config.json` (no secrets, safe
to commit) and `.secrets.json` next to it (mode 600: the panel key and any key / token / secret / password).

  python3 setup.py check            {"ok": bool, "missing": [...], "config": path} — what setup still has to ask
  python3 setup.py detect           what this machine offers: CLIs (gh and its login, terminal-notifier,
                                    osascript, git), claude-mux and its tab commands, local sources and notes,
                                    an existing config and data folder. MCP servers / connectors are not visible
                                    from here: the session reads them from its own tool list.
  python3 setup.py show             the settings in force (defaults + config), the panel key hidden
  python3 setup.py write - <<'J'    deep-merge JSON from stdin into the config; secrets in it go to .secrets.json;
                                    makes a panel key if none
  python3 setup.py set <dotted.key> <json value>     one setting, e.g. set reviews.level '"comment"'

The defaults, and which settings setup must have asked (`_required`), are in the skill's defaults.json.
"""
import json
import os
import secrets
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402
import mux  # noqa: E402


def required():
    return common.load(common.DEFAULTS, {}).get("_required", [])


def _has(conf, dotted):
    cur = conf
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    return cur is not None and cur != ""


def check(raw=None):
    raw = common.merge(common.raw_config(), common.secrets()) if raw is None else raw
    missing = [k for k in required() if not _has(raw, k)]
    return {"ok": bool(raw) and not missing, "missing": missing if raw else ["(no config yet)"] + missing,
            "config": common.CONFIG}


def _which(name):
    return shutil.which(name) or next((p for p in (f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}")
                                       if os.path.exists(p)), None)


def detect(run=subprocess.run):
    out = {"bot": common.BOT, "config": common.CONFIG, "config_exists": os.path.exists(common.CONFIG),
           "data": common.DATA, "data_exists": os.path.isdir(common.DATA), "platform": sys.platform, "cli": {}}
    for name in ("gh", "git", "terminal-notifier", "osascript"):
        out["cli"][name] = _which(name)
    if out["cli"]["gh"]:
        try:
            p = run([out["cli"]["gh"], "auth", "status"], capture_output=True, text=True, timeout=20)
            out["gh_logged_in"] = p.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            out["gh_logged_in"] = False
    out["claude_mux"] = mux.caps(run) or None
    d = os.path.join(common.CONF, "sources")
    files = sorted(os.listdir(d)) if os.path.isdir(d) else []
    out["local_sources"] = [f for f in files if f.endswith(".py") and not f.startswith("_")]
    out["local_notes"] = [f for f in files if f.endswith(".md")]
    out["secrets"] = common.SECRETS if os.path.exists(common.SECRETS) else None
    out["config_is_git"] = os.path.isdir(os.path.join(os.path.dirname(common.CONF), ".git"))
    out["rules"] = os.path.join(common.CONF, "rules.md") if os.path.exists(os.path.join(common.CONF, "rules.md")) \
        else None
    return out


def hide(conf):
    if isinstance(conf, dict):
        return {k: ("…" if common.is_secret(k) and v and not isinstance(v, dict) else hide(v)) for k, v in conf.items()}
    return conf


def write(patch):
    plain, secret = common.split_secrets(patch)
    raw = common.merge(common.raw_config(), plain)
    sec = common.merge(common.secrets(), secret)
    if not (sec.get("panel") or {}).get("key"):
        sec.setdefault("panel", {})["key"] = secrets.token_urlsafe(18)
    if not (raw.get("panel") or {}).get("port"):
        raw.setdefault("panel", {})["port"] = common.defaults().get("panel", {}).get("port")
    os.makedirs(common.CONF, mode=0o700, exist_ok=True)
    common.save(common.CONFIG, raw)
    common.save(common.SECRETS, sec)
    os.chmod(common.SECRETS, 0o600)
    return check(common.merge(raw, sec))


def set_one(dotted, value):
    patch, cur = {}, None
    parts = dotted.split(".")
    cur = patch
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value
    return write(patch)


def main(argv):
    cmd = argv[0] if argv else ""
    if cmd == "check":
        result = check()
    elif cmd == "detect":
        result = detect()
    elif cmd == "show":
        result = hide(common.config())
    elif cmd == "write" and argv[1:2] == ["-"]:
        result = write(json.loads(sys.stdin.read()))
    elif cmd == "set" and len(argv) == 3:
        try:
            value = json.loads(argv[2])
        except ValueError:
            value = argv[2]
        result = set_one(argv[1], value)
    else:
        print(__doc__, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
