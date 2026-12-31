"""Export an editable Flutter host, or start its trusted local backend."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from importlib.metadata import distribution
from pathlib import Path

CLIENT = """name: hug_client
publish_to: none
version: 1.0.0
environment:
  sdk: ^3.14.0
dependencies:
  flutter:
    sdk: flutter
  material_ui: 1.11.1
  http: 1.6.0
"""
HOST = """name: hug_flutter
publish_to: none
environment:
  sdk: ^3.14.0
dependencies:
  flutter:
    sdk: flutter
  hug_client:
    path: generated
  material_ui: 1.11.1
dev_dependencies:
  flutter_test:
    sdk: flutter
  flutter_lints: ^6.0.0
flutter:
  uses-material-design: true
"""
MAIN = """import 'package:flutter/semantics.dart';
import 'package:material_ui/material_ui.dart';
import 'package:hug_client/client.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final handle = SemanticsBinding.instance.ensureSemantics();
  AppLifecycleListener(onDetach: handle.dispose);
  final reply = await request({'action':'open'});
  runApp(MaterialApp(debugShowCheckedModeBanner:false, home: Scaffold(
    body: SafeArea(child: reply['root']?['kind'] == 'components'
      ? HugView(root:reply['root'], request:request, factories:factories)
      : const Text('Select a component page in the Python backend.')))));
}
"""
TEST = """import 'package:flutter_test/flutter_test.dart';
import 'package:hug_client/client.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('check the wire version', (tester) async {
    await tester.pumpWidget(MaterialApp(home:HugView(
      root:const {'version':0},request:(_) async => {})));
    expect(find.textContaining('matching Hug'),findsOneWidget);
  });
}
"""


def sources():
    base = Path(__file__).parent / "_flutter_sources"
    for name in (
        "components.dart",
        "controls.dart",
        "appearance.dart",
        "image_proof.dart",
        "record_views.dart",
        "record_clock.dart",
        "pipe.dart",
        "browser.dart",
        "index.html",
        "launch.js",
    ):
        file = base / name
        if not base.exists():
            file = (
                base.parents[2]
                / "flutter"
                / ("lib" if name.endswith(".dart") else "web")
                / name
            )
        yield name, file.read_bytes()


def widget_files(requirement):
    """Read installed distribution metadata and sources without loading Python."""
    name, sep, version = requirement.partition("==")
    dist = distribution(name)
    if not sep or dist.version != version:
        raise ValueError("Pin each trusted distribution with ==installed.version")
    manifests = [f for f in dist.files or () if f.name == "hug-widget.toml"]
    if len(manifests) != 1:
        raise ValueError("Expected one hug-widget.toml")
    manifest = manifests[0]
    info = tomllib.loads(manifest.read_text())
    package = info["package"]
    if info["contract"] != 1 or not re.fullmatch("[a-z][a-z0-9_]*", package):
        raise ValueError("Expected a Dart package for component contract 1")
    files = {}
    for item in dist.files:
        if not item.is_relative_to(manifest.parent / "dart"):
            continue
        rel = item.relative_to(manifest.parent / "dart")
        if ".." in rel.parts or rel.is_absolute():
            raise ValueError("Invalid package path")
        if rel.as_posix() == "pubspec.yaml" or rel.parts[0] in ("lib", "assets"):
            files[f"widgets/{package}/{rel}"] = item.read_binary()
    if f"widgets/{package}/lib/{package}.dart" not in files:
        raise ValueError("Missing Dart factory library")
    return package, info, files


def generate(widgets):
    data = {"lib/" + k: v for k, v in sources() if k.endswith(".dart")}
    imports = ["import 'components.dart';"]
    entries = {}
    spec = CLIENT
    for requirement in widgets:
        package, info, files = widget_files(requirement)
        name = info["name"]
        if (
            name in entries
            or data.keys() & files.keys()
            or not re.fullmatch(r"[a-z][a-z0-9_.-]*", name)
        ):
            raise ValueError("Duplicate or invalid widget name or package")
        data.update(files)
        spec += f"  {package}:\n    path: widgets/{package}\n"
        imports.append(f"import 'package:{package}/{package}.dart' as w{len(entries)};")
        entries[name] = f"  '{name}': w{len(entries)}.buildComponent,"
    data["pubspec.yaml"] = spec.encode()
    data["lib/client.dart"] = "\n".join(
        [
            *imports,
            "export 'components.dart';",
            "export 'pipe.dart' if (dart.library.js_interop) 'browser.dart';",
            "final factories = <String,ComponentFactory>{",
            *entries.values(),
            "};",
            "",
        ]
    ).encode()
    return data


def export(root, widgets):
    data = generate(widgets)
    if root.is_symlink():
        raise ValueError("Choose a local Flutter project")
    if root.exists():
        return _update(root, data)
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as folder:
        staged = Path(folder) / "host"
        _update(staged, data)
        staged.rename(root)


def _write(file, content):
    with tempfile.TemporaryDirectory(dir=file.parent) as folder:
        replacement = Path(folder) / "new"
        replacement.write_bytes(content)
        replacement.replace(file)


def _update(root, data):
    dest = root / "generated"
    record = dest / ".hug.json"
    if not root.exists():
        subprocess.run(
            [
                "flutter",
                "create",
                "--empty",
                "--no-pub",
                "--platforms=linux,web",
                "--project-name=hug_flutter",
                str(root),
            ],
            check=True,
        )
        for name, source in sources():
            if not name.endswith(".dart"):
                (root / "web" / name).write_bytes(source)
        (root / "lib/main.dart").write_text(MAIN)
        (root / "pubspec.yaml").write_text(HOST)
        (root / "test").mkdir(exist_ok=True)
        (root / "test/widget_test.dart").write_text(TEST)
    elif not record.is_file():
        raise ValueError("Choose a new directory or an existing Hug export")
    if dest.is_symlink() or record.is_symlink():
        raise ValueError("Use a local generated directory and inventory")
    previous = json.loads(record.read_text()) if record.exists() else {}
    if type(previous) is not dict or any(
        not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest)
        for digest in previous.values()
    ):
        raise ValueError("Invalid generated file inventory")
    hashes = {
        name: hashlib.sha256(content).hexdigest() for name, content in data.items()
    }
    for name in set(previous) | set(data):
        file = dest / name
        if (
            Path(name).is_absolute()
            or ".." in Path(name).parts
            or not file.resolve().is_relative_to(root.resolve() / "generated")
            or file.is_symlink()
        ):
            raise ValueError("Invalid generated file path")
        current = (
            hashlib.sha256(file.read_bytes()).hexdigest() if file.exists() else None
        )
        if current not in (previous.get(name), hashes.get(name)):
            raise ValueError(
                f"Edited generated file: {name}. Save your changes before regenerating."
            )
    for name in previous.keys() - data.keys():
        (dest / name).unlink(missing_ok=True)
    for name, content in data.items():
        file = dest / name
        file.parent.mkdir(parents=True, exist_ok=True)
        if hashes[name] != previous.get(name):
            _write(file, content)
    _write(record, json.dumps(hashes, sort_keys=True).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    create = commands.add_parser("export")
    create.add_argument("directory", type=Path)
    create.add_argument("--trusted-widget", action="append", default=[])
    run = commands.add_parser("run")
    run.add_argument("directory", type=Path)
    run.add_argument("options", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command == "export":
        export(args.directory, args.trusted_widget)
        return
    from . import _app_session

    _app_session.ROOT = args.directory.resolve()
    sys.argv[1:] = args.options
    return _app_session.main()


if __name__ == "__main__":
    sys.exit(main())
