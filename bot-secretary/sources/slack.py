"""Slack: DMs, group DMs, @mentions and replies in threads you are in, still unanswered.

A user token through Slack's OAuth with PKCE (no client secret): `wait.py login slack` opens the browser. Config
`sources.slack`:
  client_id       the Slack app's client id (an app you can authorise with these user scopes and the redirect
                  http://localhost:<redirect_port>/callback; the app your Slack MCP server uses often fits)
  token_file      where the token is kept (default ~/.config/bot/<name>/.slack-token.json, mode 600; keep it out of git)
  redirect_port   3118
  lookback_hours  how far back the very first poll looks (24)
"""
import base64
import fcntl
import hashlib
import http.server
import json
import os
import secrets
import time
import urllib.parse
import urllib.request
import webbrowser

import common
from common import load, out, save
from topics import topics_from

NAME = "slack"
EVERY = int(common.source_config("slack").get("every") or 60)
SCOPES = ("search:read.public,search:read.private,search:read.im,search:read.mpim,users:read,"
          "channels:history,groups:history,im:history,mpim:history")
API = "https://slack.com/api"
LOGIN_WAIT_SECONDS = 300
SEARCH_LAG_SECONDS = 600  # search indexes a few seconds to minutes late; re-scan this far back
SEEN_KEEP = 5000


class LoginNeeded(Exception):
    pass


