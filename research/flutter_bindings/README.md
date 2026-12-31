# Bounded SDK binding experiment

Keep this wheel out of ordinary installations. It adds a separate module
to the installed hug package. Use a disposable environment with the core
wheel, build, setuptools, Dart and a Flutter checkout. From this directory
use a fresh scratch directory outside the source checkout.

```sh
cp inspect.dart pubspec.yaml "$scratch/"
(cd "$scratch" && dart pub get --offline && dart run inspect.dart "$FLUTTER_ROOT" >sdk.json)
python generate.py "$scratch/sdk.json" "$scratch/sample"
python -m build --wheel "$scratch/sample"
python -m pip install "$scratch"/sample/dist/*.whl
hug build . --export-flutter --output "$scratch/client" --trusted-widget hug-sdk-sample==0.0.1
(cd "$scratch/client" && flutter pub get --offline && flutter analyze && flutter test && flutter build web --no-web-resources-cdn)
python -m hug.flutter_project run "$scratch/client" app.py --page / --web
```

The analyzer reads SDK source only. The Python allowlist specifies the
bridge types. Removing a selected parameter, making another one required
or introducing positional arguments fails generation. Dart compilation
checks constructor calls. Re-run with a second SDK and diff the emitted
sources before accepting a change. The AST alone cannot establish semantic
compatibility, inherited constraints or correct ownership.

Ten wrappers use a single explicit factory. They cover one nested child,
scalar named properties, text direction and a tap event. A synchronous
LayoutBuilder needs a value during layout. FadeTransition takes a live
Animation and CustomPaint a painter with local lifecycle. Keep all three
in Dart. Do not serialize objects, run builders in Python or round-trip
frames. No-go for automatic general SDK coverage. A small manually
reviewed subset is viable for application-specific wheels.
