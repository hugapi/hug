"""Package the prebuilt Linux and web application clients for offline installs."""

import argparse
import base64
import glob
import hashlib
import json
import os
import runpy
import stat
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / "tools/check_wheel.py"))
PROTOCOL_TAG = "3.0.0-alpha.3+protocol.28"
VERSION = "0.1.0a2"
PLATFORM = "linux_x86_64"
TAG = f"py3-none-{PLATFORM}"
FILENAME = f"hug_flutter-{VERSION}-{TAG}.whl"
INFO = f"hug_flutter-{VERSION}.dist-info"
RECORD = f"{INFO}/RECORD"
LINUX = "build/linux/x64/release/bundle"
WEB = "build/web"
RUNNER = f"{LINUX}/hug_flutter"
NATIVE = [RUNNER, f"{LINUX}/lib/libapp.so", f"{LINUX}/lib/libflutter_linux_gtk.so"]
ASSETS = [
    "AssetManifest.bin",
    "FontManifest.json",
    "fonts/MaterialIcons-Regular.otf",
    "fonts/Roboto-Regular.ttf",
    "fonts/Roboto-Medium.ttf",
    "fonts/Roboto-Bold.ttf",
    "fonts/Roboto_LICENSE.txt",
    "packages/material_ui/shaders/ink_sparkle.frag",
    "shaders/ink_sparkle.frag",
    "shaders/stretch_effect.frag",
]
# Package only release inputs. In particular the web bridge serves every file
# in build/web, so never sweep in debug symbols, source maps or scratch files.
CLIENT = [
    *NATIVE,
    f"{LINUX}/data/icudtl.dat",
    f"{LINUX}/data/flutter_assets/NOTICES.Z",
    f"{LINUX}/data/flutter_assets/NativeAssetsManifest.json",
    f"{LINUX}/data/flutter_assets/version.json",
    *(f"{LINUX}/data/flutter_assets/{name}" for name in ASSETS),
    *(f"{WEB}/assets/{name}" for name in ASSETS),
    f"{WEB}/assets/NOTICES",
    f"{WEB}/assets/AssetManifest.bin.json",
    f"{WEB}/index.html",
    f"{WEB}/launch.js",
    f"{WEB}/install/index.html",
    f"{WEB}/install/app.webmanifest",
    f"{WEB}/install/icon-192.png",
    f"{WEB}/install/icon-512.png",
    f"{WEB}/version.json",
    f"{WEB}/flutter.js",
    f"{WEB}/flutter_bootstrap.js",
    f"{WEB}/flutter_service_worker.js",
    f"{WEB}/main.dart.js",
    *(
        f"{WEB}/canvaskit/{engine}.{ext}"
        for engine in ("canvaskit", "chromium/canvaskit", "webparagraph/canvaskit")
        for ext in ("js", "wasm")
    ),
]
GENERATED = {
    "hug_flutter/__init__.py": (
        f'PROTOCOL_TAG = "{PROTOCOL_TAG}"\nREVIEWED_NUMERIC_FOCUS = True\nCOMPONENT_VERSION = 2\n'
    ).encode(),
    f"{INFO}/WHEEL": (
        f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {TAG}\n"
    ).encode(),
    f"{INFO}/METADATA": (
        "Metadata-Version: 2.4\nName: hug-flutter\n"
        f"Version: {VERSION}\nRequires-Python: >=3.11\n"
        "Requires-Dist: hug-dev==3.0.0a3\nLicense-File: LICENSE\n"
    ).encode(),
}


