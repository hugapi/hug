# No Two Hug Apps Look Alike

Acceptance ledger for the managed-effects baseline e6624a64 and proposals
9cf5db6. Every row starts open. A passing subset is recorded separately.
Use disposable profiles, fictional fixtures and isolated displays. Never
activate a beta, publish a package or sign with personal keys.

| Gate | Required observation | Evidence |
| --- | --- | --- |
| Canvas | Pointer and touch drag, keyboard move, persist, undo and reload on web and mobile | Open |
| Pocket | Search, rich offline edits and restart on web and mobile | Open |
| Contract | Inference, component identity, slots, variants, responsive tokens, Python and static review agree | Open |
| Studio | Edit layout and tokens, review diff, undo, save, reopen, reject stale writes, preserve Python | Open |
| State | Local derived charts, filters, focus, history, optimistic failure and authoritative validation | Open |
| Extensions | Installed third party, schemas, target, trust, fallback, Flutter, mobile, HTML, TUI, CLI, ASGI, MCP | Open |
| Progression | Same function through generated form, labels, Studio, components, state, plugin, independent client | Open |
| Ledger | Enter and chart transactions | Open |
| Bloom | Browse plant photography and schedule reminders on phone | Open |
| Dispatch | Nested commands, config, progress and automation | Open |
| Ink | Responsive editorial typography, artwork and search metadata | Open |
| Pulse | Live updates, disconnect and reconnect | Open |
| Orbit | Keyboard workspace and custom terminal widget in PTY | Open |
| Distribution | Branded launcher, icon, splash, runtime, installer, clean launch, upgrade, data and rollback | Open |
| Verification | Installed wheel outside source, Rust, Python, Flutter, Studio, proposals, six interfaces and managed effects | Open |
| Review | Screenshots, accessibility, timings, blind design review, fixes, canonical sync and independent integration review | Open |

| Platform | Built | Signed | Installed | Device tested | Simulation / blockers |
| --- | --- | --- | --- | --- | --- |
| Linux | — | — | — | — | Open |
| Windows | — | — | — | — | Open |
| macOS | — | — | — | — | Open |
| Android | — | — | — | — | Open |
| iOS | — | — | — | — | Open |
| Web | — | — | — | — | Open |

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
build.json. The tested mobile runner has no network handler or Python service.
Only package local collections and text with this runner.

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
board, notebook and extension fallback. Other nodes fail before compilation.
Use a cached Flutter 3.50.1 SDK, the host toolchain and an isolated HOME.
The manual CI matrix builds Canvas, checks for output and never distributes
it. It has not run on hosted runners. Offline pub resolution requires a
previously populated cache. Builds are not byte-for-byte reproducible.

Linux emits a tarball with the Flutter runtime, data, executable and
install.sh. Unpack a trusted archive into an empty directory. Run
`./install.sh "$HOME/MyCanvas"`. For an update build with
`--build-number 2` and install from the second extracted archive into the
same directory. Launch "$HOME/MyCanvas/current/canvas". Roll back with
`./install.sh "$HOME/MyCanvas" switch 1`. Keep applications in separate
installation directories. Use only data-compatible builds. App files live
under the user data directory, outside the installation. No migration
or automatic updater is provided. The installer requires GNU utilities.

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