def post(method, data, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    req = urllib.request.Request(f"{API}/{method}", data=urllib.parse.urlencode(data).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode())


# ---- settings ----------------------------------------------------------------------------------

def client_id():
    cid = common.source_config("slack").get("client_id")
    if not cid:
        raise common.NotConfigured("sources.slack.client_id is not set")
    return cid


def token_path():
    return os.path.expanduser(common.source_config("slack").get("token_file")
                              or os.path.join(common.CONF, ".slack-token.json"))


def port():
    return int(common.source_config("slack").get("redirect_port") or 3118)


def redirect():
    return f"http://localhost:{port()}/callback"


# ---- login -------------------------------------------------------------------------------------

def store_token(answer):
    answer["expires_at"] = int(time.time()) + int(answer.get("expires_in", 43200))
    save(token_path(), {k: answer[k] for k in ("access_token", "refresh_token", "expires_at", "user_id") if k in answer})


def login():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = "https://slack.com/oauth/v2_user/authorize?" + urllib.parse.urlencode({
        "client_id": client_id(), "scope": SCOPES, "redirect_uri": redirect(), "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "response_type": "code",
    })
    print(json.dumps({"login": url, "source": NAME}), flush=True)
    webbrowser.open(url)

    got = {}

    class Callback(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.update(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(f"{common.BOT} is logged in to Slack. You can close this tab.".encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", port()), Callback)
    server.timeout = 5
    deadline = time.time() + LOGIN_WAIT_SECONDS
    while not got and time.time() < deadline:
        server.handle_request()
    server.server_close()
    if not got:
        out({"error": "nobody finished the Slack login within five minutes", "source": NAME}, 1)
    if got.get("state") != state or "code" not in got:
        out({"error": f"Slack login refused: {got.get('error', 'bad callback')}", "source": NAME}, 1)
    answer = post("oauth.v2.user.access", {
        "client_id": client_id(), "code": got["code"], "code_verifier": verifier,
        "redirect_uri": redirect(), "grant_type": "authorization_code",
    })
    if not answer.get("ok"):
        out({"error": f"Slack token exchange: {answer.get('error')}", "source": NAME}, 1)
    store_token(answer)


def access_token():
    """A valid token, refreshed under a file lock: other tools may share the token file, and a refresh token is
    spent on use, so two refreshing at once would log both out."""
    path = token_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        token = load(path, None)
        if not token:
            raise LoginNeeded
        if token.get("expires_at", 0) - time.time() > 300:
            return token["access_token"], token["user_id"]
        answer = post("oauth.v2.user.access", {
            "client_id": client_id(), "grant_type": "refresh_token", "refresh_token": token["refresh_token"],
        })
        if not answer.get("ok"):
            raise LoginNeeded
        answer.setdefault("user_id", token["user_id"])
        store_token(answer)
        return answer["access_token"], answer["user_id"]


# ---- polling -----------------------------------------------------------------------------------

def search(token, query, after, channel_types=None):
    """Every message matching query since after (unix seconds), all pages."""
    found, cursor = [], None
    while True:
        data = {"query": query, "after": str(int(after)), "limit": 20, "sort": "timestamp"}
        if channel_types:
            data["channel_types"] = channel_types
        if cursor:
            data["cursor"] = cursor
        answer = post("assistant.search.context", data, token)
        if not answer.get("ok"):
            if answer.get("error") in ("invalid_auth", "token_expired", "token_revoked", "not_authed"):
                raise LoginNeeded
            raise RuntimeError(f"search {query!r}: {answer.get('error')}")
        found += answer.get("results", {}).get("messages", [])
        cursor = answer.get("response_metadata", {}).get("next_cursor")
        if not cursor:
            return found


def thread_of(message):
    """The thread's parent ts if the message sits in a thread (search results carry it in the permalink)."""
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(message.get("permalink", "")).query))
    return query.get("thread_ts")


def answered(token, me, message):
    """Did I post after this message where it was said: in its thread, or in the DM / channel itself."""
    thread = thread_of(message)
    if thread:
        answer = post("conversations.replies", {"channel": message["channel_id"], "ts": thread,
                                                "oldest": message["message_ts"], "limit": 200}, token)
    else:
        answer = post("conversations.history", {"channel": message["channel_id"],
                                                "oldest": message["message_ts"], "limit": 200}, token)
    if not answer.get("ok"):
        return False  # can't tell: let the session look
    return any(m.get("user") == me and float(m["ts"]) > float(message["message_ts"])
               for m in answer.get("messages", []))


def poll(sub):
    """New unanswered rows since sub's cursor. Bots are kept: the session judges them on content."""
    sub.setdefault("seen", [])
    sub.setdefault("pending", {})
    client_id()
    token, me = access_token()
    hours = float(common.source_config("slack").get("lookback_hours") or 24)
    sub.setdefault("cursor", time.time() - hours * 3600)  # the first poll looks this far back
    started = time.time()
    after = sub["cursor"] - SEARCH_LAG_SECONDS
    hits = {}
    for why, query, types in (("dm", "is:dm", "im,mpim"),
                              ("mention", f"<@{me}>", None),
                              ("thread", f"is:thread with:<@{me}>", None)):
        for m in search(token, query, after, types):
            key = f"{m['channel_id']}:{m['message_ts']}"
            if key in hits or m.get("author_user_id") == me:
                continue
            if key in sub["seen"] or key in sub["pending"]:
                continue
            hits[key] = (why, m)

    rows = []
    for key, (why, m) in sorted(hits.items(), key=lambda kv: float(kv[1][1]["message_ts"])):
        if answered(token, me, m):
            sub["seen"].append(key)
            continue
        text = (m.get("content") or "")[:400]
        rows.append({
            "source": NAME, "kind": NAME, "key": key, "why": why, "channel_id": m["channel_id"],
            "channel": m.get("channel_name") or "DM", "author": m.get("author_name"),
            "author_id": m.get("author_user_id"), "bot": bool(m.get("is_author_bot")),
            "ts": m["message_ts"], "thread_ts": thread_of(m), "text": text,
            "permalink": m.get("permalink"), "topics": topics_from(text, m.get("permalink")),
        })
    sub["seen"] = sub["seen"][-SEEN_KEEP:]
    if rows:
        sub["pending"].update({r["key"]: r for r in rows})
    else:
        sub["cursor"] = max(sub["cursor"], started)
    return rows


def cursor_of(rows, sub=None):
    return f"{max(float(r['ts']) for r in rows):.6f}"


def ack(sub, cursor):
    """Everything handed out up to cursor is worked."""
    sub.setdefault("seen", [])
    for key, row in list(sub.get("pending", {}).items()):
        if float(row["ts"]) <= float(cursor):
            sub["seen"].append(key)
            del sub["pending"][key]
    sub["cursor"] = max(sub.get("cursor", 0), float(cursor))
