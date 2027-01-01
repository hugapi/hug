"""Check generated mobile artifacts without loading an application or contacting a device."""

import argparse
import os
import plistlib
import re
import runpy
import subprocess
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]


BUILDER = runpy.run_path(str(Path(__file__).with_name("build_offline.py")))
EXAMPLES, PACKAGES = BUILDER["EXAMPLES"], BUILDER["PACKAGES"]


def check_archive(apk, example="journal", *, abi="x86_64", app=None):
    with ZipFile(apk) as package:
        for name in (
            "libapp.so",
            "libflutter.so",
            "liboffline.so",
            "libpython3.15.so",
            "libpy_hug._native.so",
            "libsqlite3_python.so",
            "libpy__sqlite3.so",
        ):
            header = package.read(f"lib/{abi}/{name}")[:20]
            if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != (
                b">\0" if abi == "x86_64" else b"\xb7\0"
            ):
                raise ValueError(f"Expected Android {abi} library {name}.")
        with ZipFile(BytesIO(package.read("assets/runtime.zip"))) as code:
            if len(set(code.namelist())) != len(code.namelist()):
                raise ValueError("Duplicate embedded source name.")
            source = app[0] if app else (ROOT / EXAMPLES[example][0]).read_bytes()
            if code.read("workshop.py") != source:
                raise ValueError("Packaged Python differs from the selected source.")
            if app and code.read("mobile_selection.py") != (
                f"names = {app[1]!r}\nreview = True\n".encode()
            ):
                raise ValueError("Packaged form selection changed.")
            for name, path in (
                ("renderer.py", "flutter/runtime.py"),
                ("mobile_entry.py", "flutter/mobile/mobile_entry.py"),
            ):
                if code.read(name) != (ROOT / path).read_bytes():
                    raise ValueError(f"Rebuild after changes to {path}.")
            for name in (
                "hug/__init__.py",
                "_hug_dev/_worker.py",
                "encodings/__init__.py",
            ):
                code.getinfo(name)
            expected = {
                f"{folder}/{source.relative_to(ROOT / parent / folder).as_posix()}": source
                for parent, folder in PACKAGES
                for source in (ROOT / parent / folder).rglob("*.py")
                if "desktop" not in source.stem and "fixture" not in source.stem
            }
            actual = {
                name
                for name in code.namelist()
                if name.startswith(tuple(f"{folder}/" for _, folder in PACKAGES))
            }
            if actual != expected.keys():
                raise ValueError("Unexpected framework modules in offline APK.")
            for name, source in expected.items():
                if code.read(name) != source.read_bytes():
                    raise ValueError(f"Rebuild after changes to {name}.")
            if any(not name.endswith(".py") for name in code.namelist()):
                raise ValueError("Only Python source belongs in the app archive.")


def check_android(
    apk, tools, example="journal", *, abi="x86_64", package_id=None, app=None
):
    subprocess.run([tools / "apksigner", "verify", apk], check=True)
    metadata = subprocess.check_output(
        [tools / "aapt", "dump", "badging", apk], text=True
    )
    if f"native-code: '{abi}'" not in metadata.splitlines():
        raise ValueError("Expected one matching Android ABI.")
    package_id = package_id or EXAMPLES[example][1]
    for line in metadata.splitlines():
        if line.startswith("uses-permission") and line != (
            f"uses-permission: name='{package_id}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION'"
        ):
            raise ValueError(f"Unexpected permission in offline APK: {line}")
    if not metadata.startswith(f"package: name='{package_id}' "):
        raise ValueError("Unexpected Android application ID.")
    check_archive(apk, example, abi=abi, app=app)


def check_ios(project):
    """Inspect the connected simulator client. This does not certify a signed app."""
    ios = project / "ios"
    workspace = ios / "Runner.xcworkspace/contents.xcworkspacedata"
    if not ElementTree.parse(workspace).findall(
        ".//FileRef[@location='group:Runner.xcodeproj']"
    ):
        raise ValueError("Missing Runner project.")
    config = (ios / "Runner.xcodeproj/project.pbxproj").read_text()
    if "PRODUCT_BUNDLE_IDENTIFIER = org.hugapi.hugFlutter;" not in config:
        raise ValueError("Expected the hug Flutter simulator runner.")
    versions = set(re.findall(r"IPHONEOS_DEPLOYMENT_TARGET = ([0-9.]+);", config))
    if not versions or any(int(version.split(".")[0]) < 15 for version in versions):
        raise ValueError("Expected iOS 15 or newer deployment targets.")
    info = plistlib.loads((ios / "Runner/Info.plist").read_bytes())
    if info.get("NSAppTransportSecurity", {}).get("NSAllowsArbitraryLoads"):
        raise ValueError("Do not enable unrestricted transport for the simulator.")
    for target, source in (("main", "mobile"), ("loopback", "loopback")):
        if (project / f"lib/{target}.dart").read_bytes() != (
            ROOT / f"flutter/lib/{source}.dart"
        ).read_bytes():
            raise ValueError("Regenerate the connected iOS client from the checkout.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=["android", "ios"])
    parser.add_argument("path", type=Path, help="APK or generated Flutter project root")
    parser.add_argument("--tools", type=Path, help="Android build-tools directory")
    parser.add_argument("--example", choices=EXAMPLES, default="journal")
    args = parser.parse_args()
    if args.platform == "android":
        tools = args.tools or Path(os.environ["ANDROID_HOME"]) / "build-tools/36.0.0"
        check_android(args.path, tools, args.example)
        print("Signed x86_64 workshop APK, embedded app and no network permission.")
    else:
        if args.example != "journal":
            parser.error("Choose the connected iOS project without an offline example.")
        check_ios(args.path)
        print(
            "Connected simulator runner configuration checked. No Xcode build implied."
        )
