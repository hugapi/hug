# Try the shared Flutter client in an iPhone simulator

**iOS execution remains unverified.** Linux generated a Runner workspace
with an iOS 15.0 deployment target. I inspected the project and exercised
the host separately on Linux. An authenticated loopback request opened
Workbench, saved one fictional piece and read one row. No Apple device,
Xcode build, signing identity or simulator was used.

## Mac rehearsal

Use Flutter 3.50.1 and Dart 3.14.0 with cached iOS and web artifacts,
Roboto and the locked packages in [the build guide](../flutter/BUILD.md).
Follow [Flutter’s iOS setup](https://docs.flutter.dev/platform-integration/ios/setup)
to select Xcode, finish first launch and install an iOS simulator runtime.
The simulator needs neither an iPhone nor a device provisioning profile.
Start an iPhone in Device Hub on Xcode 27 or Simulator on earlier Xcode.
Run these commands from the checkout on that Mac.

```sh
flutter doctor -v
tools/build_mobile.sh ios
flutter devices
```

The script creates a fresh project under `build/mobile-*`, copies
`flutter/lib/mobile.dart` to its `lib/main.dart` and runs
`flutter build ios --simulator --no-pub` on macOS. The printed
`Prepared` line precedes compilation. Check the exit status.
From the generated directory containing `ios/Runner.xcworkspace`, run
`flutter run --no-pub -d SIMULATOR_ID` with the simulator identifier from
[Flutter’s CLI](https://docs.flutter.dev/reference/flutter-cli).

In a second terminal on the same Mac, start at the checkout root with
stable Rust and CPython 3.12. The host checks for web assets even for a
native client. Use a trusted copy of the example and a fresh directory.

```sh
repo="$PWD"
trial=$(mktemp -d)
python3.12 -m venv "$trial/host"
"$trial/host/bin/python" -m pip install .
tools/build_flutter.sh web
mkdir "$trial/app"
cp examples/workshop/quick/file.py "$trial/app/"
cd "$trial/app"
"$trial/host/bin/python" -IB "$repo/flutter/runtime.py" --web --no-open file.py
```

Enter the full printed link including the fragment into **Private session
link** and choose **Connect**. Keep it private. Anyone with the link and
local access can submit changes. Tap **Record one finished piece** once,
check Recent for one row, then reconnect and check the row remains.
Stop Python with Ctrl+C. The SQLite file stays in the trial’s app directory.

The [client](../flutter/lib/loopback.dart) accepts only a literal
`127.0.0.1` session. It sends the secret in a header. Verify that this
simulator can reach the Mac over loopback. If the connection fails, keep
the host local and record the simulator version and error without the link.

## Physical devices and offline execution

For a device build, open the generated workspace and select Runner.
Use a unique bundle ID, select a team and configure automatic signing.
Pair a trusted iPhone, enable Developer Mode and select it to test a
signed build. [Apple’s device instructions](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices)
cover provisioning. A [Personal Team](https://developer.apple.com/help/account/basics/about-your-developer-account)
supports temporary personal testing. [Distribution](https://docs.flutter.dev/deployment/ios)
requires separate signing and program enrollment.

A physical phone’s [loopback address](https://developer.apple.com/documentation/network/ipv4address/loopback)
points to itself. Installing this client would still leave the Mac session
unreachable. A private device transport with authenticated encryption
or an on-device runtime is separate work.

Offline execution would require [embedding CPython](https://docs.python.org/3/using/ios.html),
bundling the standard library and reviewed application code, building
the Hug Rust extension for iOS and packaging native extensions as signed
frameworks. Replace the desktop subprocess with in-process calls because
[Python on iOS cannot spawn a worker](https://docs.python.org/3/library/intro.html#mobile-platforms).
Keep SQLite in the app container and ship feature code with the bundle.
Review [Apple’s guideline 2.5.2](https://developer.apple.com/app-store/review/guidelines/#software-requirements)
before planning code updates. This runner contains no Python runtime.
