# Hug 3 architecture

Read [ADR 001](docs/decisions/001-native-worker.md) for the execution boundary.
[Progress](IMPLEMENTATION_STATUS.md) distinguishes design from implemented behavior.

A Rust CLI resolves source targets. Inspections and docs are static unless
explicitly asked to import. Running a selected trusted function starts the
project interpreter. The runtime reflects once, builds a transport-independent
plan, and passes values through the plan before invoking the callable.
Python holds live objects. Rust owns the listener, routing, field validation,
HTML escaping and static descriptions. A renderer receives presentation
data only. No app callbacks during rendering of a plain form.

The actor, audience, writes, public output and permission rules belong to
application code. Static visibility is never authority. Never infer a write
is safe to retry. An import can execute arbitrary user code, so only run
trusted files. Keep sessions and input values outside any shared plan.

See [the roadmap](ROADMAP.md) for component dependencies and [the scorecard](BENCHMARKS.md)
for measurements. Record behavior changes with a focused example and a failing test.

## Authored pages

Explicit bindings live in the declaring Python module. The worker captures
a signature and result projection, leaving ordinary Python callers untouched.
A page factory can describe a different tree on each request. Python retains
callable identities and caches the adapters for component functions. Rust
constructs the current tree, checks the session and target, binds form data,
and renders HTML from projected values. Component forms still rebuild native
field descriptions with each tree. Avoid caching user-dependent state to
optimize this work.

A submission and its follow-up read are distinct requests. Successful
submissions redirect with 303. Per-form feedback stays in the server
session and expires after 60 seconds. Changed targets invalidate stale form
tokens. Progressive updates use the same submission path, request linked
tables by key, and replace only the affected regions. Server-side helpers
remain responsible for access rules. The demo does not supply authentication.

The optional Python store uses SQLite in the project interpreter to persist
typed dataclasses. Storage is independent of public projection. A private
field remains in the database even when excluded from public rows.
