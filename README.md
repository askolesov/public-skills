# public-skills

Agent skills for [Claude Code](https://claude.com/claude-code) that I use and share.

| Skill | What it does |
|---|---|
| [project-review](project-review/SKILL.md) | Whole-project review through three lenses (consistency, best practices, simplicity), run as parallel fresh subagents and merged into one report ranked by scale. |
| [tab-state](tab-state/SKILL.md) | A [claude-mux](https://github.com/askolesov/claude-mux) task tab keeps its note (`name (note)` in the sidebar) at where the task stands — ⏳ working, 👀 waiting on someone, 🙋 needs you, 🔴 stuck, ✅ done — so you see which tab needs you without switching to it. |

## Install

```bash
git clone https://github.com/askolesov/public-skills.git
mkdir -p ~/.claude/skills
ln -s "$PWD/public-skills/project-review" ~/.claude/skills/project-review   # one line per skill you want
```

Then ask Claude Code to "review the project" (or `/project-review`). `tab-state` needs claude-mux v0.8.0-rc.12 or
newer.
