# Offline workshop embedding checks

**No offline iOS app has been built yet.** These files prepare the reviewed
workshop resource and its in-process interface. The Linux probe runs without
Flutter, a host service or the Python subprocess adapter.

From the checkout, choose a fresh output directory and a trusted matching
Linux core wheel. The compiler test links and runs native code from that
wheel. Use CMake 3.21 or later, Clang, Linux CPython development files and a matching
`python3.X-config` on PATH.

```sh
out=$(mktemp -d)
python3 -IB flutter/mobile/ios/stage.py "$out/workshop.zip"
python3.15 -IB flutter/mobile/ios/check_host.py "$wheel"
```

[stage.py](stage.py) uses the Android builder's application selection with
an empty Python prefix. The uncompressed ZIP contains the Python framework,
reviewed journal, page adapter and mobile entry point. There is no standard
library, database, native code, signing key or host site-packages in it.
Staging refuses to overwrite an existing archive. Regenerate the resource
when the source changes. Include it at build time only.

## Ordinary functions

With the matching core wheel installed, use the Android selector and
the same Python-only archive format. Choose a fresh archive path.

```sh
python -IB flutter/mobile/ios/stage.py "$out/forms.zip" --target app.py:shipping
python3.15 -IB flutter/mobile/ios/check_host.py "$wheel" --forms
```

The second command builds a separate synthetic resource. The Linux host
checked the selected form, denial of an unselected call, invalid input
and recovery. No Apple binary is produced. The existing authored iOS
surface build remains separate.

## Verified locally

On 26 December 2026, [check_host.py](check_host.py) passed with CPython
3.12 and 3.15 on Linux x86-64 and the core wheels from `d8e9a665` and `3e373a46`. It
compiled [workshop.c](workshop.c) with warnings treated as errors and
linked the wheel's exported `PyInit__native` as the built-in `hug._native`.
The interpreter accepted only the supplied standard library, extension
directory and resource archive as import paths. A conflicting workshop
module in the writable data directory stayed inert.

Four separate probe processes opened the page, validated and saved a
synthetic row, corrected it and reopened it. Checks included malformed
and oversized messages, calls from the wrong thread, zero quantity, a
forged actor field, stale correction, a single revision increase and an
unchanged timestamp and row count. The probe used a temporary private
directory for SQLite.

Clang parsed [workshop.h](workshop.h) as a freestanding Objective-C header
for an iOS 15 arm64 device and two simulator targets (arm64, x86-64). The implementation
compiled against Linux headers only. No Swift compiler, Xcode, Apple SDK,
iOS CPython distribution or Apple Rust targets were available here.

## Build the bridge library

[CMakeLists.txt](CMakeLists.txt) builds a static library and installs its
header. The same target passed the Linux host exercise on CPython 3.12
and 3.15 with core f618fec6. The following simulator configuration is
pending a Mac with Xcode. Set `IOS_PYTHON_HEADERS` to the simulator
distribution's directory containing both Python.h and pyconfig.h.

```sh
cmake -S flutter/mobile/ios -B "$out/simulator" -G Xcode \
  -DCMAKE_SYSTEM_NAME=iOS -DCMAKE_OSX_SYSROOT=iphonesimulator \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=15.0 -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DHUG_PYTHON_HEADERS="$IOS_PYTHON_HEADERS"
cmake --build "$out/simulator" --config Release
cmake --install "$out/simulator" --config Release --prefix "$out/staged"
```

For a device, use a separate build directory, device headers and
`iphoneos`. Link the resulting library once in Runner. The archive
still needs the Python and Rust symbols at final link time.

## Remaining Mac integration and acceptance

1. Start a separate disposable Flutter Runner with
   [mobile_offline.dart](../../lib/mobile_offline.dart) as its entry.
   Keep the existing [connected simulator trial](../../../research/overnight-ios.md)
   independent. Add the ZIP as a bundled resource. Link `libhug_workshop.a`
   and expose `workshop.h` to the host. Leave [host.c](host.c) out of Runner.
2. Embed a matching iOS CPython build and standard library. Provide Apple's
   signed extension layout including SQLite. Build the Rust extension for
   each selected Apple target, link it so `PyInit__native` is available,
   and check the assembled app's architecture, deployment target and code
   signatures. The Linux wheel cannot supply Apple code. Verify every
   dependency imports on the simulator, including the page adapter's
   desktop-related imports.
3. Establish a writable private Application Support directory before
   opening the workshop. The example resolves a relative SQLite path on
   import. The host probe sets its process working directory at launch.
   Verify the equivalent storage choice on iOS without racing other file
   users. Never add this writable directory to the Python search path.
4. Bind the Flutter channel `org.hugapi.offline`, method `request`, to
   one dedicated thread across scene changes. A serial queue may change
   threads. Call `hug_workshop_start` once with the absolute resource,
   standard library and extension paths from the installed app. Stop on
   failure. Forward at most 64 KiB per request to `hug_workshop_request`
   and supply a 1 MiB reply buffer off the stack. Return the reported
   bytes on the main thread. A zero-length response has unknown outcome.
   Surface the failure and never replay the request.
5. Repeat the [Android correction scenario](../README.md) on the simulator
   and then a signed device with no connection. Check suspension, process
   restart and upgrade preserve the same private history. Verify no
   duplicate writes and no fallback to a host. Record platform versions,
   signing and storage observations separately from the Linux probe.
