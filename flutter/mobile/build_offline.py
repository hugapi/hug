"""Build offline Python APKs from a trusted checkout."""

import argparse
import hashlib
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TARGET = "x86_64-linux-android"


EXAMPLES = {
    "journal": ("examples/workshop/journal/file.py", "org.hugapi.workshop"),
    "workshop_records": (
        "examples/workshop_records/file.py",
        "org.hugapi.workshop.records",
    ),
}

# The core, hug-cli and hug-dev: where each is, and the one folder it owns.
PACKAGES = (
    ("packages/core", "hug"),
    ("packages/cli", "_hug_cli"),
    ("python", "_hug_dev"),
)


def package(archive, prefix, example="journal", *, app=None):
    """Store uncompressed Python for bootstrap before the zlib extension loads."""
    if app is None:
        if example not in EXAMPLES:
            raise ValueError("Choose a reviewed workshop example.")
        source_path = ROOT / EXAMPLES[example][0]
        if source_path.resolve(strict=True) != source_path:
            raise ValueError("Refusing a linked workshop source.")
        payload = source_path.read_bytes()
        names = None if example == "journal" else ["record", "recent"]
    else:
        payload, names = app
    for parent, folder in (
        (prefix / "lib/python3.15", ""),
        *((ROOT / parent / folder, f"{folder}/") for parent, folder in PACKAGES),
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
            archive.writestr(folder + relative.as_posix(), source.read_bytes())
    archive.writestr("workshop.py", payload)
    archive.writestr(
        "mobile_selection.py", f"names = {names!r}\nreview = {app is not None}\n"
    )
    archive.writestr("renderer.py", (ROOT / "flutter/runtime.py").read_bytes())
    archive.writestr("mobile_entry.py", (HERE / "mobile_entry.py").read_bytes())


def compile_native(prefix, destination, target, triple=TARGET):
    compiler = triple + "24-clang"
    subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--offline",
            "--locked",
            "--target",
            triple,
            "-p",
            "hug-python",
        ],
        check=True,
        cwd=ROOT,
        env={
            **os.environ,
            "CARGO_TARGET_DIR": str(target),
            f"CARGO_TARGET_{triple.upper().replace('-', '_')}_LINKER": compiler,
            "PYO3_CROSS": "1",
            "PYO3_CROSS_PYTHON_VERSION": "3.15",
            "PYO3_CROSS_LIB_DIR": str(prefix / "lib"),
        },
    )
    destination.mkdir(parents=True)
    shutil.copy(
        target / triple / "release/lib_native.so", destination / "libpy_hug._native.so"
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
            compiler,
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


def build(
    output,
    prefix,
    target,
    example="journal",
    *,
    app=None,
    abi="x86_64",
    package_id=None,
    label=None,
    number=1,
):
    arch, triple = ARCHES[abi]
    package_id = package_id or EXAMPLES[example][1]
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
        cwd=output.parent,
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
    if label or example == "workshop_records":
        source = source.replace(
            'android:label="workshop"', f'android:label="{label or "Workshop records"}"'
        )
    manifest.write_text(
        source.replace("<application", '<application android:allowBackup="false"')
    )
    with (output / "android/app/build.gradle.kts").open("a") as script:
        script.write(f'\nandroid.defaultConfig.applicationId = "{package_id}"\n')
        script.write("\nandroid.packaging.jniLibs.useLegacyPackaging = true\n")
    (main / "assets").mkdir(exist_ok=True)
    with ZipFile(main / "assets/runtime.zip", "x") as archive:
        package(archive, prefix, example, app=app)
    compile_native(prefix, main / "jniLibs" / abi, target, triple)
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
            f"--target-platform={arch}",
            f"--build-number={number}",
            "--target=lib/mobile_offline.dart",
        ],
        cwd=output,
        check=True,
    )
    return output / "build/app/outputs/flutter-apk/app-release.apk"


ARCHES = {
    "x86_64": ("android-x64", TARGET),
    "arm64-v8a": ("android-arm64", "aarch64-linux-android"),
}


def application(name, source, names, output, arch, number):
    # A core source distribution contains the archive helper for its tests,
    # but only a full framework checkout supplies a native runner.
    for path in (
        HERE / "MainActivity.kt",
        HERE / "offline.c",
        HERE / "mobile_entry.py",
        HERE / "check.py",
        HERE.parent / "pubspec.yaml",
        HERE.parent / "pubspec.lock",
        HERE.parent / "lib/mobile_offline.dart",
    ):
        if not path.is_file():
            raise ValueError(
                f"Missing {path.name}. Set HUG_MOBILE_SDK to a complete trusted Hug checkout"
            )
    prefix = Path(os.environ.get("HUG_ANDROID_PYTHON", ""))
    library = prefix / "lib/libpython3.15.so"
    if not prefix.is_absolute() or not library.is_file():
        raise ValueError(
            "Set HUG_ANDROID_PYTHON to the unpacked Android CPython 3.15 prefix"
        )
    prefix = prefix.resolve(strict=True)
    with library.open("rb") as stream:
        header = stream.read(20)
    abi = {62: "x86_64", 183: "arm64-v8a"}.get(int.from_bytes(header[18:20], "little"))
    if header[:6] != b"\x7fELF\x02\x01" or not abi or arch and arch != ARCHES[abi][0]:
        raise ValueError(
            "Choose a matching 64-bit Android CPython prefix and --android-arch"
        )
    triple = ARCHES[abi][1]
    tools = Path(os.environ.get("ANDROID_HOME", "")) / "build-tools/36.0.0"
    if (
        not tools.is_absolute()
        or not (tools / "aapt").is_file()
        or not (tools / "apksigner").is_file()
    ):
        raise ValueError(
            "Set ANDROID_HOME and install build-tools;36.0.0 and platforms;android-36"
        )
    for program, advice in (
        ("flutter", "Install Flutter and cache the Android artifacts"),
        ("java", "Install JDK 21"),
        ("cargo", f"Install Rust and run rustup target add {triple}"),
        (triple + "24-clang", "Add the Android NDK LLVM bin directory to PATH"),
    ):
        if not shutil.which(program):
            raise ValueError(f"Missing {program}. {advice}")
    identity = hashlib.sha256(source + b"\0" + ",".join(names).encode()).hexdigest()[
        :20
    ]
    package_id = "org.hugapi.local.app" + identity
    target = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target/mobile")).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    print(f"Building {package_id} ({abi}): {', '.join(names)}", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        apk = build(
            Path(tmp) / "runner",
            prefix,
            target,
            app=(source, names),
            abi=abi,
            package_id=package_id,
            label=name.replace("_", " ").title(),
            number=number,
        )
        check = runpy.run_path(str(HERE / "check.py"))["check_android"]
        check(apk, tools, abi=abi, package_id=package_id, app=(source, names))
        output.mkdir()
        shutil.copyfile(apk, output / f"{name}.apk")
    print(output / f"{name}.apk")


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
