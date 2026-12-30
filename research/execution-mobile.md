# Native Flutter with a separate worker

Verified on Linux on 26 December 2026. A native Android client and a native
Linux window each ran the shipping form from an empty client directory.
The application lived in a separate process on the same host. The bridge
selected its private Unix socket with `--on` and fetched the contract with
`--remote-only`. Each test had its own loopback-only network namespace.

## Rehearsal

Use an installed execution wheel and a checkout with the
[Flutter clients built](../flutter/BUILD.md). Set `ROOT` to the checkout,
`PY` to the installed environment's Python and `SOCKET` to a fresh short
socket path inside a user-private directory. Use the same variables in each
terminal. Run the worker from a disposable copy of
[the invariants example](../examples/invariants/file.py).

```sh
hug serve quote_shipping --socket "$SOCKET"
```

For call counts, the test copy added one line immediately before the return.

```python
with open("calls", "a") as log:
    print(weight, international, file=log)
```

Start the bridge from an empty directory.

```sh
"$PY" -IB "$ROOT/flutter/runtime.py" --web --no-open --on "$SOCKET" --remote-only quote_shipping
```

Use a disposable Android emulator with USB hidden. Install the development
APK, reverse the printed loopback port with
`adb -s "$SERIAL" reverse "tcp:$PORT" "tcp:$PORT"` and enter the private
link in the app. Keep the session link secret. Remove the reverse mapping
after testing. The APK was reused unchanged from the workshop trial, SHA-256
`b2fac4b7fc8e960d008533076d69e1886f8ea1cee4aa8d5bdf062079c0827afe`.
The test used Android Emulator 36.2.12, API 35 x86_64, KVM, software graphics
and a 540 × 1080 display. The native client communicated with the Python
bridge over loopback. The bridge held the worker connection details.

| Android action | Observed result | Total handler calls |
| --- | --- | --- |
| Connect | Weight, minimum hint and International control | 0 |
| Submit −1 | Weight focused with “weight must be at least 0.” | 0 |
| Correct to 10 | 12.5 | 1 |
| Check International and submit | 45.0 | 2 |
| Stop only the worker, submit again | Draft retained, previous result replaced by “Could not confirm the result. Check the outcome before trying again.” | 2 |

The two logged arguments were `10.0 False` and `10.0 True`. The client
directory remained empty. No local handler or retry was observed.

For Linux, use a fresh worker and empty client directory, then launch the
native window from the latter.

```sh
"$PY" -IB "$ROOT/flutter/runtime.py" --on "$SOCKET" --remote-only quote_shipping
```

Using the private KWin compositor and AT-SPI helpers from
[native_smoke.py](../flutter/native_smoke.py), entering 10, checking
International and tapping Quote Shipping produced 45.0 and exactly one
worker call. These were targeted rehearsals. The existing smoke script
does not run this sequence automatically.

## Scope

This checks the native renderers against a separately selected local worker.
The Android header shows the bridge port. It does not identify the downstream
worker. A shared deployment would need a trustworthy destination display and
end-user authorization. No AWS account, physical device, iOS build,
cross-host transport or offline Python execution was involved.
