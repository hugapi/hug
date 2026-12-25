# Hug 3 delivery plan

[Accepted HOPEs at 12a90f7](https://github.com/hugapi/HOPE/tree/12a90f755eeb979f22dc08f6e6345125364540d2/all)
define the scope. [Implementation status](IMPLEMENTATION_STATUS.md) tracks evidence.
The [engineering queue](BACKLOG.md) records parallel ownership and next work.
The roadmap is an ordered set of gates. Advance independent work in parallel.
Never infer a passing gate from an API name, a build or an accepted design.

| Gate | Depends on | Deliverable and exit test |
| --- | --- | --- |
| M0 foundation | None | Native executable, extension handshake, reproducible build, compiler-free wheel installs, CI, review and timing harness |
| M1 shipping | M0 packaging, source + binding + rendering | Run an untouched function by name. Exercise keyboard, errors, both checkbox states, session isolation, reload, timing and five existing utilities. |
| M2 shared interfaces | M1 plan | Change one signature. Compare Python, CLI, HTTP, documentation, controls, schema and field errors from real adapters. |
| M3 everyday tooling | M2 projections | New users run static tools offline and recover from errors. Verify docs export, script metadata, runtime inspection, diff, tests, profiling and dev reload. |
| M4 applications | M2, M3 checks | Build shipping, CSV transformer, image utility, expenses, blog, board and protected tracker. Verify persistence, access, private output, paging, updates and documented board tasks. |
| M5 advanced tools | M3 reports, M4 board | Show visual override round-trip, editor parity, measured observability, reviewed diffs and cross-interface suites on real projects. Record evidence gates. |
| M6 hardening | Instrument from M0, finish after M5 | Publish repeatable performance, correctness, failure and usability evidence. Review unsafe boundaries, deployment, accessibility and dependency risks. |
| M7 release candidate | All preceding evidence | Build versioned artifacts, docs site and tutorials, verify clean installs across supported platforms. Resolve audit findings. Hold public publication for authorization. |

## Dependency graph

    executable + wheel handshake ─┐
    native source → descriptions ─┼→ live plan → CLI / HTTP / browser
    static checks + diagnostics ──┘       │               │
               ↓                          ↓               ↓
          editor overlays          diff + test      pages + storage
               ↓                          ↓               ↓
          visual authoring ←────── component plan ←──── board
                                          ↓
    benchmarks + peer review + release audit → release candidate

Every milestone needs independent review for complexity, failure paths,
usability and performance. Record evidence, outstanding decisions and
approved deferrals in the status log. These gates include the experiments
in HOPE 300, 301, 315 and 316. Never represent targets as results.

## Current priorities

1. **Correctness before throughput.** Verify provider cleanup and cancellation,
   bound session feedback by bytes and age, and test old-worker shutdown.
   Cache reusable descriptions only after proving account isolation.
2. **Complete the shared input model.** Expand explicit null handling and
   structured records, improve parity of inspection with runtime adapters,
   and test the generated interfaces on realistic edits.
3. **Measure review and usability.** Run the shipping and board tasks with
   people working from local help. Record failures and follow-up changes.
   Collect layout and editor demand evidence before widening tooling.
4. **Prepare release evidence.** Resolve accessibility and dependency audit
   findings, test instrumented overhead and sustained load, verify distinct
   version upgrades, and check portable packages in clean environments.
   Confirm every gate or agree on specific deferrals with Timothy.

## Human evaluation

Use the [offline exercises](research/usability/README.md) with five Python
developers new to Hug. Record prior API and scripting experience. Separate
the first attempt, second edit, board build and return visit. Use the
[blinded expense reviews](research/review/README.md) to measure whether
readers predict permission, stale-write and disclosure behavior. Verify
equivalent conventional-stack tasks before drawing comparisons.

## First deployment trial

Prioritize the native Rust worker behind a reverse proxy. Repeat the
[private HTTPS exercise](docs/proxy.md) with the release artifacts,
then verify shutdown under load, access revocation and storage recovery.
Keep provider setup, explicit publication and verification separately timed.

## GuiBuilder

Build GuiBuilder in parallel as a first-class optional visual development
environment. The core owns discovery, descriptions, validation, rendering,
diagnostics and the launch contract. The separate editor owns its interaction
model, undo, review and conflict-checked saves. Share inert previews and
exercise real shipping, CSV and board tasks across revisions. Gate individual
editing capabilities on review, accessibility, safety and repeated use.
Keep the ordinary CLI and application fully usable without an editor.

An explicitly selected authored page can opt into narrowly scoped literal
layout changes with an exact Python diff, conflict detection and explicit
save. Keep dynamic expressions and authority boundaries read-only.
Ordinary function presentation changes stay in TOML.
