# Hug 3 delivery plan

[Accepted HOPEs at cc083ea](https://github.com/hugapi/HOPE/tree/cc083ea9261392509ebd44629d0233ca5b509c37/all)
define the scope. [Implementation status](IMPLEMENTATION_STATUS.md) tracks evidence.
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

## Backlog

1. Prove all three wheel targets and measure duplication. Verify mismatches before importing user code.
2. Exercise the shipping workflow against the installed artifact and add the second edit.
3. Track all unverified cells below through the status document. Prioritize a failed access, data or correctness invariant over timing improvements.
