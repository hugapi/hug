# GuiBuilder evidence

25 December 2026 · Development builds on Linux x86-64, CPython 3.12.
All [release gates](ROADMAP.md) remain open. No deferrals recorded.
See [Hug revision ledger](INTEGRATION.md) for pairing. A successful
automation run is evidence for its specific inputs and environment.

| Scope | Implementation | Available evidence | Still needed |
| --- | --- | --- | --- |
| M0 · HOPE 300, 313 | [launcher](hug_designer/__main__.py), [service](src/main.rs), [packaging](tools/README.md) | [Offline install and removal](docs/runtime.md), static discovery and failure checks | Independent release and platform verification |
| M1 · HOPE 313 | [form projection](src/editor.rs), [inspector](static/editor.js), [storage](src/storage.rs) | [Shipping](tests/test_runtime.py) checks companion, denial, CLI, Python, HTTP, deletion, reopen and live submission. [Browser](tests/test_editor.py) checks keyboard, conflicts, drag, narrow screens, sample inputs and branding. | Additional manual accessibility, usability, crash and compatibility checks |
| M2 · HOPE 313 | [layout editing](src/layout.rs), [inspector](static/layout.js), [page protocol](src/pages.rs) | [Board](tests/test_layout_runtime.py) verifies exact Python bytes, guards, reopen, trusted behavior and conflict. Browser checks cover opt-in, selection, nesting, movement, undo, redo and review. | Compose new pages and actions, reusable sections and cross-parent moves |
| M3 · HOPE 313, 318 | [Board effects](docs/layout.md) shown from static metadata | Inspected success, clear and focus edges and verified the saved layout in a separate runtime. [Tool library](research/acceptance/README.md) exercises two desks, a stale slip and restart. | Author connections and prove behavior in the complete timed task |
| M4–M5 | [Acceptance work](research/acceptance/), [page representation](research/page-representation.md) | Themes currently follow Hug defaults. Dynamic helpers remain opaque. | Site authoring, custom components, role-sensitive review, synchronized workflows |
| M6 | [Benchmark protocols](BENCHMARKS.md), [trial kit](research/trials/README.md) | Preliminary installed timings, stress smoke checks and [scripted maintenance](research/layout-edits.md) | Independent human results, memory, long sessions, uncertainty and matched comparisons |
| M7 | [Artifact checker](tools/check_install.py), [draft checks](../.github/workflows/guibuilder.yml) | Local packaging and failure exercises | Compatible candidate, full platform matrix, audit, real upgrades and release decision |

## Reproduction log

- `cf09ae89` with Hug `1be1b99c`. Eleven Chromium tests passed including
  the shipping and page tasks. The app title led the page at 320 and 375
  pixels. The editor also had no horizontal overflow at 850 and 1280.
  The board's staged bytes matched the literal replacement fixture.
- `635e67b2` with Hug `a223d906`. Eleven Chromium tests including the
  optional axe checks, eight form integration cases, four page cases and
  four library cases passed. The same eleven browser cases passed on
  Firefox 162.0.1 and WebKit 27.2. Build identifiers are in [integration](INTEGRATION.md).
  This is a developer build. Use the remapping installer when evaluating
  a distributable artifact.

- [Field rename repair](docs/repair.md) with Hug `a223d906` and local
  editor wheel SHA-256 `24e133024cf7d65f4e7ad1e82bd063dc0c65c53163e4e4aaa929ebc2d2a35fc8`.
  Thirty Rust tests and 33 installed checks passed, including twelve in
  Chromium and four [repair integration tests](tests/test_repair_runtime.py).
  Cold sessions and externally changed companions require manual repair.

For future runs record the two commits or exact artifact digests, machine,
browser and interpreter, command, skips and failures. Keep logs free of
private session links and source. See [open work](BACKLOG.md).
