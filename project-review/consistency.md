# Lens: consistency

A project is consistent when every kind of thing is done one way: one error
mapping, one way to read a request, one way to write a file, one look for a
button, one name for one concept. Linters passing says nothing about this.
Neither does reading files one by one: an outlier only shows next to its
siblings.

Unused code belongs to the simplicity lens; here, report only what is
inconsistent, stale or untrue.

## Procedure

1. **Rules.** Read the project's CLAUDE.md / AGENTS.md, its docs and the
   user's code style (if any).
   A rule broken is a finding.
2. **Leftover markers.** Grep for `TODO|FIXME|XXX|HACK` and owner-specific
   paths (`/Users/…`, personal hosts).
3. **Inventory kinds, then compare instances.** List the kinds of things the
   project has and, for each kind, every instance. The majority way is the
   convention; each outlier is a finding. Kinds to cover:
   - architecture: layers and packages, file layout, what each layer may do
   - surfaces: routes, request binding, input trimming/validation, error →
     response mapping, response shapes
   - types: closed sets typed, twin types mirroring each other
   - repeated mechanics: file writes, locking/copy idioms, background loops,
     retries, platform stubs (every `_other` has its `_darwin`)
   - UI: controls, dialogs, colours/tokens, inline styles, key hints per
     platform, the same action named the same everywhere
   - naming: one concept, one name, in code, UI and docs
4. **Sweep recent changes for leftovers.** Read `git log` since the last
   release or ~30 commits. For every concept added, renamed, moved or
   removed, grep code, comments, docs, tests, CSS and config for the old
   form. Half-removed features and old names live here.
5. **Check every claim.** Each doc statement (route tables, file lists,
   behaviour) and each doc comment against the code it describes. A comment
   that was true three changes ago is a finding.
6. **Follow features end to end.** For each user-visible feature, trace it
   through every layer and platform it touches; a layer or platform where it
   silently does nothing is a bug finding.

## Red flags

| Thought | Reality |
|---|---|
| "Linters and tests pass, so it's clean" | They check rules nobody wrote down; consistency isn't one of them. |
| "I'll review the files one by one" | Outliers only show when siblings sit side by side. Inventory kinds first. |
| "The docs looked right" | Check each claim against code. Docs rot one change at a time. |
| "That feature was removed, done" | Grep for its names in comments, docs, CSS and tests. |
| "It's taste" | If the project already does it one way elsewhere, it's a convention. |
