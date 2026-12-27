# One signed-in workshop from AOSP and desktop Chrome

The [cross-client exercise](rehearse_workshop_android.py) uses the installed
Flutter **web app** from Chromium's WebView test shell on a disposable AOSP
35 emulator and a separate Linux Chrome process. Both use the same local
Python worker and SQLite database. The test creates a fictional project,
two temporary sign-in codes and the database in a disposable directory.

## Repeat privately

Use the [isolated Android test profile](../flutter/mobile/README.md) with
a fresh `offline_35` x86-64 AVD, 540 × 1080 at 240 dpi, KVM and the stock
`org.chromium.webview_shell` package. No APK installation is needed. Boot
only this AVD in a disposable home and loopback-only Linux namespace
without USB. Use the private ADB server there. Leave the test shell closed
and all forwarding lists empty. The driver checks these constraints before
opening the app.

Install matching hug and hug-flutter wheels into an app-only environment.
Use the matching example from the same checkout. Run from the repository
root inside the namespace with Playwright, local Chrome and the Android SDK
platform tools available. Use a short private temporary path for Chrome.

```sh
ANDROID_SERIAL=emulator-5554 python -IB research/rehearse_workshop_android.py \
    --app "$APP_ENV" --chromium "$CHROME"
```

ADB forwards the test shell's local debugging socket to a temporary
loopback port. Playwright relays the emulator's HTTP requests to their
original loopback URLs, disables redirects on the relay and returns
the actual worker responses to the guest. The guest has no listener for
the app. The driver never uses ADB reverse. Chrome accesses the worker
directly. Stop and discard the test AVD and private home after the run.

## Results

The [same app-only wheels and fixture](workshop-studio.md) from
`39a8e1c2` passed with Android 15 system WebView 124.0.6367.219, Linux
Chrome 159.0.8154.58 and Playwright 1.66.1.

- Jo on Android selected the project Kim created on desktop. A single
  start produced revision 1. Both editors opened that revision.
- Kim's correction succeeded. Jo's stale submission was refused. After
  refreshing, Jo saw revision 2 with Kim's note and replaced the draft.
  The new draft survived real emulator rotations from 360 to 672 logical
  pixels and back, verified through the browser's accessible textbox.
- The relay dropped the reply to Jo's next correction **after** the worker
  reported success. A second press was blocked. The reconnect probe sent
  only action and session access. Both clients refreshed to revision 3 with
  Jo's note. Jo sent two correction requests in total, including the
  refused stale one.
- Kim lost access on refresh after revocation. Jo signed out. Neither
  client retained the protected heading or the checked code, search or
  note values in input elements.

Controls were driven through browser semantics and keyboard events. This
is an instrumented web transport check. Native Android packaging,
physical touch or screen reader use, real connection loss, phone networking
and deployment remain separate checks.
