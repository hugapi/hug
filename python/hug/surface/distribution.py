"""Generate an isolated Flutter runner. Never import the packaged project."""

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from urllib.parse import urlsplit

from . import load, save, web
from .branding import icon, native_icons, token_asset


def _form_endpoints(routes, urls, *, feed=False):
    """Only the builder chooses hosts. A project cannot grant itself network access."""
    purpose = "feed" if feed else "form"
    option = "--trusted-feed" if feed else "--trusted-action"
    endpoints = {}
    for url in urls or ():
        if not isinstance(url, str) or not re.fullmatch(
            r"https?://[A-Za-z0-9.-]+(?::[1-9][0-9]{0,4})?/api/[a-z][a-z0-9_-]*", url
        ):
            raise ValueError("Use a full HTTPS URL with a bare host and /api/ route")
        parsed = urlsplit(url)
        host = parsed.hostname
        if (
            not host
            or len(host) > 253
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in host.split(".")
            )
        ):
            raise ValueError("Use a valid endpoint host")
        if parsed.scheme == "http" and not (host == "127.0.0.1" and parsed.port):
            raise ValueError("HTTP is limited to 127.0.0.1 with an explicit test port")
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError("Choose a valid endpoint port")
        if parsed.path in endpoints or parsed.path not in routes:
            raise ValueError(
                f"Each trusted endpoint must match one declared {purpose} route"
            )
        endpoints[parsed.path] = url
    if endpoints.keys() != routes:
        raise ValueError(f"A connected {purpose} requires {option} URL for each route")
    return endpoints


