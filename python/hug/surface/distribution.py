"""Generate an isolated Flutter runner. Never import the packaged project."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import load, save, web
from .branding import icon, native_icons, token_asset


def build(
    source,
    platform,
    output=None,
    build_number=1,
    android_arch="android-arm64",
    *,
    trusted_widgets=None,
):
    model = load(source / "surface.json")
    name = model["name"]
    output = (output or Path(f"{name}-{platform}")).absolute()
    if platform == "web":
        web.build(source, output, trusted_modules=trusted_widgets)
        print(output / "index.html")
        return

    widgets = {}
    photos = {}

    def check_native(item):
        if item["kind"] == "extension" and (
            "flutter" in item["targets"] or platform in item["targets"]
        ):
            tag = item["tag"]
            if tag in (trusted_widgets or {}):
                widgets[tag] = trusted_widgets[tag]
        if item["kind"] == "album":
            for row in item["items"]:
                photos[row["photo"]] = token_asset(source, row["photo"])
        if item["kind"] not in (
            "album",
            "column",
            "row",
            "heading",
            "text",
            "board",
            "notebook",
            "extension",
        ):
            raise ValueError(f"{item['kind']} requires the web renderer")
        for child in item["children"]:
            check_native(child)

    check_native(model["root"])
    if set(trusted_widgets or {}) != set(widgets):
        raise ValueError("Widget was not declared for this target")
    host = {
        "linux": "linux",
        "windows": "win32",
        "ios": "darwin",
        "macos": "darwin",
    }.get(platform)
    if host and host != sys.platform:
        raise ValueError(f"Build {platform} on {host} with Flutter installed")
    if not name.isalpha() or not name.isascii():
        raise ValueError("Use lowercase letters for native package names")
    org, _, product = model.get("appId", "").rpartition(".")
    if not org or product != name:
        raise ValueError(
            "Set app_id to a reverse-domain identifier ending with the application name"
        )
    if build_number < 1:
        raise ValueError("Choose a positive build number")
    flutter = shutil.which("flutter")
    if not flutter:
        raise ValueError("Install Flutter with the requested platform SDK")
    output.mkdir(parents=True)
    runner = output / "runner"

    def run(*args):
        try:
            subprocess.run(
                [flutter, *args], cwd=runner if runner.exists() else output, check=True
            )
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"Flutter {args[0]} failed for {platform}") from exc

    run(
        "create",
        "--offline",
        "--no-pub",
        f"--platforms={platform}",
        "--org",
        org,
        "--project-name",
        name,
        str(runner),
    )
    assets = Path(__file__).parent
    save(model, runner / "surface.json")
    shutil.copyfile(assets / "main.dart", runner / "lib/main.dart")
    imports = ["import 'package:flutter/widgets.dart';"]
    entries = []
    for i, (tag, code) in enumerate(sorted(widgets.items())):
        (runner / f"lib/plugin_{i}.dart").write_bytes(code)
        imports.append(f"import 'plugin_{i}.dart' as plugin{i};")
        entries.append(f"'{tag}':plugin{i}.render,")
    (runner / "lib/widgets.dart").write_text(
        "\n".join(
            imports
            + [
                "final widgets=<String,Widget Function(Map<String,dynamic>)>{",
                *entries,
                "};",
            ]
        )
    )
    for filename, content in photos.items():
        (runner / filename).write_bytes(content)
    bundled = json.dumps(["surface.json", *photos])
    font = ""
    if path := model["tokens"].get("fontFile"):
        (runner / "custom.ttf").write_bytes(token_asset(source, path))
        font = "  fonts:\n    - family: Custom\n      fonts:\n        - asset: custom.ttf\n"
    pubspec = runner / "pubspec.yaml"
    if pubspec.read_text().count("\nflutter:\n") != 1:
        raise ValueError("Unsupported Flutter asset template")
    pubspec.write_text(
        pubspec.read_text().replace(
            "\nflutter:\n", f"\nflutter:\n  assets: {bundled}\n" + font
        )
    )
    native_icons(model, runner, platform)
    options = []
    if platform == "android":
        path = runner / "android/app/src/main"
        activity = path / "kotlin" / Path(*org.split(".")) / name / "MainActivity.kt"
        activity.write_text(
            (assets / "MainActivity.kt")
            .read_text()
            .replace("APP_NAME", name)
            .replace("org.hugtrial", org)
        )
        manifest = path / "AndroidManifest.xml"
        if manifest.read_text().count(f'android:label="{name}"') != 1:
            raise ValueError("Unsupported Android manifest template")
        manifest.write_text(
            manifest.read_text().replace(
                f'android:label="{name}"',
                f'android:label="{name.title()}" android:allowBackup="false"',
            )
        )
        options = ["--target-platform", android_arch]
    if platform in ("ios", "macos"):
        options = ["--no-codesign"] if platform == "ios" else []
    run("pub", "get", "--offline")
    run(
        "build",
        "apk" if platform == "android" else platform,
        "--release",
        "--no-pub",
        f"--build-number={build_number}",
        *options,
    )
    patterns = {
        "android": "app/outputs/flutter-apk/app-release.apk",
        "linux": "linux/*/release/bundle",
        "windows": "windows/*/runner/Release",
        "macos": "macos/Build/Products/Release/*.app",
        "ios": "ios/iphoneos/*.app",
    }
    paths = list((runner / "build").glob(patterns[platform]))
    if len(paths) != 1:
        raise ValueError("Flutter returned without a unique artifact")
    artifact = paths[0]
    if platform == "linux":
        (artifact / "icon.png").write_bytes(icon(model, 256))
        (artifact / ".surface").write_text(model["appId"] + "\n1\n")
        script = (
            (assets / "install.sh")
            .read_text()
            .replace("BUILD_NUMBER", str(build_number))
            .replace("APP_NAME", name)
        )
        installer = artifact.parent / "install.sh"
        installer.write_text(script)
        installer.chmod(0o755)
        import tarfile

        with tarfile.open(output / f"{name}-{build_number}.tar.gz", "w:gz") as archive:
            archive.add(artifact, arcname="bundle")
            archive.add(installer, arcname="install.sh")
    receipt = {
        "platform": platform,
        "name": name,
        "build": build_number,
        "appId": model["appId"],
        "dataVersion": 1,
        "runtime": "flutter",
        "widgets": sorted(widgets),
        "artifact": str(artifact.relative_to(output)),
        "signing": "development" if platform == "android" else "unverified",
    }
    (output / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(artifact)
