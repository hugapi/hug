# No Two Hug Apps Look Alike

For a Python function without a custom design, see [offline Android builds](application-sharing.md#offline-android-app).
The historical matrix below concerns authored clients.

Acceptance ledger for the managed-effects baseline e6624a64 and proposals
9cf5db6. Reconciled through managed effects 7e31f7ce. Local Interaction and Renderer Extensions remain HOPE-9999 drafts.
Use disposable profiles, fictional fixtures and isolated displays. Never
activate a beta, publish a package or sign with personal keys.

| Gate | Required observation | Evidence |
| --- | --- | --- |
| Canvas | Pointer and touch drag, keyboard move, persist, undo and reload on web and mobile | Chromium touch, mouse, keys and history passed. Android swipe and force-stop passed. Flutter widget test passed keyboard movement and undo. |
| Pocket | Search, rich offline edits and restart on web and mobile | Chromium offline restart, two-tab refusal and focus passed. AOSP upgrades 5 through 9, cold boots, search, delete, Undo and continued typing passed. |
| Contract | Inference, component identity, slots, variants, responsive tokens, Python and static review agree | Partial. The CLI and Python share a Rust projection into hug.surface/1 for public scalar fields, including nullable values and local dates and times. Existing interfaces still have their own representations. |
| Studio | Edit layout and tokens, review diff, undo, save, reopen, reject stale writes, preserve Python | Browser Studio passed token and root layout review, undo, reopen, changed base and stale rejection. Named layout edits, [sibling order](#component-order-in-studio), [moving components between groups](#moving-components-between-groups) and stale move repair passed. Flutter Studio uses the same review session on Linux. See the native rehearsal below. |
| State | Local derived charts, filters, focus, history, optimistic failure and authoritative validation | Web collection workflows passed. Ledger uses declarative arithmetic with local inputs in addition to collection filters and charts. Flutter tested the same calculation primitive. No visual expression editor. |
| Extensions | Installed third party, schemas, target, trust, fallback, Flutter, mobile, HTML, TUI, CLI, ASGI, MCP | Installed ledger-stamp wheel rendered on web, CLI and Linux Flutter. TUI ran in a PTY. ASGI and MCP clients exercised the installed badge. Kotlin locale channel ran on AOSP. Swift handler generated from the installed wheel. iOS compilation and runtime unverified. |
| Progression | Same function through generated form, labels, Studio, components, state, plugin, independent client | See the Ledger walkthrough. The installed progression test kept the same record function through the generated form, Studio, Python composition, plugin and independent client. |
| Ledger | Enter and chart transactions | Accepted $1.25, filtered total, rejected zero and rolled back. Local journals on Chromium, installed Linux and AOSP 35. |
| Bloom | Browse plant photography and schedule reminders on phone | Photo upload and date persisted in a phone viewport. Android bundled photo rescheduled to 19 January 2027 and reopened. No OS notifications. |
| Dispatch | Nested commands, config, progress and automation | Two parcels listed, one packed, JSON and stderr progress checked. Linux installed queue and hub config survived upgrade and rollback. |
| Ink | Responsive editorial typography, artwork and search metadata | Switched illustrated essays and checked description metadata in Chromium. Native Linux and Android emulator switched essays. Search indexing unverified. |
| Pulse | Live updates, disconnect and reconnect | Chromium, installed Linux and AOSP 35 resumed after service interruption. Native polling requires an explicit feed grant. |
| Orbit | Keyboard workspace and custom terminal widget in PTY | PTY recorded movement, toggle, exit and persisted mission. Linux installed PTY repeated the check across versions. |
| Distribution | Branded launcher, icon, splash, runtime, installer, clean launch, upgrade, data and rollback | See the platform matrix. Production distribution remains open. |
| Verification | Installed wheel outside source, Rust, Python, Flutter, Studio, proposals, six interfaces and managed effects | Installed CPython 3.11, wheel and sdist, paired Studio, Rust, Flutter, managed effects, six-interface and HOPE subsets exercised. See commands below. |
| Review | Screenshots, accessibility, timings, blind design review, fixes, canonical sync and independent integration review | Two independent screenshot critiques informed changes. Review approved c483286e at its documented scope after fixes. Follow-up review found no blocking regressions in 1f440f07 through 7c1859df. See the verification record. |

| Platform | Built | Signed | Installed | Device tested | Simulation / blockers |
| --- | --- | --- | --- | --- | --- |
| Linux | Canvas, Pocket, Ink, Pulse, Ledger journal and entry, Bloom visit, plugin, Dispatch and Orbit | Pocket 10–17, Dispatch, Orbit, bundled Ledger and Pulse 1–2 detached test signatures | private prefix | virtual KWin | Signed directory upgrade, offline switch and rollback in Bubblewrap without Python commands. GTK supplied by host |
| Windows | — | — | — | — | requires Windows toolchain |
| macOS | — | — | — | — | requires macOS and Xcode |
| Android | Canvas, Pocket, Ink, Bloom album and visit, Pulse, Ledger journal and entry, plugin | disposable debug key, v2 verified | AOSP 35 | emulator only | x86-64, no physical or store trial |
| iOS | — | — | — | — | requires macOS and Xcode |
| Web | six sites | — | offline cache on two, Pocket upgrade and rollback | headless Chromium and Firefox | simulated phone and desktop, no hosted deployment |

A dash means unverified. Browser viewport emulation never counts as a phone
install. Track clean-host CI separately from local commands.

## First offline run

With the installed CPython 3.11 wheel, run
`python -I browser_tests/unique_apps.py examples/unique NEW_DIRECTORY`.
Headless Chromium passed four cold profile reopens with networking disabled.
Canvas used a mouse at 1320 × 930 and CDP touch at 390 × 844, followed by
undo, redo and keyboard movement. Pocket exercised search, bold selection and
retained editor focus. No interaction issued a request. Navigation to the
assertion took 205 / 184 ms for Canvas and 176 / 600 ms for Pocket in this
single run. These observations are browser simulations only.

## Native experiment

The generated Flutter runner uses the same surface.json asset as the web
build. From a copied example with the development wheel installed, use
`hug build . --platform linux --output NEW_DIRECTORY` or
`hug build . --platform android --android-arch android-x64 --output NEW_DIRECTORY`.
Use a disposable home and Android debug key. The build host needs a cached
Flutter SDK, pub packages and native build tools. Launch the path in
build.json. The offline examples need no endpoint. For connected forms see the explicit
network grant below. Linux can also [bundle a Python group](#private-linux-service) with explicit local grants.

On an isolated AOSP 35 x86-64 emulator, a swipe moved the yellow card from
x=40 to x=207 and it reopened at x=207 after force-stop. Pocket reopened
a new Alpine note with **Heather** rendered in bold. Both cold launches
used an isolated ADB server and a network namespace with only loopback.
Canvas was built from the runner template during development. Pocket used
the installed command. Both used fresh development signing. An isolated
KWin virtual display received a Linux Canvas frame and the client created
its own data directory. Physical device, store signatures and clean OS
installation remain open.

## Development distribution

Use `hug build . --platform web --output NEW_DIRECTORY` for static files.
For native Flutter, select linux, windows, macos, android or ios on an
appropriate build host. Native supports text, headings, rows, columns, the
board, notebook, calculation, illustrated stories, bundled album, forms,
registers, feeds and reviewed Dart widgets with text fallback.
Use a cached Flutter 3.50.1 SDK, the host toolchain and an isolated HOME.
The manual CI matrix builds Canvas and checks local artifacts without
distributing them. It has not run on hosted runners. Offline pub resolution requires a
previously populated cache. Builds are not byte-for-byte reproducible.

Linux emits a tarball with the Flutter runtime, data, executable and
install.sh. Unpack a trusted archive into an empty directory. Run
`./install.sh "$HOME/MyCanvas"`. For an update build with
`--build-number 2` and install from the second extracted archive into the
same directory. Launch "$HOME/MyCanvas/current/canvas". Roll back with
`./install.sh "$HOME/MyCanvas" switch 1`. Keep applications in separate
installation directories. Use only data-compatible builds. App files live
under the user data directory, outside the installation. For signed directory discovery and offline rollback,
see [the generated updater](#updating-from-a-signed-linux-directory).
No data migration is provided. The installer requires GNU utilities and flock. It compares the application ID and data version marker before switching. Use a fresh prefix for older experimental archives without markers.

The Linux experiment built two numbered archives, installed both and
switched back to 1. Each launch mapped the Flutter engine, had no Python
library mapped and preserved the synthetic data on the two switches.
It used the host GTK libraries. This was a fresh HOME on a development
host, not a pristine OS image. Repeat with
`python -I tools/check_surface_linux.py FIRST.tar.gz SECOND.tar.gz`.
Android Pocket versionCode 2 installed over 1 with the disposable debug
key. Search found the original note after restart. Canvas also retained
its position on upgrade. No physical phones were connected.

### Signing boundary

The test APK comes from Flutter's development signing configuration.
Use only a disposable home. Check the artifact with the SDK's
`apksigner verify --verbose --print-certs APP.apk`. For a release, generate
an unsigned runner build with the debug signing assignment removed, align
the APK before signing in a separate organizational signing job, and
verify the certificate against the prior approved build before upgrade.
The iOS runner uses --no-codesign. Device signing, notarization, Windows
installer signing and deployment are unverified. Never put signing material
in the project, output directory or build log.


## Public authoring boundary

See Ledger (`examples/unique/ledger/README.md`) and its
factory (`examples/unique/ledger/design.py`). Call a component explicitly
when generating a document. Its decorator returns the same function.
Composition, slots and variants are Python calls and keyword arguments.
Source inspection reads the original handler without evaluating it.
The trusted design script runs separately. Review surface.json before
sharing. Every string, photo, font, prop and fixture in the projection is
public. Do not use production records. Blank optional fields are omitted.
A string default stays private. The numeric hint comes from source facts.

To try a plain function, copy app.py and its optional app.hug.toml into
a fresh directory. Keep existing designs in their own files.

```sh
set -C
hug inspect app.py:record --surface > surface.json
hug design surface.json
hug build . --platform web --output ../preview
```

Inspection needs no Python interpreter. It projects the named public
function, title, button, field order, labels, hints and text rows. It
supports text, integers, floats, booleans and public text choices. Both paths refuse required
private inputs with current inspection evidence. Regenerate older inspection
JSON before use. Duration units and non-plain validation beyond Range and Length
need an explicit interface. A TextArea annotation supplies the row count
unless presentation settings override it. No route is inferred. Use
`hug.surface.from_inspection(facts)` on the parsed output of
`hug inspect app.py:record --presentation --json` for the same document.
To compose just the form in Python, call
`hug.surface.inferred(facts, action="/api/record")` only after defining the
same-origin endpoint and its validation and authorization. Native builds
require a separate appId and a lowercase letters-only name (change
`print-run` to `printrun`). Disconnected forms stay in preview mode.
Run `python -I browser_tests/unique_projection.py "$TMPDIR/projection-images"`
to check field values, omission of blanks and server rejection over ASGI.

Studio field overrides use the form key and parameter, such as
`record.label`. Edit a label or hint and switch text to multiline input.
Changing a field's binding, type, required flag or action requires editing
the base. Keep keys stable when regenerating a document. After a change
from text to number, Studio ignores the incompatible saved text control
and warns. Choose Inherit to clear it before saving. Labels remain intact.

For a row or column root run `hug design surface.json` from its directory
with the matching Linux Flutter Studio wheel. Ctrl+S reviews the draft.
Choose Save to apply the reviewed change. Review undo also requires Save.
Use `hug design --web surface.json` with either Studio package for browser editing. Studio previews inert blocks,
saves a style file after diff review and warns if the base changed.
Review undo and Review redo preview saved revisions. Inspect the diff and
choose Save to move through history, including after closing either editor.
Discard draft restores the current saved view without a write. Editing and
saving from an earlier revision replaces the redo branch.

Studio keeps up to 20 previous changes as exact style file bytes under
`~/.hug-studio-history`. These local SQLite files can contain old labels,
hints and asset names. They are outside the project and application bundle.
Studio stores neither Python source nor unreviewed drafts there. Set
`HUG_STUDIO_HISTORY=off` before launch for in-memory undo and redo. To
remove local history, close Studio and remove the history directory.
Moving or replacing the base file can start a new history. A changed base
or style detaches incompatible revisions. If another Studio saves while
a review is open, reopen and check the current files before editing again.
An interruption between the style write and history commit can detach the
history. The style document remains authoritative.

Empty token fields inherit. Add a key to any nested row or column to edit its direction separately.
Missing keys are ignored and listed for review. Choose Inherit to remove one. Regenerate the base, inspect the diff and rebuild
into a new directory. Never run untrusted design scripts or plugin builds.

Use six-digit hex for paper, ink, accent, darkPaper, darkInk, darkAccent,
hover and focus. Check both foreground/background pairs. Use whole pixels
for gap, breakpoint, radius and border. The web host also takes font,
gradient, shadow and duration as constrained CSS values and honors reduced
motion. Adjacent fontFile TTF and backgroundImage PNG/JPEG assets must be
regular files up to four MiB. Native supports the palette, packaged TTF,
font fallback list, background image, gap and responsive breakpoint.
See the portable control styles below for the supported CSS subset.

Browser collections use local storage by origin, app name and stable key.
Use a private profile and separate origin per app. Register persistence
is opt-in and suitable only for a personal journal. A stale tab must copy
edits before reloading. Concurrent write serialization needs Web Locks.
Wait for save confirmation before closing. Offline installation caches the
public shell only. The API stays online. A server failure can mean an
unknown write outcome. Verify it before another attempt. This projection
does not grant authorization or replace managed action confirmation.

## Native Studio rehearsal

On Linux with the installed Flutter pair, PyGObject, AT-SPI, KWin Wayland
and Spectacle, use a short home-backed TMPDIR and run from the checkout.

```sh
/usr/bin/python3 -I designer/flutter/rehearse_surface_native.py "$(command -v hug)" examples/unique/ledger/surface.json --screenshot "$TMPDIR/studio.png"
python -I -m unittest discover -s designer/tests -p test_surface_session.py
```

The rehearsal runs on a private virtual compositor and session bus. It edits a
copy, saves a nested layout and palette change, reviews and applies undo,
saves again, reopens, retains a refused draft and rejects a stale save. It compares source bytes and a handwritten Python
file. The preview shows structure and palette only. Save before closing the
native window. Unsaved drafts are lost on exit. Saved undo and redo persist when local history is available and enabled.

## Repeat the evidence

Use a fresh environment with the built Hug and Studio wheels, Playwright
Chromium, pexpect, Starlette and uvicorn. Set ROOT to the absolute source
checkout. Use a new home-backed temporary directory and disposable profiles.

```sh
export TMPDIR="$HOME/.cache/hug-trials"
mkdir -p "$TMPDIR"
trial=$(mktemp -d)
cp -R "$ROOT/examples/unique" "$trial/apps"
cd "$trial/apps"
for name in ledger pulse ink bloom; do
  (cd "$name" && hug build . --platform web --output site) || exit 1
done
python -I "$ROOT/browser_tests/unique_workflows.py" "$trial/proof"
python -I "$ROOT/browser_tests/unique_apps.py" . "$trial/offline"
python -I "$ROOT/browser_tests/unique_studio.py" ledger/surface.json
python "$ROOT/browser_tests/unique_failures.py"
```

The browser workflows use ports 8731–8734. Use another fresh copy for
plugin verification (`examples/unique/plugins/README.md`). The second
offline trial included stale-tab checks. Its four elapsed times were
356, 202, 876 and 658 ms in the order above. These include automation
and are observations, not performance budgets.

Run `cargo test --locked --workspace`, `cargo test --locked --manifest-path designer/Cargo.toml`,
`python -I -m unittest discover -s tests -p 'test_surface_documents.py'`,
`python -IB tools/check_wheel.py DIST`, `python -I designer/tools/check_install.py PAIR`
and `python tools/hope_index.py ../HOPE 966e223`. DIST holds the wheel and
source distribution. PAIR holds the two wheels. The framework Flutter
suite passed 344 with one skip. Studio passed 479 Flutter tests and built
on Linux. These suites exercise the existing hosts. They do not substitute
for the separate application trials.

Blind screenshot reviews identified pocket editor duplication, card
occlusion, unclear amount units, missing monitoring scale and care
actions. The revised apps split reading from editing, raise selected cards,
show USD, label the sample window and add a care action. Independent
integration review identified private fields in builds, incorrect default
submission, ambiguous failures and lost stale edits. The installed
failure and offline scripts and document tests cover these cases.
A full accessibility audit, clean OS testing, arbitrary Python bundling,
verification of installers outside Linux and unattended updates remain open.


## Follow-up verification

After the second independent review, local storage uses getRandomValues
for revisions even on plaintext LAN origins. Service workers still require
a secure context or loopback. A server-accepted submission with a failed
local write now blocks resubmission. The failure script covers that case,
a simulated LAN origin and dark notebook colors. The generated Flutter
test covers an empty board and keyboard movement with undo. Run
`flutter test --no-pub` in the generated runner. These changes postdate
the independent review of 6c5c900b.

From another empty directory with the plugin installed, run
`python "$ROOT/browser_tests/unique_progression.py" "$ROOT/examples/unique/ledger"`.
The script creates a new ledger directory, generates two forms, submits
the same transaction to each, reviews a Studio diff and exercises the
plugin and independent frontend. The browser Studio edits only the
sidecar. The test also simulates an external source edit and checks that
the editor refuses a stale save.

Run the Linux archive check again with
`--without-python --screenshots NEW_DIRECTORY` on a merged-usr Fedora
host with bubblewrap, KWin and Spectacle. Only the private display is
captured. The installer and app receive an allowlist of shell tools,
empty home, no host network and no Python commands. Host GTK and graphics
libraries remain available. The test checks a saved card through both
upgrade and rollback. A separate ordinary run checks the process mappings.

The Windows builder needs Inno Setup 6 with ISCC.exe on PATH. It compiles
a per-user installer and shortcut. On macOS pkgbuild creates an unsigned
component package. Test each on its own disposable host before distribution.
The iOS build stops at an unsigned application. Its launch images depend on
the Flutter template. Hosted CI and all three hosts remain unverified.

For external Android signing choose `--platform android --unsigned`. Review
the application ID, version code, permissions, runtime and any trusted
widgets in the runner. Pass only the unsigned APK to an isolated signing
job. Keep signing keys out of worktrees. Example commands for that job
use an externally supplied organizational keystore and interactive prompts.

```sh
zipalign -P 16 -f 4 app-release.apk aligned.apk
apksigner sign --ks "$ORGANIZATION_KEYSTORE" --out signed.apk aligned.apk
apksigner verify --verbose --print-certs signed.apk
```

Compare the signing certificate with the approved upgrade identity. For
a rollback, build the prior compatible source with a higher build number
and the same approved identity. Rehearse retention before release. No
production signing, notarization, store submission or deployment was run.

A local rehearsal produced an unsigned x86-64 Canvas build 6, confirmed
the missing signature, aligned a copy and signed it with a one-day test
key. Android verified both v2 and v3. That key was discarded. The signed
copy was never installed and has a different identity from the emulator
upgrade tests. The Android journal trial displayed US Dollar from Kotlin
on an AOSP 35 emulator. The server extension trial used MCP 1.30.0, a
real stdio client, ASGI lifespan and the installed CLI.

## Reviewed scope and follow-up

Independent integration review approved c483286e within the documented
scope. The following refinements came after that review. Windows packaging
now requires HUG_MSVC_RUNTIME set to the matching licensed x64 Microsoft
CRT redistributable directory. It copies the three runtime DLLs before
running Inno Setup. The macOS component manifest disables relocation and
bundle version checks for explicit replacement. Neither change has run on
a target host. Check upgrade and rollback on clean VMs before relying on
either. The selected story inherits its foreground and navigation hover
colors use the configured token.

For an automated scan, serve from a fresh copy with a site directory built
for each graphical example. Run
`python "$ROOT/browser_tests/unique_access.py" /path/to/axe.min.js NEW_DIRECTORY`.
The local trial used axe-core 4.14.1, headless Chromium, reduced motion,
one Tab and widths 390 and 1320. The twelve initial views had no reported
violations or horizontal overflow. This does not test screen reader speech,
other browsers or every workflow state.

## Local calculations

Use `hug.surface.calculation` in a row or column to bind sliders to
derived values on the web or Flutter. Each instance owns its inputs.
Outputs reference the input names even when other instances use the same
names. An expression is an integer, an input name or a list containing
an operator and two expressions. The operators are addition, subtraction
and multiplication. There is no Python evaluation or API route. Reloading
resets the scenario. Revalidate any future submission in Python.

```python
from hug.surface import calculation

budget = calculation(
    "Print run",
    inputs={"copies": {"label": "Copies", "min": 1, "max": 200, "initial": 40}},
    outputs={"Margin (USD)": ["*", "copies", ["-", 30, 12]]},
)
```

Use 1–24 named inputs and 1–24 labelled outputs. Each slider allows up
to 10,000 unit steps. Constants and endpoints are bounded to one million
in magnitude. Validation rejects trees deeper than eight operations and
conservatively bounds intermediate integers for exact browser arithmetic.
See Ledger for independently adjustable prices and costs. The complete Ledger journal includes the calculation component and
uses the same ASGI route on web and Flutter.

The later Ledger trial changed Copies from 40 to 41 by keyboard. Margin
changed from 720 to 738 and reset to 720 without an API call. Focus stayed
on the slider. The Flutter widget test exercised the same nested expression
with a smaller range and checked reset. The native test ran in a generated
runner using the updated Dart sources. The earlier Android and Linux
application archives predate this calculation component.


Use descriptive output labels such as `Year 2027` in calculations. Bare
JavaScript array indices are rejected because the browser would reorder them.

## Linux Studio and distribution follow-up

The installed Linux pair with Studio d5c883ba passed the native rehearsal
above, both session tests, browser Studio and the Ledger progression. The
staged Flutter suite passed 480 tests, including repeated Ctrl+S after
asynchronous review and refusal of an unreviewed save. Rust passed 746
framework and 316 editor tests. Python surface, managed and uniqueness
suites ran 28, 84 and 12 tests with 1, 6 and 3 skips respectively.

The independent review of c483286e through a4e038de requested focus,
slider announcements and hover contrast fixes. These landed in d5c883ba
after review. Widget semantics now report the slider's label, integer value
and next value. Chromium exercised selected and unselected navigation,
reset contrast and negative ranges with two independent calculations.
The four repeated Canvas and Pocket browser offline trials took 107, 95,
290 and 308 ms. All six workflows and twelve initial axe views passed again.
The Windows missing-compiler check used a simulated host only.

To rehearse Android signing from a trusted unsigned build directory run
`python -I tools/check_surface_android.py OUTPUT "$ANDROID_HOME/build-tools/36.0.0"`.
This checks the package ID and version against build.json, aligns a copy,
signs it with an ephemeral key and verifies alignment and v2/v3 signatures.
The command discards its key and signed copy. The local run used the earlier
Canvas build 6. The manual workflow includes this check but has not run.

## Mobile channel follow-up

The installed ledger-stamp 1.1.0 wheel supplies Dart, Kotlin and Swift in
addition to JavaScript. See mobile method channels (`examples/unique/plugins/README.md#mobile-method-channels`).
The Linux CLI built the unsigned Android receipt from the installed Dart
and Kotlin resources. A disposable signature rehearsal passed, then a
separate debug-signed copy installed and cold-launched on a fresh isolated
AOSP 35 x86-64 emulator. The accessibility dump and screenshot both showed
US Dollar. The activity launch reported 842 ms. The simulator had no
external network, physical USB or display access.

The Swift handler was injected into an actual Flutter 3.50.1 iOS runner
template. Generation is the only local evidence for iOS. A manual CI step
builds the plugin on a macOS host. That step has not been run. The installed
surface suite passed 28 with one skip, bundle tests passed nine, and the
updated plugin passed Ledger progression, browser, CLI, ASGI and stdio MCP
checks. The mobile bridge and signing checks postdate the independent
review of a4e038de.

## Launcher artwork and repeated widgets

Choose `panels`, `note`, `leaf`, `angle`, `tide` or `wave` for the
`icon` token in Python or Studio. Panels is the default. Existing trial
documents without an icon still load. To retain the previous example
artwork after rebuilding, regenerate from the example design script or
set the token explicitly. A custom mark uses eight rows of eight pixels,
separated by single spaces. Hashes draw in paper and dots in accent.

```python
tokens = {
    "accent": "#29314c",
    "paper": "#fcf6ec",
    "icon": "........ ...##... ..####.. .##..##. .######. .##..##. .##..##. ........",
}
```

The web manifest, native launcher assets and mobile launch artwork use
the same mark. Rebuild to see asset changes. The six example scripts
regenerated their documents and produced byte-identical web icons to the
previous trial. A unit test checks a custom mark and renaming the project.
Repeated widgets must agree on schema, targets and trust for the same tag
because the host binds code once per tag.

Independent review through 68aa990a found a remaining keyboard focus loss
on the native layout dropdown and a possible missing Android SDK command
on CI. Revision 9a33b142 uses stable focus nodes for named and root layouts
and an explicit SDK path. All 482 Studio Flutter tests passed, including
Tab, Enter, Down, Enter and Ctrl+S on each layout. The subsequent icon and
repeated-widget changes were outside that review.

## Source projection rehearsal

The independent review of 68aa990a through 13cd64a8 reproduced a
Studio lockout after a parameter changed type, lost rules and units,
a private-input mismatch and incomplete native naming guidance. The
follow-up d1a968be handles these cases. That revision has no independent
approval. Current source evidence includes the private-input flag when
needed. Regenerate older facts before projecting. Choosing a different
control cannot replace the Python binding.

The d1a968be wheel passed the offline install check. A Linux preview of
print_run launched on isolated KWin without touching the import sentinel.
Flutter analysis and four generated widget tests passed. Both Studio
hosts edited a field and reviewed a diff. After removing a redundant
AT-SPI tap on the focused token, the native save, undo, reopen and stale
write rehearsal passed three consecutive times. The installed Ledger
journey, independent frontend, CLI, ASGI and MCP plugin trials passed.

The combined run covered 244 Python tests with 15 skips, the Rust
workspace and Studio suites, Clippy, the HOPE index at 966e223 and
483 Flutter Studio tests on the unchanged Flutter assets. Chromium
reported zero axe violations or horizontal overflow in twelve views.
Canvas desktop and phone viewport offline restarts took 361 and 244 ms.
Pocket took 740 and 833 ms. These are single observations including
automation. The original Android captures predate these form changes. Apple and
Windows deployment remains open.

## Native form network grant

A route in a document is not permission to contact a host. For each distinct
connected form route, pass `--trusted-action https://example.org/api/record`
to the native builder. It matches the path exactly and compiles the reviewed
destination into the runner. The build receipt lists these public URLs under
formEndpoints. The CLI refuses extra, duplicate and missing grants, query
strings, fragments and embedded credentials. Use only a host you trust with
every field in every form bound to that route. The Android builder adds
Internet permission and macOS enables outbound client access for these apps.
A reviewed plugin runs with the app's privileges. These grants govern the
built-in submitter and do not sandbox arbitrary plugin code.

See Ledger's entry screen (`examples/unique/ledger/README.md#connect-a-native-entry-screen`).
A test-only HTTP destination must use 127.0.0.1 and an explicit port. For
remote use, provide HTTPS with a system-trusted certificate. No bearer
credential, browser session or authentication flow is bundled. The server
remains responsible for authorization and effects. This client handles
public submissions and displays the successful JSON response, including
all its public fields. Limit responses to 64 KiB, or return HTTP 204.
Do not include sensitive information. Form inputs and results stay in
memory. Redirects are refused. A timeout, disconnect or unrecognized reply
requires checking the outcome before retrying. This in-memory guard is not
an idempotency guarantee. Use authoritative reconciliation for effects.

On Linux, set PYTHON to the absolute installed environment interpreter.
LEDGER is an isolated writable copy with site already built. BINARY is
the absolute path of the trusted ledgerentry executable. CAPTURE must be
new. The test requires system AT-SPI, KWin and Spectacle. Run in a fresh
network namespace with only loopback. The harness starts its own display.

```sh
unshare -Urnm bash -c 'ip link set lo up && exec "$@"' _ \
  /usr/bin/python3 -I tools/check_surface_forms.py \
  "$PYTHON" "$LEDGER" "$BINARY" "$CAPTURE"
```

The isolated Linux run verified Python rejection, draft retention, an
accepted negative amount, HTTP 307 refusal and a lost response after the
server read the body. Android AOSP 35 x86-64 accepted 2.75 as 275 cents
after rejecting zero. Removing the loopback mapping exercised the unknown
outcome state. These were development builds. No public service was used.

### Review follow-up for connected forms

The independent review of 13cd64a8 through 28484f54 requested changes.
Switching a row to a column destroyed its state and allowed a second
submission after a lost response. The native renderer now uses a single
Flex subtree across breakpoints. Generated widget tests rotate both
pending and uncertain submissions. They check that the draft, arithmetic
and collection state survive. They also test feedback above a simulated
keyboard and refuse input changes during submission. The test failed on
the previous renderer with the bottom of the feedback at 374 logical
pixels in a 355 pixel viewport.

Web and native plain forms now accept an empty HTTP 204 success. The
browser also requires explicit acknowledgement after an uncertain write.
Browser tests exercise a dropped connection, HTTP 500 and 503, optional
fields, a rejected out-of-range integer and the optimistic journal rollback
path. Stale text controls ignored after a base type change produce a build
warning. Source projection refuses conditional requirements, positive
dependencies and references. The CLI warns when inspection has caveats.
Review the full inspection before attaching any route. A client lock is
local to the current view and does not replace server checks.

The Linux network test uses a locally started ASGI service. It checks two
HTTP posts in the service log, then starts a separate HTTP stub for
redirect and loss after receipt. Run the generated suite in the runner
with `flutter analyze --no-pub` and `flutter test --no-pub`. The hosted
workflow was edited locally and has not run.

The AOSP 35 emulator installed Ledger entry build 4 over build 3 with
the disposable development identity. With the keyboard open, the editable
amount kept focus after rejection. UI Automator read both 275 cents after
correction and the uncertain outcome after removing the port mapping.
The server recorded exactly two POSTs. After closing the keyboard the
acknowledgement button was visible. An earlier emulator restart after
build 2 left package metadata with a missing application path. This trial
does not establish retention across an emulator reboot. Ledger entry
intentionally keeps no persistent draft. The native form rehearsal did
not test remote TLS, authenticated submissions or physical phones.

## Offline native collection checks

Pocket, Canvas and Bloom keep their original JSON list format. Wait for
the save confirmation before closing. A newer pending edit replaces queued
intermediate writes. The client compares the last opened or saved contents
under an advisory lock, flushes a same-directory temporary file and renames
it into place. New Linux runners set a private creation mask. Local storage
is plaintext. The lock protects cooperating instances of the new runner.
Keep old clients closed during an upgrade. The check is not a transaction
with external editors and does not guarantee power-loss durability.

If another writer changed the file, select **View unsaved copy** to copy
the in-memory JSON before closing. Reopen to see the other version.
A damaged or incompatible file stays untouched. Restore a compatible
backup and choose **Retry opening**. The app does not create a backup or
merge records automatically.

On a new AOSP 35 x86-64 virtual device, the archived Pocket 5 APK saved
Orchard with bold Apricot. After sync, guest power-off and cold launch
without snapshots, both the title and markup remained. Pocket 6 installed
over 5 with the same disposable development identity. The updated note
`**Apricot** harvest` reopened after another cold boot. The build 6
manifest had no INTERNET permission. A previous interruption in another
emulator left a different app unavailable. This test demonstrates orderly
shutdown and restart only.

The Linux harness uses two trusted archives built with build numbers 5
and 6. Build 5 used the 913f2fb0 wheel. In an empty profile on a private
KWin compositor, with Python commands hidden from the application, it
wrote the old file, upgraded, edited the note and rolled back. It then
switched forward, simulated another writer and a truncated file, and
confirmed recovery. Run with a home-backed TMPDIR on a merged-usr Fedora
host with Bubblewrap, system AT-SPI and Spectacle.

```sh
/usr/bin/python3 -I tools/check_pocket_linux.py pocket-5.tar.gz pocket-6.tar.gz "$TMPDIR/pocket-check" --without-python
```

### Native notebook controls

At 760 logical pixels of available width, the note strip becomes a list
with excerpts alongside the editor. Use Ctrl (Command on macOS and iOS) with F
for search or N for a new note while working in the notebook. Enter in
search selects the first result. Select body text and use Ctrl/Command+B
or I to toggle bold or italic. Read renders simple, non-nested spans.
Confirm deletion in the dialog. Undo and Redo in the toolbar include
note creation and deletion and restore the affected note. The toolbar keeps
up to 60 changes until close. It groups consecutive single-character
length changes within 800 ms in one field. Keyboard text undo stays
local to the open field. Only the current collection is persisted.

An independent review of 28484f54 through 36aa8fa1 confirmed the earlier
resize, dependency, HTTP 204 and Studio warning fixes within the tested
scope. It found that field undo could copy text between notes. Regression
tests reproduced the overwrite for title and body on both Linux and
Android widget targets. The repair resets Flutter field history on note
or snapshot changes and keeps it through resize. Tests also cover search
from Read mode and undoing deletion after 65 typed characters. A busy
file lock gets three bounded retries. A crash can leave a plaintext
snapshot in a private `.hug-write-*` staging directory. Protect the entire
app data directory as sensitive. Local storage is not encrypted by Hug.

A separate Linux trial upgraded build 5 to 7 and rolled back. AOSP
upgraded 6 to 7, filtered by body text, appended “today” and reopened
the new edit after guest power-off. Delete and Undo restored the note.
Those builds predate the field undo repair. For another build, pass its
number via `--current-build` to the Linux harness.

Pocket 8 upgraded from 7 and reopened “Apricot harvest today at dawn”
after another orderly AOSP shutdown. Toolbar Undo reverted an edit to
a second note. Injected Android Ctrl+Z did not undo the control edit,
so the shortcut evidence is limited to widget tests. Linux 5 to 8 and
rollback also passed. Independent review confirmed the cross-note fix
and identified a disconnected input client after switching focused fields
and a redundant history entry when a typing burst cancels itself.
The follow-up uses fresh focus nodes per field generation, checks that
text input reaches the file after two New note shortcuts and after a
toolbar Undo, and drops empty history entries. Use builds newer than 8
for these fixes.

### Native reading and notebook evidence

The Flutter story renderer displays the public paragraphs and alt text
alongside two-colour tidal prints. It retains selection across width
changes and offers numbered buttons and Left and Right navigation.
The narrow layout puts the print above the text. A wide spread needs
at least 740 logical pixels and the configured breakpoint (default 760).
The illustration is specific to coastal stories. There is no automatic
image synthesis from descriptions.

Linux Pocket 9 passed upgrade from 5 and rollback with Python hidden.
A separate installed Xwayland trial saved two titles after consecutive
Ctrl+N commands and focused search with Ctrl+F. AOSP upgraded 8 to 9.
Toolbar Undo left the software keyboard open, the next text arrived
without refocusing, and switching notes kept the keyboard active.
The next edit reopened after an orderly cold boot. The browser rehearsal
also checks deletion and undo across notes, retained formatting selection,
65 typed characters, stale drafts and refusal of malformed or newer data.

### Verified local Linux releases

A Linux build now writes a companion `.tar.gz.release` file. Its four
ASCII lines contain `hug.linux/1`, the reverse-domain app ID, the decimal
build number and the lowercase SHA-256 digest of the compressed archive.
Every line ends in LF. The build receipt includes the digest and file name.
Neither the digest nor the receipt authenticates a download on its own.
Identical staged files, executable bits and installer produce a stable
archive with the same Python and zlib versions. The renderer toolchain
may still generate different binaries across builds.

Review the archive and its identification before signing. In a separate
organizational job with an approved key, sign only the reviewed record.
Here is a disposable local trial using an empty, private test directory.
Never include the private key in distribution files.

```sh
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$scratch/trial.key"
openssl pkey -in "$scratch/trial.key" -pubout -out "$scratch/trial.pem"
openssl dgst -sha256 -sign "$scratch/trial.key" -out pocket-10.tar.gz.sig pocket-10.tar.gz.release
```

Use a trusted copy of `python/_hug_dev/surface/verify-install.sh` from Hug
and an independently pinned verification key. Obtain the expected app ID
and release number through a trusted channel. Do not use a verifier or
public key supplied alongside an untrusted download. The recipient needs
OpenSSL, tar, gzip and the Linux installer utilities, including sha256sum.
Run from a private directory, with a private installation prefix.

```sh
sh "$ROOT/python/_hug_dev/surface/verify-install.sh" org.hugtrial.pocket 10 pocket-10.tar.gz pocket-10.tar.gz.sig "$scratch/trial.pem" "$HOME/MyPocket"
```

The verifier stages a copy, reconstructs the record from the requested
identity, version and staged bytes, and checks the detached signature
before extracting code. It then checks application and data markers and
invokes the existing installer. Only accept a publisher trusted to run
code as your user. Repeat with the approved next build for upgrades or
explicitly select an earlier signed, compatible build for rollback. This single-archive verifier has no release discovery or key rotation.
The installer trusts the contents of the private install directory.
Close running clients before switching.

For a two-release trial, place each detached signature beside its archive
with the additional suffix `.sig`. Run the following on a supported host.

```sh
/usr/bin/python3 -I tools/check_pocket_linux.py pocket-10.tar.gz pocket-11.tar.gz "$TMPDIR/signed-check" --previous-build 10 --current-build 11 --verify-key "$scratch/trial.pem" --without-python
```

### Updating from a signed Linux directory

`hug build . --platform linux --build-number 14` emits an app-specific
updater beside the tarball. The `updater` field in `build.json` names the
file. For Pocket this is `pocket-update.sh`. Give recipients a **trusted
copy of the updater** and the publisher's public key through a trusted
channel. A signature on an archive does not authenticate an adjacent shell
script. The updater includes the reverse-domain application ID, launcher
name and minimum build for discovery. Keep the original trusted updater
when installing newer builds of the same application.

Use an absolute private prefix dedicated to the application. Close the
app before switching. Back up your user data separately. The updater
requires the Linux installer tools, OpenSSL, GNU coreutils including
`sync`, GNU tar, gzip, diff and flock. No Python interpreter, network
service, background scheduler or desktop registration is needed.

For each build, place `pocket-N.tar.gz` and `pocket-N.tar.gz.sig` together
in a local release directory. The signature covers the four-line record
described above. Publish the signature to the directory first, then rename
the complete archive into place. Reserve `pocket-*.tar.gz` for builds
numbered with one through eighteen decimal digits, starting at 1 without
leading zeros. Discovery compares numbers numerically and fails on
malformed names or an unsigned or invalid newest release. It never
silently falls back to an older release.

Here FEED initially contains only signed build 14. PREFIX is a fresh
private folder. KEY is a trusted public PEM file. UPDATER is the trusted
launcher produced alongside build 14.

```sh
sh "$UPDATER" "$PREFIX" "$KEY" check "$FEED"
sh "$UPDATER" "$PREFIX" "$KEY" apply "$FEED"
"$PREFIX/current/pocket"
# Close Pocket. Make signed build 15 available in FEED.
sh "$UPDATER" "$PREFIX" "$KEY" check "$FEED"
sh "$UPDATER" "$PREFIX" "$KEY" apply "$FEED"
# These switches also work offline with FEED removed.
sh "$UPDATER" "$PREFIX" "$KEY" switch 14
sh "$UPDATER" "$PREFIX" "$KEY" switch 15
```

- **Check** verifies a staged copy and reports current, held and verified
  builds. It can create the prefix and lock file and remove abandoned
  updater stages. It does not activate, cache or pin an update.
- **Apply** rechecks the chosen release under the installer lock. It
  pins the exact public key file and application identity, caches the
  verified archive and signature in `.updates/N`, installs the bundle in
  `N` and replaces the `current` link atomically. Keep these private files.
  The updater never runs an installer from the feed. A repeated build
  must match the cached signed bytes and installed files. A directory
  older than the highest stored build is refused.
- **Switch** rechecks a cached signature and bundle before activating an
  explicitly chosen build. Choosing an older build puts updates on hold,
  even when a new release arrives. While held, apply verifies and caches
  the release or repairs a damaged copy, then exits with a hold message
  and leaves the launcher alone. Switch to the highest stored build to
  resume. App data stays outside the prefix. Only data version 1 is
  supported. No data migration or key rotation is performed.

**Moving an existing installation.** Include the currently installed
release and its signature in FEED alongside the newer signed release.
The updater compares the older signed files with the installed bundle
and saves a rollback copy before activating the new one. The old release
can predate the discovery floor. If a higher build was already installed
before adoption, the older active build is treated as a deliberate hold.
An older cache without an identity marker needs a matching public key and
active application marker for adoption. An unsigned prior build with no matching
signed archive cannot be adopted. Keep its original directory separate
and use a fresh private prefix for the signed installation.

**Recovery.** Retry apply after an interrupted update. A damaged cached
pair can be replaced from a valid signed feed. If the active build directory
is missing, switch to a verified cached build. If both the active directory
and its cache were lost, apply a matching signed release from the feed. If existing files differ,
close the app, preserve the suspect numbered folder outside the prefix,
then switch to that cached number to recreate it. Never move user data
or the key pin. An unexpected application or data version requires
investigation before any switch. The cache is retained until the owner
removes the installation. Reserve space for the archives, unpacked
versions and temporary copies. Do not mix manual changes or the legacy
installer with a prefix managed this way.

### Linux update evidence

The first independent review through 7089f6f1 reproduced missing rollback
coverage for earlier installations, failed recovery from a missing active
build, incomplete cache entries and ambiguous holds. Revision e45460c9
added adoption, missing-build recovery, staged cache repair, explicit
holds and cleanup of interrupted stages. The test suite also killed a
disposable updater immediately before its launcher rename. The previous
build still ran and the retry activated the next one. This test does not
simulate power loss.

Pocket builds 14 and 15 were created by the installed e45460c9 wheel.
Both release records used one disposable signing identity. The generated
build-14 updater installed 14, upgraded to 15, then switched to 14 and
back to 15 after removing the entire feed. A private KWin session in
Bubblewrap with Python hidden preserved **Apricot** and the edit adding
plum. The test also retained a conflicting draft and recovered a restored
backup. This is a fresh user profile on a development host with host GTK.
The generated command was also exercised with signed builds 12 and 13.

A separate prefix used the single-archive verifier to install build 14.
The build-15 updater adopted it, installed 15 and rolled back offline
after moving the active directory away. Restoring 15 matched all original
files. It rejected a truncated archive and repaired it from the signed
feed, then refused to advance a held release without an explicit switch.
The Canvas Linux workflow step passed locally with two clean builds and
disposable keys. The hosted workflow has not run.

Run the following with absolute paths to the two builds and both detached
signatures beside their respective archives. Supply the corresponding
public key, a trusted launcher and a fresh capture directory.

```sh
/usr/bin/python3 -I tools/check_pocket_linux.py "$V14/pocket-14.tar.gz" "$V15/pocket-15.tar.gz" "$TMPDIR/verified-switch" \
  --previous-build 14 --current-build 15 --verify-key "$KEY" \
  --updater "$V14/pocket-update.sh" --without-python
python -I -m unittest discover -s tests -p test_surface_linux_release.py -v
```

### Verification record through 7c1859df

Local hug3 at 1f25d646 is an ancestor. HOPE 966e223 adds two indexed
drafts. The latest independent review found no blocking regression in
the editor and packaging follow-up. It identified an extra undo step
in a simulated composition sequence where the final text arrives after
compositionend. Chromium passed real composition events via its debugging
protocol. Firefox, Safari and physical keyboards on Android remain
unverified. The earlier emulator key injection did not demonstrate
Ctrl+Z. The Android toolbar and Flutter keyboard tests are separate.

The installed Linux trial verified four release signatures in order
10, 11, 10 and 11. The two archives used one disposable identity.
No private key was retained. All four runs preserved the note.
The trial also exercised conflicting edits and damaged-file recovery.
The fresh Ink Linux install opened both essays with Python hidden.
The AOSP build 1 accepted title taps and retained selection on rotation.
Those captures predate the assistive-technology fix that labels the
selected button and separates the title announcement. The updated
25-test suite checks the labeled controls in both Linux release runners.

The combined local checks covered 748 Rust tests and Clippy with warnings
denied. The installed wheels passed the 38 surface, 84 managed, 12 storage
uniqueness, 42 HOPE, 18 use-contract, four parity, nine bundle and three
Studio session tests. Run the session fixtures once with the app and MCP
extras, then exercise the missing-app case without the renderer. The Flutter
clients passed 344 tests plus the separately run installed-wheel document
test, 63 runtime tests and 11 picker tests. Studio passed 483 Flutter tests
and compiled on Linux. The paired installation passed an inert Studio
preview and live quote. The Studio wheel in the trials was the earlier
compatible build. To repeat the additional checks on Linux, follow
Flutter build preparation (`flutter/BUILD.md`) and use disposable output
directories with the installed packages on PATH.

```sh
cargo test --workspace --locked -j4
cargo clippy --workspace --all-targets --locked -j4 -- -D warnings
for pattern in surface managed unique hope use_contracts parity_matrix bundle fixture_sessions; do
  python -I -m unittest discover -s tests -p "test_$pattern*.py" || exit 1
done
python -I tools/hope_index.py ../HOPE 966e223
(cd flutter && HUG_PYTHON="$(command -v python)" flutter test --no-pub)
python -IB designer/flutter/build.py --controls flutter/lib/controls.dart --out "$TMPDIR/studio-check" --platform linux
python -IB flutter/test_runtime.py
python -IB flutter/test_project_picker.py
```

The combined checks do not establish a production release. The public
scalar projection still covers a subset of the existing application
contracts. Richer projects continue to use their existing interfaces.
Native builds require supported node kinds. Connected actions use a separate service unless bundled on Linux. Linux supports on-demand local discovery. No background updates run. The platform table
distinguishes local results from hosted and physical-device checks.

### Pulse monitoring

Pulse (`examples/unique/pulse/README.md`) uses one feed declaration on
web and native clients. The optional adaptive scale keeps low readings
visible and the label shows the current ceiling. The default remains
0–100. For native builds, review each polling route separately from form
actions. The receipt lists feedEndpoints. The packaged monitor requires
a running service and stores no history on disk.

With a disposable copy of Pulse in APP and empty output paths, run the
following from the source root with the wheel installed. The system
interpreter needs the same isolated desktop tools as the other native
checks. Keep loopback port 8732 free.

```sh
hug build "$APP" --platform web --output "$APP/site"
hug build "$APP" --platform linux --output "$RUN/linux" --build-number 2 \
  --trusted-feed http://127.0.0.1:8732/api/sample
/usr/bin/python3 -I tools/check_pulse_linux.py "$(command -v python)" \
  "$APP" "$RUN/linux/pulse-2.tar.gz" "$RUN/desktop"
```

The installed Linux test exercised pause, reconnect, denied access,
redirect refusal, the 16 KiB limit and manual recovery through AT-SPI.
Chromium covered the same response failures. The generated Linux project
passed analysis and 29 Flutter tests. A disposable x86-64 AOSP 35 guest
upgraded from build 1 to 2 with a development signature. The service
resumed after a simulated outage on a private loopback mapping. The
request count held at 59 during Pause and 63 while backgrounded in
three-second observation windows. These are emulator observations.
No physical phone, production signing or remote HTTPS service was used.

### Installed Ledger journal and monitoring follow-up

Both clients now build directly from their existing documents. The public
Ledger function is unchanged. Build from Ledger (`examples/unique/ledger/README.md`)
in a disposable APP directory with the server stopped. Use the trusted
tarball from that build. First build the service's static files with
`hug build . --platform web --output site` in APP if absent. From the
checkout run the following command.

```sh
unshare -Urnm bash -c 'ip link set lo up && exec "$@"' _ \
  /usr/bin/python3 -I tools/check_surface_forms.py --journal "$(command -v python)" \
  "$APP" "$APP/journal/ledger-1.tar.gz" "$RUN/ledger"
```

The Linux virtual desktop test rejected zero, retained the draft, accepted
−$1.25, filtered, undid, redid and reopened at $1,178.75. It then exercised
a redirect and a dropped response. The development-signed Android build
on AOSP 35 recorded Glaze for $1.25 after rejecting zero. The balance
reopened at $1,181.25 after force-stop. Filtering showed only Glaze.
Each service log recorded two transaction submissions.

Independent review of 57fb0a07 reproduced an encoding mismatch in native
HTTP. The follow-up e5fe7ab7 requests identity encoding on both paths,
bypasses proxies on loopback, applies the dark accent, retries interrupted
handshakes and reports rate limits. HTTP 429 requires manual retry. A
loopback server test inspected both requests. The generated Ledger and
Pulse Linux projects each passed analysis and 33 Flutter tests. Pulse
build 3 passed the installed Linux checks including rate limiting. The
manual CI matrix now also builds Pulse. Hosted execution remains untested.

### Public choice fields

A string Literal or supported string-valued enum projects
to a select field with type `choice`. A component can declare the same
binding with a list of distinct nonblank text values in `choices`. No
default value is added to the document. Leaving an optional select
unchanged omits that argument. A required select starts without a value.
The wire value is a string, including an option such as "true". Studio
can edit labels and hints. A text area override cannot remove the choices.
Options with control characters require an explicit interface. The action remains responsible for checking inputs.

```python
from typing import Literal

def estimate(paper: Literal["Matte", "Satin"] = "Matte"):
    return paper
```

Use `hug inspect quote.py:estimate --surface` for an inert review. Run
`python -I browser_tests/unique_projection.py "$RUN/projection"` for the
installed preview and a separately bound ASGI action.

### Review and host checks after the journal upgrade

Review through 56883e63 confirmed the register now checks for stale
snapshots before posting, keeps an accepted but unsaved row visible,
clears successful drafts and hides the balance on unreadable data.
Build 2 upgraded over the original Ledger APK on the isolated x86-64
emulator. Glaze remained. Adding Ribbon for $2.50 and pressing Record
again made one request. Both rows and the $1,183.75 balance reopened
offline. The original save confirmation lingered beside required-field
errors. The follow-up clears feedback on validation failure or local
history operations. It also rejects nonprintable and replacement
characters in choice values. A confirmed but unsaved row is in memory
only. Copy it before closing the application.

The manually dispatched surface-build workflow includes an installation
trial restricted to disposable hosted runners. On Windows and macOS it
checks the installed document and launches the installed executable with
an empty PATH. It seeds a fictional board in the application-created
profile, installs a changed document, then reinstalls the first build.
The iOS job builds separate debug simulator applications, creates a
disposable simulator and uses the same board-retention checks. The
unsigned device build is separate. The checks exercise file retention
and process startup. They do not establish UI correctness, a clean OS
without Python, production signing, or compatibility with physical phones.
These three host trials have not run. Do not run the installers on a
personal machine for this rehearsal.

### Fresh frame checks and remaining review limits

The independent review of 56883e63 through 38e3e846 confirmed the
journal feedback and choice fixes. It also identified a false positive
in the host rehearsal. A hung upgrade could outlive the process check
while leaving the board untouched. Instrumented host builds now explicitly
bind a test-only Flutter extension. Each launch must produce a new
per-process signal after a frame with Add card and the expected attached
card title. The check identifies the build and distinguishes the initial
fixture from the retained card. It does not establish visual correctness.
A missing, stale or incorrect signal fails the trial. A macOS sandbox
consent prompt or a change of signing identity between builds can block
this rehearsal. Do not bypass prompts or sign with a personal identity.

On the isolated Linux desktop the installed instrumented clients displayed
the fixture on build 1 and the retained card on build 2 and again on
rollback to build 1. The application and installer ran in Bubblewrap
without Python. To reproduce on the Linux test host, use the installed
wheel and the prerequisites for the earlier isolated Linux trial.

```sh
export RUN="$(mktemp -d)"
python -I - <<'PY'
import os
import runpy
from pathlib import Path

trial = Path(os.environ["RUN"])
instrument = runpy.run_path(".github/scripts/surface_hosts.py")["instrument"]
for version in (1, 2):
    instrument("linux", trial / f"source{version}", trial / f"build{version}", version)
PY
/usr/bin/python3 -I .github/scripts/rehearse_board_probe.py "$RUN"
python -I -m unittest discover -s .github/scripts -p test_surface_hosts.py
```

The uninstrumented Ledger build 3 passed 38 generated Flutter tests and
the installed Linux checks. AOSP kept both prior transactions. Adding
Clay for $6.25 and pressing Record again produced two required-field
errors, no stale success message and just one POST. All three transactions
reopened offline with a balance of $1,190.00. The choice format excludes
nonprintable characters including zero-width joiners. An option consisting
only of spaces, combining marks or blank fillers is invalid. A combining
accent after a visible letter is preserved.

### Portable control styles

Ledger's Python document sets the same tokens editable in Studio.
A native backdrop accepts an adjacent PNG or JPEG. The image fills the
viewport and takes precedence over a gradient. For a two-color gradient
use integer degrees and two six-digit colors as in
`linear-gradient(135deg, #102d36, #164747)`. A packaged custom font comes
first, followed by the comma-separated font family names available on
the device. Installed typefaces vary by platform.

Use whole pixels for border and radius. Native controls apply these
to buttons and input outlines. Hover and focus take six-digit colors.
A shadow such as `0px 3px 6px #081d25` supplies a native button's shadow
color and elevation from the blur value. Material positions the shadow.
Use whole milliseconds such as `140ms` for the transition. Native button
and palette transitions use zero duration when animations are disabled.
Other CSS expressions retain the platform defaults. Use Preview and
test the resulting contrast at each size when changing these settings.

### Follow-up to the portable control review

The independent review of 38e3e846 through 2b925e29 identified contrast
and shape changes on validation and submission. An explicit dark paper
now replaces decorative backgrounds when the system requests dark mode.
Transparent and disabled native buttons receive no token elevation. Native
input outlines keep their radius on errors and while disabled. The Pocket
body stays borderless. The generated tests exercise an invalid select,
dark mode and button elevation. The Chromium projection test changes
appearance while the form is open.

The desktop host trial checks process exits while waiting for each
instrumented frame. The signal proves widget layout, not visible pixels.
After rollback it installs the ordinary build too and checks the document,
the retained board and ten seconds of process survival. This last check
does not establish a usable window. Hosted execution remains outstanding.

For the legacy Qt project browser, install the native extra in an isolated
wheel environment and run the following command. It exercises the scoped
alias selection, including stale and unscoped review rejection.

```sh
QT_QPA_PLATFORM=offscreen python -I -m unittest discover -s tests -p test_project_alias.py
```

### Nullable inputs

A proof request can use the shop's normal quantity, leave the quantity
undecided or specify a number. Keep those choices in the Python signature.

```python
from typing import Annotated, Literal
import hug

def proof(
    note: str | None,
    copies: Annotated[int, hug.Range(ge=1)] | None = 3,
    finish: Literal["none", "gloss"] | None = "gloss",
):
    return dict(note=note, copies=copies, finish=finish)
```

Run `hug inspect app.py:proof --surface` on this source. The first field
has both `required: true` and `nullable: true`. The first flag requires a
key in the submitted object. The second permits JSON null. An explicitly
composed form uses the same two booleans. Omitting `nullable` preserves
older controls. Studio can relabel the fields and change text to multiline
without changing the signature or either flag.

| Choice | Request | Result for the example |
| --- | --- | --- |
| Send None for Note, leave the other defaults | `{"note":null}` | Three glossy copies, no note |
| Enter value for Note and leave it empty, send None for Copies | `{"note":"","copies":null}` | Empty text, quantity undecided |
| Enter values for all three | `{"note":"Draft","copies":2,"finish":"none"}` | Two copies with the literal finish "none" |

Without a default the user must first choose a mode. Selecting a default
omits the key. A public integer default can appear as a numeric hint.
Sending None bypasses the inactive editor's local limits. Switching back
restores its draft. Enter value applies the field's rules to the typed
value, including an empty string. Python checks requests independently.
A journal entry always needs a label and integer cents. Its fields cannot
be nullable. This trial covers public scalar and text-choice controls.
Lists, dependencies and private inputs remain outside this projection.

### Public scalar limits

A form projected from source now carries numeric ranges and text lengths.
The Python binder remains authoritative. Studio shows the requirement
while you edit presentation, and both clients check it before submission.

```python
from typing import Annotated
import hug


def plan_run(
    title: Annotated[str, hug.Length(min=2, max=40)],
    copies: Annotated[int, hug.Range(ge=1, le=200)] = 8,
):
    return {"title": title, "copies": copies}
```

Use `hug inspect app.py:plan_run --surface` for the import-free document.
To describe an explicit number field use
`"bounds": hug.surface.bounds("int", ge=1, le=200)`. The helper returns
the scalar, numeric limits and checked requirement text. Only the matching
field type is allowed. Integer endpoints must be exact in JavaScript
(absolute value below 2⁵³). Currency controls check integer cents after
conversion. Length counts Unicode code points, including spaces and
combining marks. Empty non-nullable optional controls still omit the argument so
Python supplies its default. A client can skip these controls entirely,
so declare the rules on the Python handler as well.

### Studio history and scalar verification

The independent history review of 36d92839 found that a first save could
fail when the private store was unavailable. A refused first save could
also leave an empty database, and a process exit with a pending rollback
journal could disable later history. The follow-up 876a16da falls back
to session history on storage failure, allows SQLite recovery and clears
discarded entries using secure deletion. It does not retry a failed style
write. File replacement remains separate from the SQLite transaction.
This trial forced a writer exit during an update in a temporary profile.
It did not simulate disk or power loss. A real remount and Windows folder
permissions remain untested.

On Linux, 014c903d passed 750 Rust tests and Clippy. Studio passed 484
Flutter tests before its Linux and web builds. The paired wheel carried
the limits into both Studio previews. Ledger build 6 upgraded an AOSP 35
emulator at $1,200.00, refused 1000000.01 without contacting the service,
accepted 3.25 once, and reopened offline at $1,203.25. The amount field
temporarily showed its earlier range error after correction. Updated
controls clear stale errors locally while keeping uncertain server outcomes
visible. Zero still reaches the Python action, which rejects it.

To exercise the browser and native editors with installed packages, use a
new capture directory and a disposable user profile. Use the matching
Studio wheel for each trial. Both checks create isolated copies.

```sh
python -I browser_tests/unique_studio.py examples/unique/ledger/surface.json "$TMPDIR/studio-history"
/usr/bin/python3 -I designer/flutter/rehearse_surface_native.py "$(command -v hug)" examples/unique/ledger/surface.json --screenshot "$TMPDIR/studio-history.png"
python -I -m unittest discover -s designer/tests -p test_surface_session.py
```

### Cold restart with the origin shut down

The installed dcc887e1 wheel passed all four Canvas and Pocket cases in
each browser. The test now closes the HTTP listener after the service worker
takes control, before making any edits. It keeps the listener closed when
a second browser process opens the same profile. Both widths in Firefox
use a mouse. Chromium also covers touch at phone width and IME composition
in Pocket. Use a new output directory for each run.

```sh
python -I browser_tests/unique_apps.py examples/unique "$TMPDIR/chromium-offline"
python -I browser_tests/unique_apps.py examples/unique "$TMPDIR/firefox-offline" --browser firefox
```

One run measured 180 and 115 ms for Canvas and 398 and 351 ms for Pocket
in Chromium, then 310 and 306 ms for Canvas and 963 and 948 ms for Pocket
in Firefox. Each pair lists desktop then narrow. The timer starts at
navigation and includes the restart assertions and screenshot, excluding
browser launch. These are observations from a single host.

### Large text and Ledger upgrade

Build 7 on AOSP 35 retained $1,203.25 from build 6. Two presses recorded
one POST for $1.75 and a force-stop and offline reopen showed $1,205.00.
Review of dcc887e1 found clipped validation messages at larger font sizes.
A failing regression reproduced the truncation using Flutter's paragraph
metrics at a width of 320 logical pixels and a text scale of 1.3.

The installed wheel at f2a43297 passed both browsers' cold restart runs,
source projection, the package receipt and 42 generated Flutter tests.
Ledger build 8 on virtual KWin passed local refusal, Python rejection,
correction, journal reopen, redirect and dropped-response checks. The
harness now diagnoses a missing web build before starting a compositor.
The AOSP 35 emulator upgraded from build 7 to build 8, retained $1,205.00
and showed the entire range over two lines at 130% font size. Correcting
the amount retained focus and removed the error offline. No transaction
was submitted in that trial. The disposable v2 signature verified. Linux
build 8 is unsigned. These tests establish neither physical device behavior
nor production readiness.

### Nullable controls and installed evidence

At 733b78f0 the Rust workspace passed 751 tests and Clippy with warnings
denied. Studio passed 484 Flutter tests, built Linux and web releases
and passed 13 installed session tests. Its web editor checked the inert
preview with a nullable field, undo, discard, redo, separate process
reopens and stale refusal. Independent integration review of
bfec3ea5..733b78f0 found no blocker. It identified outdated documentation,
ambiguous untouched text, an omitted numeric hint and missing coverage.

After review, required nullable arguments wait for a mode selection.
The updated controls show public numeric hints and keep inactive drafts.
The widget checks now cover zero, false, an invalid hidden draft and a
denied callback. A longer JSON result also exposed a phone layout issue.
It widened a 390-pixel page to 995 pixels. The browser checks now assert
that the full response fits without horizontal scrolling.

The 61390b5c installed wheel passed the public projection in Chromium and
Firefox. The private Linux test used a Linux release bundle. No
physical mobile device was tested. The keyboard browser trial moved from Note to
Copies to Finish by Tab, skipped the unused inputs, and submitted by Enter.
At 320, 390 and 1320 pixels axe found no violations or horizontal overflow
on either the initial or result view. This does not test spoken feedback.
The generated Flutter suite passed 44 tests. A fresh environment with
optional dependencies passed 45 surface, 84 managed, 18 use-contract,
11 nullable and 4 parity tests without skips.

Use installed Hug and Studio, cached Flutter, Playwright with both engines,
and a new home-backed scratch directory. The Linux check requires system
AT-SPI, KWin and Spectacle. It stages a trusted local proof service and
client. Run its capture phase only with private loopback and a virtual display.

```sh
run=$(mktemp -d "$TMPDIR/nullable.XXXXXX")
for browser in chromium firefox; do
  python -I browser_tests/unique_projection.py "$run/$browser" --browser "$browser"
done
python -I tools/check_surface_nullable.py "$(command -v python)" "$run/project"
unshare -Urnm bash -c 'ip link set lo up && exec "$@"' _ \
  /usr/bin/python3 -I tools/check_surface_nullable.py "$(command -v python)" \
  "$run/project" --capture "$run/desktop"
```

### Web release consistency and rollback

The web builder hashes each public asset and embeds its integrity value in
the service worker. The cache name includes the worker template and the
file-to-digest mapping. An install reloads the public assets from the
origin, refuses redirects and commits them together only if all match.
The worker accepts only the listed GET requests. Application API responses
and browser storage are outside the release cache.

Serve a complete build at the same origin and path. A worker that has
finished installing waits for the older clients to close. This lets the
person finish a note without a forced reload. To roll back, serve a prior
compatible build at the same location including its worker. Preserve the
application name, storage version and notebook key. A changing origin or
incompatible data schema requires its own migration plan. The integrity
values check consistency with the worker supplied by that origin. They do
not authenticate a publisher. Use HTTPS outside loopback. A first visit
without a controlling worker still depends on a coherent server release.

The original implementation accepted a worker from B alongside the
application document from A. The regression run against 7475ac96 served
that combination deliberately. Chromium and Firefox both rejected the
mixed install, kept A available offline, accepted the complete B and
retained text entered while B waited. Both reopened A after rollback
with the latest edits after the server closed. The test also checks that
cleanup preserves another cache with a nested scope. The original cleanup
deleted that cache. Run with the installed wheel and Playwright browsers.

```sh
for engine in chromium firefox; do
  python -I browser_tests/unique_update.py examples/unique/pocket "$TMPDIR/upgrade-$engine" --browser "$engine"
done
```

### Combined release checks

A second independent review of 7089f6f1..1f9b3593 identified a hold that
could prevent cache repair, legacy rollback detection and a missing identity
marker in the initial experimental cache. The follow-up in e03d56c1
addressed all three. The installed ff9c86d0 build passed 14 release tests
and produced signed test pairs for Pocket 16 and 17 with one disposable
identity. The updater delivered with 16 passed the private no-Python
install, upgrade, offline switch, conflicting-draft and backup recovery
trial. The receipts describe the unsigned builds before external test
signing. Only the disposable public key and detached signatures remain.
The review request covering the last hold repair and new web controls
did not return a review. No independent approval is claimed for them.

The installed 7475ac96 wheel passed 57 surface tests including the 14
release checks, 84 managed, 18 use-contract, 11 nullable, four parity,
five host fixture and 13 Studio session tests. The eight example workflows
included the Orbit PTY and both browsers' offline Canvas and Pocket trials.
The separate Ledger progression, installed plugin, independent client,
failure cases and 12 Chromium accessibility and overflow checks passed.
The hosted workflow has not been run. The web tests used simulated widths
and the Linux trials used isolated virtual displays.

### Local calendar and clock controls

With the installed a7b795f0 wheel, the Bloom visit planner in `examples/unique/bloom`
used the same function for static inspection and the live route. No temporal
defaults appeared in the projection. Browser Studio previewed a datetime
field, saved a label edit without changing its control, then undid it.
To reproduce the browser checks in a fresh profile, run

```sh
for engine in chromium firefox; do
  python -I browser_tests/unique_temporal.py examples/unique/bloom "visit-$engine" --browser "$engine"
done
```

Both engines submitted values through the installed ASGI binder, including
a wall time inside a daylight saving gap. They distinguished default omission
from JSON null. Python rejected impossible dates, offsets and an end before
the start. The private Linux runner rejected 2100-02-29 locally and retained
2028-02-29 after picker cancellation. On an isolated AOSP 35 emulator, the
x86-64 APK passed v2 verification with a disposable development identity.
The calendar opened on the typed leap day. Confirming 09:30 on the clock
kept 01.125 seconds. A finish of 10:30:01.456 returned 60 whole minutes.
The accessibility tree and two service requests confirmed both submissions.
The service ran separately on loopback through an emulator reverse port.
This was a clean install and cold launch. No physical device trial or
production signature is claimed.

Local checks passed 752 Rust tests, workspace formatting and Clippy,
58 installed surface, 84 managed, 18 use-contract, six temporal, 11 nullable,
four parity, five host fixtures, 13 Studio session and 46 Flutter runner
tests. Flutter analysis, the HOPE index and the wheel installation check
passed. Both engines repeated the projection, offline and upgrade trials.
Chromium repeated the eight workflows including the PTY, 12 accessibility
and overflow checks, failure cases and the Ledger progression. The previous
independent review does not cover these calendar controls.

### Reinstalling an active version and recovering a held switch

Independent review of 1f9b3593..66bc244e identified two failure paths.
Both reproduced on the installed wheel. The test in
`browser_tests/unique_update.py` now installs B while A is active, then
offers A again with mismatched assets. Both Chromium and Firefox previously
lost A offline. With 7026efad, a failed atomic install removes only a newly
created cache. Both browsers retained the edit in A, activated B after A
closed and rolled back to A. An actual second registration under the
first app's path also reopened after the server stopped.

The Linux trial interrupted an explicit upgrade from a legacy rollback
before replacing the active link. A routine apply previously changed 9 to
11. The fix in 033b8d56 preserves the inferred hold before recording the
application identity. Further independent reviews found that two-number
holds conflicted with earlier launchers, and that retrying a half-finished
switch with an older launcher could lose the hold on another interruption.

Use the same trusted updater to recover a switch. Starting with 980ae7ec
a switch between two held versions marks the cache as transitioning until
the active link and the single-number hold agree. Older launchers report
an incompatible application or data version during this window. Stop and
use the trusted updater that started the switch. Do not delete the cache
or its identity marker. Use `check` to see which build is active. Use
`switch` with the desired cached build to finish. Normal release checks
still require the same application ID, data version and publisher.

A mixed trial used the updater from 66bc244e against a switch from 9 to
10 interrupted before activation. Both an older switch and an older apply
stopped. The current updater preserved 9, then explicitly selected 10.
The earlier updater recognized the completed hold and switched to 11
only on request. These checks cover process interruption, not power loss.

The final review also identified a migration gap specific to eed0f452.
That experimental launcher moved its identity aside while switching.
2dae372a verifies the earlier marker against the app and data version,
recovers the missing active bundle from a signed archive and restores the
ordinary marker. An independent read-only review of 980ae7ec..2dae372a
reported no further defects in that change. These reviews were scoped to
the listed changes. They do not establish deployment readiness.

The installed 2dae372a wheel passed the offline manual and wheel checks
and 60 surface tests, including 16 Linux release tests. The same launcher
template with a floor of 16 repeated the signed Pocket 16 and 17 private
display trial without Python commands. Both archives and the disposable
public key came from the earlier trial. The installer preserved the note,
recovered a backup and protected a conflicting edit. Both browser engines
repeated the offline, upgrade, projection and visit tests. Chromium
repeated the other workflows, PTY, independent client and installed plugin.
All 12 accessibility and overflow checks passed.

The 2dae372a installed checks also covered 84 managed, 18 use-contract,
six temporal, 11 nullable, four parity, five host, 13 Studio session, nine
bundle, 12 storage uniqueness, 42 HOPE and eight interface fixture tests.
For the optional tests, the paired environment supplied the Flutter wheel,
MCP, Moto and Pillow. The missing-renderer case ran separately without
Flutter. The HOPE index still points to 966e223. Both proposals are drafts.

### Terminal runtime and installer

Dispatch and Orbit can now run on x86-64 Linux without a user-installed
Python or Flutter. Use a trusted clean Python runtime with bundled pip
and a complete set of local wheels. See `examples/unique/README.md` for
the two builds, a preparation helper for a uv-managed Python 3.11 tree,
installation and the PTY rehearsal.

```sh
hug build . --platform linux --terminal org.hugtrial.dispatch \
  --runtime "$RUNTIME" --wheel "$WHEEL" --build-number 1 \
  --include dispatch.toml --include orders.json --output "$OUT/dispatch-1"
```

The terminal target ships a single readable app.py. Initial files are
explicit public inputs. Never use a live order book or a personal task
list. Review the supplied runtime and wheels as executable software.
Direct imports are checked without loading the app. The launcher uses
the packaged interpreter in isolated mode. It initializes private user
data separately from executable files, so a new release does not replace
saved settings or restore deleted records. Back up data separately.
This path assumes a single writer and a stable data schema. It does not
package a connected Flutter app's ASGI service.

With the installed 4d983cb2 wheel and a clean copy of CPython 3.11.15,
the four installer archives passed detached verification with disposable
test identities. The Bubblewrap rehearsal hid host Python commands and
standard library directories. It used private homes and the development
machine's kernel, libraries and terminal database. Dispatch packed P-76,
kept P-82 through upgrade, and listed B-11 after a hub change and offline
rollback. Orbit went from one to two completed missions in a PTY and
reopened with two after upgrade and offline rollback. Both launchers
switched back to 2 without the feed. The first Dispatch archive matched
a repeat build byte for byte at a second output path. These results do
not establish reproducibility across interpreters or hosts.

Independent review found that copying the seed directory preserved public
permissions and that the last switch checked only the active link. The
revised bootstrap publishes a private directory and owner-only files.
It stops if a preexisting data directory is shared or linked. Check
ownership and permissions before restarting. The rehearsal reopened both
apps after resuming build 2. Dispatch still listed B-11 and Orbit still
showed two completed missions. The second review found no blocking issue
under the stated single-writer, private-home assumptions. Its suggested
fixture correction makes the public seed permissions explicit even when
the caller already has a restrictive umask. That test passed with 077.

The combined checks included 752 Rust tests, workspace formatting and
Clippy, the wheel check and offline manual, 62 surface and nine portable
build tests, nine source bundle, 84 managed, 18 use-contract, six temporal,
11 nullable, four parity, 42 HOPE, 12 uniqueness, eight fixture sessions
across paired and unpaired environments, five host and 13 Studio session
tests. The Canvas release runner from 4e01e949 passed analysis and 46
Flutter tests. The later changes affect the terminal bootstrap and test
harness. The Linux workflow includes the bootstrap tests. The full private
display and terminal trials ran locally. Hosted CI remains unverified.

### Private Linux service

The build and rehearsal commands (`examples/unique/README.md#bundle-ledger-and-pulse-with-local-python-on-linux`)
reuse the same Ledger and Pulse functions as the browser examples.
The Linux x86-64 builder accepts one trusted Python file and group via
`--service FILE.py:GROUP`. It checks syntax and exact grant coverage
without importing the app. Service and network routing are mutually
exclusive. The generated endpoints use the private `hug-local` scheme.
An ordinary Flutter build omits the interpreter and worker.

The first permitted request starts the bundled interpreter in isolated
mode. The worker checks the selected method and path before importing the
module, then checks actual group bindings and calls the in-process Hug
router. A private pipe carries JSON with a 256 KiB frame limit. Successful
GET and POST responses are limited to 16 KiB and 64 KiB respectively.
The client receives status codes without application error bodies.
Authentication failures remain denials. This transport supplies no
credentials, streaming, external HTTP listener or background scheduler.
Grants limit client calls. They do not sandbox trusted app code.

Run installed-wheel tests with
`python -I -m unittest discover -s tests -p test_surface_service.py`.
They cover grant mismatch, denial before import, failed startup,
one lifecycle, diagnostics, authorization, missing routes and oversized
responses. The generated widget suite also starts a feed read and tries
to submit an entry while the local worker is busy.

### Linux recovery evidence through db610efb

Installed the wheel outside the checkout and built Ledger and Pulse twice
from copied examples. Both versions of each passed Flutter analysis and
47 widget tests. Both apps ran under virtual KWin with Bubblewrap hiding
host Python and isolating the network. A disposable test key signed the
release statements. The separate updater verified and installed builds
1 and 2 and switched offline to 1 and back to 2. No desktop registration
or production signing took place.

- Ledger rejected an over-limit amount before creating service state.
  Python rejected zero and accepted −$1.25. During upgrade the rehearsal
  temporarily replaced the installed handler with one that flushed a
  receipt to disk and exited before replying. The client retained the
  draft, reported an unknown outcome and waited for acknowledgement.
  Exactly one receipt remained. After restoration and explicit submission,
  the balance of $1,181.25 survived both switches.
- Pulse paused and resumed. A missing worker script broke the pipe and
  polling resumed when it returned. In a separate launch, module startup
  wrote a marker and exited before signaling readiness. Only one marker
  appeared. Pulse required reopening and hid the ineffective retry button.
  The restored build received live readings on the next launch.

Independent review of 2b8f5493 through 3369af9a identified the false
conflict on a busy service, repeated startup effects and the interrupted
write coverage gap. The follow-up through fc74927d requested the final
startup interruption check and restart guidance. Review of the remaining
delta through db610efb found no further issues. The reviewers inspected
code. The runtime checks above were run separately.

The combined run included 752 Rust tests, formatting, Clippy, wheel and
sdist checks, 66 surface, 84 managed, 18 use-contract, 12 ASGI with
lifespan support, 11 nullable, six temporal, four parity, nine source
bundle, nine portable build, 13 Studio session, five host, 42 HOPE and
12 uniqueness tests. The eight fixture session cases used paired and
unpaired environments. The installed workflows, progression and plugin,
12 browser accessibility reports, Chromium and Firefox offline and update
checks, Pocket 16–17 rollback and both installed terminal rehearsals passed.
Two independent Dispatch build directories yielded identical first archives.
The wheel and these results precede this evidence-only edit.


### Component order in Studio

Give two or more children of the same layout stable keys. For example,
Ledger (`examples/unique/ledger/design.py`) keeps the inferred form key
`record` and names its calculation `estimate`. Leave the header unkeyed to
pin its slot. Use **Move estimate earlier** by pointer or keyboard.
The position changes in the draft. Review to update the inert preview
and see the file diff. Save, close Studio and build the project. Web and
Flutter consume the same ordered child list. Order changes never rewrite
the base JSON, Python source, action binding or persistence key.

The `orders` property maps `@root` or a nested row or column key to a
permutation of its direct keyed children. Unnamed children retain their
indices during sibling reordering. For parent changes use [Move between groups](#moving-components-between-groups). If regeneration
changes membership, the client uses source order for the affected group
and warns. Choose **Reset order** for that group before saving. A new
draft with extra, missing, duplicate or foreign keys is refused. Python
callers can use `hug.surface.child_orders(model)` to inspect the groups
and `apply_style` to validate and apply an explicit order. A rejected
proposal leaves the supplied document unchanged.

An ordinary edit writes `surface.style.json`. The first order change
creates `surface.style.2.json`, a complete style with the same
`hug.surface/1` document contract. Edits stay there after resetting the order
until a group change creates a third layer. Undo back through its creation removes only
the newer file. Keep all present style layers with the project. Older clients see the
unchanged fallback layout and omit all changes saved to the newer file.
The newer file records `previousStyle`, the SHA-256 digest of the exact
fallback bytes, or null if none existed. If an older editor changes the
fallback, back up all style files. Restore the matching fallback to keep the
newer edits, or move the newer file aside and reopen the older layout.
Neither editor merges conflicting revisions automatically.

### Ordering evidence through 27f32e1d

The installed core wheel from 7c8a1cf1 and both Studio packages from
27f32e1d ran outside the checkout. Each passed 16 session tests including
an interrupted save, simultaneous undo and changed fallback refusal.
The concurrency regression also reproduced the old FileNotFoundError on
the earlier editor. The installed 174e4ef5 trial packages opened the old
layout with its original 19px spacing alongside an ordered layout. The new
client detected a one-byte change to that fallback.

The Ledger progression in `browser_tests/unique_progression.py` activated
a move with Enter, retained keyboard focus and checked the reviewed
preview. Undo and redo in a new process restored the exact fallback and
ordered files. The independent client and installed plugin ran with the
same Python function. The browser DOM put the calculator before the
register. A separate reparenting trial showed the stale group warning and
reset it. A browser save on the standalone package, undo on Flutter Studio
and redo back on the browser package preserved both files byte for byte.

Run the [native rehearsal](#native-studio-rehearsal) with the current
Ledger fixture. On virtual KWin, AT-SPI found the move button by name
and changed the order, layout, field label and palette. Review, save,
reopen, undo, redo, discard, invalid input and stale-write refusal passed.
The Linux and web Flutter build passed analysis and 485 tests. The
installed Studio host suites passed 16 web, six page and three installed
run tests. Rust passed 316 Studio and 752 core workspace tests. The core
wheel passed 68 surface, 84 managed and 42 HOPE tests alongside the
existing contract, host and browser suites. Twelve Chromium accessibility
reports for the example apps showed no rule violations or horizontal
overflow at the checked widths. This is automated coverage only.

A separate unsigned Linux Ledger build 3 from 482fbb0b loaded the order
with the local Python service bundled. It passed analysis and 47 widgets.
The AT-SPI tree placed the planner before the journal. Closing at the
optimistic balance change lost the provisional entry. Waiting for explicit
save confirmation retained Ochre and $1,179.75 after restart. This trial
used a disposable home without host Python. It did not upgrade a signed
build or test a physical device.

Independent review identified partial mutation on refusal, rollback
compatibility, inaccurate file diffs and concurrent reads during undo.
Follow-up checks covered the fixes in 482fbb0b, 7c8a1cf1 and cd3d0349.
The last review of 27f32e1d found no blocking issue. The native check
above separately confirmed the accessible names missing in the earlier
Flutter build.

### Moving components between groups

Open **Move between groups**. Pick a component and a destination. To make
a new group, choose **New row** or **New column** and give it a unique key
using letters A–Z, digits, hyphens and underscores. Review the move before
saving. Studio appends the new group to the root and the component to its
destination. Use the order controls to adjust its position. **Reset groups
and order** proposes removing all placements, created groups and orders.
Review the diff before saving that reset.

Python can propose the same change without importing the application.

```python
import json
from pathlib import Path
from hug.surface import VERSION, apply_style, place, placement_choices, validate

base = validate(json.loads(Path("surface.json").read_bytes()))
print(placement_choices(base))
draft = {"version": VERSION, "tokens": {}}
proposal = place(base, draft, "record", "journal", create="column")
preview = apply_style(base, proposal)
```

Use the original document for each call to `place` and pass the previous
proposal as the draft for subsequent moves. Both inputs stay unchanged.
`apply_style` updates its document after validating the complete edit.
A movable child needs a key and a direct parent that is the root or a
named row or column. A move cannot form a cycle, including through an
unnamed ancestor. The grouped tree is limited to 100 levels below the root.

Keep **all present** `surface.style*.json` files alongside `surface.json`.
The first group edit creates `surface.style.3.json` with a complete style,
a `groups` map for new rows or columns, and `placements` mapping each moved
key to its original and destination parent keys. The digest binds this
file to the immediate fallback, which can be the ordered style, the first
style, or absent. Undoing creation restores the exact prior view. The
previous ordering Studio with the current core refuses to edit a grouped project.
An older pair can still open the fallback. Do not save from that pair.
If it changes a fallback, preserve all files, then restore the exact
fallback bytes from backup or move the newer layer aside to use the
earlier view.

After Python regeneration, a missing or reparented child can invalidate
the placement batch. Studio warns and shows the base hierarchy. When the
remaining moves form a valid tree, **Review removal of stale moves** drops
the invalid entries and incompatible orders. Review that diff to keep
unaffected groups. If a new Python key collides with a Studio group,
rename the new key in Python or review a full group reset.

### Group editing evidence

Core 5f5d9884 passed 71 surface tests, 84 managed tests, 42 HOPE
tests and 12 installed example tests, plus the fixture session and
interface checks. Rust formatting and Clippy passed with 752 workspace
and 316 designer tests. Chromium and Firefox exercised offline restart,
upgrade and rollback. Chromium ran all six web workflows. Both browsers ran 12 automated
accessibility checks each with no reported violations or horizontal overflow.
These checks cover particular pages and viewport sizes.

The Linux installer trial used the same ordered Ledger build 3 and
a grouped build 5 from 1cbab17f with a bundled service and no host Python commands
available inside the sandbox. The generated runner passed analysis and
47 Flutter tests. After a confirmed save on build 3, the entry Ochre and
the balance $1,179.75 survived installing 5, switching to 3, then switching
to 5. These unsigned trials used an isolated prefix. Build numbers are
local to this trial. Never mix these with unrelated Ledger archives.

Independent review reproduced lost focus, disabled Review after refusal,
an old editor writing through a fallback, and a failed repair after the
last order was reset. The installed Studio from 1cbab17f reproduced the
last exception. The follow-up in 141f2ea7 guards absent properties and
tests repair directly and after clearing the order and correcting an
invalid token. The depth limit applies to the entire resulting hierarchy,
including any unchanged branches.

An additional review found that repairing stale moves could drop a new
keyboard order set after a reset. The Flutter and browser editors now
retain a fresh order. A follow-up reproduced the failure when one of two
incoming moves survived. Studio 5f5d9884 uses the expected group
membership after repair for order controls. The preview continues to
show the source hierarchy until the repair is reviewed. The independent
checks also covered invalid group names, anonymous ancestors and depth.

At 390px in Chromium, Ledger inputs occupied 194px inside a 311px form
column. The register now fills that column. Placeholder text follows the
theme foreground at 80% opacity. The accessibility check also asserts the
field widths and placeholder styles. A separate persistent Chromium
profile with service workers blocked retained the journal entry on cold
restart through layers 2, 3 and 2. The offline cache trials ran separately.

Both Studio wheels from 0f09cba4 passed 20 session tests each. The
browser rehearsal covers plain repair, reset before repair, a fresh
order after reset, and retry after a validation error. The Flutter client from f1c49f8a
passed 487 widget tests and built for web and Linux.
On private KWin the installed editor moved a component into an existing
row, reviewed the diff, saved, then undid the change. Browser save,
native undo and browser redo across packages preserved exact bytes.
A separate installed check exercised 25 saves, a failed replacement,
competing undo and the retained 20 steps. The framework Flutter suite
passed 344 with one skip. The development host uses the cached SDK fonts.

For the browser journey, use a fresh writable working directory outside
the checkout with the core, Studio and ledger-stamp wheels installed.
Keep the selected environment active. If several installations coexist,
set `HUG_PYTHON` to the absolute interpreter path for the matching Studio.
Run `python "$ROOT/browser_tests/unique_progression.py" "$ROOT/examples/unique/ledger"`.
The test writes a disposable Ledger directory, a local history profile and
a review screenshot. It verifies the receipt of a single review request
after typing the group key, fallback preservation, reopen, undo, redo,
regeneration, and the plugin and independent frontend.

Review of 5f5d9884 also found that a stale move could prompt removal
of a valid layout override on a newly created group. The session now
recognizes surviving groups before issuing warnings. The regression test
failed on the earlier installed wheel and verifies that a saved column
override on a new row survives the repair.
Independent integration review of 5f5d9884 through 0f09cba4 found no
remaining regression in that fix. It compared five cases including
empty and nested groups, missing layouts and a key collision. Reviewing
each left the saved file unchanged.

The CPython 3.12 paired environment passed 20 session tests and five
compatibility tests with two compatibility skips. The standalone
`designer/tools/check_install.py` trial used CPython 3.11 and the
5f5d9884 core with Studio 0f09cba4. It covered offline reinstall and
removal, with 271 runtime tests passing and 13 skipped. Optional Qt cases
were among the skips. The Flutter native rehearsal ran separately.
