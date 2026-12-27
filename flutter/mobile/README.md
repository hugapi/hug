# Check a workshop correction on Android

Use the [offline build and emulator instructions](../../research/mobile-offline.md).
These checks exercise the installed x86-64 APK through Android's accessibility
tree, taps and keyboard events. They require no app test hooks, host Python
server or shared storage.

1. In a private Linux namespace with only loopback and no USB bus, start
   a private ADB server and one disposable AOSP 35 x86-64 AVD named
   `offline_35` on port 5554. Use 540 × 1080 at 240 dpi, English,
   portrait and the default font size. Keep the screen unlocked. Use
   neither personal devices nor a shared ADB server.
2. Install the verified workshop build. In an empty journal, select Sand,
   enter quantity 1 and note Birch, then press Record activity once.
   Expect just entry 1. For an upgrade test, use `adb -s emulator-5554
   install -r "$apk"` with the same disposable signing key before continuing.
3. From the checkout, in that namespace, run

   ```sh
   python3 -IB flutter/mobile/check_correction.py --disposable
   ```

The command **force-stops the test app, modifies the synthetic row and
restarts the app**. Any unsaved draft in that test app is discarded.
It requires a one-digit quantity in entry 1, checks Edit has prefilled it,
submits an invalid zero and verifies retained focus, validation feedback
and unchanged history. It submits 4 (6 if already 4) and requires exactly
one revision increase, the same timestamp, note and identity, and no extra
row after refresh and cold restart. Repeating the test increments the
revision again. On failure inspect Recent before trying again. The script
does not retry a write, install packages or clear the database.

The host checks below can run outside the namespace without Android tools.
They exercise refusal before device contact on a networked host, refusal of
a different AVD before app launch, and synthetic row matching.

```sh
python3 -IB flutter/mobile/test_mobile.py
```

## Rehearsal on 26 December 2026

The initial in-place upgrade retained the synthetic Birch row at revision
3. Manual correction to 7 produced revision 4. The first scripted pass
changed 7 to 4 at revision 5. After an in-place upgrade to the clean
`d8e9a665` archive, the script observed revision 5, rejected 0, saved 6
at revision 6 and read the same corrected row after a process restart.
The ADB reverse list stayed empty. Both builds used an isolated SDK
cache and Android Emulator 36.2.12 with no external network access.

The latter development APK was 20,292,444 bytes and had SHA-256
`fa8e0f4d6388b638f72e9bf540a555b4d461dbbe9496758a6685a92535e1a981`.
Signature, x86-64 ABI, packaged Python and merged permission checks passed.
No Internet permission was requested. This run covered the packaged
workshop on one virtual display. It did not test other ABIs, hardware,
spoken feedback, arbitrary app packaging or production signing.

## Prepare the offline workshop for iOS

[Stage a Python-only resource and test the embedded dispatcher](ios/README.md)
before moving to Xcode. The Linux checks use real local Python, Rust and
SQLite. An Apple build, Runner channel and device execution remain open.
The separate [connected simulator client](../../research/overnight-ios.md)
still needs a host session.
