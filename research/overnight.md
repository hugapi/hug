# Overnight trial · 26 December 2026

[Run the five-minute guide](../examples/workshop/MORNING.md). This is an independent Linux
development branch based on 9ab7782c. It uses the [accepted HOPE revision
13d2c97](https://github.com/hugapi/HOPE/tree/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all).
The results cover disposable fictional data under the conditions below.
No owner usability observations have been collected.

## Acceptance

| # | Result | Reproduction or observation |
| --- | --- | --- |
| 1 | Pass | Select an untyped ticket by name. A paired Flutter/HTML exercise preserved literal 007 across a Studio label edit. Add str for CLI and automatic layout. See [pair](../flutter/test_pair.py). |
| 2 | Pass | [Phone form](../browser_tests/test_workshop.py) and [Flutter journal](../flutter/test_journal.py) record a choice, quantity and optional note. Qt offscreen saved a 30-minute offset and SQLite retained both times. |
| 3 | Pass | Empty, then one row after save. [Two explicit writers](../browser_tests/test_multiwriter.py) refresh only linked placements. |
| 4 | Pass | Qt changed quantity 2 to 4 on ID 1, then 5 after resolving a conflict. Reopening showed one row at revision 3. [Storage regression](../tests/test_store_edits.py) checks other rows. |
| 5 | Pass | Stale Qt edit retained the draft and focused revision. Failed transition, unexpected trigger writes and commit rollback leave the earlier snapshot intact in storage tests. |
| 6 | Pass | [Restart trial](../tests/test_workshop.py), Flutter web restart and paired rollback below. |
| 7 | Pass | The restart test adds Polish to Literal in Python and reads the old entries unchanged. |
| 8 | Pass | [Invariants](../tests/test_invariants.py) use an invocation marker. Zero passes, negative weight stops before invocation and negative output is withheld. Independent wrong-price expectation also fails. |
| 9 | Pass on loopback | [Two clients](../tests/test_workshop_shared.py) and isolated Chromium contexts saw one another's changes and attribution. Two concurrent additions survived restart. |
| 10 | Pass | Ada reviewed Lin's revision after rejection and resubmitted. No blind overwrite. A lost response and a disconnected request are tested separately in the phone browser tests. |
| 11 | Pass | Installed Flutter web and [Android emulator](overnight-android.md) submitted to the same prepared Hug actions and read the corrected row. |
| 12 | Pass in automation | 360 CSS px HTML, 390 and 360 px Flutter web and 360 × 720 logical Android. Human accessibility, physical phones and [iOS](overnight-ios.md) remain unverified. |
| 13 | Partial | Projection omits private fields. Unknown, ambiguous, expired and revoked membership cannot write in the tested demo. No external transport, device security or encrypted storage claim. |
| 14 | Pass | [Journal](../examples/workshop/journal/file.py) had 70 nonblank lines in this trial. [Counts and diffs](../examples/workshop/README.md) separate the optional report and the distinct sharing exercise. |
| 15 | Pass on installed beta | Blank folder, installed offline manual and terminal guide available. Verified layout advice and a typed ticket returning Workshop · 007 outside the checkout. |

## Follow-up on snapshot rows · 27 December 2026

Against `ac5a5e26`, replacing repeated field copies with
[`Snapshot.row`](../docs/related-records.md#display-selected-fields-from-a-snapshot)
reduced nonblank lines in the shared reader example from 84 to 74, the
journal from 69 to 66 and the team app from 129 to 128. The shared reader
no longer constructs a page by hand. The team reader keeps project access
and status decisions visible and formats both timestamps with one function.
Each table still declares its own visible column order.

Using the Linux core and Flutter wheels from that revision, all three
edited files passed `hug check --strict`. For each app, six fictional SQLite
entries including one correction gave equal projected keys, values, record
order and cursors over two pages before and after. Raw dictionary key order
changed in the journal and team app. The configured table order held in
the [Chromium journal](../flutter/test_journal.py) and
[team exercise](../flutter/test_workshop_team_live.py) with `--watch`.
The installed [shared exercise](../tests/test_workshop_shared.py) checked
two local clients, expiry, revocation and restart. A separate
[Android in-place upgrade](mobile-offline.md#snapshot-row-upgrade-27-december-2026)
checked the same journal change and its stored row across cold launches.

## Decisions and boundaries

- HOPEs 301, 312 and 331. The application owns the database path, record,
  time semantics, visible columns and permitted edits. Keep the existing
  Python SQLite adapter. No generated endpoints. Conditional updates use
  an ID and revision in a transaction. A trusted synchronous check may
  reject the candidate under lock. Avoid effects and further writes there.
  Deletion reserves an ID and any operation key. It does not securely
  erase storage. Restart paging if its anchor disappears. Additive internal
  upgrades support old board rows. Changed user schemas still need an
  explicit migration. [Backups](../docs/2.-message-board.md) include private
  fields. Restoring can rewind revisions and receipts.
- Local time means the host's timezone. The [report](../tests/test_workshop_review.py)
  uses two local midnights, including a 25-hour day. Filters can scan and
  each page sees a separate transaction. The recent list orders by insert.
  A blank note is an empty string. No universal duration or grouping widget.
- HOPEs 309, 329 and 331. [Layout inspection](../tests/test_layout_inspect.py)
  suggests relationships only. Explicit table links name successful actions.
  The correction form asks the user for ID and revision. Choosing a task
  or opening the page never records one. A zero-input action still needs
  a press. Wide HTML rows retain their headers and keyboard controls.
- HOPE 332. [Annotated rules](../docs/invariants.md) are experimental.
  Rust compares scalar bounds. Ordinary Python supplies cross-field checks
  and transition rules. Predicates run only at the authorized boundary.
  Static discovery does not import the app. Calling Python directly bypasses
  Hug validation. Output checks cannot undo arbitrary effects. Examples give
  independent expected results. Thirteen declared Python, CLI and HTTP checks
  passed. Neither testing nor source inspection proves correctness.
  [Studio limitations](overnight-studio.md) include unresolved bounded forms.
- Sharing uses two temporary bearer credentials and explicit loopback
  selection. Every authorized member can edit all shared rows. Revocation
  applies at the next request. The ordinary journal is a separate, unguarded
  local example. After an ambiguous write, refresh and compare. The store
  supports an explicit operation key for exact unchanged inserts. No form
  generates one, guarantees exactly-once adds or queues offline writes.
- HOPE 330. Flutter shares a renderer with separate pipe and loopback
  transports. Session-local paging handles keep reader cursors on the host.
  The APK uses a development tunnel. The separate Android executable
  exercises offline Python, Rust and SQLite. Integration, sandbox lifecycle,
  signed distribution and remote membership still need work.

## Installed evidence

The [guide](../examples/workshop/MORNING.md) pins both commits and the renderer. These
SHA-256 digests identify the development build used here.

| Item | Digest |
| --- | --- |
| Core wheel built from source distribution | `8accb7802196e236b7d8b647fdd72922ba812d7e82dbc48fedeff759e7a416a9` |
| Studio wheel | `436416973a8956f1dd02549a0936e4426fe4d90b6f694cb10bc3f4c255e4aaac` |
| Staged pair descriptor | `9aadcf1a5f8c170b3f6f1425773de1434f55c4a6c1e89bd4d71ac8f8d75d3148` |
| Flutter manifest | `9968c57e0db4113b7e6ec554e4b4e0ee653546abbce840a070552341ceac9cef` |

- Rust formatting, workspace Clippy with warnings denied and 588 Rust
  tests passed. Ruff formatting and lint passed on the Python package,
  tests, workshop, invariants, beta tools, browser tests and Flutter scripts.
- Installed CPython 3.12 suite with Qt offscreen passed 1,344 and skipped
  91. The parallel attempt terminated before reporting. The standalone
  rerun completed. Pinned Chromium passed 155 and skipped 11. All six
  workshop and multiwriter browser tests also passed on WebKit and Firefox.
  Skipped cases and other platform combinations remain unverified.
- Flutter passed 20 widget/client tests and 24 bridge tests. Linux
  accessibility automation checked the quote, validation, persistence,
  focus and closing during a pending read. Two earlier runs failed on
  shutdown with a pending read. Repeated runs and the installed rehearsal
  passed. The intermittent fault is still unexplained.
- Wheel check and candidate check passed, including protocol 27 mismatch
  refusal and rollback, the 83-file manual and inert Studio smoke tests.
  Separately rehearsed from the actual prior protocol 28 pair and Flutter
  bundle. Backed up and corrected an earlier board row, rolled back,
  read it and appended another, then upgraded again. IDs 1 and 2 retained
  revisions 2 and 1. A scratch edit survived. A second seed was refused.
- Activated the matching verified preview in the existing launcher. The
  previous pair remains selected for rollback. Checked the interactive
  guide, blank folder, totals, two-client trial, examples, Flutter journal
  and paired Studio edit again with the live installation. All exercises
  used disposable copies. No tests wrote fictional rows into owner projects.

To repeat, follow [contributing](../CONTRIBUTING.md) and the
[Flutter build guide](../flutter/BUILD.md). In an installed test environment
with the launcher in `$launcher`, run the following from the checkout.

```sh
python -IB -m unittest discover -s tests
python -IB -m unittest discover -s browser_tests
"$launcher" python -IB flutter/test_runtime.py
python -IB flutter/test_pair.py "$launcher"
python -IB flutter/test_journal.py --launcher "$launcher"
```
