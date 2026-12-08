---
name: tab-state
description: Use when the user says "tab state", "/tab-state", "show your state on the tab", "mark your tab", or when a task tab is started for a piece of work (a bot or a startup message may ask the new tab to load this). Keeps this claude-mux tab's note — shown after its name in the sidebar as "name (note)" — set to where the task stands: working, waiting on a system, waiting on a person, needs the user, stuck, or done, so the user sees which tab needs them without switching to it. Only for task tabs, not for long-running bots or dashboards. Needs claude-mux v0.8.0-rc.12 or newer (`tab note`).
---

# Tab state

This session runs in a claude-mux tab (`$CLAUDE_MUX_BIN` is set). The user watches many tabs at once and wants to
see from the sidebar alone which one needs them. So this tab keeps its **note** — the text claude-mux shows after
the tab's name, `name (note)` — equal to where the task stands.

## The states

Five states, the same ones a status line at the end of a reply would use:

| Note starts with | When |
|---|---|
| `⏳` | working, or waiting on a system that moves by itself (CI, a build, a deploy, a background agent) |
| `👀` | waiting on a person (a review, someone's answer) — name who |
| `🙋` | needs the user: a decision, an approval, an action only they can take — nothing moves until they do |
| `🔴` | stuck: something failed and this tab can't fix it alone |
| `✅` | done: nothing running, nothing pending — the tab can be closed |

Most urgent wins when several apply: 🙋 > 🔴 > ⏳ > 👀 > ✅.

## Setting it

```bash
"$CLAUDE_MUX_BIN" tab note self "🙋 merge prod or wait for staging?"
```

- **When:** at the end of every reply — the same moment the status line is written — and whenever the state
  changes mid-turn (a long build starts: `⏳ build`; it fails and needs the user: `🙋 …`). Not on every tool call:
  only when the note would read differently.
- **Text:** the emoji, then 2–6 words a glance can take in: `👀 Mike: review #812`, `⏳ CI on #3863`,
  `🙋 approve key rotation?`, `🔴 deploy failed`, `✅ v2.0.49 on prod`. One line, under ~60 characters. No
  secrets, tokens, customer names or personal details — the sidebar is on screen.
- **The name is the user's:** never rename the tab to show a state; the note is the only place for it.
- `"$CLAUDE_MUX_BIN" tab info` shows this tab (name, note, group) if you need to check it.
- Not in claude-mux (`$CLAUDE_MUX_BIN` unset) or an older claude-mux (`tab note` unknown): say so once and carry on
  without it.

## When the task ends

Set `✅ <what landed>` and leave it; the user closes the tab. If the user says the task is dropped, clear the
note (`tab note self ""`).
