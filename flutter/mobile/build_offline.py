"""Build the self-contained workshop rehearsal APK from a trusted checkout."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TARGET = "x86_64-linux-android"
COMPILER = "x86_64-linux-android24-clang"


EXAMPLES = {
    "journal": ("examples/workshop/journal/file.py", "org.hugapi.workshop"),
    "workshop_records": (
        "examples/workshop_records/file.py",
        "org.hugapi.workshop.records",
    ),
}


def package(archive, prefix, example="journal"):
    """Store uncompressed Python for bootstrap before the zlib extension loads."""
    if example not in EXAMPLES:
        raise ValueError("Choose a reviewed workshop example.")
    source_path = ROOT / EXAMPLES[example][0]
    if source_path.resolve(strict=True) != source_path:
        raise ValueError("Refusing a linked workshop source.")
    for parent, folder in (
        (prefix / "lib/python3.15", ""),
        (ROOT / "python/hug", "hug/"),
    ):
        for source in sorted(parent.rglob("*.py")):
            relative = source.relative_to(parent)
            if folder and ("desktop" in source.stem or "fixture" in source.stem):
                continue
            if {"site-packages", "test", "tests", "idlelib", "tkinter"} & set(
                relative.parts
            ):
                continue
            if source.is_symlink() or not source.resolve().is_relative_to(parent):
                raise ValueError("Refusing a linked Python source.")
            archive.write(source, folder + relative.as_posix())
    archive.write(source_path, "workshop.py")
    archive.write(ROOT / "flutter/runtime.py", "renderer.py")
    archive.write(HERE / "mobile_entry.py", "mobile_entry.py")


def compile_native(prefix, destination, target):
    subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--offline",
            "--locked",
            "--target",
            TARGET,
            "-p",
            "hug-python",
        ],
        check=True,
        cwd=ROOT,
        env={
            **os.environ,
            "CARGO_TARGET_DIR": str(target),
            "CARGO_TARGET_X86_64_LINUX_ANDROID_LINKER": COMPILER,
            "PYO3_CROSS": "1",
            "PYO3_CROSS_PYTHON_VERSION": "3.15",
            "PYO3_CROSS_LIB_DIR": str(prefix / "lib"),
        },
    )
    destination.mkdir(parents=True)
    shutil.copy(
        target / TARGET / "release/lib_native.so", destination / "libpy_hug._native.so"
    )
    lib = prefix / "lib"
    for dependency in (lib / "libpython3.15.so", *lib.glob("lib*_python.so")):
        shutil.copy(dependency, destination)
    for extension in (lib / "python3.15/lib-dynload").glob("*.so"):
        name = extension.name.split(".")[0]
        if not name.startswith("_test") and name != "_ctypes_test":
            shutil.copy(extension, destination / f"libpy_{name}.so")
    subprocess.run(
        [
            COMPILER,
            "-O2",
            "-shared",
            "-fPIC",
            "-Wl,-z,max-page-size=16384",
            "-Wl,--no-undefined",
            "-Wall",
            "-Werror",
            "-I",
            prefix / "include/python3.15",
            HERE / "offline.c",
            "-L",
            lib,
            "-lpython3.15",
            "-o",
            destination / "liboffline.so",
        ],
        check=True,
    )


def build(output, prefix, target, example="journal"):
    flutter = ["flutter", "--no-version-check"]
    subprocess.run(
        [
            *flutter,
            "create",
            "--no-pub",
            "--empty",
            "--org",
            "org.hugapi",
            "--project-name",
            "workshop",
            "--platforms=android",
            output,
        ],
        check=True,
    )
    for name in ("pubspec.yaml", "pubspec.lock"):
        shutil.copy(ROOT / "flutter" / name, output)
    shutil.copytree(ROOT / "flutter/lib", output / "lib", dirs_exist_ok=True)
    sdk = Path(shutil.which("flutter")).resolve().parents[1]
    fonts = output / "fonts"
    fonts.mkdir()
    for name in ("Regular.ttf", "Medium.ttf", "Bold.ttf", "LICENSE.txt"):
        filename = "Roboto" + ("_" if name.endswith(".txt") else "-") + name
        shutil.copy(sdk / "bin/cache/artifacts/material_fonts" / filename, fonts)
    main = output / "android/app/src/main"
    shutil.copy(HERE / "MainActivity.kt", main / "kotlin/org/hugapi/workshop")
    manifest = main / "AndroidManifest.xml"
    source = manifest.read_text()
    if source.count("<application") != 1 or "android.permission.INTERNET" in source:
        raise ValueError("Check the generated Android permissions before building.")
    if example == "workshop_records":
        source = source.replace(
            'android:label="workshop"', 'android:label="Workshop records"'
        )
    manifest.write_text(
        source.replace("<application", '<application android:allowBackup="false"')
    )
    with (output / "android/app/build.gradle.kts").open("a") as script:
        script.write(
            f'\nandroid.defaultConfig.applicationId = "{EXAMPLES[example][1]}"\n'
        )
        script.write("\nandroid.packaging.jniLibs.useLegacyPackaging = true\n")
    (main / "assets").mkdir(exist_ok=True)
    with ZipFile(main / "assets/runtime.zip", "x") as archive:
        package(archive, prefix, example)
    compile_native(prefix, main / "jniLibs/x86_64", target)
    subprocess.run(
        [*flutter, "pub", "get", "--offline", "--enforce-lockfile"],
        cwd=output,
        check=True,
    )
    subprocess.run(
        [
            *flutter,
            "build",
            "apk",
            "--release",
            "--no-pub",
            "--target-platform=android-x64",
            "--target=lib/mobile_offline.dart",
        ],
        cwd=output,
        check=True,
    )
    return output / "build/app/outputs/flutter-apk/app-release.apk"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path, help="Android CPython 3.15 x86_64 prefix")
    parser.add_argument("--example", choices=EXAMPLES, default="journal")
    args = parser.parse_args()
    prefix = args.prefix.resolve()
    if not (prefix / "lib/libpython3.15.so").is_file():
        parser.error("Pass the unpacked Android CPython 3.15 prefix.")
    (ROOT / "build").mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="offline-", dir=ROOT / "build"))
    target = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target/mobile"))
    print("Generating", output, flush=True)
    apk = build(output, prefix, target.resolve(), args.example)
    subprocess.run(
        [
            sys.executable,
            "-IB",
            HERE / "check.py",
            "android",
            apk,
            "--example",
            args.example,
        ],
        check=True,
    )
    print(apk)
