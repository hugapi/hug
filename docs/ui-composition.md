# Composing a Hug window

Start with a normal function. Use the inferred form or register it with
`@hug.ui()`. A page with a keypad or a clock needs a different layout.
Use `from hug import ui` and ordinary Python helpers for those pages.
The existing `@hug.page`, form, table, row and column APIs keep their
existing behavior. Component views are separate fixed routes.

Install a matched pair from a trusted local wheelhouse. For example,
`python -m pip install --no-index --find-links=wheelhouse 'hug[ui]'`.
The app and ui extras select the same prebuilt client. Neither the
calculator nor the clock needs an SDK. The core wheel alone supports
declaring views and running headless tests.

Save this as `app.py` and run `hug ui app.py --page /` or
`hug web app.py --page / --no-open`. Keep the printed launch link private.

```python
from dataclasses import dataclass
from hug import ui


@dataclass
class Score:
    total: int = 0

    def add(self, points: int):
        self.total += points


@ui.page("/", state=Score, fallback="Open with hug ui app.py to keep score.")
def score(model):
    return ui.column(
        ui.display("Home"),
        ui.display(str(model.total), style=ui.Style(size=32, bold=True)),
        ui.button("One point", model.add, 1, key="point", shortcuts=("1",)),
        style=ui.Style(width=320, gap=12, padding=16),
    )
```

Calling `score(Score())` just builds a description. For a live headless
session, use `session = ui.session(score)` and close it when finished.
With several state factories on the same view, specify `state=Score`.
A factory must produce fresh state. Keep reads, permissions, effects and
validation in application code. Never put a secret into display text, a
key, a fallback or a prop. Treat every such value as visible to the client.

See [linked displays and grouped buttons](display-refresh.md) for selective reads after success.

## A styled page with real inputs

Try the family chore board (`examples/family_board/README.md`) first.
The same `hug.form(add_chore)` used on a traditional page can live inside
a `ui.column`. Use the existing scalar field annotations and a synchronous
module-level function. The Flutter editor owns the draft. Successful
submission re-renders the view, clears only named fields and shows a
confirmation. The component form does not include the writer's return
value in the reply. Project the result explicitly in the view if needed.

Use `ui.checkbox(label, done, mark, entry, revision, key=key)` to call
`mark(entry, revision, checked=True)` when checking an item. Stable keys
identify the row. Keep the observed revision in the bound arguments so
a second window cannot silently overwrite a change. Have the writer check
that revision in the store. Raise `hug.InputError` with a public field
and safe message **before** writing. A form highlights the field and keeps
the draft. A button or checkbox displays the correction and redraws.
Exceptions do not roll back side effects. Check the saved state after an
uncertain outcome. The client never automatically resubmits.

Trees containing a form or checkbox use version 2 of the same contract.
Other trees stay at version 1. The runtime requires a client supporting
version 2 at launch because a later action can add a form to a version 1
tree. Install a fresh pair of wheels or regenerate
the exported client for version 2. The form node carries the page field
descriptions. Its change payload contains only public draft fields, using
the page editor's text, boolean and nullable representations. The ordinary
native binder performs conversion and validation. A reply may include
field errors, a correction, or a completion flag if projection failed
after the action returned. Unrelated edits preserve the form's draft while
its key, definition and writer stay stable.

For now, leave file uploads, references, repeated records, navigation,
sign-in and actor injection on traditional pages. The desktop and browser
views are local. Studio should leave embedded forms in source.

## Examples

Run from the indicated directory with the matched wheels installed.

| Directory | Command | Try |
| --- | --- | --- |
| Calculator (`examples/composed_calculator`) | `hug ui app.py` | Type 0.1 + 0.2 and Enter. Escape clears, Delete clears the entry, F9 changes sign. |
| Calculator | `hug web app.py --page /modern` | Enter 200 + 10 % = and compare with the first window. |
| Calculator | `hug run arithmetic.py divide 1.2 0.3` | A zero divisor produces a public correction for b. |
| Calculator | `hug serve arithmetic.py --explicit` | GET /add?a=0.1&b=0.2 returns a decimal string. |
| Clock (`examples/household_dial`) | `hug ui app.py --page /` | Start and restart a ritual. Each client uses its own local wall clock and elapsed timer. |
| Instrument (`examples/instrument`) | See below | Drag the master level, press M to mute, then run the lamp application. |

