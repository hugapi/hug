# Building the Flutter clients

See the [standard library explorer](EXPLORER.md) for installed desktop and browser journeys.

This checkout uses Flutter 3.50.1 with Dart 3.14.0. The native runner needs
Clang, CMake, Ninja, pkg-config and the GTK 3 development files. The browser
build uses CanvasKit. Neither client embeds a browser.

From the repository root, with the SDK artifacts and locked packages cached,
run the targets you need.

```sh
tools/build_flutter.sh prepare
(cd flutter && flutter --no-version-check test --no-pub)
tools/build_flutter.sh linux
tools/build_flutter.sh web
```

Running the script with no arguments builds both clients. Each build includes
the preparation step. It resolves packages offline and copies Roboto and its
Apache license from the installed SDK into the generated assets. Keep the
**whole** Linux bundle or web directory together, including the fonts, license
and Flutter notices. The web build serves its renderer and fonts locally.
Characters outside the bundled fonts may display as missing glyphs.

## Smoke checks

Use a disposable graphical session for the Linux check. The example assumes
x86-64. It starts the actual executable, answers its opening request and
checks that the first table asks for its rows. It then stops the process.

```sh
python3 -I flutter/smoke.py --linux flutter/build/linux/x64/release/bundle/hug_flutter
```

The web check needs Python Playwright with Chromium already installed.
It intercepts every page request, serves the static files in memory and checks
that the same session opens and reads one table, with the amount in
the browser accessibility tree. An unexpected network request fails the check.

```sh
python3 -I flutter/smoke.py --web
```

These checks use synthetic data. They do not import an application or run a
handler. Test the selected Python application separately before distribution.

## Rehearse the native client on a private Linux desktop

Build the Linux bundle first. This check uses a trusted local beta launcher,
KWin Wayland with virtual output and scripting, Mesa software rendering, D-Bus, `gdbus`,
`/usr/libexec/at-spi2-registryd` and a system Python with PyGObject and
the Atspi 2.0 typelib. It needs permission to create local Unix sockets.
From the repository root run

```sh
/usr/bin/python3 -IB flutter/native_smoke.py ~/Projects/hug-beta/start
```

That command uses the checkout's adapter and Linux build with the launcher's
Python environment. Add `--installed` to exercise the launcher's installed
`start hug ui --flutter TARGET` path instead. In that mode the checkout only
supplies the test driver and sample source files.

The driver gives the compositor, registry and clients a disposable home,
an isolated session bus and a fresh SQLite database. It uses AT-SPI to set
Weight to 10, select International and verify 45.0. In the board it submits
without email, checks the draft and focus, corrects the error and verifies
that only the message clears. A second Python process writes another post.
The UI must show it without pressing Refresh and keep the email and focus.
A fresh client must show both posts once and omit both email addresses.

The driver shortens the copied board's polling interval from 30 seconds to
two. A final run holds a table read while the private compositor closes the
window. After the client pipe closes, the driver releases the read and checks
for a successful exit and no remaining client process. This checks a specific
shutdown race. It does not establish physical keyboard traversal or spoken
screen-reader output.

## Practice and workshop corrections

Use a core wheel with `Form.from_row`. The Linux driver seeds each journal
with Python, selects a row through AT-SPI, checks the prefilled value,
saves, reopens and makes a second write from Python. Submitting the old
revision must retain the draft and show the conflict. The test checks
that AT-SPI exposes the new input's editable value separately from its label.

Run the Chromium trial with a Playwright test interpreter and the same
trusted launcher. It uses disposable projects.

```sh
python -IB flutter/test_journal.py --launcher ~/Projects/hug-beta/start
```

The practice case rejects zero minutes. In the workshop case two clients
select the same revision. Refreshing the second must leave its open draft
on that revision. The test also checks Tab and Enter, an unrelated unsaved
note and history after restart.

## Check the packaged Linux clients

Build the core and Flutter app wheels from the same source. Pair them with
the compatible Linux hug studio wheel containing its Flutter clients.
Use a new temporary virtual environment. Set `core` and `studio` to the
two wheel paths and `scratch` to a fresh directory. No Qt package or
separately installed preview bundle is needed.

