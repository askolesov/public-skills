# public-skills

Agent skills for [Claude Code](https://claude.com/claude-code) that I use and share.

| Skill | What it does |
|---|---|
| [project-review](project-review/SKILL.md) | Whole-project review through three lenses (consistency, best practices, simplicity), run as parallel fresh subagents and merged into one report ranked by scale. |
| [bot-secretary](bot-secretary/SKILL.md) | A long-running work secretary in its own Claude Code session: one background waiter over Slack, GitHub and any local sources you add wakes it only when something is addressed to you; it answers checkable facts, reviews PRs (approving what its settings allow), investigates breakages read-only, and puts everything that needs you on a local web panel as an ask with buttons. Never blocks on a question dialog. |
| [bot-planner](bot-planner/SKILL.md) | A long-running planner: keeps the big picture (goals → tasks → subtasks, what matters today and why this comes first) on a local panel, rebuilt on a schedule from your trackers, task list, work log, PRs and [claude-mux](https://github.com/askolesov/claude-mux) tabs, and brings one small tracker hygiene proposal at a time. |
| [tab-state](tab-state/SKILL.md) | A [claude-mux](https://github.com/askolesov/claude-mux) task tab keeps its note (`name (note)` in the sidebar) at where the task stands — ⏳ working, 👀 waiting on someone, 🙋 needs you, 🔴 stuck, ✅ done — so you see which tab needs you without switching to it. |

## Install

```bash
git clone https://github.com/askolesov/public-skills.git
mkdir -p ~/.claude/skills
ln -s "$PWD/public-skills/project-review" ~/.claude/skills/project-review   # one line per skill you want
```

Then ask Claude Code to "review the project" (or `/project-review`). `tab-state` needs claude-mux v0.8.0-rc.12 or
newer.

### The bots

`bot-secretary` and `bot-planner` are bots: start one in a Claude Code session of its own (`/bot-secretary`) and
leave it open. The first start looks at what the session can reach (MCP servers, `gh`, a notifier, claude-mux),
proposes what to use and asks a few workflow questions; the answers go to `~/.config/bot/<name>/config.json`
("reconfigure the secretary" to change them), secrets such as the panel key to `.secrets.json` next to it. Your
own additions live there too, not in the skill: `sources/*.py` (extra event sources, same interface as the
built-in ones), `sources/*.md` (how their events are handled) and `rules.md` (your rules, which win over the
skill's defaults). `~/.config/bot/` can be a git repo of your bot configs (each SKILL.md has the `.gitignore`).
Whatever the bots write follows the language of where it goes. Data stays local in `~/bots/<name>/`.
Both need python3 and git; claude-mux is optional (with it, each bot names its tab, opens its panel next to it and
can hand tasks to new agent tabs; the panel's tab shows its open count with claude-mux's page API when present).
Tests: `cd bot-secretary && python3 -m unittest discover -t . -s tests`.