The calculator uses 16 significant digits for keypad operations. The
arithmetic functions use the caller's decimal context. The clock is a
window-local timer, with no household accounts or persistence.

## Base contract

An existing native pipe or origin-checked loopback client requests
`{"action":"open"}`. A component root contains `kind=components`, version 1,
an opaque session token, revision 0 and a tree. Each node describes kind,
key, label, scalar props, children, style, enabled state, shortcuts,
a change schema and a binding generation. Callables, bound arguments,
providers and application state stay in Python. An event looks like this.

```python
root = session.root
reply = session.respond({
    "action": "change", "session": root["session"], "revision": root["revision"],
    "id": "point", "payload": {},
})
assert reply["root"]["revision"] == 1
assert session.state.total == 1
session.close()
```

Keys must be unique within a view. Assign a new key if an item's logical
identity changes. The renderer queues rapid input while the binding stays
the same. The server checks the exact envelope, session, revision, key and
payload before calling a synchronous action. Integral JSON numbers may
represent floats. Booleans never count as numbers. Use public string,
boolean, finite float or interoperable integer fields. Re-render only
after the action returns. An unexpected exception retires the session
without replay. A normal rejection can update a public message in state.
A disabled button has no callable binding. A session token grants no
business permission. This path is for public local views. Protected pages
with providers still use the existing guarded page workflow.

Dispose with `{"action":"dispose","session":...}`. Supply a synchronous
`dispose()` on the model for cleanup. At most 64 windows per pool are
open at once. A browser leaving the document attempts retirement. Idle
sessions expire after an hour on server sweeps or subsequent requests.
Typing is local. A definite denial leaves drafts visible so you can copy
them before reopening. An interrupted request can have an unknown outcome.
The local backend must remain running. A process crash cannot guarantee
cleanup. Do not depend on disposal to commit work.

Use immutable `ui.Style` values across helpers. Columns stack and scroll.
Row children share available width by positive flex. A grid groups by
column count. Width caps a group, height gives a minimum, and gap,
padding, radius and text size are logical pixels. Use #RRGGBB colors,
bold, alignment and pressed, disabled and focus colors. The native client
owns focus, gestures, animation and text scaling. Provide readable
labels and verify contrast at the intended brightness and zoom. Focused
buttons retain Enter and Space. Shortcuts are local to the component view.
CSS only applies to HTML. HTML receives explicit fallback text. The
[terminal host](terminal.md) renders the same session with cell controls. Studio can review and save literal
`ui.display` text in direct `ui.row` and `ui.column` return expressions.
Computed trees, callbacks, extension internals and state remain in Python.
Static discovery and Studio never open a model to inspect its values.

## Export and trusted widgets

The source for `hug-meter` (`examples/instrument/wheel`) includes typed
Python declarations, a portable Extension, a metadata file, a Dart package,
assets and Flutter dependencies. This uses a separate explicit build grant.
Installing a wheel alone never enables its Dart code. Read-only
`hug.extensions.Widget` and property-only surface hooks acquire no events.
Inspect the wheel, Dart sources, transitive packages, licenses, platform
support and native privileges before granting trust. An extension runs
with the client's privileges. Use a private index or local wheelhouse,
a pinned SDK, reviewed wheel hashes and a committed host pubspec.lock.

From the repository root, in a disposable environment with the matching
core wheel and build dependencies, set `work` to an empty scratch directory.
The custom export needs Flutter, its Linux toolchain and SDK assets.

```sh
cp -R examples/instrument/wheel "$work/source"
python -m build "$work/source" --outdir "$work/dist"
python -I tools/check_extension_boundaries.py "$work/dist/*.whl" "$work/dist/*.tar.gz"
python -m pip install --no-index --no-deps "$work"/dist/*.whl
hug build . --export-flutter --output "$work/host" --trusted-widget hug-meter==1.0.0
cp examples/instrument/meter_test.dart "$work/host/test/"
(cd "$work/host" && flutter pub get && flutter analyze && flutter test &&
 flutter build linux --release && flutter build web --release --no-web-resources-cdn)
(cd examples/instrument && python -m hug.flutter_project run "$work/host" app.py --page /)
(cd examples/instrument && python -m hug.flutter_project run "$work/host" lights.py --page / --web --no-open)
```

