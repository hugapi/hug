# Hug 3 delivery plan

Use the [alpha matrix](docs/alpha.md) for the current qualification scope. Studio remains experimental pending repeatable recovery.

## Current milestone · public release readiness

Freeze expansion during qualification. Verify the same ordinary function
through six interfaces, narrow access independently, reconcile the
[proposal corpus](docs/hope-reconciliation.md) and rehearse installation
and rollback on identified artifacts. Treat Linux CPython 3.12 as the
reference trial. Other platforms require their own evidence. Earlier
priorities below describe individual workstreams.

## Proposed · one shared core

[Stage 0](research/shared-core.md) measured a small core that every interface
would depend on. The maintainer chose Python for the core and the interfaces,
and Rust for reading source and serving HTTP. The [goal](SHARED_CORE_GOAL.md)
lists the stages and their gates. [Stage 1](research/shared-core-stage-1.md),
the core and hug-cli, and [Stage 2](research/shared-core-stage-2.md), the full
package on top of them, are built and measured on Linux. [Stage 3](research/shared-core-stage-3.md) is in progress. The
[proposed HOPE 321 amendment](docs/shared-core.patch) follows that choice.

## Draft · Level Zero

Verify [explicitly named scripts](docs/level-zero.md) across local hosts before considering a change to discovery policy. Keep directory and package discovery limited to existing declarations.

## Draft · human-first authoring

Try [local guidance and static review](docs/authoring.md) under the
[draft proposal](../HOPE/drafts/HOPE-9999--Human-First-AI-Assisted-Development.md).
Keep the [evaluation](ai/BENCHMARK.md) separate from acceptance.
Measure human predictions and independent maintenance before claiming a benefit.

Track [bespoke applications](docs/unique-apps.md) separately from beta qualification. Remaining work includes shared projections across hosts, broader Studio editing, Apple platform plugins and clean-host distribution.

