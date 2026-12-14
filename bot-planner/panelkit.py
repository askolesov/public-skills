"""The face both bots share (bot-secretary, bot-planner): one look and one behaviour for their panels.

The same file lives in both skills, byte for byte; tests/test_shared.py fails when the copies differ, so a fix is
made here and copied to the other skill. Stdlib only.

What it gives: the CSS, the page shell (header with the bot's name, "N need you", summary, a slot for the bot's
own buttons; a "Needs you" section; the flash line), the ask card (recommended option first and dark, a free-text
answer, "Hand to agent" with a ticket box), the lock a click puts on its card ("⏳ <Bot> is working on: …
· since hh:mm"), the failed-handoff box, live in-place refresh, seen tracking, the tab note (the open count, set
through claude-mux's page API when the page runs inside it), the HTTP server, and the claude-mux helpers (list
tabs, open a tab and hand it its brief, switch to a tab). Each bot keeps its own views.
"""
import html
import http.server
import json
import os
import re
import subprocess
import time
import urllib.parse

E = html.escape
FLASH_FOR = 60  # seconds a flash line stays on the page
_flash = {"at": 0.0, "text": ""}
_tabs_cache = {"at": 0.0, "tabs": None}

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#0e0e0e);--ink:light-dark(#111,#f2f2f2);
--mute:light-dark(#6d6d6d,#9b9b9b);--line:light-dark(#e4e4e4,#262626);--soft:light-dark(#f3f3f3,#1a1a1a);
--red:#e4002b;--redsoft:light-dark(#fde8ec,#3a0b14)}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 Archivo,system-ui,sans-serif}
.top{display:flex;flex-wrap:wrap;gap:10px 24px;align-items:baseline;padding:14px 20px 12px;
border-bottom:3px solid var(--ink)}
.top h1{margin:0;font-size:28px;font-weight:800;letter-spacing:-.02em}
.top .count b{color:var(--red);font-size:20px}
.top form{display:inline}
main{max-width:920px;padding:8px 20px 40px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--mute);margin:24px 0 8px}
.ask{display:block;border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:10px 0}
.ask.urgent{border-color:var(--red);background:var(--redsoft)}
.ask h3{margin:0 0 4px;font-size:16px}
.meta{color:var(--mute);font-size:12px}
.body{margin:8px 0}.body p{margin:0 0 8px}.body ul,.body ol{margin:0 0 8px;padding-left:20px}.body h4{margin:10px 0 4px;font-size:14px}.body blockquote{margin:0 0 8px;padding-left:10px;border-left:3px solid var(--line);color:var(--mute)}code{font:12px ui-monospace,Menlo,monospace;background:var(--soft);padding:1px 4px;border-radius:4px}pre.code{font:12px/1.4 ui-monospace,Menlo,monospace;background:var(--soft);border-radius:8px;padding:8px;margin:0 0 8px;white-space:pre-wrap;overflow-x:auto}
.opts{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px}
button{font:inherit;color:inherit;cursor:pointer;border:1px solid var(--line);background:var(--soft);
border-radius:8px;padding:6px 12px}
button.rec{background:var(--ink);color:var(--bg);border-color:var(--ink);font-weight:700}
input[type=text]{font:inherit;flex:1;min-width:200px;padding:6px 10px;border:1px solid var(--line);
border-radius:8px;background:var(--bg);color:var(--ink)}
label{display:inline-flex;gap:4px;align-items:center}
ul{padding-left:18px;margin:4px 0}
li{margin:3px 0}
a{color:inherit}
.handoff{border-top:1px dashed var(--line);padding-top:8px}
.hand{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:4px}
.hand input[type=text]{min-width:160px;padding:3px 8px;font-size:12px}
.hand button{padding:3px 10px;font-size:12px}
.hand label{font-size:12px;color:var(--mute)}
.sent{opacity:.75}
.working{margin-top:8px;padding:6px 10px;border-radius:8px;background:var(--soft);font-size:13px}
.top .working{margin:0}
.working form.undo{display:inline;margin-left:8px}.working form.undo button{padding:1px 10px;font-size:12px}
.failed{margin-top:8px;padding:6px 10px;border-radius:8px;background:var(--redsoft);font-size:13px}
.flash{background:var(--redsoft);border:1px solid var(--red);border-radius:8px;padding:6px 10px;margin:10px 0}
form.sending button{opacity:.4;pointer-events:none}
.enter{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.mermaid{background:var(--soft);border-radius:8px;padding:8px;margin:8px 0}
"""


# ---- small helpers -------------------------------------------------------------------------------------------

def safe_url(url):
    """Only http(s) links reach the page."""
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else ""


# ---- rich text ---------------------------------------------------------------------------------------------------

_FENCE = re.compile(r"```[^\n]*\n(.*?)(?:\n```|$)", re.S)
_TOKEN = re.compile(r"`([^`\n]+)`|\[([^\]\n]+)\]\((https?://[^)\s]+)\)|<(https?://[^>|\s]+)(?:\|([^>\n]+))?>"
                    r"|(https?://[^\s<>()\[\]]+[^\s<>()\[\].,;:!?'\"])")
_EMPH = ((re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), "b"), (re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])"), "i"),
         (re.compile(r"(?<![\w_])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])"), "i"), (re.compile(r"~~(?=\S)(.+?)(?<=\S)~~"), "s"))


def _a(url, label):
    return f'<a href="{E(url)}" target="_blank">{label}</a>'


def md_inline(text):
    """One line of markdown (also Slack's <url|label>) as safe html: `code`, links, bare http(s) URLs, **bold**,
    *italic* / _italic_, ~~strike~~. Everything else is escaped; only http(s) links are made."""
    out, pos = [], 0
    for m in _TOKEN.finditer(text):
        out.append(_emph(E(text[pos:m.start()])))
        code, label, url, surl, slabel, bare = m.groups()
        if code is not None:
            out.append(f"<code>{E(code)}</code>")
        elif url:
            out.append(_a(url, _emph(E(label))))
        elif surl:
            out.append(_a(surl, E(slabel or surl)))
        else:
            out.append(_a(bare, E(bare)))
        pos = m.end()
    out.append(_emph(E(text[pos:])))
    return "".join(out)


def _emph(escaped):
    for rx, tag in _EMPH:
        escaped = rx.sub(lambda m, t=tag: f"<{t}>{m.group(1)}</{t}>", escaped)
    return escaped


_ITEM = re.compile(r"^\s*(?:([-*•])|(\d+)[.)])\s+(.*)$")


def md(text):
    """A block of markdown as safe html: ``` fences, paragraphs (single newlines kept), - / * / 1. lists,
    # headings, > quotes, and md_inline inside. Raw html in the text is escaped, never passed through."""
    parts, pos = [], 0
    for m in _FENCE.finditer(text or ""):
        parts.append(_blocks(text[pos:m.start()]))
        parts.append(f'<pre class="code">{E(m.group(1))}</pre>')
        pos = m.end()
    parts.append(_blocks((text or "")[pos:]))
    return "".join(parts)


def _blocks(text):
    out, para, items, kind = [], [], [], None

    def flush():
        nonlocal para, items, kind
        if para:
            out.append("<p>" + "<br>".join(md_inline(x) for x in para) + "</p>")
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{md_inline(x)}</li>" for x in items) + f"</{kind}>")
        para, items, kind = [], [], None

    for line in text.split("\n"):
        m = _ITEM.match(line)
        if not line.strip():
            flush()
        elif m:
            k = "ul" if m.group(1) else "ol"
            if para or (kind and kind != k):
                flush()
            kind = k
            items.append(m.group(3))
        elif items and line.startswith(("  ", "\t")):
            items[-1] += " " + line.strip()
        elif re.match(r"^#{1,6}\s", line):
            flush()
            out.append(f"<h4>{md_inline(line.lstrip('#').strip())}</h4>")
        elif line.startswith(">"):
            flush()
            out.append(f"<blockquote>{md_inline(line[1:].strip())}</blockquote>")
        else:
            if items:
                flush()
            para.append(line)
    flush()
    return "".join(out)


def ok_key(path, key):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
    return bool(key) and q.get("k", [""])[0] == key


def age(at):
    """Seconds since an ISO time (local), 0 when it can't be read."""
    try:
        return time.time() - time.mktime(time.strptime(at[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return 0


def flash(text):
    """A red line on top of the page for a minute (a click that could not be done)."""
    _flash.update(at=time.time(), text=text)


def flash_html():
    return (f'<div class="flash">{E(_flash["text"])}</div>'
            if _flash["text"] and time.time() - _flash["at"] < FLASH_FOR else "")


def back_to(referer, key):
    """Where a click returns: the page it came from (same view, same item), else the start page."""
    u = urllib.parse.urlparse(referer or "")
    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items() if k in ("view", "id")}
    return "/?" + urllib.parse.urlencode({**q, "k": key})


# ---- clicks and locks ----------------------------------------------------------------------------------------

def live(answers):
    """The answer rows that still stand: an Undo row ({"ask_id", "undo": true}) cancels the click on the same
    card before it; the Undo rows themselves are left out."""
    out = []
    for r in answers:
        if r.get("undo"):
            out = [x for x in out if x.get("ask_id") != r.get("ask_id")]
        else:
            out.append(r)
    return out


def undone_text(answers, ask_id):
    """The text of this card's click that was just undone, so the card comes back with it typed in."""
    rows = [r for r in answers if r.get("ask_id") == ask_id]
    if not rows or not rows[-1].get("undo"):
        return ""
    clicks = [r for r in rows if not r.get("undo")]
    return (clicks[-1].get("text") or "") if clicks else ""


def unread(answers, ask_id, read):
    """Can this card's click still be undone: it stands (not undone), and the waiter has not read it yet (its
    line is at or after the panel source's `read` in cursors.json)?"""
    rows = [(i, r) for i, r in enumerate(answers) if r.get("ask_id") == ask_id]
    return bool(rows) and not rows[-1][1].get("undo") and rows[-1][0] >= read


def panel_read(cursors_path):
    """How far the waiter has read panel/answers.jsonl (cursors.json → panel.read)."""
    from common import load
    sub = load(cursors_path, {}).get("panel", {})
    return int(sub.get("read", sub.get("offset", 0)))


def undo_row(ask_id):
    return {"ask_id": ask_id, "undo": True}


def pending_asks(open_asks, answers):
    """Answers the session has not handled yet, for asks still open: {ask_id: answer row}. An answer counts
    until the ask closes, until the session sets `reopened` on it (it asked again), or until it is undone."""
    open_by_id = {a["id"]: a for a in open_asks}
    out = {}
    for r in live(answers):
        a = open_by_id.get(r.get("ask_id"))
        if a and r.get("at", "") >= a.get("reopened", a.get("created", "")):
            out[a["id"]] = r
    return out


def answer_row(form):
    """The answers.jsonl row for a posted form (without `at`)."""
    row = {"ask_id": form["ask_id"], "choice": form.get("choice", ""), "text": form.get("text", "")}
    if row["choice"] == "agent":
        row["ticket"] = form.get("ticket") == "1"
    return row


def rec_index(a):
    """The recommended option's index: `recommended` may be the index or the option's action."""
    rec = a.get("recommended")
    if isinstance(rec, str):
        return next((i for i, o in enumerate(a.get("options") or []) if o.get("action") == rec), None)
    return rec


def chosen_label(a, r):
    """What a click chose, in words: the option's label, "Answer", or "Hand to agent · with ticket"."""
    choice = r.get("choice", "")
    if choice == "agent":
        return "Hand to agent" + (" · with ticket" if r.get("ticket") else "")
    if choice == "free":
        return "Answer"
    return next((o.get("label") for o in (a or {}).get("options") or [] if o.get("action") == choice), choice)


def working(bot, label, r=None, undo=None):
    """The lock a click puts on its card until the bot handles it: "⏳ Secretary is working on: <b>Send — “text”</b>
    · since 14:02". `undo` = (key, ask_id) while the bot has not read the click yet: an Undo button that gives
    the card back, the text still typed in. Clicks wait a little before the bot reads them, for this."""
    r = r or {}
    text = f" — “{r['text']}”" if r.get("text") else ""
    since = f' <span class="meta">· since {E(r["at"][11:16])}</span>' if r.get("at") else ""
    button = (f'<form class="undo" method="post" action="/undo?k={E(undo[0])}"><input type="hidden" name="ask_id" '
              f'value="{E(undo[1])}"><button>Undo</button></form>' if undo else "")
    return f'<div class="working">⏳ {E(bot.capitalize())} is working on: <b>{E(label + text)}</b>{since}{button}</div>'


def failed(error):
    return f'<div class="failed">Last handoff failed: {E(error[:200])}</div>' if error else ""


# ---- cards ---------------------------------------------------------------------------------------------------

def ticket_box(checked):
    return f'<label><input type="checkbox" name="ticket" value="1"{" checked" if checked else ""}> ticket</label>'


def ask_card(a, key, bot, sent=None, handoff=True, undo=False, draft=""):
    """One ask: title, meta (from · time · auto at · open), body, diagram; buttons with the recommended one first
    and dark, a free-text answer and, with `handoff`, "Hand to agent" with its ticket box (pre-ticked when the ask
    has `ticket: true`). After a click, until handled: the lock instead of the buttons, with Undo while `undo`
    (the bot has not read the click yet); after an Undo, `draft` is the text that click carried."""
    opts = list(enumerate(a.get("options") or []))
    rec = rec_index(a)
    opts.sort(key=lambda io: io[0] != rec)
    buttons = "".join(
        f'<button name="choice" value="{E(o.get("action") or o.get("label", ""))}"'
        f'{" class=rec" if i == rec else ""}>{E(o.get("label", ""))}</button>' for i, o in opts)
    mermaid = f'<pre class="mermaid">{E(a["mermaid"])}</pre>' if a.get("mermaid") else ""
    link = f' · <a href="{E(safe_url(a["url"]))}" target="_blank">open</a>' if safe_url(a.get("url")) else ""
    auto = f' · auto at {E(a["auto_at"][11:16])}' if a.get("auto_at") else ""
    who = " · ".join(E(x) for x in (a.get("from") or "", a.get("created", "")[11:16]) if x)
    head = (f'<h3>{E(a.get("title", ""))}</h3><div class="meta">{who}{auto}{link}</div>'
            f'<div class="body">{md(a.get("body") or "")}</div>{mermaid}')
    urgent = " urgent" if a.get("urgent") else ""
    if sent:
        lock = working(bot, chosen_label(a, sent), sent, (key, a["id"]) if undo else None)
        return f'<div class="ask sent{urgent}">{head}{lock}</div>'
    hand = (f'<div class="opts handoff">{ticket_box(a.get("ticket"))}'
            f'<button name="choice" value="agent">Hand to agent</button>'
            f'<span class="meta">a new tab owns it; the text above goes along as instructions</span></div>'
            if handoff else "")
    return (f'<form class="ask{urgent}" method="post" action="/answer?k={E(key)}">'
            f'<input type="hidden" name="ask_id" value="{E(a["id"])}">'
            # Enter in the text box submits the form's first button: this one, "Answer" — never the recommended
            # action (it stays in the page, off screen, so every browser counts it as the default button).
            f'<button name="choice" value="free" tabindex="-1" aria-hidden="true" class="enter"></button>{head}'
            f'<div class="opts">{buttons}<input type="text" name="text" value="{E(draft)}" placeholder="or answer in your words">'
            f'<button name="choice" value="free">Answer</button></div>{hand}</form>')


def hand_form(key, ask_id, bot, ticket=False, sent=None, error="", undo=False):
    """"Hand to agent" for something that is not an ask (a board item): instructions, ticket box, button —
    the same order as on an ask card. While the click is unhandled, the lock; after a failed handoff, why."""
    if sent:
        return working(bot, chosen_label(None, sent), sent, (key, ask_id) if undo else None)
    return (f'{failed(error)}<form class="hand" method="post" action="/answer?k={E(key)}">'
            f'<input type="hidden" name="ask_id" value="{E(ask_id)}">'
            f'<input type="text" name="text" placeholder="instructions for the agent (optional)">'
            f'{ticket_box(ticket)}<button name="choice" value="agent">Hand to agent</button></form>')


def button_form(key, ask_id, choice, label, bot, sent=None, undo=False):
    """A one-button action (the planner's Rebuild now): the button, or the lock while it is unhandled."""
    if sent:
        return working(bot, label, sent, (key, ask_id) if undo else None)
    return (f'<form method="post" action="/answer?k={E(key)}"><input type="hidden" name="ask_id" '
            f'value="{E(ask_id)}"><button name="choice" value="{E(choice)}">{E(label)}</button></form>')


def needs_you(cards):
    return f'<h2>Needs you</h2>{"".join(cards) or "<p class=meta>Nothing needs you.</p>"}'


# ---- the page ------------------------------------------------------------------------------------------------

MERMAID_URL = "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js"
MERMAID_SRI = "sha384-EOXBFmc3gx5mb+vn0vPvvGqACToJD24hhacX5Yx+8NUUQrHIle/Qi5Bg9o3zKwW2"
MERMAID_JS = ('<script>function draw(){if(!document.querySelector("#live pre.mermaid:not([data-processed])"))return;'
              'if(window.mermaid){mermaid.run({querySelector:"#live pre.mermaid:not([data-processed])"}).catch(()=>{});return}'
              'if(window.mmLoading)return;window.mmLoading=1;const s=document.createElement("script");'
              f's.src="{MERMAID_URL}";s.integrity="{MERMAID_SRI}";s.crossOrigin="anonymous";'
              's.onload=()=>{mermaid.initialize({startOnLoad:false,theme:"neutral"});draw()};'
              'document.head.appendChild(s)}draw();</script>')
"""Diagrams (mermaid) for asks that carry one: the library is fetched only when the page shows a diagram, at a
pinned version with its integrity hash, so a changed file on the CDN is refused, never run next to the panel key.
To move to a newer mermaid: change both lines (sha384 of the exact file: `openssl dgst -sha384 -binary | base64`)."""


NOTE_JS = ('<script>let noteN=null;function syncNote(){const t=document.querySelector("#live .top");'
           'const n=t?(+t.dataset.open||0):0;if(n===noteN)return;noteN=n;'
           'try{if(window.claudeMux&&window.claudeMux.can&&window.claudeMux.can.note)'
           'window.claudeMux.note(n?n+" open":"")}catch(e){}}syncNote();</script>')
"""The panel's own tab note in claude-mux ("3 open", cleared at 0) through the page API claude-mux gives pages in
its browser tabs (`window.claudeMux.note`). Feature-detected: outside claude-mux, or on a version without the
API, it does nothing. Set on load and whenever the open count changes (refresh_js calls syncNote after a swap)."""


def page(bot, key, count, summary, body, top="", css=""):
    """The whole page: title "<bot> · N" (plain at 0), the header (name, "N need you" when N > 0, summary, the
    bot's own `top` html), the flash line, `body`; then mermaid, the tab note and the live-refresh script."""
    title = f"{bot} · {count}" if count else bot
    need = f'<span class="count"><b>{count}</b> need you</span>' if count else ""
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>{E(title)}</title><style>{CSS}{css}</style></head><body><div id="live">'
            f'<div class="top" data-open="{int(count)}"><h1>{E(bot)}</h1>{need}<span class="meta">{E(summary or "")}</span>{top}</div>'
            f'<main>{flash_html()}{body}</main></div>{MERMAID_JS}{NOTE_JS}{refresh_js(key)}</body></html>')


def refresh_js(key):
    """Live updates without a page reload (a reload flickers and jumps to the top): every 15 s,
    unless the user is typing, fetch this same view and swap #live in place only when it changed, keeping the
    scroll position and open <details>. A click posts in the background and swaps in the answer, so the page
    never navigates; the clicked form greys out at once. The panel counts as seen only when really looked at."""
    return ('<script>const K=' + json.dumps(key) + ';const Q="k="+encodeURIComponent(K);'
            'const live=()=>document.getElementById("live");'
            'const busy=()=>[...document.querySelectorAll("#live input[type=text]")]'
            '.some(i=>i.value!==i.defaultValue||i===document.activeElement);'
            'let last=live().innerHTML;'
            'function swap(html){const d=new DOMParser().parseFromString(html,"text/html");'
            'const n=d.getElementById("live");if(!n)return;document.title=d.title;'
            'if(n.innerHTML===last)return;'
            'const open=[...document.querySelectorAll("#live details")].map(x=>x.open);const y=scrollY;'
            'last=n.innerHTML;live().innerHTML=last;'
            'document.querySelectorAll("#live details").forEach((x,i)=>{if(open[i])x.open=true});'
            'scrollTo(0,y);draw();if(window.syncNote)syncNote()}'
            'const here=()=>{const p=new URLSearchParams(location.search);p.set("auto","1");return "/?"+p};'
            'async function refresh(){if(busy()||document.hidden)return;'
            'try{const r=await fetch(here());if(r.ok)swap(await r.text())}catch(e){}}'
            'setInterval(refresh,15000);document.addEventListener("visibilitychange",refresh);'
            'const seen=()=>{if(document.visibilityState==="visible"&&document.hasFocus())'
            'fetch("/seen?"+Q,{method:"POST"})};'
            'addEventListener("focus",seen);document.addEventListener("visibilitychange",seen);'
            'document.addEventListener("click",seen);'
            'document.addEventListener("submit",async e=>{const f=e.target;e.preventDefault();'
            'if(f.classList.contains("sending"))return;f.classList.add("sending");'
            'const fd=new FormData(f);if(e.submitter&&e.submitter.name)fd.set(e.submitter.name,e.submitter.value);'
            'const ctl=[...f.querySelectorAll("button,input")];ctl.forEach(b=>b.disabled=true);'
            'try{const r=await fetch(f.action,{method:"POST",body:new URLSearchParams(fd)});'
            'if(!r.ok)throw r;swap(await r.text())}'
            'catch(err){f.classList.remove("sending");ctl.forEach(b=>b.disabled=false)}});</script>')


# ---- requests ------------------------------------------------------------------------------------------------

def query(path):
    return urllib.parse.parse_qs(urllib.parse.urlparse(path).query)


def route(path):
    return urllib.parse.urlparse(path).path


def form(body):
    return {k: v[0] for k, v in urllib.parse.parse_qs(body).items()}


def mark_seen(seen_path):
    from common import save
    save(seen_path, {"at": time.time()})


def get_seen(path, seen_path):
    """A GET the user made (not the 15-s refresh) counts as seen."""
    if "auto" not in query(path):
        mark_seen(seen_path)


def serve(port, handle_get, handle_post):
    """Serve on 127.0.0.1:<port>: GET → handle_get(path), POST → handle_post(path, body, referer); each returns
    (code, text), a 303's text being the Location."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.reply(*handle_get(self.path))

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            self.reply(*handle_post(self.path, self.rfile.read(n).decode(), self.headers.get("Referer", "")))

        def reply(self, code, text):
            self.send_response(code)
            if code == 303:
                self.send_header("Location", text)
                text = ""
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *a):
            pass
    http.server.ThreadingHTTPServer(("127.0.0.1", int(port)), Handler).serve_forever()


# ---- claude-mux ----------------------------------------------------------------------------------------------

def mux():
    return os.environ.get("CLAUDE_MUX_BIN") or "claude-mux"


def _tab(args, run):
    p = run([mux(), "tab", *args], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip() or f"tab {args[0]} exited {p.returncode}")
    return p.stdout


def live_tabs(run=subprocess.run):
    """claude-mux's tabs of this environment, {id: tab}; cached 10 s; {} when claude-mux can't be asked."""
    if _tabs_cache["tabs"] is not None and time.time() - _tabs_cache["at"] < 10:
        return _tabs_cache["tabs"]
    try:
        p = run([mux(), "tab", "list", "--json"], capture_output=True, text=True, timeout=10)
        tabs = {t["id"]: t for t in json.loads(p.stdout).get("tabs", [])} if p.returncode == 0 else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        tabs = {}
    _tabs_cache.update(at=time.time(), tabs=tabs)
    return tabs


def activate(tab, tabs, run=subprocess.run):
    """Switch the claude-mux window to the tab; on failure (a closed tab, an app without `tab activate`) say so
    in the flash line. True when it switched."""
    if not tab or tab not in tabs:
        flash("That tab is gone.")
        return False
    try:
        p = run([mux(), "tab", "activate", tab], capture_output=True, text=True, timeout=10)
        ok, err = p.returncode == 0, (p.stderr or p.stdout).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        ok, err = False, str(e)
    if not ok:
        flash(f"Couldn't switch to the tab (claude-mux needs `tab activate`): {err[:200]}")
    return ok


def tab_status(tab, run):
    """The tab's status in `tab list` (ready, working, needs-you), or "" when it is not listed."""
    for line in _tab(["list"], run).splitlines():
        parts = line.split()
        if tab in parts:
            i = parts.index(tab)
            return parts[i + 2] if len(parts) > i + 2 else ""
    return ""


def open_tab(name, group, pointer, cwd=None, run=subprocess.run, sleep=time.sleep, tries=2, wait=20):
    """Open a Claude tab (in `group` when given — made at the top level if it doesn't exist yet, else next to
    this bot's tab; in `cwd` when given), send it the pointer line, and make sure it started working
    (typing into the tab is more reliable than a startup message); returns the tab id."""
    args = ["new", "claude", "--name", name] + (["--group", group] if group else []) + (["--cwd", cwd] if cwd else [])
    try:
        out = _tab(args, run)
    except RuntimeError as err:
        if not group or "no group" not in str(err):
            raise
        _tab(["group", "new", group, "--top"], run)  # a group named in the settings that isn't there yet
        out = _tab(args, run)
    tab = out.strip().split("\t")[0]
    for _ in range(tries):
        sleep(8)  # let Claude come up before typing into it
        _tab(["send", tab, pointer], run)
        for _ in range(wait // 2):
            sleep(2)
            if tab_status(tab, run) in ("working", "needs-you"):
                return tab
    raise RuntimeError(f"tab {tab} opened but never started on the brief")
