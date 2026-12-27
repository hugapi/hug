"""Check generated mobile artifacts without loading an application or contacting a device."""

import argparse
import os
import plistlib
import re
import subprocess
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]


def check_archive(apk):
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
            header = package.read(f"lib/x86_64/{name}")[:20]
            if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b">\0":
                raise ValueError(f"Expected Android x86-64 library {name}.")
        with ZipFile(BytesIO(package.read("assets/runtime.zip"))) as code:
            for name, path in (
                ("workshop.py", "examples/workshop/journal/file.py"),
                ("renderer.py", "flutter/runtime.py"),
                ("mobile_entry.py", "flutter/mobile/mobile_entry.py"),
            ):
                if code.read(name) != (ROOT / path).read_bytes():
                    raise ValueError(f"Rebuild after changes to {path}.")
            for name in ("hug/__init__.py", "hug/_worker.py", "encodings/__init__.py"):
                code.getinfo(name)
            expected = {
                f"hug/{source.name}": source
                for source in (ROOT / "python/hug").glob("*.py")
                if "desktop" not in source.stem and "fixture" not in source.stem
            }
            actual = {name for name in code.namelist() if name.startswith("hug/")}
            if actual != expected.keys():
                raise ValueError("Unexpected framework modules in offline APK.")
            for name, source in expected.items():
                if code.read(name) != source.read_bytes():
                    raise ValueError(f"Rebuild after changes to {name}.")
            if any(not name.endswith(".py") for name in code.namelist()):
                raise ValueError("Only Python source belongs in the app archive.")


def check_android(apk, tools):
    subprocess.run([tools / "apksigner", "verify", apk], check=True)
    metadata = subprocess.check_output(
        [tools / "aapt", "dump", "badging", apk], text=True
    )
    if "native-code: 'x86_64'" not in metadata:
        raise ValueError("Expected one Android x86_64 build.")
    for line in metadata.splitlines():
        if line.startswith("uses-permission") and line != (
            "uses-permission: name='org.hugapi.workshop.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION'"
        ):
            raise ValueError(f"Unexpected permission in offline APK: {line}")
    check_archive(apk)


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
    args = parser.parse_args()
    if args.platform == "android":
        tools = args.tools or Path(os.environ["ANDROID_HOME"]) / "build-tools/36.0.0"
        check_android(args.path, tools)
        print("Signed x86_64 workshop APK, embedded app and no network permission.")
    else:
        check_ios(args.path)
        print(
            "Connected simulator runner configuration checked. No Xcode build implied."
        )