```bash
python3.12 -IB tools/build_flutter_wheel.py --out "$scratch/renderer"
python3.12 -m venv "$scratch/check"
python="$scratch/check/bin/python"
"$python" -m pip install --no-index "$core" "$scratch"/renderer/*.whl "$studio"
"$python" -IB tools/beta/smoke.py 3.0.0-alpha.3+protocol.28
"$python" -IB flutter/test_runtime.py
"$python" -IB flutter/test_project_picker.py
```

The staging check verifies both Linux executables have execute permission.
It opens the shipping controls through the web studio API and checks that
the Python file stayed untouched and its import marker stayed absent. It
then runs a separate trusted web app and submits an international quote
for 10 through the session API. The expected result is 45.0. This check
needs loopback sockets and no display. Older Qt installations retain their
original native and web studio checks for rollback.

Exercise the actual widgets separately with a disposable paired launcher.
The browser tests need Playwright and Chromium in the driver environment.
The Linux driver uses the private session described above.

```bash
python -IB flutter/test_example_loading.py --launcher "$trial/start"
python -IB flutter/test_journal.py --launcher "$trial/start"
/usr/bin/python3 -IB flutter/native_smoke.py "$trial/start" --installed
```

On Linux x86-64 with CPython 3.12.16, core and renderer from `60c42d84`
passed the staging check with studio `f7252d7f` and again with the later
studio wheel whose SHA-256 starts with `f646c58b`. Removing execute permission
from either Linux client or introducing a PySide6 module prevented approval.
Two previous Qt installations passed their original checks.

The installed app also passed the example and journal checks in Chromium
and on the isolated Linux desktop. In a separate nested project trial,
selecting `shop/billing.py` and canceling left the package and module import
markers absent. Trusting that selection and submitting 10 then produced
12.5 exactly once on each surface. The nested trial used temporary drivers.
The six project picker and 32 runtime bridge tests used the installed
core with the matching source adapter.

## Protocol boundary

The trusted project process retains Python objects, reads and writes.
The Linux executable sends one JSON request per line prefixed with
`hug:1 ` and reads one reply from its private pipe. Browser commands use a
random loopback port, a separate per-launch session header and same-origin
POSTs. Do not share the startup URL. A request opens the already selected
tree, submits one form by placement ID, or reads a displayed table.
Only selected public columns cross the bridge. Validation uses the existing
Rust form plan. The browser and desktop widgets share the same input model.
Studio previews disable submissions and stay separate from trusted runs.
These adapters are for local development. They do not provide a deployment
service, an offline phone runtime or user authentication.

## Mobile development clients

Use the same cached SDK and locked packages. Each command generates a
fresh runner under framework build output, separate from the Python project.
For Android use an isolated SDK, Gradle cache, developer home and test
signing key. The first build may need Gradle and Maven downloads.

```sh
tools/build_mobile.sh android
tools/build_mobile.sh ios
```

The Android command prints the development APK path. This is a native
Flutter build using the generated runner's debug signature. Keep it
private. For the [isolated emulator exercise](../research/overnight-android.md)
the trusted computer runs Python and SQLite. The app accepts a temporary
loopback link and connects through an explicit ADB reverse mapping.
The separate Android Python probe needs no live server.

The iOS command prints a generated Runner workspace. On macOS it also
attempts the simulator build. See [Mac steps](../research/overnight-ios.md).
Linux project generation alone gives no evidence of iOS execution.

## Paged readers and forms

A linked reader can refresh after several explicitly chosen writers.
Older requests the next page and Newest returns to the first. Refresh
and linked updates retain the selected page. Only the phone host requests
another read when it resumes. The worker keeps at most 64 opaque page
references per session, each scoped to its reader and backed by a cursor
of at most 4096 bytes. Return to Newest if a page expires. A read failure
hides old rows without replaying a write.

A successful reset restores a declared numeric default, including zero.
Dates and local clock readings can be typed or picked. Changing the clock
with the picker selects minute precision. Editing text accepts seconds
according to [the temporal input rules](../docs/temporal.md).
The trusted worker supplies bound hints and validates submissions.