def build(
    source,
    platform,
    output=None,
    build_number=1,
    android_arch="android-arm64",
    *,
    trusted_widgets=None,
    trusted_actions=None,
    trusted_feeds=None,
    trusted_android=None,
    trusted_ios=None,
    unsigned=False,
    service=None,
    runtime=None,
    wheels=(),
):
    if service is not None and platform != "linux":
        raise ValueError("Use --service only with Linux")
    if service is None and (runtime or wheels):
        raise ValueError("Select --service before supplying a native Python runtime")
    model = load(source / "surface.json")
    name = model["name"]
    output = (output or Path(f"{name}-{platform}")).absolute()
    if unsigned and platform != "android":
        raise ValueError("Use --unsigned only for Android APKs")
    if trusted_android and platform != "android":
        raise ValueError("Android bindings require an Android target")
    if trusted_ios and platform != "ios":
        raise ValueError("iOS bindings require an iOS target")
    if platform == "web":
        if trusted_feeds:
            raise ValueError("Web feeds use same-origin reads only")
        if trusted_actions:
            raise ValueError("Web forms use same-origin actions only")
        web.build(source, output, trusted_modules=trusted_widgets)
        print(output / "index.html")
        return

    widgets = {}
    native_tags = set()
    photos = {}
    if background := model["tokens"].get("backgroundImage"):
        photos[background] = token_asset(source, background)
    routes = set()
    feeds = set()

    def check_native(item):
        if item["kind"] == "extension" and (
            "flutter" in item["targets"] or platform in item["targets"]
        ):
            tag = item["tag"]
            if platform in item["targets"]:
                native_tags.add(tag)
            if tag in (trusted_widgets or {}):
                widgets[tag] = trusted_widgets[tag]
        if item["kind"] in ("form", "register") and item["action"] is not None:
            routes.add(item["action"])
        if item["kind"] == "feed":
            feeds.add(item["action"])
        if item["kind"] == "album":
            for row in item["items"]:
                photos[row["photo"]] = token_asset(source, row["photo"])
        if item["kind"] not in (
            "calculation",
            "form",
            "register",
            "album",
            "column",
            "row",
            "heading",
            "text",
            "board",
            "notebook",
            "story",
            "feed",
            "extension",
        ):
            raise ValueError(f"{item['kind']} requires the web renderer")
        for child in item["children"]:
            check_native(child)

    check_native(model["root"])
    if service is not None:
        from .service import review

        local = review(
            service, runtime, wheels, routes, feeds, trusted_actions, trusted_feeds
        )
        endpoints = {path: "hug-local:" + path for path in routes}
        samples = {path: "hug-local:" + path for path in feeds}
    else:
        endpoints = _form_endpoints(routes, trusted_actions)
        samples = _form_endpoints(feeds, trusted_feeds, feed=True)
    if set(trusted_widgets or {}) != set(widgets):
        raise ValueError("Widget was not declared for this target")
    if set(trusted_android or trusted_ios or {}) - (native_tags & set(widgets)):
        raise ValueError(f"Declare {platform} support and bind a reviewed widget first")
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
    if platform == "linux" and (
        type(build_number) is not int or build_number >= 10**18
    ):
        raise ValueError("Choose an integer Linux build number of at most 18 digits")
    if build_number < 1:
        raise ValueError("Choose a positive build number")
    if platform == "windows":
        windows_prerequisites()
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
    for module in (
        "main.dart",
        "collection_store.dart",
        "notebook.dart",
        "story.dart",
        "feed.dart",
        "local_service.dart",
        "register.dart",
        "temporal.dart",
        "style.dart",
    ):
        shutil.copyfile(assets / module, runner / "lib" / module)
    (runner / "test").mkdir(exist_ok=True)
    (runner / "test/widget_test.dart").write_text(
        (assets / "widget_test.dart").read_text().replace("APP_NAME", name)
    )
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
                "const endpoints=<String,String>"
                + json.dumps(endpoints, sort_keys=True)
                + ";",
                "const feeds=<String,String>"
                + json.dumps(samples, sort_keys=True)
                + ";",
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
    if platform == "linux":
        # Keep new local records private even with a permissive shell umask.
        main = runner / "linux/runner/main.cc"
        entry = "int main(int argc, char** argv) {"
        contents = main.read_text()
        if contents.count(entry) != 1:
            raise ValueError("Unsupported Linux entry point")
        main.write_text(
            "#include <sys/stat.h>\n"
            + contents.replace(entry, entry + "\n  umask(0077);")
        )
    native_icons(model, runner, platform)
    options = []
    if platform == "macos" and (endpoints or samples):
        for profile in ("DebugProfile", "Release"):
            entitlements = runner / f"macos/Runner/{profile}.entitlements"
            grants = plistlib.loads(entitlements.read_bytes())
            grants["com.apple.security.network.client"] = True
            entitlements.write_bytes(plistlib.dumps(grants))
    if platform == "android":
        gradle = runner / "android/app/build.gradle.kts"
        development = 'signingConfig = signingConfigs.getByName("debug")'
        if gradle.read_text().count(development) != 1:
            raise ValueError("Unknown Android signing configuration")
        if unsigned:
            gradle.write_text(
                gradle.read_text().replace(development, "signingConfig = null")
            )
        path = runner / "android/app/src/main"
        activity = path / "kotlin" / Path(*org.split(".")) / name / "MainActivity.kt"
        registrations = []
        for i, (tag, code) in enumerate(sorted((trusted_android or {}).items())):
            package = f"{org}.{name}.plugin{i}"
            (activity.parent / f"Plugin{i}.kt").write_text(
                code.decode("utf-8").replace("PLUGIN_PACKAGE", package)
            )
            registrations.append(f'{package}.register(engine, "hug.surface/{tag}")')
        activity.write_text(
            (assets / "MainActivity.kt")
            .read_text()
            .replace("APP_NAME", name)
            .replace("org.hugtrial", org)
            .replace("// PLUGIN_BINDINGS", "\n        ".join(registrations))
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
        if endpoints or samples:
            manifest.write_text(
                manifest.read_text().replace(
                    "</manifest>",
                    '<uses-permission android:name="android.permission.INTERNET"/>\n</manifest>',
                )
            )
        options = ["--target-platform", android_arch]
    if trusted_ios:
        bind_ios(runner / "ios/Runner/AppDelegate.swift", trusted_ios)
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
    package = None
    verification = {}
    if platform in ("windows", "macos"):
        package = desktop_installer(platform, output, artifact, model, build_number)
    if platform == "linux":
        if service is not None:
            from .service import package as package_service

            verification.update(package_service(artifact, runtime, wheels, local))
        package, info = _linux_package(artifact, output, model, build_number)
        verification.update(info)
    receipt = {
        "platform": platform,
        "name": name,
        "build": build_number,
        "appId": model["appId"],
        "dataVersion": 1,
        "runtime": "flutter",
        **verification,
        "widgets": sorted(widgets),
        "formEndpoints": endpoints,
        "feedEndpoints": samples,
        "androidBindings": sorted(trusted_android or {}),
        "iosBindings": sorted(trusted_ios or {}),
        "artifact": str(artifact.relative_to(output)),
        "signing": "development" if platform == "android" else "unverified",
    }
    if unsigned:
        receipt["signing"] = "unsigned"
    if package:
        if not package.is_file() or not package.stat().st_size:
            raise ValueError("Installer was not produced")
        receipt["installer"] = package.name
    (output / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(artifact)


def _linux_package(artifact, output, model, build_number):
    name = model["name"]
    (artifact / "icon.png").write_bytes(icon(model, 256))
    (artifact / ".surface").write_text(model["appId"] + "\n1\n")
    script = (
        Path(__file__)
        .with_name("install.sh")
        .read_text()
        .replace("BUILD_NUMBER", str(build_number))
        .replace("APP_NAME", name)
    )
    installer = artifact.parent / "install.sh"
    installer.write_text(script)
    installer.chmod(0o755)
    package = output / f"{name}-{build_number}.tar.gz"
    release, digest = _linux_archive(
        artifact, installer, package, model["appId"], build_number
    )
    updater = _linux_updater(output, model, build_number)
    verification = {
        "installerSha256": digest,
        "signingInput": release.name,
        "updater": updater.name,
    }
    return package, verification


def _linux_updater(output, model, build_number):
    """Emit a separate trusted launcher for this public application identity."""
    name = model["name"]
    script = (
        Path(__file__)
        .with_name("update.sh")
        .read_text()
        .replace("APP_NAME", name)
        .replace("APP_ID", model["appId"])
        .replace("BUILD_NUMBER", str(build_number))
    )
    updater = output / f"{name}-update.sh"
    updater.write_text(script)
    updater.chmod(0o755)
    return updater


def _linux_archive(artifact, installer, package, identifier, build_number):
    """Produce a stable archive and the precise bytes for an external signer."""
    import gzip
    import hashlib
    import tarfile

    def normalize(info):
        info.uid = info.gid = info.mtime = 0
        info.uname = info.gname = ""
        info.mode = 0o755 if info.isdir() or info.mode & 0o111 else 0o644
        return info

    with (
        package.open("xb") as target,
        gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as stream,
        tarfile.open(fileobj=stream, mode="w|") as archive,
    ):
        archive.add(artifact, arcname="bundle", filter=normalize)
        archive.add(installer, arcname="install.sh", filter=normalize)
    digest = hashlib.sha256()
    with package.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    release = package.with_name(package.name + ".release")
    release.write_bytes(
        f"hug.linux/1\n{identifier}\n{build_number}\n{digest.hexdigest()}\n".encode(
            "ascii"
        )
    )
    return release, digest.hexdigest()


def bind_ios(delegate, handlers):
    """Bind reviewed Swift method handlers in the existing Xcode source target."""
    marker = "GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)"
    template = delegate.read_text(encoding="utf-8")
    if template.count(marker) != 1 or "FlutterImplicitEngineDelegate" not in template:
        raise ValueError("Unsupported iOS AppDelegate template")
    registrations = [marker]
    for index, (tag, code) in enumerate(sorted(handlers.items())):
        body = textwrap.indent(code.decode("utf-8").strip(), "      ")
        if not body:
            raise ValueError("Supply a Swift method handler")
        registrations.append(
            f"    let hugChannel{index} = FlutterMethodChannel(\n"
            f'      name: "hug.surface/{tag}",\n'
            "      binaryMessenger: engineBridge.applicationRegistrar.messenger())\n"
            f"    hugChannel{index}.setMethodCallHandler {{ call, result in\n"
            f"{body}\n    }}"
        )
    delegate.write_text(
        template.replace(marker, "\n".join(registrations)), encoding="utf-8"
    )


def windows_prerequisites():
    compiler = shutil.which("ISCC.exe")
    if not compiler:
        raise ValueError("Install Inno Setup 6 and put ISCC.exe on PATH")
    runtime = os.environ.get("HUG_MSVC_RUNTIME")
    if not runtime:
        raise ValueError(
            "Set HUG_MSVC_RUNTIME to the matching Microsoft x64 CRT redistributable directory"
        )
    files = []
    for dll in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        path = Path(runtime) / dll
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing regular Microsoft runtime file {dll}")
        files.append(path)
    return compiler, files


def desktop_installer(platform, output, artifact, model, build_number):
    """Compile unsigned installers using host tools. Never touch installed apps."""
    name = model["name"]
    identifier = model["appId"]
    stem = f"{name}-{build_number}"
    if platform == "macos":
        dest = output / (stem + ".pkg")
        payload = output / "payload"
        shutil.copytree(artifact, payload / artifact.name, symlinks=True)
        components = output / "components.plist"
        components.write_bytes(
            plistlib.dumps(
                [
                    {
                        "RootRelativeBundlePath": artifact.name,
                        "BundleIsRelocatable": False,
                        "BundleIsVersionChecked": False,
                        "BundleOverwriteAction": "upgrade",
                    }
                ]
            )
        )
        args = [
            "pkgbuild",
            "--root",
            str(payload),
            "--component-plist",
            str(components),
            "--install-location",
            "/Applications",
            "--identifier",
            identifier,
            "--version",
            str(build_number),
            str(dest),
        ]
    elif platform == "windows":
        if not (artifact / f"{name}.exe").is_file():
            raise ValueError("Missing Windows application executable")
        dest = output / (stem + ".exe")
        compiler, files = windows_prerequisites()
        for path in files:
            shutil.copyfile(path, artifact / path.name)
        parts = artifact.relative_to(output)
        script = output / "install.iss"
        script.write_text(
            rf"""[Setup]
AppId={identifier}
AppName={name.title()}
AppVersion={build_number}
DefaultDirName={{localappdata}}\Programs\{identifier}
PrivilegesRequired=lowest
OutputDir=.
OutputBaseFilename={stem}
SetupIconFile=runner\windows\runner\resources\app_icon.ico
UninstallDisplayIcon={{app}}\{name}.exe
[Files]
Source: "{parts}\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{{userprograms}}\{name.title()}"; Filename: "{{app}}\{name}.exe"
""",
            encoding="utf-8",
        )
        args = [compiler, str(script)]
    else:
        raise ValueError("Choose windows or macos")
    try:
        subprocess.run(args, cwd=output, check=True)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"Installer compilation failed for {platform}") from exc
    return dest
