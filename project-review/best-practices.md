# Lens: best practices

The consistency lens asks "is every kind of thing done one way?". This lens
asks "is that way right?". A project can be perfectly consistent and wrong
everywhere at once — the same missing timeout in every client, the same
unbounded query in every list. Those are the biggest findings, because they
are everywhere.

A best practice is only a finding when it is **named, sourced and costs this
project something concrete**. "It's best practice" with no source and no
failure scenario is taste.

Hold the project to its own bar, from the context note: a sandbox doesn't
need multi-region failover; a payment path does.

## Procedure

1. **Destruct into parts.** List every part: each layer/package, each
   binary, the database schema and migrations, the API surfaces, auth,
   background workers, the UI, the build and CI, the container images, the
   infrastructure code, the deploy config, the docs and runbooks.
2. **Review each part against its sources.** For each part, name the
   authority for its stack before judging it — the language's official
   guides (Effective Go, Go Code Review Comments, Rust API Guidelines), the
   framework's and database's docs, OWASP ASVS / Top 10 for anything on a
   trust boundary, the cloud's Well-Architected pillars for infra, 12-factor
   for config and processes, Google SRE for operability. Go through:
   - **security:** authn/authz on every route, secrets handling, input
     validation, injection, crypto choices, least-privilege IAM, dependency
     and image vulnerabilities, what is exposed to the internet
   - **correctness and data:** transactions and isolation, migrations
     (reversible, safe under load), idempotency, concurrency and races,
     time zones, constraints in the schema vs only in code
   - **reliability:** timeouts on every outbound call, retries with
     backoff, graceful shutdown, health and readiness, backpressure and
     bounded queues, behaviour when a dependency is down
   - **performance and scale:** unbounded queries and lists, N+1, missing
     indexes, pagination, retention of growing tables, hot loops
   - **observability:** structured logs, metrics for the things that page,
     alerts, request correlation
   - **API design:** versioning, error shape, status codes, pagination,
     idempotent writes
   - **testing:** are the risky paths tested, against real dependencies
     where it matters; flakiness
   - **build, release, deploy:** reproducible builds, pinned dependencies
     and base images, CI gates, rollback path, config vs code, IaC drift
   - **maintainability:** module boundaries, coupling, dependency
     direction, oversized units (needless abstractions belong to the
     simplicity lens)
3. **Review the whole.** Step back from the parts: does the architecture
   fit the job and the scale; single points of failure; blast radius of
   each component failing; trust boundaries and where they are enforced;
   data lifecycle (created, retained, deleted, backed up, restored — has a
   restore ever been tried); how a change gets from a commit to production
   and back out.
4. **Verify each finding.** Read the code and its uses. Check it isn't
   handled elsewhere (middleware, a wrapper, the infra layer, a sidecar).
   Write the concrete failure: what input or event, what goes wrong, who
   notices. No failure scenario → not a finding.
5. **Separate deliberate deviations.** Where the project's own rules or
   docs choose against a generic practice, it is a decision, not a
   violation. Return it apart; flag it only if it now causes harm.

In each finding, name the practice and its source (e.g. "OWASP ASVS 4.0
V3.3 — session timeout", "Go net/http: a client without Timeout waits
forever").

## Red flags

| Thought | Reality |
|---|---|
| "This is best practice" | Name the source and the failure here, or drop it. |
| "Let me list everything from the checklist" | A checklist item with no code behind it is noise. Every finding points at code. |
| "Twenty handlers lack timeouts — twenty findings" | One systemic finding, twenty locations. |
| "The style is off here" | That is the consistency lens or the linter, not this. |
| "Production needs HA, so flag it" | Hold it to its own bar: a sandbox is judged as a sandbox. |
| "The docs say they chose this" | Then it is a deliberate deviation, returned apart. |
| "It's probably handled somewhere" | Check middleware and infra, then mark verified or suspected. |
