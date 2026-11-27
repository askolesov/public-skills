# public-skills

Agent skills for [Claude Code](https://claude.com/claude-code) that I use and share.

| Skill | What it does |
|---|---|
| [project-review](project-review/SKILL.md) | Whole-project review through three lenses (consistency, best practices, simplicity), run as parallel fresh subagents and merged into one report ranked by scale. |

## Install

```bash
git clone https://github.com/askolesov/public-skills.git
mkdir -p ~/.claude/skills
ln -s "$PWD/public-skills/project-review" ~/.claude/skills/project-review
```

Then ask Claude Code to "review the project" (or `/project-review`).
