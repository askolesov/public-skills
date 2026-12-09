"""Topic keys: the stable ids a message is about, so the same thing is recognised across sources.

Only ids that cannot be confused are keys: a GitHub PR, an issue key of a configured tracker project, and
whatever the config's own patterns name. Wording never is.

Config `topics`:
  default_owner   GitHub owner for a short `repo#12` (no owner → only owner/repo#12 and PR URLs count)
  issue_projects  issue-key prefixes, e.g. ["ABC", "OPS"] → "jira:ABC-12" (the prefix is `issue_prefix`)
  issue_prefix    the key's kind, default "jira" (use "linear" for Linear keys)
  patterns        [{"regex": "tickets/(\\d+)", "key": "card:{1}"}] — extra keys; {1} is the first group
"""
import re

import common

PR_URL = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
PR_SHORT = re.compile(r"(?<![\w./-])(?:([\w.-]+)/)?([A-Za-z][\w.-]*)(?:#|/pull/)(\d+)\b")
NOT_REPOS = {"pr", "issue", "issues", "ticket", "pull"}


def _conf(conf):
    return (common.setting("topics", {}) if conf is None else conf) or {}


def topics_from(*texts, conf=None):
    c = _conf(conf)
    owner_default = (c.get("default_owner") or "").lower()
    projects = [p for p in c.get("issue_projects") or [] if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", p)]
    issue = re.compile(r"\b(" + "|".join(projects) + r")-(\d+)\b") if projects else None
    prefix = c.get("issue_prefix") or "jira"
    extra = []
    for p in c.get("patterns") or []:
        try:
            extra.append((re.compile(p["regex"]), p["key"]))
        except (re.error, KeyError, TypeError):
            continue
    keys = set()
    for text in texts:
        if not text:
            continue
        for owner, repo, n in PR_URL.findall(text):
            keys.add(f"pr:{owner.lower()}/{repo.lower()}#{n}")
        for owner, repo, n in PR_SHORT.findall(PR_URL.sub(" ", text)):
            if repo.lower() in NOT_REPOS or not (owner or owner_default):
                continue
            keys.add(f"pr:{(owner or owner_default).lower()}/{repo.lower()}#{n}")
        if issue:
            for project, n in issue.findall(text):
                keys.add(f"{prefix}:{project}-{n}")
        for rx, key in extra:
            for m in rx.finditer(text):
                out = key
                for i, g in enumerate(m.groups(), 1):
                    out = out.replace("{%d}" % i, g or "")
                keys.add(out)
    return sorted(keys)