Review the [draft file-selection changes](docs/six-interfaces.md#draft-proposal-changes) across M1–M4 before updating proposal status.

## Priority · first-class APIs and commands

Exercise the [inventory migration](docs/first-class.md) with an installed
command, generated clients and native HTTP. Preserve the simple function
path. Verify grouped static review, scoped dependencies, independent
application selection and wire compatibility before widening the HTTP host.
Track native background work and duplex connections separately from the
optional ASGI bridge.

## Static and hybrid websites

Follow the [publication walkthrough](docs/static-sites.md) and
[companion draft](https://github.com/hugapi/HOPE/blob/1e9621d01b78f756ce75d52ea30ae79bcde0ec93/drafts/HOPE-9999--Static-and-Hybrid-Websites.md).
Keep the HOPE 308 renderer shared with HTTP. Verify that public paths,
static files and dynamic handlers agree on the same deployment prefix.
Before broader support, check atomic exchange on macOS, Windows update
semantics and native Studio support beyond Linux.

## Priority · first-class terminal applications

[HOPE 336](https://github.com/hugapi/HOPE/blob/3f176a0e14584ae7a685a4b2f5ccaa265b9ffac1/all/HOPE-336--First-Class-Terminal-Applications.md)
makes terminal applications a foundational target alongside Flutter and
semantic HTML. Use the [Household Clock acceptance checklist](docs/terminal-acceptance.md)
for core, both Studio hosts and independent clients. Preserve existing
graphical commands and test a terminal-only installation separately.

## Priority · data modeling, portable persistence and synchronization

[HOPE 335](https://github.com/hugapi/HOPE/blob/5604e05c2b6c2daac9c13272efc9348bb518d591/all/HOPE-335--First-Class-Data-Modeling-and-Relationships.md)
is foundational alongside HOPE 334. Use the [linked journal](docs/linked-journal.md)
to check stable identity, scoped reads and atomic relationship checks on
both providers. The local [interruption rehearsal](docs/portable-persistence.md#recover-a-local-upgrade-with-work-still-queued)
keeps the replica schema and authority fixed. Verify any change to either
with outstanding drafts and explicit recovery for failed dependencies
before extending key strategies.

[HOPE 334](https://github.com/hugapi/HOPE/blob/5604e05c2b6c2daac9c13272efc9348bb518d591/all/HOPE-334--Portable-Persistence-and-Synchronization.md)
is foundational. Start with the [joint acceptance checklist](docs/portable-persistence.md#joint-acceptance-checklist).
Keep a local journal useful independently. Verify the bounded authority
on SQLite and emulated DynamoDB, then both studio hosts, recovery and
real authenticated transport before any personal-data or phone rollout.

[Unique text](docs/unique.md) now has a shared commit-time contract and
a bounded experiment. Prioritize reviewed recovery for rejected dependencies
and migration with outstanding operations before a synchronized rollout.

## Existing delivery checkpoints

[Personal application platform](PERSONAL_PLATFORM.md) builds on the
[Flutter-first acceptance ledger](FLUTTER_FIRST.md). Start with
[the workshop progression](docs/workshop-progression.md). Before switching the
beta, run the paired editor, independent clients, a stale correction, schema
upgrade and rollback with disposable data. Keep mobile device testing separate
from browser width and emulator results.

[Record relationships, time and private sharing](https://github.com/hugapi/HOPE/tree/46d8a475c674bead3538405f52ce560e2213c906/drafts)
are draft proposals. Storage upgrades and restore checks remain part of 312.

Start with the [integrated baseline and next three tasks](FOUNDATION.md).

The current priority is [private beta 1](PRIVATE_BETA.md). Production gates remain open.

[Accepted HOPEs at 46d8a47](https://github.com/hugapi/HOPE/tree/46d8a475c674bead3538405f52ce560e2213c906/all)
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

## Review each increment

[Progressive Complexity](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-331--Progressive-Complexity.md)
and [First-Class Invariants](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-332--First-Class-Invariants.md)
apply across the gates. Record the visible benefit, concepts introduced,
duplicate declarations and cost of undoing each change.

| Gate | Evidence to add |
| --- | --- |
| M1 | Select an untyped greeting by name. Preserve `007` as text and show unknown type. Add a type to join automatic layout. |
| M2–3 | Declare finite nonnegative weight once. Check zero, denied negatives, a broken result and direct Python coverage. Tighten the rule and flag stale examples without changing their expectations. |
| M4 | Correct a fictional entry with two clients. Check stable identity and count, precommit rollback, stale refusal and a failed refresh without repeating the write. |
| M5–7 | In both studio hosts change a label, reopen and reset. Check both renderers. Require reviewed disposable reset before generated cases or shrinking. |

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
3. **Measure review and usability.** Use the solo shipping and board
   tasks with local help. Record failures and follow-up changes.
   Collect layout and editor demand evidence before widening tooling.
4. **Prepare release evidence.** Resolve accessibility and dependency audit
   findings, test instrumented overhead and sustained load, verify distinct
   version upgrades, and check portable packages in clean environments.
   Confirm every gate or agree on specific deferrals with Timothy.

## Human evaluation

Use the [solo walkthrough](research/usability/owner.md). The project owner
is the sole human tester for 3.0. Record friction, failed predictions,
assistance and repeat attempts separately. Automated checks and code review
continue independently. Newcomer success rates remain unknown.

## First deployment trial

Prioritize the native Rust worker behind a reverse proxy. Repeat the
[private HTTPS exercise](docs/proxy.md) with the release artifacts,
then verify shutdown under load. Repeat the local access revocation and
SQLite restore checks with the release proxy and storage configuration.
Keep provider setup, explicit publication and verification separately timed.

## Native and web interfaces

[HOPE 326](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-326--Native-and-Web-Interfaces.md)
requires independent desktop and browser hosts for applications and hug studio.
[HOPE 330](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-330--Flutter-Application-Rendering.md)
selects Flutter for desktop, mobile and web applications, including studio.
Retain semantic HTML for websites, progressive enhancement and documentation.
The first gate is a [local Flutter trial](PRIVATE_BETA.md#flutter-preview)
beside the established interfaces. Require native pipes and a separate
origin-checked browser session to use the same validation and action plans.
Gate phone support on an installed offline application with real lifecycle
and data retention tests. Keep platform builds in the framework.
Use `hug ui` and `hug design` for native windows. Use `hug web` and
`hug design --web` for browser applications and the browser editor.
Keep the base wheel independent of Qt and never silently switch renderers.
Test one Python shipping function and an authored board on both. Require
independent desktop rendering without a web engine. Keep shared binding and access
checks in the runtime. Measure native installation and interaction separately.

## Component views and Flutter ownership

See [UI composition and export](docs/ui-composition.md) and the
[proposed HOPE changes](docs/flutter-interop.patch). Keep component v1,
trusted custom hosts and the experimental SDK subset separately gated.
Verify device lifecycle before any mobile rollout.

## Family apps

Start with [one shared-computer chore board](examples/family_board/README.md).
A Python author should be able to change its appearance, add a field,
recover from bad input and reopen saved chores in an afternoon. Reuse page
forms, the store and the existing Flutter client. Test this with an author
before claiming the time target. Compare a traditional page with the styled
board using the same functions. Try quantities in a shopping list, saved
activities in a household timer, expenses and recipes before adding more
controls.

Keep private delivery separate. Require explicit membership, denial,
revocation and reconnect tests on a real phone before recommending a
shared link. For offline installations require stable app identity,
signed updates and preserved data. Local app creation grants no network
access.

## hug studio

Build hug studio in parallel as a first-class optional visual development
environment. The core owns discovery, descriptions, validation, rendering,
diagnostics and the launch contract. The separate editor owns its interaction
model, undo, review and conflict-checked saves. Share inert previews and
exercise real shipping, CSV and board tasks across revisions. Gate individual
editing capabilities on review, accessibility, safety and repeated use.
Keep the ordinary CLI and application fully usable without an editor.

Deliver both directions of [application authoring](https://github.com/hugapi/HOPE/blob/74fd4541ac1914c38a2d1edd415e8ce2ed7aad39/all/HOPE-325--Application-Authoring.md).
From ordinary functions, compose, register, save and run a working page.
From a canvas, generate typed stubs, open a preferred editor and reload
the implementation. Support creating, moving, copying, editing and removing
pages with explicit review of routes, access, effects and dependencies.
Preserve hand-written Python across edits and recovery. Keep function
presentation in TOML. A draft is an intermediate result.

| Step | Depends on | Evidence |
| --- | --- | --- |
| Source choices | M2, M3 | Import-free public bindings, unresolved registrations, type-aware palette |
| Application plan | M4, source choices | Deterministic Python, safe stubs, inert preview, explicit edges, route checks |
| Editing and recovery | Application plan | Exact diff, external edit, interrupted save, undo, reopen |
| Local execution | M3 reload, editing | Trusted launch, editor change, last good worker, no partial project or implicit publication |
| Independent verification | All above | Shipping, board and protected pages without editor installed, keyboard and human review |

## First-class examples

[HOPE 327](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-327--First-Class-Examples.md)
uses one reviewed example across inspection, documentation, forms and
explicit tests. Keep private inputs, authority and real results out of
inert previews. Require independent failure, stale signature repair and
disposable adapter runs before closing this gate.

## Existing libraries

[HOPE 328](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-328--Using-Existing-Python-Libraries.md)
extends M1 and M3 discovery to existing libraries. Separate source browsing,
trusted inspection and invocation. Test module navigation, corrections and
reviewed reuse across both renderers and both studio hosts.

## Adaptive project milestone

[HOPE 329](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-329--Adaptive-Application-Discovery-and-Layout.md)
is foundational to M1, M4 and M5. Private beta 1 starts with independent
shipping and addition forms in one window. Next verify lazy project
navigation, duplicate names, inherited overrides and paired editor saves.

## Visual application authoring

[HOPE 333](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-333--Visual-Application-Authoring.md)
is foundational across discovery, composition, rendering and studio.
Follow the [studio implementation goal](STUDIO_GOAL.md). First prove a
module can gain a responsive result view and custom content with no Python
change. Then demonstrate the reverse journey from a blank canvas and
design and Run at each scope. Verify independent apps after studio closes.
