"""Helpers every part of the bot shares: who it is, where its config and data live, state files, JSONL logs.

The bot's name comes from its skill folder (`bot-secretary` → `secretary`), so this file is the same in every
bot skill. Config: `~/.config/bot-<name>/config.json` (mode 600) over the skill's `defaults.json`; data:
`~/bots/<name>/` unless the config's `data_dir` says otherwise. Tests point both elsewhere with
`BOT_<NAME>_CONF` and `BOT_<NAME>_STATE`.
"""
import copy
import datetime as dt
import json
import os
import sys

SKILL = os.path.dirname(os.path.realpath(__file__))
BOT = os.path.basename(SKILL)  # bot-secretary
NAME = BOT[4:] if BOT.startswith("bot-") else BOT  # secretary
_ENV = NAME.upper().replace("-", "_")
CONF_ENV = f"BOT_{_ENV}_CONF"
STATE_ENV = f"BOT_{_ENV}_STATE"
CONF = os.path.expanduser(os.environ.get(CONF_ENV, f"~/.config/{BOT}"))  # config, secrets, local extensions
CONFIG = os.path.join(CONF, "config.json")
DEFAULTS = os.path.join(SKILL, "defaults.json")


class NotConfigured(RuntimeError):
    """A source is switched on but a setting it needs is missing: reported at once, not after five tries."""


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def merge(base, over):
    """`over` deep-merged onto a copy of `base`: dicts merge key by key, anything else is replaced."""
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else copy.deepcopy(v)
    return out


def defaults():
    return {k: v for k, v in load(DEFAULTS, {}).items() if not k.startswith("_")}


def raw_config(path=None):
    """Only what the user set; {} when there is no config yet."""
    return load(path or CONFIG, {})


def config(path=None):
    """The settings in force: the skill's defaults with the user's config on top."""
    return merge(defaults(), raw_config(path))


def setting(dotted, default=None, conf=None):
    """One setting by its dotted path (`sources.slack.client_id`), or default."""
    cur = config() if conf is None else conf
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def source_config(name):
    """A source's own settings: config `sources.<name>` ({} when there are none)."""
    return setting(f"sources.{name}", {}) or {}


DATA = os.path.expanduser(os.environ.get(STATE_ENV) or raw_config().get("data_dir") or f"~/bots/{NAME}")


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def out(line, code=0):
    print(json.dumps(line, ensure_ascii=False), flush=True)
    sys.exit(code)


def flag(name, default=None):
    args = sys.argv[1:]
    key = f"--{name}"
    return args[args.index(key) + 1] if key in args[:-1] else default


def _ensure_dir(path):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)


def save(path, data):
    _ensure_dir(path)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1 if path.endswith("config.json") else None)
    os.replace(path + ".tmp", path)


def append_jsonl(path, obj):
    _ensure_dir(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path):
    """Every line that is a JSON object; a line cut short by a crash is skipped, not fatal."""
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows
