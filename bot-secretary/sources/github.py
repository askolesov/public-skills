"""GitHub: review requests to the user, and CI / reviews on the user's own open PRs, through `gh`.

Events: {"kind":"github","what":"review_requested"|"team_review_requested"|"ci_failed"|"ci_passed"|"review", ...}.
The first poll records what is already there and reports only review requests updated in the last `fresh_days`
days, so a start does not flood the panel with every old request. A team review request comes at most once per
PR a day: every push re-sends it. Needs `gh`, logged in (`gh auth login`).
Config `sources.github`: every (120), fresh_days (3), repos (["owner/repo", "owner/*"]; empty = every repo).
"""
import copy
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone

import common

NAME = "github"
EVERY = int(common.source_config("github").get("every") or 120)
PR_URL = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
FAILED = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}


class LoginNeeded(Exception):
    pass


def login():
    raise LoginNeeded()  # gh keeps its own login: `gh auth login` by the user


def gh(args):
    res = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        if "auth" in res.stderr.lower() and "login" in res.stderr.lower():
            raise LoginNeeded()
        raise RuntimeError(res.stderr.strip() or f"gh {' '.join(args)} failed")
    return res.stdout


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def search(run, query):
    return json.loads(run(["api", f"search/issues?q={query}&per_page=100"]))["items"]


def pr_ref(url):
    owner, repo, n = PR_URL.search(url).groups()
    return f"{owner.lower()}/{repo.lower()}#{n}"


def wanted(ref, repos):
    """Is the PR in one of the watched repos (owner/repo or owner/*)? No list = every repo."""
    if not repos:
        return True
    repo = ref.split("#")[0]
    return any(repo == r.lower() or (r.endswith("/*") and repo.startswith(r[:-1].lower())) for r in repos)


def _result(c):
    """A check run's conclusion, or a commit status's state (StatusContext: Jenkins, CircleCI, …), upper-case;
    "" while it runs."""
    r = (c.get("conclusion") or c.get("state") or "").upper()
    return "" if r in ("PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS") else r


def ci_state(checks):
    if any(_result(c) in FAILED for c in checks):
        return "failed"
    if checks and all(_result(c) for c in checks):
        return "passed"
    return "pending"


def poll(sub, run=gh, now=now_utc, conf=None):
    """All-or-nothing: the poll works on a copy of sub and commits it only when every gh call succeeded."""
    conf = common.source_config(NAME) if conf is None else conf
    work = copy.deepcopy(sub)
    rows = _poll(work, run, now, int(conf.get("fresh_days") or 3), conf.get("repos") or [])
    sub.clear()
    sub.update(work)
    return rows


def _poll(sub, run, now, fresh_days, repos):
    rows = []
    first = not sub.get("seeded")
    cutoff = (datetime.strptime(now(), "%Y-%m-%dT%H:%M:%SZ") - timedelta(days=fresh_days)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    seen = sub.setdefault("requests", {})
    day_ago = (datetime.strptime(now(), "%Y-%m-%dT%H:%M:%SZ") - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    team = {r: at for r, at in sub.get("team_sent", {}).items() if at > day_ago}
    sub["team_sent"] = team
    mine = {pr_ref(i["html_url"]) for i in search(run, "is:pr+is:open+user-review-requested:@me")}
    for i in search(run, "is:pr+is:open+review-requested:@me"):
        ref = pr_ref(i["html_url"])
        if not wanted(ref, repos) or seen.get(ref) == i["updated_at"]:
            continue
        seen[ref] = i["updated_at"]
        if first and i["updated_at"] < cutoff:
            continue
        if ref not in mine:  # a push re-sends a team request: one per PR a day is enough
            if team.get(ref, "") > day_ago:
                continue
            team[ref] = now()
        rows.append({"kind": NAME, "source": NAME,
                     "what": "review_requested" if ref in mine else "team_review_requested",
                     "pr": ref, "url": i["html_url"], "title": i["title"], "author": i["user"]["login"],
                     "key": f"gh:rr:{ref}:{i['updated_at']}", "topics": [f"pr:{ref}"]})
    prs = sub.setdefault("prs", {})
    for i in search(run, "is:pr+is:open+author:@me"):
        ref = pr_ref(i["html_url"])
        if not wanted(ref, repos):
            continue
        v = json.loads(run(["pr", "view", i["html_url"], "--json", "statusCheckRollup,reviews"]))
        ci = ci_state(v.get("statusCheckRollup") or [])
        reviews = v.get("reviews") or []
        old = prs.get(ref)
        prs[ref] = {"ci": ci, "reviews": len(reviews)}
        if old is None:
            continue
        base = {"kind": NAME, "source": NAME, "pr": ref, "url": i["html_url"], "title": i["title"],
                "topics": [f"pr:{ref}"]}
        if ci != old["ci"] and ci in ("failed", "passed"):
            rows.append({**base, "what": f"ci_{ci}", "key": f"gh:ci:{ref}:{ci}:{now()}"})
        for r in reviews[old["reviews"]:]:
            rows.append({**base, "what": "review", "state": r.get("state"), "by": (r.get("author") or {}).get("login"),
                         "key": f"gh:rv:{ref}:{r.get('submittedAt')}:{(r.get('author') or {}).get('login')}"})
    sub["seeded"] = True
    sub.setdefault("pending", {}).update({r["key"]: r for r in rows})
    return rows


def cursor_of(rows, sub=None):
    return str(len(rows))


def ack(sub, cursor):
    """The waiter is not running between a hand-out and its ack, so an ack covers everything pending."""
    sub["pending"] = {}
