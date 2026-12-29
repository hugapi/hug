# hug studio evidence

The [surface trial](../docs/unique-apps.md) adds loopback web editing of root layouts and tokens. Installed-wheel tests cover idle connections, keyboard review, undo, reopen, source preservation and stale writes. Nested keyed layouts and stale-key warnings are covered. Linux Flutter Studio also edits explicit surfaces through its private pipe.
Both editors support [keyed sibling order](../docs/unique-apps.md#component-order-in-studio) with an older-client fallback.
[Group editing](../docs/unique-apps.md#moving-components-between-groups)
adds new rows and columns, transfers keyed components and offers reviewed
repair after regeneration. Keep all style layers together. An older pair
can read its fallback but should not save into the grouped project.
Both editors support labels, hints and text control overrides on named forms from hug inspect --surface or explicit Python.
The shared session checks review tickets and stale files for both hosts.
The 733b78f0 Studio pair renders nullable controls in the inert preview.
The [installed trial](../docs/unique-apps.md#nullable-controls-and-installed-evidence) covers browser editing and the Flutter preview test.
The 876a16da history trial covered 13 session tests on each installed
Studio wheel. The standalone browser saved a style, Flutter reviewed and
undid it on an isolated Linux display, and a new browser process redid
it byte for byte. The regression suite includes interrupted SQLite journal
recovery, stale cursors and unavailable storage. A process interruption
between file replacement and history commit may detach old revisions.
The file is authoritative. Wait for the Saved confirmation before closing.
See [the history settings](../docs/unique-apps.md) for retention and opt-out.
See the [native rehearsal](../docs/unique-apps.md#native-studio-rehearsal)
for scope and commands. The Qt package offers the browser path only for
these documents.

Desktop editing requires the [Flutter Studio bundle](flutter/README.md). The base editor wheel supports explicit browser editing. Earlier Qt checkpoints are historical.

Layout review, save and undo now use the same project discovery rules as
the module picker. The Rust tests in `editor::adaptive::picker` and
`transaction::tests::layout_follows_discovery_and_rechecks_ignored_modules_before_save_and_undo`
cover restoration without imports, excluded files and changes to
`.hugignore` that invalidate an approval. Discovery failures omit configuration text and local paths. All 320 Studio Rust tests passed
on Linux with the locked dependencies.

[Private beta 1 trials](research/acceptance/private-beta.md) take priority before broader
production checks. The framework tracks shared acceptance in `PRIVATE_BETA.md`.

[26 December 2026 · Progressive complexity and invariants](research/acceptance/progression.md)
records the fix for an explicitly selected untyped greeting. Both studio
hosts and the Flutter preview accept raw text and show the unknown Python
type. Automatic project layout still requires static control evidence.
Known nonempty validation is visible in source facts. General invariant
coverage, impact review and stateful generation remain acceptance work.

The [Flutter editor](flutter/README.md) supports typed function creation,
inferred applications and authored pages on Linux and the web. See the
[visual acceptance ledger](VISUAL_AUTHORING.md) for tested revisions
and open work. No phone builds have been verified.

## Historical evidence

25 December 2026 · Development builds on Linux x86-64, CPython 3.12.
All [release gates](ROADMAP.md) remain open. Production qualification
follows the private beta trial.
See [hug revision ledger](INTEGRATION.md) for pairing. A successful
automation run is evidence for its specific inputs and environment.

| Scope | Implementation | Available evidence | Still needed |
| --- | --- | --- | --- |
| Adaptive application layout | Both hosts preview forms, group and hide tools, edit project, package and module preferences and review a selected module before launch. Large folders open in the source browser. | [Shipping and sum](research/acceptance/private-beta.md#shipping-and-sum) and [nested modules](research/acceptance/adaptive-roundtrip.md) on Linux. | Full scans before editing, accessibility, other platforms and owner feedback. |
| M0 · HOPE 300, 313 | [launcher](hug_studio/__main__.py), [service](src/main.rs), [packaging](tools/README.md) | [Offline install and removal](docs/runtime.md), static discovery and failure checks | Independent release and platform verification |
| M1 · HOPE 313 | [form projection](src/editor.rs), [inspector](static/editor.js), [storage](src/storage.rs) | [Shipping](tests/test_runtime.py) checks companion, denial, CLI, Python, HTTP, deletion, reopen and live submission. [Browser](tests/test_editor.py) checks keyboard, conflicts, drag, narrow screens, sample inputs and branding. | Additional manual accessibility, usability, crash and compatibility checks |
| M2 · HOPE 313 | [layout editing](src/layout.rs), [inspector](static/layout.js), [page protocol](src/pages.rs) | [Board](tests/test_layout_runtime.py) verifies exact Python bytes, guards, reopen, trusted behavior and conflict. Browser checks cover opt-in, selection, nesting, movement, undo, redo and review. | Keyboard placement across deep groups and shared content in more layouts |
| M3 · HOPE 313, 318 | [Board effects](docs/layout.md) shown from static metadata | Inspected success, clear and focus edges and verified the saved layout in a separate runtime. [Tool library](research/acceptance/README.md) exercises two desks, a stale slip and restart. | Verify more connections and complete the timed task |
| M4–M5 | [Acceptance work](research/acceptance/), [page representation](research/page-representation.md) | [Site appearance](static/site.js) and [page management](src/editor/management.rs) cover explicit navigation, shared styling, protected links and source review. [Shared sections](docs/components.md) support documented arguments and individual values. [Eight scripted applications](research/acceptance/README.md) cover creation and maintenance. | Broader shared actions, deeper role-sensitive review and synchronized workflows |
| M6 | [Benchmark protocols](BENCHMARKS.md), [trial kit](research/trials/README.md) | [Browser and startup checks](BENCHMARKS.md), [one sustained session and memory samples](benchmarks/session.md) and [scripted maintenance](research/layout-edits.md) | Owner walkthrough, repeated [two-hour sessions](benchmarks/retention.md), uncertainty and matched comparisons |
| M7 | [Artifact checker](tools/check_install.py), [draft checks](../.github/workflows/hug-studio.yml) | Local packaging and failure exercises | Compatible candidate, full platform matrix, audit, real upgrades and release decision |

## Desktop and browser

Protocol 26 selects the native editor by default. The browser remains
available with `--web` or a private URL via `--no-open`. All previously
recorded protocol 25 trials used explicit native selection or the earlier
browser default. On Linux, the protocol 25 development pair `4023de69`
(studio) and `906714e5` (hug) passed ten installed native Run cases,
including the exact sign-in prompt for a selected non-root route. The
earlier pair `7690abcd` and `c1c85f83` passed 316 checks with five skips
in the general suite.

The [native editor](docs/native.md) uses Qt Widgets and the shared Rust
project. Installed Linux checks cover draft history, label and heading edits,
new public pages, reversal, external edits and a round trip through the web
editor API. The next installed Linux build passed 45 checks including
typed function creation (`7d29a570:designer/tests/qt_function.py`), manual recovery (`7d29a570:designer/tests/qt_recovery.py`),
source location and refusal to remove a changed implementation. See
[Wayland accessibility](research/acceptance/assistive.md) for focus behavior
and the open express selection issue.

The protocol 24 Linux pair (studio wheel prefix `21e44f1d`, hug `e5aca13c`)
passed 86 checks across twelve installed suites. They include
insertion (`7d29a570:designer/tests/qt_insert.py`), form and table options (`7d29a570:designer/tests/qt_options.py`),
site settings (`7d29a570:designer/tests/qt_site.py`), pipe behavior and local execution.
The expanded round trip (`7d29a570:designer/tests/qt_roundtrip.py`) on that pair also checks
single-target refusal and exact restoration of a multi-page site's CRLF source.
The protocol 25 Linux pair (`2b79dab4` studio, `04df2dd4` hug) passed
117 checks in 16 installed suites, including explicit provider selection
for new and attached pages, shared wording, separate affected-page
previews and reversal. A review transmits only helper roots in scope
and placements on the proposed page. Its 16 MiB combined limit now
counts serialized layout descriptions alongside HTML.
A later protocol 25 pair (`26c5dd03` studio, `04df2dd4` hug) passed 141
checks across 19 installed suites. They include refreshing the project (`7d29a570:designer/tests/qt_chooser.py`),
repairing saved input references (`7d29a570:designer/tests/qt_repair.py`), two-page undo,
offscreen Qt pointer moves and a function repair projection that matches
the reopened settings. These checks do not measure physical pointer use.
The desktop development wheels `7690abcd` (studio) and `c1c85f83`
(hug, including an experimental Qt choice widget) passed 165 tests
in 21 suites on Linux. These include standalone form repair (`7d29a570:designer/tests/qt_presentation_repair.py`),
a narrow 18-input dialog, layer settings (`7d29a570:designer/tests/qt_layer_settings.py`)
and inert choices and filters (`7d29a570:designer/tests/qt_options.py`). The development
wheel differs from the committed core. Recheck the final pair.
The protocol 26 pair at `76d4be0b` used hug `d6255f74` and studio
`c3ba0815`. CPython 3.12 and 3.15 passed 336 installed checks in 52 suites
with 14 Qt-related skips in Qt-free environments. The studio source archive
was unpacked and built offline. The resulting wheel `29ac59de` passed
the install and uninstall rehearsal. The [25 to 26 rehearsal](tools/paired-upgrade.md#protocols-25-and-26)
tested five Python minors. These are same-version development wheels.

Studio `ce5254ea` (wheel `c37a5654`) added [native conflict comparison](docs/native.md#how-it-works).
With hug `d6255f74`, 318 general checks passed with seven skips
and 171 checks passed separately in 21 installed Qt and pipe suites.
The latter 171 also passed with hug `37ffa437` from the later protocol
26 build. The [shipping comparison](research/acceptance/native_shipping.md)
records the accessibility correction. See the [application index](research/acceptance/README.md#desktop-and-web-together)
for cross-interface checks. Each entry records its own build scope.
Native workflow coverage, platform evidence, accessibility and timing
remain open across the release gates.

## Creating applications

| Scope | Implementation and evidence | Remaining work |
| --- | --- | --- |
| M2–M3 · HOPE 313, 325 | [Palette](static/compose.js), [new page](src/editor/creation.rs) and [tests](research/acceptance/test_creation.py) cover a board with a writer, public columns, refresh on success, polling, focus and clear. A saved module works independently. | Broader reuse of behavior, more layout operations and human tasks |
| M4 · HOPE 325 | [Management](src/editor/management.rs) and [runtime checks](tests/test_manage_runtime.py) exercise attachment, copying, removal, route changes and table connections. | Reference checks beyond sibling Python files and editing computed layouts |
| M5 · HOPE 313 | [Editor launch](tests/test_jump_runtime.py), [trusted run](tests/test_run_runtime.py), [reviewed undo](src/editor/reversal.rs) and [optional history](tests/test_history_runtime.py) | Real editor integrations, recovery across operation types, remote filesystems and multi-platform evidence |

- [New function](docs/functions.md) uses the [typed generator](src/editor/signature.rs),
  [guarded write](src/editor/stub_save.rs) and [signature editor](static/signature.js).
  With hug `9a4aa648` and editor wheel
  `f5953583de3a5c0a5e97b706a0b71cc31a2a64922a7c51abb4f4d57d14d95496`,
  59 Rust tests and 70 installed checks passed. A separate run passed
  21 editor and four new-function tests on each of Chromium, Firefox
  and WebKit before Literal support. An externally implemented shipping
  function survived a refused undo and returned 12.5 for 10 in hug alone.
- [Protected pages](tests/test_actor_runtime.py) cover two accounts,
  access revocation, scoped readers, repeated placements, attachment,
  refresh changes and renaming. The inspector shows the provider's file
  and line and which controls receive the account. [Guarded captions](docs/guarded-display.md) use a provider-aware review. Access checks and dynamic code remain in Python.

## Protocol 17 development checks

On Linux with hug `a616f64d` and the editor through `0682a98a`, 238 installed
checks and 28 [scripted application cases](research/acceptance/README.md)
passed. The editor wheel SHA-256 was
`7f50a938f4c44c8f5986afeedf69abbf9d743262176d929cc037d22423898a7e`.
Protected forms stayed inert until a live request. A revoked submission
returned 403 without invoking the handler. Chromium, Firefox and WebKit
also passed a separate follow-up with nested input selection, four
keyboard moves across record boundaries, save and live submission.

Earlier builds covered [real Vim](research/acceptance/vim.md), an
[interrupted grouped save](research/acceptance/interruption.md) and
[paired canvas and Layers timings](benchmarks/browser.md#paired-drag-trials-on-25-december-2026).
The linked reports identify their own builds and limits.

## Reproduction log

- `cf09ae89` with hug `1be1b99c`. Eleven Chromium tests passed including
  the shipping and page tasks. The app title led the page at 320 and 375
  pixels. The editor also had no horizontal overflow at 850 and 1280.
  The board's staged bytes matched the literal replacement fixture.
- `635e67b2` with hug `a223d906`. Eleven Chromium tests including the
  optional axe checks, eight form integration cases, four page cases and
  four library cases passed. The same eleven browser cases passed on
  Firefox 162.0.1 and WebKit 27.2. Build identifiers are in [integration](INTEGRATION.md).
  This is a developer build. Use the remapping installer when evaluating
  a distributable artifact.

- [Field rename repair](docs/repair.md) with hug `a223d906` and local
  editor wheel SHA-256 `24e133024cf7d65f4e7ad1e82bd063dc0c65c53163e4e4aaa929ebc2d2a35fc8`.
  Thirty Rust tests and 33 installed checks passed, including twelve in
  Chromium and four [repair integration tests](tests/test_repair_runtime.py).
  Cold sessions and externally changed companions require manual repair.

- Editor wheel `0d27d0b691badb6b1bcb245be5ad4b131496786667f6c4e384ed46da9c295085`
  built from the hug `9a4aa648` checkout. The local suite ran 52 Rust
  tests and 65 installed tests including 21 Chromium tests. A repeat
  with hug wheel `86c5b15cd5013e9a70db998914db2fa907fe5d1de2e9f4d48ad7f920c365f2ab`
  passed the same 65 tests. A ninth management test subsequently passed
  in its own suite. The
  management dialog had no automated axe findings or horizontal overflow
  at 1440, 375 and 320 CSS pixels in a separate Chromium check. A duplicate
  followed by reviewed undo restored the board byte for byte.

For future runs record the two commits or exact artifact digests, machine,
browser and interpreter, command, skips and failures. Keep logs free of
private session links and source. See [open work](BACKLOG.md).

## Guarded authoring check

At hug `3e292eb2` the Linux pair below passed 63 Rust tests and 84
installed checks, including Chromium and the scoped reader scenario.
These checks used CPython 3.12, `cargo test --locked` and
`python -IB -m unittest discover -s tests -v` with a separate hug-only
interpreter and an axe script. Static checks passed. This was a
development build and does not establish platform or release readiness.

| Wheel | SHA-256 |
| --- | --- |
| hug | `bf97b26ed3b7075e9118d12db96b9022455026ac6e2154fc41820f38401b2fe5` |
| hug studio | `30c3e01b61a92e6357cb641234aaad9e761ad75851a7e99470ea17669f29661e` |

## Reopening and revising applications

With hug `957a232e` and the Linux pair below, 66 Rust tests passed. The
installed run initially timed out locating a select by its label. The
test now locates the named combobox. On the same wheels, all 98 installed
checks then passed, including Chromium. [Selection](docs/proposals.md),
[component insertion](tests/test_insert_runtime.py) and
[the browser exercises](tests/test_editor.py) cover an explicit identity
provider, two linked controls, an expired review, suggestions from shared
storage and an input renamed outside the editor. The automatic checks do
not measure human understanding or certify deployment readiness.

| Wheel | SHA-256 |
| --- | --- |
| hug | `7a4e32822d20081fec2ecdd7645c5cab2ad9f7bfc5a3104d1f06b94cc6d5ec02` |
| hug studio | `da189d615682353fb0c5d9e1338b7d189485a8e66991b57355278ce6c68546b6` |

## Website workspace

Use `hug design . --site` with the matching installed core and Studio
wheels. The browser tests in ../browser_tests/test_static_sites.py cover
literal components, a handwritten template, preserved source, stale
saves, reopen, inert preview and deliberate export. This command opens
a separate local browser workspace. With the Flutter wheel, add `--native`
for the same site operations over private desktop pipes. The widget test
in flutter/test/publication_test.dart checks trust reset and stale feedback.
Run `/usr/bin/python3 -IB designer/flutter/rehearse_publication_native.py "$(command -v hug)"`
from the repository root with a home-backed TMPDIR and an installed
Flutter Studio wheel. It starts a private compositor and accessibility bus.
The existing scoped CSS preview remains a distinct operation.

## Shared site appearance and author-owned apps

At hug `c4e77a8c`, 76 Rust tests and 119 installed tests passed on
Linux x86-64 with CPython 3.12.16. Three focused browser checks ran in
each of Chromium, Firefox and WebKit. These covered the site workflow,
guarded edits and removal, and copying a group with its reader after
removing the original reader. The original two-reader case exposed a
hug limitation, tracked separately for the next pair.

The [site exercise](tests/test_editor.py) rejects a light accent,
reviews and saves blue accents with serif headings, adds explicitly
ordered local links, tests undo and redo, edits text on the styled page
and follows the live navigation at 320 pixels. Separate screenshots
checked a journal with and without navigation. The app begins with its
own content. The editor's appearance dialog had no automated axe
findings in the desktop Chromium exercise. Screen reader evaluation
and owner feedback remain open.

| Wheel | SHA-256 |
| --- | --- |
| hug | `e243e0674725cfec66252c96596ddb634bed11d994efbf17fa56c940c889c6d5` |
| hug studio | `8c1e876009b87441630cdb9afa37679110243079f670994366d172ea8d980efc` |

## Repeated rows and linked moves

hug `e90cdcf6` and the optional editor built from the same checkout
passed 80 Rust tests, strict Clippy and 135 installed tests on Linux
x86-64 with CPython 3.12. The six additional site and movement cases
were included on the paired rerun. Three browser exercises passed
on Chromium, Firefox and WebKit. They cover copying a row with a
writer and reader, moving a writer in a saved page and changing a
two-page site's appearance. The [portable portfolio](docs/site.md)
and [private notebook](docs/move.md) use fictional data and local
accounts. The selected placement keeps its success event across a move.
The [disk watcher](docs/watch.md) now checks immediately on focus and
backs off between unchanged reads.

| Wheel | SHA-256 |
| --- | --- |
| hug | `865c50992d0fa888a24411e61306c0c3ec1902445d82d1d1ddfe2888a91b783f` |
| hug studio | `8bc83f2ad4854edc0eac41baf7b59b29c70556f10cbf7516d3942f1ddb150766` |

## Repeated controls and sample states

The hug `8a729bb7` pair passed 84 Rust tests and 144 installed tests
on Linux x86-64 with CPython 3.12.16. Three targeted tests also passed
in each of Chromium, Firefox and WebKit. The first development pass
failed a fixture assertion because the test had omitted its import
marker. The corrected test verifies unchanged source and absence of
that marker. A screenshot showed a second table heading from the inert
preview. The preview now hides that placeholder and the browser test
asserts it stays hidden. Chromium at 320, 375 and 1500 CSS pixels showed
no page overflow or automated axe findings on the sample rows screen.

The [notebook exercise](docs/repeat.md) tests independent placement keys
and links. [Temporary examples](docs/examples.md) cover field errors,
loading, failures, denied access, empty results, long content and paging.
They do not establish actual runtime or screen reader behavior.

| Wheel | SHA-256 |
| --- | --- |
| hug | `0729b5edc6a47d522826e0997459218c8b49ebd8319e1e3fa065cc7377078d21` |
| hug studio | `e9ed114fbdbe433f2813dbcbf3b339650b61d9e8833639c5a4561550d4f5b9fe` |

## Shared content and menu repair

hug `d01b0a80` and the editor pair below passed 96 Rust tests, strict
Clippy and 152 installed checks on Linux x86-64, CPython 3.12.16. The
first installed pass exposed an ambiguous browser selector, a changed
provider warning and two outdated assumptions about pages containing
helpers. The rerun includes the corrected tests and three additional
[portfolio cases](docs/site.md). [Shared text](docs/sections.md) and
menu repair also passed on Chromium, Firefox and WebKit. In Chromium
the inspector, edit dialog and multi-page review showed no automated
axe findings. A separate hug-only worker with JavaScript disabled
served the updated hours on both routes, each with its own browser
title and no masthead.

The earlier hosted run on `a2a2e1e0` passed Linux. Windows stopped at an
LF-only expected value in the CRLF board test. macOS rejected the
temporary path alias in a direct native launcher fixture. The revised
local tests cover both newline forms and canonical paths. Hosted checks
remain necessary.

| Wheel | SHA-256 |
| --- | --- |
| hug | `f3c657628dc3b017903d16494614fe9654616f30af82b334c2996006b4a4fad6` |
| hug studio | `320bf79e2d0df9e167f5a3bd99811683f1b537c7d5168f8423e88fa388490943` |

## Function and page creation, spreadsheet input and result wrapping

On Linux x86-64, CPython 3.12.16, hug `ebbfefe2` with the editor below
passed 102 Rust tests, strict Clippy and 154 installed tests. The
[print studio](research/acceptance/paired.md) adds five acceptance cases.
The first paired browser test exposed a missing editor action after redo.
The fixed implementation and the seven signature checks passed on
Chromium, Firefox and WebKit. Two additional
[spreadsheet checks](tests/test_editor.py) passed separately on each
engine. These include reset, comments and removing only an incompatible
row setting after a Python type change.

The [function tutorial](docs/functions.md) and [text tutorial](docs/text.md)
cover the new controls. In Chromium, automated axe checks of the input
and result settings at 1440 CSS pixels and the narrow canvas at 375
reported no violations. The spreadsheet preview used synthetic choices
and displayed the first delimiter until the user selected another.
The app default comes from Python. The heading used inferred title
case even for acronyms. Both issues are with the hug team.

| Wheel | SHA-256 |
| --- | --- |
| hug | `165aa9c19796c5dc0573aa0113091e0a8d2e21ac946b7efa6eb82146fef524b9` |
| hug studio | `f6630cb0aaa6714b8896d43981ca54f18f7a0c43e758d414a0e73786e468d367` |

## Repair input references on multiple pages

On hug `ebbfefe2` and Linux x86-64, hug studio wheel SHA-256
`39785e9b547076c3fb1793cf7301385a06bf56c6a6487126b37f9b4981ac1746`
passed 105 Rust tests, Clippy, 164 installed tests, and separate single
and multi-file browser cases in Chromium, Firefox and WebKit. The
[repair guide](docs/page-repair.md) describes the limited scope of the
previously inspected sources. Using two pages named home exposed the
need for filenames in the preview selector. An early check started
against the previous wheel and found no repair entries. The new pair
showed both choices, preserved them on returning from review and
restored the exact LF and CRLF page files on undo. The Python rename
stayed in place. Chromium axe checks found no violations in the choice
dialog and in desktop and 320 CSS pixel review dialogs.

## Local display changes beside shared content

The [section exercise](docs/sections.md) now includes editing a local
heading while keeping the notice on both pages. The guarded API case
verifies unchanged controls, denies edits inside the shared call and
rejects a save after a provider change. The [text exercise](docs/text.md)
uses a custom heading, browser title and guidance. The shipping check
submits the saved form with JavaScript disabled and checks that markup
in the guidance stays plain text. The CSV preview now shows the declared
tab choice without changing the menu.

On Linux x86-64 with CPython 3.12.16 and hug `7e9ca7d8`, 105 Rust tests
and 166 installed checks passed. The initial installed run was interrupted
by a host restart. The numbers refer to the fresh run after rebuilding
the hug wheel. The shared and local heading workflow and shipping title
passed in Chromium, Firefox and WebKit. The local heading, shared selection
and diff in Chromium had no automated axe findings.

The hosted run for `25ac88ae` passed Linux and macOS. Windows passed the
native tests and installed both wheels before a Python subprocess rejected
a path object in its environment. The direct installer suite passed five
checks locally after the fix. Repeat on Windows before claiming support.

| Wheel | SHA-256 |
| --- | --- |
| hug | `bfc8e90cfcabdaedfade5b50f4103127acfb9288e2a2ec190633c2d6da900462` |
| hug studio | `501ccf51fa17522d7720369c1fec01968c1ffae2df3903989fb0563942c74e7b` |

### Reuse, saved behavior and interrupted writes

- [Desk notice](docs/components.md) exercises searchable Python sections,
  placement by keyboard or pointer and separate changes to local inputs
  and shared literals. The installed [site cases](tests/test_site_runtime.py)
  cover guarded insertion, a same-length local change, a second page,
  missing and unknown inputs, private notes and single-page scope.
  The browser exercise passed in Chromium, Firefox and WebKit on
  `8fea26e4`. A separate Chromium drag, inspector, 320 px modal and
  review check had no automated axe findings.
- [Table settings](docs/table.md) and [form success](docs/layout.md#reset-a-shared-kiosk-after-each-post)
  passed their browser cases in all three engines with hug `fbf18fb8`
  and editor `d095dfb1` (wheel SHA-256 prefix). The kiosk fixture verifies
  failure, correction, refresh, cleared inputs, focus and undo. The
  [protected case](tests/test_actor_runtime.py) exercises two placements,
  provider drift and private fields. The nested record focus restriction
  at `038cb4dc` still needs integration.
- [Recovery](tests/test_recovery_runtime.py) covers interrupted single
  file saves. Reopen and rescan show names without reading staged bytes.
  A disappearing selection invalidates its pending Run approval.
- [Scale](benchmarks/scale.md) records the 200 and 1,000 field comparison,
  contention and repeated timings. [Long session](benchmarks/retention.md)
  results are pending. The [maintenance study](research/acceptance/board-maintenance.md)
  checks ten edits and renamed fields. These are scripted exercises.
- The [hosted editor jobs](https://github.com/hugapi/hug/actions/runs/51819064901)
  at `d2bc2a3c` passed Linux and Windows. The macOS job was canceled
  before assignment. Two separate hug jobs failed on this older pair.
  Repeat on a common candidate before relying on platform support.

The combined Linux build at `5c642763` passed 118 Rust tests and
195 installed checks including the table cases added at `3f8a8efd`.
CPython 3.12.16, Linux x86-64, Chromium for installed browser tests.

| Wheel | SHA-256 |
| --- | --- |
| hug `fbf18fb8` | `6fe06a48b042f36b79c3a204a20395ca1359636a08c9ca96a44a38d6b26f692d` |
| hug studio | `69163206dbdde8bdb66ac946870fcb605417391f4d20cb2e5e9ba63390d758ea` |

## Lowercase name, keyboard and application checks

- The [component exercises](docs/components.md) and paired saved clipboard
  ran on hug `9716e626`. The Linux pair passed 121 Rust and 201 installed
  tests. The later [behavior review](docs/checks.md) passed targeted checks
  in Chromium, Firefox and WebKit. See [native editor trials](docs/jump.md)
  and [upgrade limitations](tools/README.md).
- The [three-path board comparison](research/trials/equivalent.md) records
  18 scripted assembly runs and 18 maintenance runs. The times include
  verification. Human implementation time remains unknown.
- The lowercase editor build on hug `b069a986` passed 125 Rust and 208
  installed checks on Linux x86-64 with CPython 3.12.16. These include the
  editor header and tab, an unbranded live app and preview, activation of
  the 100th section from a keyboard, new editor settings, private history
  and recovery. This build predates the lowercase CLI diagnostic. Desktop
  handoff used test executables. The Chromium accessibility scan reported
  zero violations at 320 and 1440 pixels for the shipping form.

| Wheel | SHA-256 |
| --- | --- |
| hug `b069a986` | `4ec6ed7ea6085e46ec0b6ac9e0caec8e239aad673143ffc5922feb8ff63890b0` |
| hug studio | `701dce119ad5516eb4e13c0ed360838fcde9fb1f84b330586b469c3906b00427` |

## Protocol 16 and the paired CLI

On Linux x86-64, CPython 3.12.16, the pair below passed 125 native editor
tests and 215 installed checks including Chromium. Rust formatting and
Clippy, Ruff, Prettier and ESLint passed. The [visitor filters](docs/filters.md)
checks cover keyboard creation, attaching and updating a page, explicit
removal, changed providers, paired links, undo and redo. A saved receipt
created with the earlier environment setting could be reopened using the
new setting, undone and restored byte for byte. A clean installation of
hug alone gave the lowercase optional-editor message.

The [PNG trials](research/acceptance/png-picker.md) include a separate
three-engine run on the preceding editor build. After the file picker
mapping was added, two repair tests detected a missing field list during
recovery. The final build below skips that optional lookup when no list
exists. Both repairs and the file input retest passed before the full
suite. A large section test now waits for the selected page before
typing a layer query.

| Wheel | SHA-256 |
| --- | --- |
| hug `659740ae` | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` |
| hug studio | `05d7d7ec5b9cefb4e80a594f2a1ae925ae668aa9c5d9ba9e5c23c742d3582aad` |

## Help for reusable sections and local wording

With hug authoring at `6365b91f` and the installed runtime at `659740ae`,
the [library desk](docs/components.md) exercise adds documented inputs to
the chooser and the [print studio](tests/test_site_runtime.py) exercise
changes one shared literal to a required keyword argument. A restricted
selection, an invalid name, confirmation through another page and an
edited identity provider all blocked the change. The original wording,
guarded page and two public pages survived save, undo and redo.

On Linux x86-64, 125 Rust and 217 installed tests passed with editor wheel
`2908394500029c26374d144ff90399baa9942ed40d6c9d9d6375be743c76f158`.
After shortening the notice and accounting for the sticky actions,
`f09fb5460a18f045b79bef2ff007c548b0fc6a9297562321c3b953932ce99754`
passed three targeted cases in each of Chromium, Firefox and WebKit.
The 320-pixel test checks the full explanatory text remains visible.
Automated axe checks of that dialog passed in Chromium at widths of
320 and 1440. No real assistive technology was tested.

The [guarded issue desk](research/acceptance/issue-desk.md) covers
building both pages in the editor and recovering from a stale revision.
The [earlier draft checks](https://github.com/hugapi/hug/actions/runs/51824828234)
at `18f360ee` passed on Linux and Windows. No macOS runner was assigned.
Separate Intel and arm64 jobs now track both architectures.

## Lowercase branding, guide and undo review

The [paired offline checks](docs/runtime.md#lowercase-name-and-paired-installation)
cover hug `2a055d8f` with the caption update. After the [history](docs/history.md)
and [guide](README.md) changes through `194cd389`, 125 Rust and 224 installed
checks passed on Linux x86-64 with CPython 3.12.16, Chromium and editor wheel
`fbc2132bfd857942c2f638e03d56177505a17bfa29a4e3bdbfad2dbceb3040ad`.
Firefox and WebKit each passed three targeted cases for branding, the
offline guide and board creation with palette undo and file removal.
The guide checks used axe at 320 and 1440 pixels and verified keyboard
focus returned to its button with the draft intact. The [large project
checks](benchmarks/rescan.md) used an earlier wheel.

Page creation history now checks direct imports in neighboring Python
modules again when confirming a removal. Redo shows an inert preview and
the current planner notes. The [history limits](docs/history.md) include
callers outside the folder, dynamic imports and races with independent
writers. No human usability or assistive technology result is implied.

## Direct canvas moves and launcher compatibility

The [canvas](docs/layout.md#move-a-layer-on-the-canvas) and Layers use
the same placement rules. The [browser tests](tests/test_editor.py)
reordered two fields at half zoom, canceled with Escape, used keyboard
undo, moved a heading into a group, undid the saved change byte for
byte and refused a stale move after a hand edit. The five targeted cases
including palette insertion passed in Chromium, Firefox and WebKit with
editor `8a98a8d4` and hug `bbd1b247`. The installed suite passed 228
checks on Linux. Touch gestures and real assistive technology remain
unverified.

After adding the [launcher check](INTEGRATION.md#launcher-compatibility),
editor `6121c27b` and hug `f5100fe6` passed 125 Rust tests and 229
installed checks with Chromium on Linux x86-64, CPython 3.12.16.
The [offline verification](tools/README.md) passed 137 checks on each
of CPython 3.12.16 and 3.15.2. This includes refusing wrong and missing
tags without a session URL. Both removals left hug installed.

| Distribution | SHA-256 of the Linux wheel |
| --- | --- |
| hug | `d828daefcdd76eeecc449010d6df757f40aed70bb32a2ac319c9e0bfd5fddd24` |
| hug-studio | `b668976b35246103a7b51dafd174bc7ef392d099d02f407690425ba3f7397f0e` |

On the same pair the first [application run](research/acceptance/README.md)
stopped at the PNG example. Its worker lacked the optional script checker
and image library. Repeating in a fresh hug-only worker with packaging
26.4 and Pillow 13.0.0 passed all 23 checks across the eight applications
and five more [utility checks](research/acceptance/test_utilities.py).
These were automated runs on disposable local projects.

## Parameterized paths and moving draft layers

The Linux pair built against hug `0898ef1b` (protocol 19) passed 142
installed checks each in clean CPython 3.12 and 3.15 environments.
125 native tests passed. [Parameterized route checks](tests/test_manage_runtime.py)
refused nine matching addresses across move, duplicate and attach. The
non-overlapping parent path passed review. Chromium, Firefox and WebKit
showed a read-only route with no preview or launch, saved nested input
order and exercised [draft moves](docs/cut.md) including rejected paste,
retry and undo. These were automated runs.

- hug wheel SHA-256 `ef14ea6f1b58ffbf4db4944a9ac1740be115bc41fa503e2454482e770c974b64`
- hug studio wheel SHA-256 `860d9eafe06128b9e72580b8731b9c77407607ad8a0bd5430e6f8f8c8d620ed8`

## Bound resources and selection feedback

At hug `5efa9dfe`, both CPython 3.12.16 and 3.15.2 passed 143 installed
checks on Linux. The full installed suite passed 248 checks on Python 3.12. The paired editor includes the [canvas links](docs/checks.md)
and [recovery guide](docs/transaction.md). Static tests confirm that
private keyword values supplied by Python partials stay out of the
page projection and rejected review. Native tests passed 125 checks.
The local wheel digests follow.

- hug `ba1efd76966a074c1a62084220049939435d2425fd771924e1471242bd364179`
- hug studio `89c61eb0e78b9357dd7ba50142337d3977c4bfa54d647c67756094540502ceaa`

## Page links and offline practice

With hug `3b955b80` the protocol 21 Linux run passed 260 installed
checks including keyboard navigation and source scope. In each of
Chromium, Firefox and WebKit, a link added to an existing page stayed
inert through review and reopen. The live destination denied access
with HTTP 403. A new page in the same module could link back to home.
See [links](docs/links.md) and the [focus report](research/acceptance/accessibility.md).

For the [offline walkthrough](tools/README.md#pack-a-local-walkthrough)
the protocol 22 wheel pair at hug `50bbe65e` passed 145 isolated checks
on each of CPython 3.12 and 3.15. On Linux x86-64 the extracted ZIP
installed with no index, passed pip check and opened the empty project,
shipping and the board without an interpreter override. CLI results for
weight 10 were 12.5 and 45.0. The archive SHA-256 was
`398d82cdec3209c70bcab90334e76c33da4e3197c61e53a51e21543c50d3a9b5`.
No observation from the owner is implied.

## Shared tables and local images

On Linux x86-64 with hug `7fd1c2fa`, protocol 22, 125 Rust tests
and 273 installed checks passed. [Table scope](tests/test_table_section_scope_runtime.py)
rejects an actor-only reader on a public page, malformed operations,
unselected helpers, key collisions and a changed dependency.
[Browser checks](tests/test_table_section_browser.py) followed the reading
order report back to the shared layer, changed a single title and exercised
the saved module with two accounts, denial and revocation. [Images](tests/test_images.py)
kept review inert, showed the public mount warning and checked live
access separately from page access. The nine image and table browser
suite cases passed on Chromium, Firefox and WebKit, including two image
API checks per run. The approval checkbox was fully visible in the
1280 × 720 review. Reader implementation and shared action edits remain
in Python. No manual assistive technology result is implied.

The earlier walkthrough pair at `50bbe65e` also passed the 28 scripted
[application cases](research/acceptance/README.md). The two-hour
[retention report](benchmarks/retention.md) used a separate earlier
pair. Repeat it on a release candidate.

## Explicit refusal and uncertain results

Protocol 23 at `33103e71` passed 273 installed checks on CPython 3.12
and 149 isolated checks each on CPython 3.12 and 3.15. The
[upgrade exercise](tools/paired-upgrade.md#protocols-22-and-23) rejected
24 incompatible launches across four interpreters. [Board trials](research/acceptance/board-watch.md#refusal-before-writing)
kept the draft on a pre-write refusal. [Synthetic examples](docs/examples.md)
distinguish that refusal from an uncertain outcome. The preview adds no
automatic retry. A separate browser check exercised synthetic rows in
a shared table. These are Linux development builds.

## Print studio walkthrough

The [two-page example](examples/studio/app.py) uses the same workshop
reader and visitor notice on two navigable pages. With hug `d6070996`,
the [walkthrough test](tests/test_studio.py) edited each page through
the extracted kit, checked the exact files after both edits and tested
the saved app on a separate hug-only worker. At 320 pixels, the Screen
filter returned just Botanical posters. Chromium, Firefox and WebKit
passed on Linux x86-64, CPython 3.12. The private ZIP's SHA-256 was
`70dbb49783e74ce58dc9008b09a38ec06a7c1587f32b617b02b58bd2f99b6cab`.
The site is public, locally served and uses fictional entries.

## Renamed walkthrough and form sections

At hug `743e187a` and hug studio `4b7fd9b5`, the optional extra installed
offline into a fresh environment and replaced the previous development
package after its removal. The Linux CPython 3.12 run passed 278 checks,
with 153 isolated install checks on each of 3.12 and 3.15. The extracted
[walkthrough](tools/README.md#pack-a-local-walkthrough) passed the studio
exercise in Chromium, Firefox and WebKit. ZIP SHA-256
`e242b3a22b64368e1233b583823486aab780e83bb86be7efc93de5701055caf6`.
The same wheels passed 30 [application checks](research/acceptance/README.md)
after the board exercise waited for draft creation to become available.
These are development builds. The owner walkthrough and release decision
remain open.

A subsequent local build adds [shared form repair](docs/components.md#repair-a-shared-writer-after-an-input-rename).
The [installed checks](tests/test_form_section_runtime.py) verified
restricted launches, changed provider rejection, exact source and undo.
[Keyboard and live behavior](tests/test_shared_action.py) passed on all
three engines, including clearing and focusing one input after submission.

## Protocol 23 save and migration checks

At `e5265e00` on Linux x86-64, the checkout wheel passed 284 installed
checks and 30 scripted application checks under CPython 3.12.16.
The extracted walkthrough passed both studio exercises in Chromium,
Firefox and WebKit. ZIP SHA-256
`32bebe825ccdb1b3baaa35ad83a7369fef61e282e10017456337ce167d3eec00`.
See the [source build](tools/source.md#protocol-23-source-rehearsal)
and [four-interpreter rename and rollback](tools/paired-upgrade.md#replacing-hug-designer-with-hug-studio)
for the distinct wheel hashes. [Grouped save checks](docs/transaction.md)
cover new import conflicts under lock. Undo warns before restoring a
stale input after a shared writer repair.

The Linux development pair `a8a0933b` and `37ffa437` passed 202 installed
checks across 23 suites, including placement review, cancel, copy and
stale-source refusal, responsive panes, connection navigation, insertion
and comparison. Qt ran offscreen. The Rust suite passed 130 tests. This
sample preceded the adjustment to cancel a simultaneous pointer drag on
Escape. It does not establish physical keyboard or screen reader behavior.

In the subsequent Linux development pair `b447343e` and `37ffa437`,
209 installed checks passed, including five sample output cases, narrow
palette scrolling and canceling an interrupt with a dirty draft. Three
additional Unix process-group interrupts against the installed CLI each
exited cleanly without a traceback or project changes on a clean form.
Both hosted macOS jobs for `76d4be0b` failed on Return in the project
chooser. Explicit Return handling passed a local regression with the tree
activation signal disconnected. Hosted verification remains necessary.

The Linux pair built with studio at `f650391b` and the desktop43 core
wheel (SHA-256 prefixes `3eb31770` and `f3e4405b`) passed 220 installed
checks in 25 suites. The chooser regression exercised Return and keypad
Enter without tree activation. Native section extraction covered review,
stale files and undo. All 130 studio Rust tests, Clippy, formatting,
Ruff and JavaScript lint passed. The separate two-hour protocol 26
[desktop](benchmarks/qt_retention.md) and [web](benchmarks/retention.md)
runs used earlier wheels. The desktop idle control was interrupted.

## Python handoff and refreshed choices

Linux x86-64 with studio `b70e2a5e` and hug `af06f3cd` used wheels with
SHA-256 prefixes `5e297b98` and `5236e857`. The installed CPython 3.12
suite ran 339 tests, skipping seven Qt checks. CPython 3.15.2 with
PySide6 6.11.2 offscreen passed 208 Qt tests in one process and all 12
native run tests. Three isolated terminal interrupts exited cleanly on
an unchanged form with a top-level import tripwire.

[Form preview](docs/function-preview-native.md) projects typed controls
before either new module exists. [Source navigation](docs/jump.md)
points at the exact generated placeholder, then the definition after an
implementation edit. Refreshing available functions before insertion
keeps the saved page (`7d29a570:designer/tests/qt_insert.py`) and selected layer intact.
Seven focused [browser checks](tests/test_editor.py) passed in each of
Chromium, Firefox and WebKit. They covered keyboard filter creation,
renamed filters and success fields, missing functions, new inputs,
cancelling refresh and inserting an externally edited sibling.

[Reproducibility](tools/source.md#protocol-26-double-build-on-linux-x86-64)
and [upgrade checks](tools/paired-upgrade.md#recorded-installation)
identify their separate artifacts. The earlier hosted studio run
[on 8fe970cd](https://github.com/hugapi/hug/actions/runs/51881133093)
passed Windows and Ubuntu after the checkout line-ending fix.
Intel macOS previously failed keyboard access to Save in insertion
review. The explicit tab order needs hosted verification, as does the
new source archive build path. These results contain no owner trial.

## Native board authoring and repair

The [native board rehearsal](research/acceptance/board-maintenance.md#native-creation-ten-edits-and-two-repairs)
now covers creation from the tutorial functions, all ten maintenance
cards, persistent posts through edits and two repairs. The source-archive
build from `cc72f1a9` passed offline install, reinstall and removal and
the full rehearsal on Linux. The [native board](research/acceptance/native_board.md)
also passed the 30-second update check with a second Firefox reader.

On the protocol 26 development pair (studio `dedf2aaf`, hug `d39a624f`,
wheel SHA-256 prefixes), 216 Qt cases and 12 native run checks passed,
along with 15 native and 33 browser application checks. The matched
browser build also preserved invalid numeric drafts in Chromium,
Firefox and WebKit. The repository checks ran 131 Rust tests and
342 Python tests with seven skips. Hosted platform verification is
separate. No human trial or public release is recorded here.

A follow-up native preview check caught a Boolean selection using its
display label instead of the stored value. With studio wheel `ef66f6db`,
the required and nullable Boolean samples select No and a literal
`"false"` retains its spelling. The 216 Qt checks and 12 native runtime
checks passed. After waiting for each modal to own focus, the keyboard
tutorial completed 100 consecutive times in the regular Linux offscreen
layout and 100 with the Qt macOS button order. This does not establish
behavior on a macOS host.

### Linux verification of studio 28305aec with hug 70157f9e

The [wheel pair](INTEGRATION.md#control-values-and-displayed-labels) passed
217 Qt tests, 12 managed native run tests, 15 paired acceptance cases
and 33 browser app checks. The [board exercise](research/acceptance/board-maintenance.md)
passed all ten changes and both repairs. The local suite also passed 131
Rust tests and ran 342 Python cases with seven skips. Separate follow-up
checks covered required Boolean choices in Qt and all three web engines.
The keyboard fix for reaching Save passed simulated Mac button ordering
on Linux. A real macOS result is still needed.

### First-class examples and existing libraries

[Protocol 28 evidence](INTEGRATION.md#library-browsing-and-selected-assertions-protocol-28)
covers named examples from three origins, typed companion editing and
one-use Python tests in both editors. A changed rate fails the original
assertion. Review and undo check source and companion revisions. The
[follow-up build](INTEGRATION.md#library-forms-and-example-repair-protocol-28)
adds desktop capture of selected sample inputs and reviewed input renames.
[Selected adapter checks](INTEGRATION.md#one-reviewed-interface-check-protocol-28)
exercise explicit Python, CLI, HTTP, native and browser choices.
Composed example states still need acceptance.

The [library view](docs/libraries.md) searches modules without executing
Python. Both hosts show source and stub evidence, launch selected scalar
forms after approval, and support keyboard and drag placement of source
functions. Installed checks cover new and guarded pages, review, stale
save, undo, redo, and reopening a nested package binding. The latest
[Linux archive](INTEGRATION.md#observed-results-and-relocated-bindings-protocol-28)
also covers [trusted inspection](docs/libraries.md#inspect-a-compiled-function),
relocated bindings and opt-in observed results. Hosted verification of
this pair and the owner walkthrough remain open.

## Installed extension panels

Native Studio opens a read-only extension browser with F8. A panel references
a documentation hook on the same wheel target. The dialog displays literal
documentation and the associated capabilities as plain text. It does not run
a renderer supplied by a wheel or load a project. The offscreen
`qt_desktop.py -k extension_panel` case checks keyboard activation, Escape,
literal markup, removal on reopen and the untouched source. The [browser tests](tests/test_extension_panels.py)
cover the same keyboard path, missing and disabled packages, authorization,
plain text, narrow layout and malformed metadata. A browser session uses
a launch snapshot. Restart the editor to refresh it. The separate Flutter Studio project editor
uses F8 on the main toolbar after leaving the canvas. Its [widget test](flutter/test/panels_test.dart)
checks failure recovery and keyboard traversal. The [web host](flutter/test_web_host.py)
checks authority and library isolation. The [paired session test](flutter/test_page_host.py)
rejects arguments on both transports. Run the [installed check](flutter/rehearse_panels.py)
with the absolute path to the Flutter Studio environment's hug executable.
Use `--desktop` with the Linux AT-SPI interpreter for a private KWin session
and `--empty` in a disposable environment after removing the only panel provider.

Run `python -IB designer/tests/task_interfaces.py /path/to/unpacked/examples`
from Hug with Studio, Tasks, Flutter, MCP and Playwright Chromium installed.
The driver copies the task example from the source archive and authorizes
the resume case separately for Python, CLI, HTTP, native, browser, terminal,
Flutter, Flutter web and MCP. It checks verdicts, consent reset and
unchanged files. Native and Flutter exercise a session. Flutter web uses
a loopback session. These adapter checks do not establish widget rendering.