The export command reads installed package records without importing the
widget. A wheel has one hug-widget.toml beside dart/pubspec.yaml and
dart/lib/PACKAGE.dart. The library exports buildComponent(values, children,
change). A factory may render an entire view or put the provided children
inside a custom control. The optional change function sends one typed
payload. Target and fallback come from the Python declaration. A stock
host without the matching factory displays the fallback. The meter uses
[CustomPainter](https://api.flutter.dev/flutter/rendering/CustomPainter-class.html)
and a local animation controller. A completed drag emits one integer.
A second host can load the same [Flutter package](https://docs.flutter.dev/packages-and-plugins/developing-packages).

Use the same output directory and repeat all grants to regenerate. The
generated directory contains the embeddable hug_client package, transports
and reviewed dependencies. Its inventory detects edits before replacement.
Keep application files outside it. Unchanged generated sources keep their
timestamps. Reuse Flutter's incremental build and package caches. After
reviewing the first dependency resolution, use
`flutter pub get --offline --enforce-lockfile` and `flutter build ... --no-pub`
with an already populated cache. Recheck the lock when changing grants.
This does not guarantee bit-identical artifacts.

Omit the grant for an ordinary component host. To own navigation and
preferences, copy `examples/instrument/shell.dart` over
the host's lib/main.dart and run `flutter pub add shared_preferences:2.5.6`
in the host. Build again with stock Flutter. The host uses HugView and
factories from package:hug_client/client.dart. The host owns routing,
plugins and the surrounding Scaffold. Keep HugView mounted while using
a session. Open a fresh session after disposal. For a custom transport,
pass your own request function and retain the same checks. The bundled
web transport expects the generated launch shell and same-origin server.
The Linux binary needs the Python pipe. A standalone APK needs an
appropriate backend transport and lifecycle design before it can run.

The SDK wrapper experiment (`research/flutter_bindings`) is opt-in.
Use handwritten Dart for builders, controllers, plugins and full screens.

## Local verification and remaining gates

The Linux checks used Python 3.12, Hug 3.0.0a3 and the paired 0.1.0a2
client built from this branch. Use a fresh environment. An earlier wheel
with the same alpha version can lack component support. Check the component
version before use. The custom builds used Flutter 3.50.1 and Dart 3.14.0.

* Workspace tests passed 775 cases and Studio passed 323, including
  conflict-checked save and reopen. Both clippy runs treated warnings as
  errors. The Studio check exercised the editing API. It did not exercise
  the desktop editor by hand.
* Flutter tests passed 347 cases with one skip. The installed runtime
  suite passed 82 cases. The combined installed Python run covered 149
  tests with nine skips, including CLI, HTTP and HOPE regressions.
  Manual Linux and browser runs exercised the
  keypad, local clock and meter. Two native windows retained independent
  entries of 123456789 and 42. The clock ran at narrow and wide sizes.
  The same meter wheel drove a second Python application. HTML served the
  explicit fallback. Interactive terminal parity remains separate.
* Native calculator p95 went from 59.7 ms to 38.7 ms after reusing
  unchanged controls. The final run had a 24.2 ms median and 42.1 ms
  maximum. In a 1280 by 980 Xvfb session, alternate XTest 7 and Backspace
  55 times, discard five warm-ups and wait 25 ms between measurements.
  Time from input injection until XGetImage first changes in a 130 by 54
  display region, polling every 0.5 ms. Report sorted sample 48 of 50
  for p95. This measures software-rendered pixels, excluding physical
  display latency. Browser latency remains unmeasured.
* The archived meter source produced a wheel and source distribution.
  Both passed the extension boundary check. Export, offline locked
  resolution, analysis, widget tests and Linux and web release builds
  passed. The developer-owned preferences shell also built for Linux
  and web. Regeneration preserved host edits and rejected generated edits.
  Android x64 debug compilation alone gives no device or backend evidence.
* The opt-in generator inspected 104 SDK constructors and emitted ten
  wrappers. The sample wheel was about 3.3 kB. Its release web JavaScript
  was 2,049,506 bytes including the host. This is a total size, with no
  attribution to individual wrappers. A browser tap reached Python in
  the mixed view. Cross-SDK drift and comparative performance remain open.

Require a fresh review of the integrated revision, a full keyboard, zoom
and assistive technology pass, and platform-specific checks before release.
