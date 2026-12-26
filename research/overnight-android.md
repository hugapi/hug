# Android trial · 26 December 2026

| Trial | Execution and storage | Evidence |
| --- | --- | --- |
| Installed Flutter APK | Python and SQLite on Linux | Recorded, corrected, rejected a stale revision, disconnected and recovered |
| Standalone Android executable | CPython, Hug's Rust extension and SQLite inside the emulator | Exercised the same page adapter with the host stopped and retained a corrected row across two processes |
| Single offline APK | Would combine the two | Still open. The APK has no Python runtime. |

See the [iPhone simulator rehearsal](overnight-ios.md) for Xcode and signing.
No physical device, personal credentials, LAN listener or cloud service
were used. Both trials used fictional workshop entries.

## Connected client

Use [the framework build](../flutter/BUILD.md#mobile-development-clients).
The test APK used Flutter 3.50.1, Dart 3.14.0, JDK 21, Android SDK 36 and
a disposable debug key. It weighed 50,818,071 bytes with version
3.0.0-alpha.2, minimum API 24, target 36 and native code for arm64-v8a,
armeabi-v7a and x86_64. `apksigner verify` passed. SHA-256 for this build
was `b2fac4b7fc8e960d008533076d69e1886f8ea1cee4aa8d5bdf062079c0827afe`.
Builds with other keys will differ.

Use a disposable emulator with its own SDK, home, Android user directory
and ADB server. Keep ADB, the emulator and host in a loopback-only network
namespace with USB hidden. The successful Linux trial used a private
disk-backed temporary directory, KVM and [Emulator 36.2.12](https://developer.android.com/studio/emulator_archive).
The AVD used AOSP 35 x86_64 with a Pixel 4 profile, 540 × 1080 pixels
and 240 dpi for a 360 × 720 logical display.

```sh
emulator -avd overnight_35 -port 5554 -no-window -no-audio -no-snapshot \
  -no-boot-anim -no-metrics -gpu swangle -feature -Vulkan -accel on \
  -cores 4 -memory 3072
```

In the same isolation boundary, choose only the disposable emulator.
Expect 1 from both property checks before installation.

```sh
export ANDROID_SERIAL=emulator-5554
adb shell getprop sys.boot_completed
adb shell getprop ro.kernel.qemu
```

Set `apk` to the build output. Open a fresh copy of the workshop journal
in the beta terminal and leave the server running.

```sh
adb install "$apk"
hug web --flutter --no-open file.py
```

Keep the full printed link private. Anyone with it and local access can
submit actions. In a second isolated shell with the same serial, set
`port` to the port number only.

```sh
adb reverse "tcp:$port" "tcp:$port"
adb shell am start -W -n org.hugapi.hug_flutter/.MainActivity
```

Enter the complete link in **Private session link** and tap **Connect**.
Keep it out of shell history. The [transport](../flutter/lib/loopback.dart)
accepts only literal 127.0.0.1 HTTP sessions on unprivileged ports.
It uses the existing session header, bypasses proxies, refuses redirects
and never retries writes. Use only a trusted emulator and worker. This
link identifies a temporary session. It cannot distinguish two people.

The rehearsal used an isolated installed wheel and the checkout's
`flutter/runtime.py --web --no-open file.py` with a placeholder index.
The APK supplied the widgets. The server still required the expected
Host, Origin, method and session token.

1. The initial APK saved Sand with note Birch and corrected quantity 1
   to 4 on entry 1. Repeating revision 1 failed.
2. Replacing the host with the installed wheel at `82936ec9`, upgrading
   to the final APK and opening a fresh link showed entry 1 at revision 2.
   The final APK corrected it to 6 at revision 3. Repeating revision 2
   focused Revision and explained how to recover.
3. After a cold restart and reconnection the app saved Paint with note Pine
   as entry 2. Removing the reverse mapping and pressing Refresh hid old
   rows and showed Disconnected. Home, restoring the mapping and resuming
   restored both rows without another submission.
4. The final cold activity start reported 232 ms in `am start -W`.
   One foreground `dumpsys meminfo` sample after recovery showed 80,604
   KiB total PSS. First usable page time on hardware remains unmeasured.

Stop Python, remove this trial's mapping and close the emulator.

```sh
adb reverse --remove "tcp:$port"
adb emu kill
```

Emulators 37.1.11 and 37.3.10 installed the APK but crashed during
graphical startup. A diagnostic trace on 37.1.11 showed SIGILL in the
host gfxstream GLES decoder. The successful run used the archived version
above. Physical installation, ARM execution, spoken accessibility and a
production transport remain unverified.

## On-device Python

Use the [official CPython 3.15.0 Android x86_64 archive](https://www.python.org/downloads/release/python-3150/)
with SHA-256 `2413d51948d612cf42baefba25295bb83c2ed84df5726af6fe5bde2dec5d87e7`.
Extract into a disposable directory. Install Rust 1.100.0 with the
`x86_64-linux-android` target, cache locked crates and add Android
NDK 28.2.13676358's LLVM toolchain bin directory to PATH.
Set `prefix` to the absolute path of the extracted prefix folder.

```sh
tools/build_android_probe.sh "$prefix"
```

The [script](../tools/build_android_probe.sh) cross-compiles `hug-python`
against libpython, includes Hug, the shared page adapter and workshop
source, and builds a tiny executable using `Py_BytesMain`. This test
archive contains an interpreter. Keep it private. Use only a disposable
emulator selected as above. Stop Python on the host and check that
`adb reverse --list` is empty. Set `probe` to the printed archive.

```sh
trial=$(adb shell mktemp -d /data/local/tmp/hug.XXXXXXXX)
adb push "$probe" "$trial/probe.tgz"
adb shell "cd '$trial' && tar xzf probe.tgz"
for phase in create reopen; do
  adb shell "cd '$trial' && LD_LIBRARY_PATH='$trial/lib' PYTHONHOME='$trial' ./probe -B exercise.py $phase"
done
```

The [fixture](../flutter/android_probe.py) checked protocol 28 and used
Rust validation via the Flutter adapter. Quantity 0 left history empty.
Saving 1 and correcting to 4 advanced the revision once. A stale change
to 3 failed. Two Android processes reported the same single Sand entry
at revision 2 with quantity 4 and note Birch.

The emulator shell has different permissions from an Android app. A
self-contained APK needs [embedded CPython](https://docs.python.org/3/using/android.html),
reviewed dependencies, private files, application lifecycle tests and
an in-process request adapter. Keep the test interpreter out of that APK.
