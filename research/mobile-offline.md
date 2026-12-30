# Build an offline phone app from Python

Save a self-contained file as `app.py`.

```python
def shipping(weight: float):
    return weight * 1.25
```

After the one-time Android setup below, run this in the project.

```sh
hug build app.py --platform android
```

Install the printed `app-android/app.apk` on a disposable development
emulator matching your Python ABI. Open **App**, enter **10** in **Weight**
and press **Shipping**. Expect **12.5**. The number field accepts fractional
weights. The function supplies no range or step, so Hug does not invent a
slider or a second implementation of the calculation.

Use `hug build . --platform android` for a directory with one discovered
Python module. Name the file when there are several. A file with multiple
eligible tools gets multiple forms. Use `hug build app.py:shipping --platform
android --output trial` to expose just one. Choose a fresh output directory
on each build. Select a directory containing `surface.json` to keep the
[custom Flutter client](../docs/unique-apps.md) and its explicit grants.
Select the Python file directly to build its inferred forms instead.

## One-time setup on Linux

Use a clean trusted checkout of the same revision as the core wheel. Set
`HUG_MOBILE_SDK` to its absolute path. The builder runs framework code from
this directory. Never set it to an untrusted app. You need Flutter, JDK 21,
the Android SDK, NDK and Rust as listed [below](#rebuild-in-a-disposable-linux-environment).
Use a disposable Android user home for debug signing. Unpack the official
Android CPython 3.15 distribution for your ABI. With `ANDROID_HOME`, `JAVA_HOME`
and `prefix` set, run from the framework root in a fresh environment.

```sh
export HUG_MOBILE_SDK="$PWD"
export HUG_ANDROID_PYTHON="$prefix"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/ndk/28.2.13676358/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
rustup target add x86_64-linux-android
cargo fetch --locked
flutter precache --android
(cd flutter && flutter pub get --enforce-lockfile)
python -m pip install .
```

The builder reads the architecture from `lib/libpython3.15.so`. For an
experimental arm64 build, use an arm64 Python prefix and the
`aarch64-linux-android` Rust target. An explicit `--android-arch android-x64`
or `--android-arch android-arm64` must agree. Only x86-64 has device evidence.
Gradle may download dependencies on the build host. Running the APK needs
no network, desktop wheel, development server, ADB mapping or Dart edits.

## What ships and what runs

The builder inspects a snapshot with the installed UI reader. It never
imports the app. It packages **the entire file**, even when only one
function is selected. Review it for secrets, private data and import-time
effects. The APK imports it on launch inside embedded CPython. The runtime
rechecks the selected definitions against the original source and uses the
same binding, validation and result projection as the Flutter desktop app.
Selection grants no actor or permission. Never rely on hiding a field to
authorize a write. A failed handler is not replayed.

Start with ordinary typed functions, literal defaults and supported standard
library imports. Sibling imports, third-party packages, stubs, saved layouts,
pages and registered UI tools are outside this path. Host standard library
membership cannot guarantee Android availability. Dynamic imports, file
access and platform-specific operations can still fail at runtime. No host
virtual environment, companion file, site-packages or project directory is
copied. The APK contains readable source and uses a development signature.
Its application ID changes with the source or selected names. Rebuilding
changed code creates a separate app with separate data. Drafts and results
are session state. No automatic save, upgrade or store signing is implied.

For iOS, [stage the same Python resource](../flutter/mobile/ios/README.md).
The embedded C bridge runs in a Linux test harness. Offline iOS packaging,
signing and device testing require additional Apple runner work on macOS.

## Installed trials on 30 December 2026

At 938e8843 the Android command failed with “Choose a regular document”.
The separate workshop builder accepted two examples. With the new path,
AOSP 35 x86-64 in a loopback-only namespace, USB hidden, airplane mode on,
and no reverse mappings showed a required-field error, then 12.5 for 10
and 4.0 for 3.2. After force-stop and cold launch, 8 produced 10.0.
A second directory built two forms with integer, text and boolean controls.
Its Python function returned `f"{sys.platform} | {math.comb(items, chosen)} ways"`.
A raised exception at 1 and 2 kept the draft without disclosing the exception.
Correcting the first field to 7 produced `android | 21 ways`. The host CLI
reported `linux | 21 ways`. The APK checker verified the signature, ABI,
permissions and embedded Python bytes. No physical phone was used.

## Workshop rehearsal

The [workshop journal](../examples/workshop/journal/file.py) runs inside a
private development APK. Flutter displays the same forms and history as the
desktop app. Python, the Rust extension and SQLite all run on the emulator.
The APK requests no Internet permission. It has no session picker, ADB
reverse mapping, cloud service, sync or browser fallback.

The separate rehearsal script offers two reviewed examples for **Android x86-64**. It does not
package arbitrary projects. It does not require editing the Python example,
installing studio or adding Dart or platform files to the example directory.
No physical phone or ARM build has been tested.

## Rebuild in a disposable Linux environment

Use the [Android CPython archive, Rust target and NDK instructions](overnight-android.md#on-device-python).
Set `prefix` to the unpacked x86-64 Android CPython 3.15 prefix. Put the
NDK LLVM binaries and JDK 21 on PATH. Set `ANDROID_HOME` to the SDK with API
36 and build-tools 36.0.0. Use a private Android user directory and Gradle
cache. Flutter 3.50.1, Dart 3.14, Rust 1.100.0, NDK 28.2.13676358 and
CPython 3.15.0 were used here. The SDK needs Android artifacts, the locked
packages and Roboto cached as in [the build guide](../flutter/BUILD.md).
A first Gradle build may download dependencies. This rehearsal used a
populated cache with Gradle offline in a network namespace with loopback only.

From the trusted framework checkout run

```sh
python3 -IB flutter/mobile/test_mobile.py
python3 -IB flutter/mobile/build_offline.py "$prefix"
```

The default is the journal. To exercise the inferred dataclass form and
records view in [Workshop records](../examples/workshop_records/file.py),
run this instead. Choose one reviewed example at build time. The builder
does not accept a project path as the example.

```sh
python3 -IB flutter/mobile/build_offline.py "$prefix" --example workshop_records
```

Keep the resulting APK private. It uses a generated debug signing key
even though Dart runs in release mode. The builder creates a fresh
`build/offline-*` runner, verifies the APK and prints its path. To repeat
the signature, ABI, packaged source and permission checks with `apk` set
to that path, run

```sh
python3 -IB flutter/mobile/check.py android "$apk"
```

For the records APK, append `--example workshop_records` to the checker
command too. It checks the Android application ID and compares the embedded
Python to the selected source byte for byte. Always use the build checkout.

Use the **disposable** [AOSP 35 x86-64 emulator setup](overnight-android.md#connected-client)
with USB hidden and a private ADB server. Start ADB first, unset DISPLAY
and WAYLAND_DISPLAY for headless operation, and use the archived 36.2.12
emulator with `-gpu swangle`. The trial used KVM, 540 × 1080 at 240 dpi.
Check the selected emulator reports 1 on both property checks and that
the reverse list is empty. Do not install over a personal project.

```sh
export ANDROID_SERIAL=emulator-5554
adb shell getprop ro.kernel.qemu
adb shell getprop sys.boot_completed
adb reverse --list
adb install "$apk"
adb shell am start -W -n org.hugapi.workshop/.MainActivity
```

The launch command above is for the journal. For records, follow the
[separate launch and verification steps](../flutter/mobile/README.md#check-workshop-records-on-android).
Its distinct application ID keeps the two SQLite databases separate.

1. Select **Sand**. Enter quantity 0, note Birch and submit. Expect a
   field error, a retained draft and empty history. Change 0 to 1 and
   submit once. Check Recent contains one row.
2. Select **Edit entry 1**. Keep the observed revision, change quantity
   to 4 and submit. Check the same timestamp and note, revision 2 and one
   row. No identity or revision needs to be copied.
3. Press Home, return and check history. Stop the process and reopen
   with the following commands. The app must read the same row again.

```sh
adb shell am force-stop org.hugapi.workshop
adb shell am start -W -n org.hugapi.workshop/.MainActivity
```

A second build signed by the same disposable key can be installed with
`adb install -r "$apk"` to exercise an upgrade without deleting the
database. Stop the disposable emulator with `adb emu kill` when finished.

## Snapshot row upgrade, 27 December 2026

A fresh AOSP 35 x86-64 emulator ran three locally signed builds in a
loopback-only namespace with USB hidden. The ADB reverse list was empty.
Android, Gradle, Rust and Flutter used disposable copies of cached tools.
After moving the Flutter SDK and pub cache, running
`dart pub get --offline` in the copied SDK's `packages/flutter_tools`
regenerated its local package paths before creating the runner.

The baseline and records builds used `ac5a5e26`. For the upgrade only the
journal example was replaced with the version from `c87dadb7`. This tests
an app-code change on the same SDK. All three APKs passed signature,
permission, ABI and exact embedded-source checks. The packaged
`hug/store.py` matched the SDK byte for byte and contained `Snapshot.row`.
Only the second journal used it.

1. The first journal rejected quantity 0, kept **Sand** and **Birch**, then
   saved quantity 1. The [correction driver](../flutter/mobile/check_correction.py)
   checked prefill, refused 0 and saved quantity 4. Entry 1 reached
   revision 2 and survived a cold restart.
2. After `adb install -r` the updated app showed the same single entry,
   revision, displayed time, quantity and note. The driver again rejected
   0 and changed 4 to 6. The row refreshed to revision 3 and reappeared on
   cold restart. The only displayed timestamp remained unchanged.
3. The separate records app disabled **Remind** at zero minutes. An empty
   title produced a field error and focused Title while retaining **Lathe**.
   Entering **Hinge** and **15** enabled **Remind**. One save showed the
   record with a generated UTC timestamp. The
   [records driver](../flutter/mobile/check_records.py) checked both cold
   launches in dark mode. Returning to the journal still showed its one
   Sand entry at revision 3.

| Private build | Bytes | SHA-256 |
| --- | ---: | --- |
| Journal before | 20,611,176 | `576ac188ccc3f9fc0cc96f44ddc4702b80796804b3f8928b0ecbb3d39d1d8632` |
| Journal after | 20,611,152 | `7ab9bbb2ec803d725b82639ae80a41660b3259c9942176d55e501d95d7491f24` |
| Workshop records | 20,610,720 | `914a91948cf91f8c95f548a12e5980a36e05be6a7cb8aaee78439653d63ae8ee` |

The [embedded C host probe](../flutter/mobile/ios/check_host.py) also
passed with the upgraded journal and the `ac5a5e26` core wheel on Linux
CPython 3.12 and 3.15. This checks the dispatcher and header syntax only.
It supplies no iPhone execution evidence. The emulator was stopped at the
end of the trial.

## Where work runs

- [Dart](../flutter/lib/mobile_offline.dart) uses the shared application
  widgets, light and dark themes, and re-reads tables on resume. It sends
  only the normal page requests through a private Flutter method channel.
- [The Android host](../flutter/mobile/MainActivity.kt) runs one serial
  worker for the app process across activity recreation. It refreshes the
  packaged runtime ZIP in private no-backup storage on cold start. The
  app's relative SQLite filename points into that same private directory.
- [The JNI bridge](../flutter/mobile/offline.c) initializes isolated CPython
  with the ZIP as its import path. Android installs the native libraries
  with the APK. The [entry module](../flutter/mobile/mobile_entry.py) loads
  them from that directory, checks protocol 28 and prepares only the
  reviewed journal's root page or the records example’s public `record`
  and `recent` functions. Rust and Python still validate the writer.
  Requests are bounded at 64 KiB, replies at 1 MiB. A failed request
  produces no automatic retry. There is no evaluator or path parameter.
- A separate [connected client](execution-mobile.md) requires an explicit
  temporary link to the host bridge. The downstream worker can live on
  the host. The offline app never migrates to it. A future synchronizer
  needs an explicitly trusted destination, per-operation authorization,
  conflict and duplicate handling, and a visible review of disclosed data.

## Evidence and limits

On 26 December 2026 the first APK rejected 0, preserved Birch, saved
quantity 1 and reopened with entry 1 at revision 1. An in-place upgrade
to the row-editing build showed the same row. Edit prefilled quantity 1.
Delete, 4, Tab and Enter committed once. The row refreshed to revision 2
with the original timestamp and note. A cold restart in dark mode and
a background/resume cycle both showed the corrected row. A separate
[Android command-line probe](../flutter/android_probe.py) rejected a forged
actor field and a stale revision and checked the corrected history across
two processes. The probe has its own data and does not exercise the UI.

The final build excludes desktop and fixture Python modules. It used
the workshop and page adapter from `cf183297` with the evolving shared
widgets. It weighed 20,243,148 bytes with SHA-256
`29911391b7d749f7e4712e1f72ff52596388f951c5e09f5f874f059f50ec4e6c`.
The final signed upgrade retained revision 2. Another Edit changed the
quantity to 6 and reopening showed one row at revision 3. Android reported
189 ms to cold activity start and one foreground PSS sample of 107,432 KiB.
Activity start excludes time to an interactive page. These are emulator
observations. The hash identifies this trial and changes with signing keys
and application sources. The checker rejects an older adapter against modified
source. No store distribution, production signing, hardware performance,
speech output, crash atomicity, access providers or multi-device sync
claim is implied.

For iOS, run `tools/build_mobile.sh ios` and pass the generated directory
containing `ios/` as `project` to the following check.

```sh
python3 -IB flutter/mobile/check.py ios "$project"
```

Linux generated a connected iOS 15.0 Runner and verified the workspace,
bundle identifier, deployment target, transport settings and Dart entry
point. The [Mac instructions](overnight-ios.md) cover Xcode, simulator,
signing and the remaining work to embed CPython and signed extensions.
There was no Apple build or iOS execution. The connected client still
requires a Mac session and cannot run Python offline on an iPhone.
