# Workshop on Android without a server

The [workshop journal](../examples/workshop/journal/file.py) runs inside a
private development APK. Flutter displays the same forms and history as the
desktop app. Python, the Rust extension and SQLite all run on the emulator.
The APK requests no Internet permission. It has no session picker, ADB
reverse mapping, cloud service, sync or browser fallback.

The builder offers two reviewed examples for **Android x86-64**. It does not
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
