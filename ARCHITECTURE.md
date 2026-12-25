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
