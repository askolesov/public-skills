"""The data folder: a local git repo, committed on every waiter start and, when configured, bundled to a backup
folder (a NAS share, a synced drive). Never pushed anywhere: it holds other people's messages.

Config `backup`: {"dir": "<folder for repo.bundle>", "mount_command": ["…"]}. With no `dir` there is no backup.
`mount_command` (optional) is run at most once an hour, 10 s at most, when the folder above `dir` is missing —
e.g. ["osascript", "-e", "mount volume \"smb://me@nas.local/share\""].
Restore = `git clone <dir>/repo.bundle ~/bots/<name>`.
"""
import json
import os
import subprocess
import time

import common
from common import now_iso

MOUNT_EVERY = 3600
IGNORE = "bot/backup.json\n*.tmp\n__pycache__/\n"


def mount_state():
    return os.path.join(common.CONF, "mount.json")


def git(*a, check=True):
    return subprocess.run(["git", "-C", common.DATA, *a], capture_output=True, text=True, check=check).stdout.strip()


def init():
    """Create the data folder as a git repo; safe to call on every start."""
    os.makedirs(os.path.join(common.DATA, "bot"), exist_ok=True)
    if not os.path.isdir(os.path.join(common.DATA, ".git")):
        subprocess.run(["git", "init", "-q", "-b", "main", common.DATA], check=True)
    git("config", "user.name", common.BOT)
    git("config", "user.email", f"{common.BOT}@localhost")
    path = os.path.join(common.DATA, ".gitignore")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(IGNORE)


def _ready(dst_dir, mount=None, now=None):
    """Is the folder above dst_dir there? If not, try `mount` at most once an hour (a laptop leaves home)."""
    parent = os.path.dirname(os.path.normpath(dst_dir))
    if os.path.isdir(parent):
        return True
    now = time.time() if now is None else now
    last = common.load(mount_state(), {}).get("at", float("-inf"))
    if mount and now - last >= MOUNT_EVERY:
        common.save(mount_state(), {"at": now})
        try:
            subprocess.run(mount, capture_output=True, timeout=10)
        except (subprocess.TimeoutExpired, OSError):
            pass
    return os.path.isdir(parent)


def backup(conf=None):
    """Commit what the session wrote, then write the repo as a bundle to the backup folder.

    The bundle there is replaced only if its tip is in our history: an empty or foreign repo never overwrites
    the backup.
    """
    conf = common.setting("backup", {}) if conf is None else conf
    res = {"at": now_iso()}
    git("add", "-A")
    if git("status", "--porcelain"):
        git("commit", "-q", "-m", "batch " + res["at"])
    res["head"] = git("rev-parse", "--short", "HEAD", check=False) or None
    dst_dir = os.path.expanduser(conf.get("dir") or "")
    dst = os.path.join(dst_dir, "repo.bundle")
    if not dst_dir:
        res |= {"ok": False, "why": "no backup.dir in the config"}
    elif not res["head"]:
        res |= {"ok": False, "why": "nothing committed yet"}
    elif not _ready(dst_dir, conf.get("mount_command")):
        res |= {"ok": False, "why": "backup folder not there (not mounted?)"}
    else:
        heads = subprocess.run(["git", "bundle", "list-heads", dst], capture_output=True, text=True).stdout.split()
        tip = heads[0] if heads else None
        if tip and subprocess.run(["git", "-C", common.DATA, "merge-base", "--is-ancestor", tip, "HEAD"],
                                  capture_output=True).returncode != 0:
            res |= {"ok": False, "why": f"the backup bundle ({tip[:7]}) is not in this history — restore from it first"}
        else:
            os.makedirs(dst_dir, exist_ok=True)
            tmp = dst + ".tmp"
            ok = subprocess.run(["git", "-C", common.DATA, "bundle", "create", "-q", tmp, "--branches", "--tags"],
                                capture_output=True).returncode == 0
            if ok:
                os.replace(tmp, dst)
            res |= {"ok": ok} if ok else {"ok": False, "why": "git bundle failed"}
    with open(os.path.join(common.DATA, "bot/backup.json"), "w") as f:
        f.write(json.dumps(res) + "\n")
    return res
