# hug-flutter distribution

The renderer stays in [flutter](../../flutter/BUILD.md). From the Hug root
use a disposable environment with build and setuptools 77 or later.
Cache the locked Dart packages, Flutter SDK artifacts and Linux build
tools described in the client guide. No installed Hug package is needed
to build the clients.

```sh
python -I extensions/flutter/build.py --out "$TMPDIR/renderer"
python -I tools/check_extension_boundaries.py "$TMPDIR/renderer/*.tar.gz" "$TMPDIR/renderer/*.whl"
```

This stages tracked paths from the working tree and builds a source archive,
then compiles the Linux and offline web clients from that archive using
the existing release scripts. Add `--sdist` to skip compilation. To verify
independence in a different directory use the following command.

```sh
python -m pip wheel --no-index --no-deps --no-build-isolation --no-cache-dir \
  --wheel-dir "$TMPDIR/rebuilt" "$TMPDIR"/renderer/hug_flutter-*.tar.gz
```

Use the paired Hug wheel for application tests. Run the Dart tests in
the extracted source after `bash tools/build_flutter.sh prepare` with
`cd flutter && flutter --no-version-check test --no-pub`. Integration
fixtures that import application examples require the full Hug checkout.