def inputs(root):
    sources = {f"{INFO}/licenses/LICENSE": root / "LICENSE"}
    for name in ["runtime.py", *CLIENT]:
        sources[f"hug_flutter/{name}"] = root / "flutter" / name
    for path in sources.values():
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Expected a non-empty regular file without links: {path}")
    if not os.access(root / "flutter" / RUNNER, os.X_OK):
        raise ValueError("Linux release runner is not executable.")
    for name in (f"{LINUX}/data/flutter_assets", WEB):
        version = json.loads((root / "flutter" / name / "version.json").read_bytes())
        if (
            not isinstance(version, dict)
            or version.get("package_name") != "hug_flutter"
            or version.get("version") != PROTOCOL_TAG.split("+")[0]
        ):
            raise ValueError(f"Wrong application or release version in {name}.")
    # This allowlist is specific to the offline dart2js CanvasKit build.
    bootstrap = (root / "flutter" / WEB / "flutter_bootstrap.js").read_text("utf-8")
    config = bootstrap.partition("_flutter.buildConfig = ")[2].split(";", 1)[0]
    settings = json.loads(config)
    expected = {
        "compileTarget": "dart2js",
        "renderer": "canvaskit",
        "mainJsPath": "main.dart.js",
    }
    if (
        not isinstance(settings, dict)
        or settings.get("useLocalCanvasKit") is not True
        or settings.get("builds") != [expected, {}]
    ):
        raise ValueError(
            "Rebuild the local CanvasKit client with tools/build_flutter.sh web."
        )
    return sources


def mode(name):
    return stat.S_IFREG | (0o755 if name == f"hug_flutter/{RUNNER}" else 0o644)


def verify(wheel, root=ROOT):
    """Check the exact build inputs, executable bit, native ABI and RECORD."""
    boundary = runpy.run_path(str(ROOT / "tools/check_extension_boundaries.py"))
    boundary["check"](root, [glob.escape(str(wheel))])
    sources = inputs(root)
    names = set(sources) | set(GENERATED) | {RECORD}
    with ZipFile(wheel) as archive:
        if sorted(archive.namelist()) != sorted(names) or wheel.name != FILENAME:
            raise ValueError("Unexpected Flutter wheel name or contents.")
        for entry in archive.infolist():
            if entry.external_attr >> 16 != mode(entry.filename):
                raise ValueError(f"Incorrect permissions for {entry.filename}.")
        for name, data in GENERATED.items():
            if archive.read(name) != data:
                raise ValueError(f"Unexpected {name}.")
        CHECK["verify_native_platform"](
            archive, PLATFORM, *(f"hug_flutter/{name}" for name in NATIVE)
        )
        CHECK["verify_record"](archive, RECORD, {})
        for name, path in sources.items():
            content = archive.read(name)
            if content != path.read_bytes():
                raise ValueError(f"Flutter wheel differs from build input {name}.")
            CHECK["verify_source_paths"](content, root)


def build(out, root=ROOT):
    sources = inputs(root)
    out.mkdir(parents=True, exist_ok=True)
    destination = out / FILENAME
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        candidate = Path(tmp) / FILENAME
        with ZipFile(candidate, "w") as archive:
            rows = []

            def add(name, data):
                entry = ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = mode(name) << 16
                archive.writestr(entry, data, compress_type=ZIP_DEFLATED)

            for name in sorted([*sources, *GENERATED]):
                data = (
                    sources[name].read_bytes() if name in sources else GENERATED[name]
                )
                add(name, data)
                digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                rows.append(
                    f"{name},sha256={digest.decode().rstrip('=')},{len(data)}\n"
                )
            add(RECORD, ("".join(rows) + f"{RECORD},,\n").encode())
        verify(candidate, root)
        # Publish a complete verified file without replacing an earlier build.
        os.link(candidate, destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="New wheel output directory")
    action.add_argument("--verify", type=Path, help="Compare wheel with this build")
    args = parser.parse_args()
    try:
        if args.verify:
            wheel = args.verify
            verify(wheel)
        else:
            wheel = build(args.out)
        print(hashlib.sha256(wheel.read_bytes()).hexdigest(), wheel)
    except (ValueError, OSError, BadZipFile) as error:
        parser.error(str(error))
