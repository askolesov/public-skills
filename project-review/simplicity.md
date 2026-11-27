# Lens: simplicity

Two rules:

1. **If it can be done simpler without losing performance, readability or
   stability, it must be done simpler.**
2. **Everything must be used.** No field, parameter, option, type, layer or
   dependency exists "for future use", "just in case" or "in case we need
   it later". When the future arrives, it is added then, shaped by the real
   need.

Every line is read, tested, migrated and reasoned about on each change.
Weight that does nothing still costs that.

## What to look for

- **Unused:** fields nothing reads, parameters every caller passes the
  same value to (or ignores), return values nothing checks, config options
  and flags no deployment sets or every deployment sets the same way,
  enum values never produced, feature flags stuck at one value, branches
  that cannot run, exported API with no caller outside its package,
  commented-out code, tests of deleted behaviour, files and assets nothing
  loads. Start from the dead-code tools in the baseline, then grep.
- **Speculative structure:** an interface with one implementation and no
  test double that needs it, generics or type parameters used with one
  type, a factory/builder/registry for one product, a plugin system with
  one plugin, a strategy pattern with one strategy, versioned anything with
  one version.
- **Pass-through layers:** a package, service or wrapper that only forwards
  calls, renames things, or converts between twin types with no logic.
- **Reinvented wheels:** hand-rolled code for what the standard library or
  the framework already does; a dependency pulled in for one small
  function; a config system for three constants.
- **Indirection with no payoff:** callbacks, channels, events or goroutines
  where a plain call would do; DI for something constructed once in one
  place; a cache in front of something cheap.
- **Over-general data:** a map or `any` where a struct with known fields
  fits; a generic "metadata"/"extra" blob nobody fills; a table column or
  proto field reserved for later.

## The bar for a finding

A finding needs all three:

1. **Evidence** — the grep or the callers that show it is unused, or the
   one implementation, the one type, the forwarding body.
2. **The simpler form** — concretely: delete it, inline it, replace it
   with this standard-library call, collapse these two layers.
3. **Why the simpler form isn't worse** on performance, readability or
   stability. If the simpler form is slower on a hot path, hides intent, or
   removes a real safety net (a test seam actually used, a boundary that
   isolates a real dependency), it is not a finding.

Check before calling something unused: reflection, struct tags,
serialisation (JSON/proto fields read by another service or a client),
templates, SQL, config files, other repos that import it, and code
generated from it. A public API or wire format used outside the repo is
only unused when you've checked its consumers; otherwise mark it
**suspected** and say where to look.

Rank by weight removed: a whole layer or pattern repeated across the
project is systemic (tier 2); a lone unused field is hygiene (tier 4).
State the rough size of the removal (lines, files, dependencies).

## Red flags

| Thought | Reality |
|---|---|
| "It might be needed later" | Then it is added later. Unused now is a finding now. |
| "The interface makes it testable" | Only if a test actually substitutes it. Check. |
| "Simpler means fewer lines" | Simpler means less to understand. A clear ten lines beat a clever three. |
| "grep found no callers, so it's dead" | Check reflection, serialisation, templates and other repos first. |
| "It's a common pattern" | Common where it pays. Show what it pays here, or it goes. |
| "Removing it is a big refactor" | Still a finding; give the size and let the user decide. |
