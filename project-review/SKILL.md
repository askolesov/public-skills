---
name: project-review
description: Use when the user asks for a whole-project review — "review the project", "full review", "project review", "review against best practices", "what would a senior engineer flag", "is this production-ready", "what are we doing wrong", "audit the architecture", "tear the project apart", "make everything consistent", "same things done the same way", "no leftovers / todos / garbage", "are the docs up to date", "is it ready to share", "is this overengineered", "what can be simpler", "what can be removed" — or before moving a project to production or sharing it with colleagues. Runs three lenses (consistency, best practices, simplicity) as parallel fresh subagents and merges them into one report ranked by scale. Not for one diff or PR — that is code-review.
---

# Project review

One review, three lenses, one report. Each lens asks a different question
about the same code:

| Lens | Question | File |
|---|---|---|
| consistency | is every kind of thing done one way, and do the docs tell the truth? | [consistency.md](consistency.md) |
| best practices | is that way right, by a named source, for this project's bar? | [best-practices.md](best-practices.md) |
| simplicity | can it be simpler, and is everything in it used? | [simplicity.md](simplicity.md) |

Run all three unless the user names one ("just consistency", "only
overengineering"); then run just that one, the same way.

## The target

Review the project the user means, not the session's working directory. If
the request doesn't name it, it is the repo the conversation has been
working in; say its path in the first line of the report.

## Procedure

1. **Context.** Read the project's CLAUDE.md / AGENTS.md, README,
   architecture docs, deploy config and the user's code style
   (if any). Write a
   short context note: what it does, who uses it, where and how it runs
   (sandbox, internal, customer-facing, money-moving), expected scale, the
   stack and versions.
2. **Baseline, once.** Run the project's own checks (build, linters,
   tests), the stack's audit tools where cheap (`govulncheck`, `npm audit`,
   `cargo audit`, `trivy`), and the dead-code tools (`deadcode`,
   `staticcheck -checks U1000`, `knip`, `vulture`, unused CSS). Keep the
   output; the lenses get it instead of re-running it.
3. **Dispatch the lenses in parallel**, one fresh subagent each, in a
   single message. An agent that wrote the code reads its own choices as
   obviously right; a fresh one doesn't. Each prompt carries:
   - the project path and the context note
   - the baseline output
   - the path of its lens file, to read and follow
   - "Edit nothing. Return findings in the format below, verified or
     suspected, plus a short checked-and-fine list."
4. **Merge.** Collect the findings:
   - **Deduplicate.** Same place, same cause → one finding naming every
     lens that raised it. A thing that is both unused (simplicity) and a
     leftover of a rename (consistency) is one finding.
   - **Rank** every finding on the tier scale below.
   - **Re-check tier 1 and 2 yourself** — read the code they cite. A
     wrong critical costs the user's trust in the whole report.
   - **Resolve conflicts.** Where lenses disagree (best practices wants a
     retry wrapper, simplicity says it's unused weight), say so in one
     finding and put the call under Decisions.
5. **Report** (below), then offer fixes.

Edit nothing during the review.

## Ranking — by scale

Scale = impact × reach. Every lens's findings go on one scale.

| Tier | Meaning | Typical from |
|---|---|---|
| **1 — Critical** | can leak secrets or data, give access to the wrong party, lose or corrupt data, or move money wrongly, on a path that runs | best practices; a bug any lens trips over |
| **2 — Systemic** | a wrong pattern repeated across the project or built into the architecture: an outage, wrong result or permanent weight, expensive to fix later | a missing practice everywhere; a convention split in two; a layer or abstraction that serves nothing |
| **3 — Local but real** | a concrete failure in one part: a handler, a worker, a query, a feature that silently does nothing on one platform | bugs found along the way; a doc that sends people wrong |
| **4 — Hygiene** | costs maintenance or slows the next change; nothing breaks | outliers, leftovers, unused fields, a needless wrapper |

Within a tier: more places first, then harder to fix later first. A pattern
in twenty places is one finding listing the twenty, ranked above one spot of
the same kind.

## Finding format

Every lens returns, and the report shows, findings in this shape:

- tier and a one-line title; the lens(es) that raised it
- where: `file:line`, a list of them, or "architecture"
- what is wrong — the convention vs the outlier, the practice and its
  source vs what the project does, or the simpler form vs the current one
- what it costs this project: the failure scenario, or the weight carried
- the fix and its rough size (line / file / refactor / redesign)
- **verified** (checked the code and its uses) or **suspected** (say how
  to confirm)

## The report

- **Context** — the path, two lines on what the project is and the bar it
  was held to, and the baseline in one line.
- **Findings, biggest first**, numbered across all lenses.
- **Deliberate deviations** — where the project's own rules choose against
  a generic practice; the choice, what it departs from, whether it still
  holds.
- **Decisions for the user** — trade-offs and lens conflicts: options and
  a recommendation.
- **Checked and fine** — per lens, a short list of what was reviewed with
  nothing found, so the user knows the coverage.
- **Then offer** to fix: tier 1 in its own PR, the rest grouped by area.

## Red flags

| Thought | Reality |
|---|---|
| "I'll do the three lenses myself, in order" | Three fresh subagents, in parallel. Your context bends what you see. |
| "Three lists, append them" | One list, deduplicated, on one scale. The user reads the top and stops. |
| "The subagent said critical" | Read the code for every tier 1 and 2 before it goes on top. |
| "Lenses disagree, pick one" | Show the conflict as a decision with a recommendation. |
| "The working directory is the project" | Review what the user meant; state the path. |
