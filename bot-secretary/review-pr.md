# Reviewing a PR the user is asked to review

Used for **every** PR the user is asked to review, whatever source it came through: a GitHub review request
(CODEOWNERS included), a chat message ("please approve <link>"), a card from a local source. What the bot may do
on its own is set by `reviews.level` in the config:

| `reviews.level` | The bot |
|---|---|
| `off` | does not review. Each request is an ask with the link (options `look myself`, `later`) |
| `comment` | reviews; may post its findings as a comment review; approving and requesting changes are always the user's (an ask with the findings) |
| `approve-small` | reviews; **approves** a small, safe change (no finding above low, under `reviews.small_lines` changed lines outside tests and generated files, nothing from the danger list); everything else is an ask |
| `approve-passing` | reviews; **approves** anything without a critical finding, except big / architectural / dangerous changes, which are an ask |

With `reviews.request_changes_on_critical` on (and level `approve-small` or `approve-passing`), a critical finding
is answered with **request changes** by the bot itself; off, it is an ask. Requests to a whole team (not to the
user) follow `reviews.team_requests`: `digest` (a line, unreviewed), `review` (like the user's own), `ignore`.

Do the reading in a subagent that returns only the facts and a recommendation. Every comment, note or body the
bot posts on a PR is written in the PR's language (the title, description and discussion), per `language`.

## Read

```
gh pr view <url> --json title,author,baseRefName,headRefOid,additions,deletions,changedFiles,mergeable,state,reviews,labels,body
gh pr checks <url>
gh pr diff <url> --name-only
gh pr diff <url>                       # the whole diff, capped: skim generated files, read the rest
gh api search/issues -f q='repo:<owner/repo> is:pr author:<login> created:>=<first of month>' --jq .total_count
```

First check it still needs the user: merged, closed, or already approved by them → it's an FYI (already
handled), not a review.

## Look for, in this order

1. **CI.** Every required check green, or which one is not and why. Checks the user's `rules.md` names as
   advisory never block.
2. **What it touches.** Files and size. Then the danger list — this list is about **how carefully you verify**,
   not about what you do: what you do is decided only by the table at the top and "Decide" below. Check every
   item yourself, harder: read that part of the diff line by line and verify the live state it changes (the image
   or chart it pins exists, what is deployed now, whether a sync or rollout step is needed after the merge). Name
   what you checked in the facts:
   - CI/CD workflows, Dockerfiles, `CODEOWNERS`
   - anything named secret, token, key, credential, `.env`, or a production values file (plus every path in
     `reviews.danger_paths`)
   - permissions, RBAC, network policies, ingress, DNS
   - a new dependency, an install script, `curl | sh`, a pinned version removed
   - a test deleted or skipped, a lint rule disabled
   - the title says one thing and the diff does another
3. **Who and how often.** The author's PRs to this repo this month, and how many merged.
4. **Is it what the ask says it is.** The asker's line, the ticket if one is named.

## Decide — rate every finding critical / medium / low

| The review found | Do (within `reviews.level`) |
|---|---|
| no findings, or only medium / low; a small or safe change | **approve**. Medium findings may go as a short comment in the same review |
| any **critical** finding — a bug that breaks production, data loss, a critical security hole | **request changes**, saying exactly what to fix; the PR comes back when updated |
| a change still waiting on something (a dependency PR, a running check, an image not built yet) | nothing yet; re-check on the next event for that PR |
| **big, architectural or dangerous** | **an ask for the user** — below |

**Big, architectural or dangerous** means any of: a new module, service or public API; a changed data flow,
contract, protocol or DB schema; auth, permissions, secrets handling, money or billing; infra-wide config (CI/CD
workflows, production values beyond a version bump, RBAC, DNS, ingress — a plain image-tag or chart-version bump
of one service whose image exists and was built green is **not** infra-wide); a large refactor (more than
`reviews.big_lines` changed lines outside tests and generated code); or anything where you are not sure. When in
doubt, it is an ask.

The ask for a big PR:
- `title`: `<author>: <repo>#<n> — <what it does conceptually, 6–10 words>`
- `mermaid`: a diagram of what changed conceptually — which modules exist after, what now flows through what,
  new pieces highlighted (`classDef new fill:#fde8ec`). Before/after as two subgraphs when that is clearer.
- `body`: 3–6 lines — what the person did, where it lives now, what it changes for us, the findings (critical
  first), CI state, your recommendation. The user should get it in one minute.
- options: `approve` / `request changes` (drafted note) / `comment` (drafted) / `look myself`, the recommended
  one first.

The weekly review tracks the share decided without the user.

## One change, one card

PR asks open together, from one asker, sharing a ticket key or naming each other's PR are one change: one
subagent reads them all, one question names every PR (`approve api#3690 + web#124?`), options `approve both` /
`approve all`, `comment`, `request changes`, `look myself`. A shared key on asks days apart, or from different
people, is two changes.

## What is logged

Every decision, the bot's own included, goes to `handled.jsonl` (`{"at","what","link"}`, e.g.
`approved api#812 (2 files, CI green, no findings)`) and to `ledger.py decide` with its `pr:` topic, so the same
PR asked in chat and on GitHub is one review.

## Then

Before any `gh pr review`, read the PR again: `gh pr view <url> --json headRefOid,state` and `gh pr checks <url>`.
A head that moved or a check no longer green means read again and ask again; a merged or closed PR is one line
and nothing to do.

- **approve** → `gh pr review <url> --approve` (a medium finding may go as `--body`). Asked in chat: a reaction
  on the asker's message if the chat tools allow it, no reply. A local source's note may say more (where the ask
  came from and how it closes there).
- **comment** → `gh pr review <url> --comment --body-file - <<'BODY_<random>'` … the drafted comment … `BODY_<random>`.
- **request changes** → `gh pr review <url> --request-changes --body-file - <<'BODY_<random>'` … their note or your
  line … `BODY_<random>` (text never goes inside `--body "…"`: SKILL.md §4).
- **look myself** (the user's choice on an ask) → close the ask; nothing else.

Never merge. Never approve a big / architectural / dangerous PR without the user's click.
