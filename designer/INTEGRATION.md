# hug studio and hug

Desktop editing requires the [Flutter Studio bundle](flutter/README.md). The base editor wheel supports explicit browser editing. Earlier Qt checkpoints are historical.

[hug 3 schedule](../ROADMAP.md) · [Pinned proposals](https://github.com/hugapi/HOPE/tree/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all) · [Evidence](IMPLEMENTATION_STATUS.md)

## hug 3 artwork in studio

The 26 December 2026 Linux beta pairs core `9ab7782c` with studio wheel
`c04b15d5` and Flutter bundle `351a5bc98dc4d7b6`. Studio packages the
original transparent koala and blue icon in `hug_studio/` so a wheel can
render from any working directory. Both browser hosts serve their own
local PNGs. The editor wordmark carries “embrace simplicity.” on hover.
Keep the icons and wordmark outside app previews and generated projects.

In isolated KWin/XWayland sessions the actual window icon property
reported 512 × 512 for Qt. The initial full-size GTK icon left the property
absent. Loading it at 128 × 128 at runtime produced the expected window
property for Flutter. The packaged source remains 512 × 512. Desktop
shell integration on other platforms was not tested.

The installed editor and library checks passed in Chromium, Firefox
and WebKit, plus 27 Qt editor tests, 18 Qt library tests and 15 session
tests. The 12 Flutter widget tests passed. The installed Chromium
Flutter rehearsal fetched both PNGs, edited a label and ran the app
separately. Run `flutter/rehearse.py` in the foreground so the child
server receives the interrupt used to close the session.

## Shared Flutter preview

Linux x86-64, protocol 28. The first private launcher paired
`2ee3b782` and `ec223895`. The optional Flutter bundle uses studio
`03b24ffb`, hug controls and pipe `3a354103`, and the framework's separate
trusted app host. The studio build generated Linux and web runners outside
the application. No stable wheel or user project is rewritten for the preview.

| Frozen studio component | SHA-256 |
| --- | --- |
| Shared controls.dart | `ea74009b15fe058b1246fbb330d95bce550355328a7c0afe173f6f2a34edd5f1` |
| Linux libapp.so | `4f2504c8d3d798483ac47571cc54b74d96719042a7ba7ac6dd7df1427cc6bba0` |
| Web main.dart.js | `0f5cec47a5911caa1195b0032bb6b96eb36be988131956089a93048a56838a8a` |

Flutter 3.50.1 and Dart 3.14.0. Analysis, 11 widget tests and nine Python
transport tests passed. They include disabled controls, nullable text,
review and cancellation, draft undo and redo, stale writes, rejected host
and origin, and import markers. In Chromium the installed
`flutter-549a75c2297307e8` passed [the empty project trial](flutter/rehearse.py)
and [the framework round trip](../flutter/test_pair.py). The first created
a Python placeholder, picked up a hand edit, refused a stale presentation
save and returned HELLO only after a separate launch and submission.
The second reused the saved label and button in Flutter and HTML.

The same frozen Linux bundle ran in an isolated KWin compositor with
Xwayland and software rendering. Shipping accepted a new label and hint, kept
the Python byte-identical and returned 12.5 for weight 10 independently.
The follow-up empty-project trial saved only the reviewed Python after
acknowledgment, then showed the new docstring on refresh. Both Chromium checks passed again on
the installed beta launcher in fresh temporary projects. The intermediate
browser build created choices and optional blank text in Chromium, Firefox
and WebKit. These are automated checks. Phone deployment, general desktop
packaging, full studio tools, accessibility and release gates remain open.

## Native and web interfaces

### Independent app and editor commands, protocol 27

[Run guide](docs/run.md) · [Upgrade rehearsal](tools/paired-upgrade.md)

| Linux x86-64 build | Wheel SHA-256 |
| --- | --- |
| hug `d59518ad` | `8e70776e76a696a6edf0fc8a1286a9bcb5a422e8d5a29c4bab4b3db34b6069bf` |
| hug studio `6c1ff656` | `6c7922b95706a0bc203ef23a66e1d8578843f4facf93ded18c08f8edeaac798c` |

The [native](tests/test_native_run_runtime.py) and [web](tests/test_run_runtime.py)
checks ran shipping and composed pages across hosts. Switching surfaces
invalidated approval. A reviewed non-root page opened at the exact address
and the page server left an unrelated API unavailable. Qt menu tests
substituted the external browser opener and ran real app processes.

The installed pair passed 222 Qt checks, 14 native launch checks,
10 web run checks and five rescan checks. Chromium passed 83 editor,
five image and nine signature tests. Five focused browser checks passed
in each of Chromium, Firefox and WebKit without Qt. A separate driver
used those browsers with the CPython 3.15 desktop installation. Each
opened the native sign-in dialog at `/review`, left the provider
untouched and stopped the child. Qt 6.11.2 ran offscreen. The browser
driver and offline install checks used CPython 3.12.

Upgrade from the protocol 26 pair (`910554c0` and `40d29825`), reinstall,
rollback, recovery and removal passed. The rehearsal refused 26 crossed
or untagged launches. The private walkthrough packer also verified the
inert shipping preview and refusal of POST.

### Control values and displayed labels

The shared web renderer at `f7e9e1ad` uses text boxes with decimal or
numeric input hints. Invalid keystrokes must reach validation intact.
The [editor checks](tests/test_editor.py) type `1,25` and `1k2`, check
what survives a rejected submission, then submit a valid weight. The
[accessibility check](tests/test_accessibility_tree.py) follows the
renamed field into the interactive preview.

For a synthetic Boolean choice, the Qt adapter expects the data value
`"false"` and displays **No**. A string literal with the same spelling
must still display **false**. The native checks (`7d29a570:designer/tests/qt_options.py`)
cover both a standalone form and a form in a composed page. The live
required Boolean stays unselected until the user chooses an answer.
The framework checks (`7d29a570:tests/test_desktop_defaults.py`) also verify
that an unanswered submission never calls the handler.

The following local Linux pair passed those preview and live choice
checks with Qt offscreen and the web case in Chromium, Firefox and WebKit.
The same pair passed 10 Chromium accessibility tree cases and seven
editor and signature checks in each of the three browser engines.

| Wheel | SHA-256 |
| --- | --- |
| hug `70157f9e` | `910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d` |
| hug studio `28305aec` | `b446bfbff3b067615339d7bb9571757e9bd779168ae9091881cbd77a736d559b` |

### Launch handoff

Protocol 26 at `a9ac8a21` passes an explicit `--native` or `--web` after
the protocol tag. The browser may also receive a final `--no-open`.
Native is the default for both apps and studio. A missing display or Qt
installation needs an actionable diagnostic. Never open a browser as a
fallback. Use a matched pair for selected page launches with `--page`.

Protocol 25 at `3c0635de` checks the installed adapter's protocol before
entering either editor. The native entry point also checks the installed
studio executable before loading Qt. This keeps a mismatched pair from
opening a blank window. The project never selects the binary to query.
The [runtime tests](tests/test_runtime.py) check nonzero refusal and
matching-build guidance. An installed Linux pair (hug `20200520`,
studio `2b05a064`, wheel SHA-256 prefixes) passed 103 checks in fifteen
offscreen, session and pipe suites. These include keyboard cancellation,
recovery, stale providers, page removal and restoring exact source. The
layer drag checks inject Qt events. They do not exercise the OS drag loop.

Protocol 24 pairs the CLI at `4fcfcd49` with the editor's isolated Python
entry point. hug owns application widgets and the CLI flags. hug studio
uses those inert widgets in a Qt window, with a private pipe to the same
Rust project and transaction code used by the web editor. The pipe never
listens on a network port. [Desktop checks and limits](docs/native.md)
track the HOPE 326 requirements independently of browser evidence.

At `f8a794a9`, the native preview (`7d29a570:designer/hug_studio/canvas.py`) passes validated
site preferences to hug's page widgets and shows inert navigation labels.
The desktop pipe uses a separate [native runner](src/run/native.rs).
The web editor retains its loopback runner. Neither transport lets a
client set the executable path or switch the launch mode. A local
Linux pair (hug `0119a27d`, studio `7178a1ff`, wheel SHA-256 prefixes)
passed 58 installed tests in the six qt_ scripts, the native run
suite, and the two session and pipe suites. These included canceling
a guarded login and reopening a linked board after a web API edit.

The studio source archive generated at `ecb0c3a9` (SHA-256 prefix
`753e9a7d`) passed 130 Rust tests after unpacking. The previous test
looked in the checkout layout for the Python adapter. The staged archive
places it at the root. An offline build from this archive produced wheel
`27ed1297`. The checker rejected the new hug wheel against an earlier
framework checkout. Against the matching source at `1a399aa8`, the
pair with hug `04df2dd4` passed 332 base-installation checks across
CPython 3.12 and 3.15 with ten skips. The check included removal.
Qt behavior is tested separately with the desktop dependency installed.

## Agreed on 25 December 2026

Timothy commissioned hug studio as an optional first-class product. hug owns
HOPE 300 and 313 revisions, discovery, signatures, application descriptions,
components, rendering, validation, runtime policy, diagnostics and the public
CLI. hug studio owns this directory, the separate distribution, editor,
review, undo and conflict-checked presentation writes. Coordinate changes in
the two development threads and update this log at each integration.
Development branches are `codex/hug-3` and `codex/hug-3-designer`. Compare
committed revisions. Do not copy changes out of another checkout.

| Boundary | Agreement | Evidence needed |
| --- | --- | --- |
| Launcher | hug resolves the target. The isolated interpreter checks the worker and editor launch adapter, then passes `--source ABSOLUTE_PY_FILE --function NAME --hug ABSOLUTE_HUG_CLI --hug-protocol TAG [--no-open]` to the editor. Omit the function pair for a file. For a directory or empty invocation replace source and function with `--project ABSOLUTE_DIRECTORY`. | Test missing and installed optional package, namesakes and local shadow packages. |
| Static input | Use hug-source public symbols, never import to infer, never execute to preview. | Project, single target, import marker, private names, stale source. |
| Form | hug owns hug-render preview feature. Call preview::candidate on the full proposed TOML, preview::render for inert HTML and describe_presentation for value origins. | Compare with `hug ui --preview`, `hug inspect --presentation --json` and trusted `hug ui` after explicit save. |
| Disk | Beside a selected source only, at most 64 KiB UTF-8. Preserve comments and unrelated functions. The editor can change title, button, order, input labels, hints, plain text height and result presentation on a temporary form. | Refuse stale source, stale TOML and unsafe files. Delete overrides and check original behavior. |
| Application | A temporary form says nothing about registered page layouts or permissions. hug supplies pages_from_text and preview::page, including opaque components and read-only bindings. | Compare reviewed Python bytes and independently exercise the board and access denial. |

## Revision ledger

- Base `5935a8c78b571789f0d8b7a9d6bfefdc3ce18347` with HOPE
  `2cddfd3db087cd3232e805d48390c0f3b69cfc7b` has read-only presentation
  inspection and preview. Neither the launch hook nor in-memory preview API
  is in this commit. This is a baseline for comparison.

- `9419e295` integrates the launcher, project discovery and inert form
  API. `4f264394` adds UTF-8 page spans, file mode and an inert tree.
  The [HOPE 313 scope](https://github.com/hugapi/HOPE/blob/087fbe4c9665e737840cbda24aefd98b1ce7b3f0/all/HOPE-313--Visual-Interface-Authoring.md)
  covers reviewed display changes within a selected literal page.
- `1be1b99c` matches the blue application and page previews and read-only
  success metadata. The brand stays in hug studio. [Packaging evidence](docs/runtime.md)
  covers the corresponding installer.
- `a223d906` in `635e67b2` includes local Literal aliases, cross-group
  success edges, stronger opaque handling, denial behavior and an explicit
  no-live-data preview notice. The [browser run](docs/runtime.md) identifies
  the aligned builds. Installed versions alone cannot distinguish revisions.

- `df46f06c` introduces the shared planner used for new modules and the
  [installed creation exercises](research/acceptance/creation.md).
  `28f20916` adds route changes, page removal, duplication, attachment
  and editing a refresh relationship. Both products recognize interrupted
  grouped saves. Stop a managed run before editing its Python sources.
- `9a4aa648` adds application-owned browser titles, explicit providers,
  repeated forms, page rename, reference checks and signature reporting.
  The editor's [status](IMPLEMENTATION_STATUS.md) distinguishes integrated
  features from APIs available only in hug.

- `34cb702b` adds ordered Literal choices to typed stubs and an opt-in
  guarded projection. `3e292eb2` distinguishes shared and account-scoped
  readers and identifies every placement, the supplying function and
  whether it receives an account. Review the named provider and each
  recipient. An opaque layout provides no evidence of public access.
  HOPE revision `c4e2656` requires the executable app to remain
  unavailable while a live edit is invalid. A retained preview must
  be marked stale.

## Application authoring

[HOPE 325](https://github.com/hugapi/HOPE/blob/087fbe4c9665e737840cbda24aefd98b1ce7b3f0/all/HOPE-325--Application-Authoring.md) and the amendment to HOPE 313 authorize full page creation, registration and reactive authoring.
hug owns the shared `hug-author` plan, type proposals, Python projection,
source diagnostics and runtime behavior. hug studio owns the structured
intent, canvas, review, guarded writes and undo, explicit run and editor
workflows. The first creation case is a new module next to user-selected
functions. Show imports, route, inputs, columns, bindings and relationships.
Call out unresolved access and effects before the user chooses to save.
No exposure inferred from discovery. Keep literal [layout edits](docs/layout.md) separate from structural
operations that can change routes and authority. Bind approval to the
candidate bytes and observed dependency set. Check the updated proposal pin with each integration.

## Repeat for each integration

1. Read hug's roadmap, status, current pin and relevant proposals. Review
   the diff in the shared crates and launcher. Agree on changes before use.
2. Build both wheels from the same checkout in separate target directories.
   Recreate a clean environment and run the installed tests outside the tree.
3. Compare the shipping fixture before and after save, reopen and removal.
   Rehearse the board and other applications whenever component behavior changes.
4. Record the Git revisions, build identities, platform, skipped checks and
   failures. Send actionable gaps to the owner. Retest after integration.

- `957a232e` adds guarded component insertion on saved pages, field
  reference repair and optional refresh hints. The editor uses a
  bounded in-memory snapshot for reconciliation. A previous review
  expires on another repair review or a change to the page or provider.
  The framework retains sole ownership of binding and permission semantics.
- `c94d690d` and `3c538cea` add removal, provider indexing and exact
  checks of surviving controls. The [guarded caption](docs/guarded-display.md)
  and [removal](docs/remove.md) exercises record the matched wheel hashes.
- `c4e77a8c` changes the worker protocol to 13. Install both sides of hug
  from the same wheel. [Site settings](../docs/site-authoring.md) use
  explicit local links, validated colors and named fonts and spacing.
  A theme alone adds no navigation or framework banner.
- `e90cdcf6` adds nested moves, repeated readers on new pages and
  inspection of existing site declarations. Event links stay attached to
  the selected control when it moves.
- `8a729bb7` supplies the candidate navigation list, explicit control keys
  and repeat insertion. The editor asks for an explicit copy, shows how
  the original key is pinned, and verifies the affected Python before
  writing. See [pair evidence](IMPLEMENTATION_STATUS.md).
- At HOPE `087fbe4`, [311](https://github.com/hugapi/HOPE/blob/087fbe4c9665e737840cbda24aefd98b1ce7b3f0/all/HOPE-311--Semantic-Design-System.md)
  keeps application identity separate from editor controls. HOPE 325
  specifies explicit shared calls and review of all affected pages.
  hug `d01b0a80` supplies the section catalog, insertion, shared literal
  changes and inspection for repairing a broken menu. The editor checks
  selection scope, displays each candidate and reviews the inverse.
- `8e5faade` canonicalizes the trusted root for Windows file launches.
  Recheck both the direct editor fixture and the full launcher on Windows.
- `b624af07` supplies grouped field repair. Verified choices can update
  the clear and focus references on several pages. Existing handlers,
  inputs, storage and providers remain outside this edit.
- `ebbfefe2` adds multiline input and line wrapping. `7e9ca7d8` adds a
  public literal selection index, title, result label and result hint.
  Check these settings in [the text walkthrough](docs/text.md). Build
  the CLI and worker together for protocol 14. At HOPE `c8e768a` a
  handler can reject a known public input explicitly. The designer
  continues to use fictional data and never invokes validation to
  discover such a rule. Check the [runtime contract](../docs/input-errors.md).
- `8fea26e4` projects required keyword-only text inputs for same-file
  [display helpers](docs/components.md). Static discovery never calls a
  helper or displays its docstring as a property. Review each placement
  separately from changes to literals in the definition.
- `fbf18fb8` coordinates interrupted single-file saves with hug dev.
  It includes `9bd300ec` for saved [form resets](../docs/form-success.md)
  and [table settings](../docs/table-options.md). Supply the existing
  identity provider on guarded pages and recheck the source before save.
- `038cb4dc` distinguishes individual public controls from record
  groups and unresolved annotations for the success picker.
- `9716e626` supplies [saved copies and section extraction](docs/components.md#copy-a-saved-layer)
  plus chained polling timers. Guarded content cannot be extracted into
  a public helper. Verify new helpers in the selection after undo and redo.

## Product name

The editor is **hug studio** in the header, tab, launcher and distribution
description. Install `hug-studio`, import `hug_studio` and start with
`hug design`. Existing project files need no migration. The private request
header, transaction fingerprints, recovery names and locks retain their
original spelling so existing receipts and unfinished saves remain valid.
The [editor](docs/jump.md) and [history](docs/history.md) options accept
the earlier environment settings. The historical GuiBuilder project in the
[research notes](research/lineage.md) keeps its original name.

## Standalone files and visitor filters

Pair the editor with hug `659740ae` and protocol 16. Earlier builds
through protocol 15 lack the matching file transport. Discovery uses
`StaticField::has_file_hint` even for invalid declarations. The component
picker excludes file actions. The unnamed, disabled file picker has a
selectable layer without joining the sample-value cache. File size and
type guidance come from Python and remain read-only.

Visitor filters are opt-in per placement. For a new module or an added
page, overlay the proposal in memory and apply `set_table_filters` to
the final child paths. Review the combined diff. Preserve these choices
in optional history. A saved table uses the same planner and verified
provider. See the [paired checks](IMPLEMENTATION_STATUS.md#protocol-16-and-the-paired-cli).

## Form captions and package identity

The [tested pair](docs/runtime.md#lowercase-name-and-paired-installation)
uses hug `2a055d8f`, protocol 16. The composed form preview puts the
submit caption after the inputs. Browser tests locate it separately
from the headings. Keep the launcher command `hug design`, distribution
`hug-studio` and module `hug_studio` unchanged.

## Launcher compatibility

Starting with hug `f5100fe6`, the CLI checks the installed Python adapter
and extension against its protocol. The editor package declares support
for the handoff with `PROTOCOL_HANDOFF = 1`. The native editor requires a
matching `hug_core::PROTOCOL_TAG` before discovering files, opening a port
or printing a session URL. A missing tag also fails. The editor never runs
a supplied CLI to discover its version. Checking a tag detects accidental
mixing of incompatible builds. It cannot authenticate an executable or
prove that two matching builds implement every feature identically.

Use `hug design` with the matching pair. Reinstall both wheels together
when changing builds, including development builds that reuse the same
Python package version. To print the installed CLI tag use `hug --protocol`.

## Protected forms and record inputs

Protocol 17 at `a616f64d` adds explicit identity on a standalone form.
Keep unresolved registrations and provider-backed forms read-only. The
trusted worker checks access on each request. For plain local dataclasses,
select a leaf by its complete input name. The editor moves siblings at
the first differing path segment. hug-render validates the resulting
order and requires adjacent descendants of every record.

## Installed manual

With hug `bbd1b247`, build the CLI from the full checkout. Its embedded
[manual](../packaging/manual.md) needs the reviewed docs and examples.
The optional editor still builds separately. The short **Using hug studio**
guide is part of the editor and works without invoking the CLI.

## Literal and parameterized addresses

Protocol 19 at `0898ef1b` includes [typed paths](../docs/routes.md).
The editor keeps parameterized registrations read-only and asks for a
concrete page address before preparing a local run. The shared planner
reserves all matching paths, even when an example segment would fail
conversion to the annotated Python type. See the [installed route
checks](tests/test_manage_runtime.py) for move, duplicate and attach.

## Private resource bindings

Protocol 20 at `5efa9dfe` supports resource-specific Python partials.
The editor treats a form or reader using such a callable as opaque. It
does not evaluate arguments, show bound identifiers or replace them with
visitor inputs. A concrete path or resource binding confers no access.
See the [page projection regression](tests/test_layout_runtime.py) and
the [worker checks](../tests/test_resource_partial.py).

## Links inside a composed page

Protocol 21 at `3b955b80` adds [fixed links](docs/links.md). Use
`site_routes` for verified destinations, filter the list to the selected
module and launch scope, and recheck scope on the server during review
and save. The editor uses `insert_component`, `attach_page` and
`set_link`. Preview never follows a destination. Verify access again
in the running app.

## Mounted images

Protocol 22 at `50bbe65e` adds [image authoring](docs/images.md).
The picker uses `asset_prefixes` from the current source snapshot.
Insert, attach and `set_image` require an existing verified mount.
Neither preview nor review reads the file. The public mount has its
own access implications even if the page has an identity provider.

## Sections that read data

At hug `7fd1c2fa` the editor uses the opt-in table section catalog for
opening and reviewing pages. It resolves the helper from the requested
name or exact use path and dispatches to the matching hug planner.
A [shared table](docs/components.md#reuse-a-workshop-schedule) keeps its
reader in Python. Only its title argument is editable at a call site.
The protocol stays at 22. Use a matched build for the new authoring APIs.

## Declining work before effects

Protocol 23 at `33103e71` adds [explicit refusal](../research/busy.md).
The preview illustrates the distinction between this case and an
unknown outcome. The application owns the decision. No editor action
retries a submission. See the [board test](research/acceptance/board-watch.md#refusal-before-writing).
At `0823798a`, a display section argument can change alongside a shared
reader. Revision `d6070996` extends site inspection to those readers.

## hug studio

At `743e187a` use the optional distribution `hug-studio`, launcher module
`hug_studio` and command `hug design`. The `hug[studio]` extra installs the
matching editor. The protocol remains 23. Pair the wheels by build as well
as protocol. The previous development module had another name. See
[replacement instructions](tools/README.md#moving-from-the-earlier-editor-name).

The combined catalog supplies form writers and reader facts. Studio
uses the source-declared public columns as spelling suggestions and
adds no column until the author explicitly chooses it. Shared form
repair checks each caller, current writer and provider before applying
a reviewed edit to clear and focus names.

## Required fields and keyboard reload

At `4aed4f11`, protocol 23 remains unchanged. Required controls in
novalidate forms use `aria-required="true"`. The [shipping test](tests/test_editor.py)
checks both synthetic and live controls before submission. In that build a rejected
numeric input became a text box so it could retain an invalid draft.
After correction the result is 12.5 and the error clears.

The Linux wheel pair at `293eac36` passed this test and the
[shared component exercise](research/acceptance/custom-component.md)
in Chromium, Firefox and WebKit on CPython 3.12.16.

| Distribution | SHA-256 |
| --- | --- |
| hug | `dab3b2340252ab6314d5edea8bc4e7ed1491c2caeedee21087a6eef339c33544` |
| hug-studio | `ec3a9c5d6666fb8550eb796d4e40208657a4ed333479bc89405b726faf3cec4b` |

### Named examples, protocol 27 development pair

Linux x86-64 SHA-256 digests for the private trial

| Package | Wheel SHA-256 |
| --- | --- |
| hug interim desktop81 | `951d75916ad114bc47144fe0e6378bc430ec8e135359db98b207ec1ee23a7c30` |
| hug studio `98dc40fd` | `d5f5de50affd7ffea4b62de3376dbf5c1b4f9a2fac71a05fd46d730a53dc7ca6` |

The core development wheel included an extra library module beyond the
paired source checkout. The payload checker rejected it. No exact source
revision exists for that core wheel. Use a new source archive for release
checks. Installed functional checks passed on this development pair,
including 227 offscreen Qt cases, 29 run and rescan checks, eight example
checks and eleven focused checks each in Chromium, Firefox and WebKit.

After integrating `81529c7d`, a separate debug studio executable passed
138 Rust tests and nine [example checks](tests/test_examples_runtime.py)
with the interim core. This includes collisions with Python names and
inputs, revision checks and undo. The trial installation remains unchanged.

### Library browsing and selected assertions, protocol 28

Linux x86-64, from the two source archives

| Package | Wheel SHA-256 |
| --- | --- |
| hug `dd81e78b` | `7cb2a9f159f1f6235d4d926b38aa5027f77e3da76d859961bebbaf63d570f28f` |
| hug studio `78e3df72` | `88d4fdc79f44feb28daea8ae0d1d6ca0c7c0413605188bc42de3542602111230` |

The offline checker compared the wheels to the archived checkout, installed,
reinstalled and removed studio. CPython 3.12 ran 198 checks with 8 skips.
CPython 3.15 with offscreen Qt ran all 14 native run checks, 10 application
run checks, 5 rescan checks and 239 Qt checks. The focused browser selection
passed in Chromium, Firefox and WebKit, with 5 launch, 2 library and 10
example cases per engine. The [installed package trial](research/acceptance/test_installed_library.py)
confirmed inert lookup on both transports, then one deliberate Python call.

[Additional tests](tests/test_library_runtime.py) exercised the same wheels
with typed `calendar.isleap`, an explicitly selected compiled `math.sqrt`
and a re-exported parcel quote. All eleven passed on CPython 3.12. These
use the studio service to start a reviewed library form. The archive has
no library Run controls yet. Its library browsing and example tests used
the actual interfaces. Later shutdown changes are outside this wheel pair.

### Library forms and example repair, protocol 28

Linux x86-64, from the two source archives

| Package | Wheel SHA-256 |
| --- | --- |
| hug `2ab62503` | `adee6505762c8434b0ae332412e833a7dfa78d901f763b553cde2f9354f98bad` |
| hug studio `3333a104` | `eb4494c6a6282cdbb2e53a9d2588e72ecca6174973cac3fba2aec90e49624da6` |

The offline checker used tests from that studio commit. CPython 3.12
ran 213 checks with eight skips, then both installed-library cases passed.
CPython 3.15 passed 252 offscreen Qt checks, 14 native launch checks,
10 application launch checks and five rescan checks. Chromium, Firefox
and WebKit each passed 13 library, 11 example and five launch cases.
Qt drag coverage uses simulated event delivery. No physical pointer,
screen reader or owner timing is implied.

The [library tests](tests/test_library_forms_runtime.py) create a module,
preserve the public import of a nested re-export, reverse saved bytes and
check refusal after provider or implementation changes. Run review
resolves the import again in the project and selected interpreter. A
changed nested definition invalidates the approval. The saved Python
contains a normal import and explicit type choices. It does not permanently
bind the environment in which the author inspected it.

This build predates signature inspection in studio. Two packaging
test fixtures were corrected in `96e1f37f` after the earlier hosted jobs
rejected an incomplete list of Python modules. All six installer and
ten source-package checks passed locally after the correction.

### Trusted signature inspection, protocol 28

The next Linux x86-64 source archive built from studio `79974018`
produced wheel SHA-256
`24cb7dd733659535d28ddfd6eb4f6358bedf46ea77999c878549f0b3657051fe`.
It used the same hug `2ab62503` wheel as the previous pair.
CPython 3.12 ran 218 checks with eight skips and passed both installed
library trials. CPython 3.15 passed 255 offscreen Qt checks and 29
native launch, application launch and rescan checks. Chromium, Firefox
and WebKit each passed 17 library, 11 example and five launch checks.

The [inspection tests](tests/test_library_inspection_runtime.py)
cover cancellation, a different function, a missing member and replacing
an inspection between review and save. The page proposal uses the
signature observed during a trusted import. Its Python contains no
receipt. Both editors exercised a file-backed `math.sqrt`. This is
Linux evidence only. It does not cover an interpreter with built-in
math or a physical screen reader.

The later [relocation cases](tests/test_library_forms_runtime.py) need
hug `48ba53e7` or newer. They move a re-exported function, then start
a fresh studio session for each signature. A compatible move shows the
new defining module. An added optional input, renamed input, changed
annotation or incompatible inferred default blocks Run review on both
surfaces before importing the dependency. These tests are separate from
the frozen archive results above.

### Observed results and relocated bindings, protocol 28

The Linux x86-64 archive pair used studio `10f314f9` and hug `3b507cb2`.
The wheel SHA-256 digests were
`ae77aa8a7e8bfde9d73a0928d788a02e9c64510e92f837eb124491f70a6f9d64`
for studio and
`f2bbaf69fb5efbf3d2ce3a6f04ef41363f64231b9376d194251156fed206be1e`
for hug. CPython 3.12 ran 222 checks with eight skips and passed both
installed library trials. CPython 3.15 passed 258 offscreen Qt checks
and 29 launch and rescan checks. Chromium, Firefox and WebKit each
passed five launch, 18 library and 13 example checks.

[Example checks](tests/test_examples_runtime.py) verify that changing
the rate leaves the saved expectation intact. A trusted test reports
only the verdict unless the user explicitly requests the observed
result. Unreviewed text stays withheld. Both editor transports reject
integer edits outside the supported range before review.

In the archived `examples/quotes` directory, the installed CLI passed
all ten declared checks with `hug test file.py:quote_shipping --interfaces`.
Selecting Domestic, International, Empty and Negative individually with
`--example NAME --show-result --json` returned 12.5, 45, 0 and the
exception class ValueError. This fixture declares Python, CLI and HTTP
checks. It does not exercise a native or browser adapter through that
command.

The framework installation suite separately reported a missing inferred
numeric control for a parameter named `key` with an integer default in
this core revision. The paired checks above did not cover that case.

### One reviewed interface check, protocol 28

The Linux x86-64 source archive pair was hug `6258079f` with studio
`7859bf1f`. The respective wheel SHA-256 digests were
`cf8d5027c1e8a9ba8b2e066313a1d3fcd57cae39dfb3e11a77d7c5696bb89ac1`
and `65df97219059e33537559c044bab9bbb26b9a23464c055ad3cbf25a855ca4004`.
CPython 3.12 ran 230 installation checks with nine skips, plus both
installed library trials. CPython 3.15 passed 263 offscreen Qt checks
and 29 launch and rescan checks. Chromium, Firefox and WebKit each
passed 17 example and fixture checks, 18 library checks and five
application launch checks.

[The interface trial](research/acceptance/interface_selection.py)
adds native and browser adapters to a temporary copy of the International
case in [quotes](../examples/quotes). The same saved assertion passed
at 4.50 and failed at 4.75 using Qt, Chromium, Firefox and WebKit.
The trial uses studio's native transport. The separate
desktop (`7d29a570:designer/tests/qt_examples.py`) and [browser](tests/test_editor.py)
checks exercise the controls and one-use review in each host.
[Installed tests](tests/test_examples_runtime.py) count imports and
calls, including an HTTP validation error with no handler invocation.
Reviewing the plan does not import the application. Editing an expected
value invalidates consent even when the visible case list stays identical.

This requires a CLI with reviewed interface selection. Earlier protocol
28 builds can lack it. The editor refuses an unverifiable plan and
never retries with an unrestricted suite. For setup and reset instructions
see [Check one interface](docs/examples.md#check-one-interface).
