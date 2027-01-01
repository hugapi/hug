# Prebuilt Flutter application wheel for Linux

The optional `hug-flutter` distribution contains the application runtime,
Linux x86-64 executable and engine, and a browser client with local CanvasKit.
Its sole Python dependency is `hug-dev==3.0.0a3`. Both clients use the installed
Python environment and the same authored application. hug studio has its
own distribution. The wheel needs no Qt, Dart or Flutter installation.

This is a private `linux_x86_64` build. Use a compatible Linux desktop
with GTK 3, GL and a working display for native applications. Browser apps
need a local Python process and browser. The wheel carries no manylinux,
other platform, physical phone or public release claim.

## Install an existing matched pair

Use a trusted directory with exactly one core wheel and one matching
renderer wheel. Verify their SHA-256 digests against the build receipts.
Use a new virtual environment, separate from any active beta installation.

```bash
python3.12 -m venv trial
trial/bin/python -I -m pip install --no-index --no-cache-dir --find-links=wheelhouse wheelhouse/hug_dev-*.whl wheelhouse/hug_flutter-*.whl
trial/bin/python -I -m pip check
trial/bin/hug --protocol
trial/bin/python -I -c 'import hug_flutter; print(hug_flutter.PROTOCOL_TAG)'
```

Both tags should read `3.0.0-alpha.3+protocol.28`. Matching tags alone do
not identify a particular revision. Run `hug ui calculate_shipping` and
`hug web --no-open calculate_shipping` from a trusted copy of
`examples/shipping` using the new environment's Flutter-enabled CLI.
Enter 10 and check 12.5. Select International and check 45.0. Stop the web
process after testing. Uninstalling `hug-flutter` leaves core installed.

## Build and check locally

Use a clean checkout and follow the [Flutter build prerequisites](../flutter/BUILD.md).
Build the core wheel separately. Run these commands from the repository
root with a fresh wheel output path.

```bash
tools/build_flutter.sh
python3.12 -IB tools/build_flutter_wheel.py --out wheelhouse
python3.12 -IB tools/build_flutter_wheel.py --verify wheelhouse/hug_flutter-*.whl
python3.12 -IB -m unittest discover -s tests -p test_flutter_wheel.py
```

The packager takes its inputs from `flutter/runtime.py` and
`flutter/build/{linux/x64/release/bundle,web}`. It checks the release version,
local CanvasKit configuration, three ELF headers, paths, file permissions,
member list, exact bytes and RECORD hashes. It refuses to overwrite an existing
wheel. The web bridge serves files in its web tree, so the packager includes
only listed release files and keeps debug symbols, maps and unrelated files
out. Keep the generated Flutter notices and Roboto license in both trees.
Revisit that list and the bootstrap check when changing Flutter SDK or
renderer. Verify browser requests and native startup again after building.

Two packaging passes over the same compiled files should be byte identical.
This check does not establish reproducible compilation, provenance, or runtime
library compatibility. `--verify` compares against local build outputs and
cannot authenticate an unknown wheel.
