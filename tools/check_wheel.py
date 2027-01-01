"""Check a source archive or verify, install and remove a trusted local Hug wheel offline."""

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import venv
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rust_path_flags(root: Path, env) -> list[str]:
    """Use stable source labels in Rust panic locations and file!() strings."""
    cargo = Path(env.get("CARGO_HOME") or Path.home() / ".cargo")
    target = Path(env.get("CARGO_TARGET_DIR") or root / "target")
    prefixes = {}
    for path, label in ((root, "hug"), (cargo, "cargo"), (target, "target")):
        for prefix in (path.absolute(), path.resolve()):
            if prefix.parent != prefix:
                prefixes[str(prefix)] = label
    # rustc uses the last matching prefix, so more specific paths come last.
    return [
        f"--remap-path-prefix={prefix}={prefixes[prefix]}"
        for prefix in sorted(prefixes, key=len)
    ]


def configured_rustflags(root, env):
    """Find a space-delimited build.rustflags that Cargo cannot merge with an array."""
    configs = [path / ".cargo" for path in (root, *root.parents)]
    configs.append(Path(env.get("CARGO_HOME") or Path.home() / ".cargo"))
    for directory in configs:
        path = directory / "config"
        if not path.is_file():
            path = directory / "config.toml"
        if path.is_file():
            with path.open("rb") as file:
                flags = tomllib.load(file).get("build", {}).get("rustflags")
            if flags is not None:
                return flags
    return None


def encoded_rustflags(env, extra, configured=None):
    """Preserve Cargo's precedence and keep paths with spaces in one argument."""
    if "CARGO_ENCODED_RUSTFLAGS" in env:
        previous = env["CARGO_ENCODED_RUSTFLAGS"]
    else:
        flags = env.get("RUSTFLAGS", env.get("CARGO_BUILD_RUSTFLAGS", configured or ""))
        previous = "\x1f".join(flags.split() if isinstance(flags, str) else flags)
    return "\x1f".join([*extra, previous] if previous else extra)


def macos_platform(platform: str, first: Path, *others: Path) -> str:
    """Keep the deployment target and require matching Mach-O slices."""
    tag = re.fullmatch(r"(macosx_\d+_\d+)_(arm64|x86_64|universal2)", platform)
    if not tag:
        raise ValueError(f"Unexpected macOS platform tag: {platform}")

    def architectures(path):
        result = subprocess.check_output(["/usr/bin/lipo", "-archs", path], text=True)
        return set(result.split())

    slices = architectures(first)
    if any(slices != architectures(path) for path in others):
        raise ValueError("Native binaries have different architectures.")
    if slices == {"arm64", "x86_64"}:
        arch = "universal2"
    elif slices in ({"arm64"}, {"x86_64"}):
        arch = slices.pop()
    else:
        raise ValueError(f"Unsupported macOS architectures: {sorted(slices)}")
    return f"{tag[1]}_{arch}"


def verify_native_platform(archive, platform, *names):
    """Check one or more native members against the platform, independent of Python ABI."""
    if not names:
        raise ValueError("Expected at least one native binary.")
    if platform.startswith("macosx_"):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for index, name in enumerate(names):
                path = Path(tmp) / str(index)
                with archive.open(name) as source, path.open("wb") as target:
                    shutil.copyfileobj(source, target)
                paths.append(path)
            actual = macos_platform(platform, *paths)
            if actual != platform:
                raise ValueError(f"Expected wheel platform {actual}")
    elif re.fullmatch(
        r"(?:linux|manylinux(?:1|2010|2014)|(?:manylinux|musllinux)_\d+_\d+)_(?:x86_64|aarch64)"
        r"|win_(?:amd64|arm64)",
        platform,
    ):
        windows = platform.startswith("win_")
        machines = (
            {0x8664: "amd64", 0xAA64: "arm64"}
            if windows
            else {62: "x86_64", 183: "aarch64"}
        )
        for name in names:
            # Read only the header. The installer and smoke tests separately
            # check that these binaries actually load on this system.
            with archive.open(name) as file:
                header = file.read(64)
                if windows:
                    offset = int.from_bytes(header[60:64], "little")
                    if (
                        header[:2] != b"MZ"
                        or offset < 64
                        or offset + 26 > archive.getinfo(name).file_size
                    ):
                        raise ValueError(f"Invalid DOS header in {name}")
                    file.seek(offset)
                    pe = file.read(26)
                    if pe[:4] != b"PE\0\0" or pe[24:26] != b"\x0b\x02":
                        raise ValueError(f"Expected a PE32+ binary in {name}")
                    machine = int.from_bytes(pe[4:6], "little")
                else:
                    if len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01":
                        raise ValueError(
                            f"Expected a little-endian ELF64 binary in {name}"
                        )
                    machine = int.from_bytes(header[18:20], "little")
            arch = machines.get(machine)
            if arch is None or not platform.endswith("_" + arch):
                raise ValueError(f"Architecture of {name} does not match {platform}")
    else:
        raise ValueError("Expected one supported native platform tag.")


def verify_native_tags(archive, info, platform, extension, script):
    """Require both native Hug files and the exact Python ABI and platform tag."""
    verify_native_platform(archive, platform, extension, script)
    tags = BytesHeaderParser().parsebytes(archive.read(f"{info}/WHEEL"))
    if tags.get_all("Tag") != [f"cp311-abi3-{platform}"]:
        raise ValueError(f"Expected wheel filename and WHEEL tag for {platform}")


def verify_source_paths(data: bytes, checkout: Path):
    """Flag recognizable build paths without echoing private directory names."""
    cargo = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    target = Path(os.environ.get("CARGO_TARGET_DIR") or checkout / "target")
    paths = [
        "/.cargo/registry/src/",
        "/build-via-sdist-",
        *(
            path.as_posix().rstrip("/") + "/"
            for root in (checkout, cargo, target)
            for path in (root.absolute(), root.resolve())
            if path.parent != path
        ),
    ]
    for path in paths:
        if path.encode() in data or path.replace("/", "\\").encode() in data:
            raise ValueError(
                "Native file contains a local source path. Check Cargo remapping."
            )


def layout(checkout: Path):
    """The distribution with the hug command, and the one folder it owns.

    Releases before the shared core had everything in hug.
    """
    if (checkout / "python/_hug_dev").is_dir():
        return "hug-dev", "_hug_dev"
    return "hug", "hug"


def verify_installed(wheel: Path):
    """Compare this interpreter's installed Hug files with a trusted wheel."""
    import importlib.metadata
    import sysconfig

    stem = wheel.name.split("-")[0]
    package_folder = "_hug_dev" if stem == "hug_dev" else "hug"
    distribution = importlib.metadata.distribution(stem)
    installed = {entry.as_posix(): entry.locate() for entry in distribution.files or ()}
    info = f"{stem}-{distribution.version}"
    executable = "hug.exe" if os.name == "nt" else "hug"
    script = f"{info}.data/scripts/{executable}"
    launchers = [path for path in installed.values() if path.name == executable]
    expected = Path(sysconfig.get_path("scripts")) / executable
    if len(launchers) != 1 or not expected.samefile(launchers[0]):
        raise ValueError(
            "Expected one installed Hug executable in the scripts directory."
        )
    installed[script] = expected
    with zipfile.ZipFile(wheel) as archive:
        members = {item.filename for item in archive.infolist() if not item.is_dir()}
        if not {script, f"{package_folder}/__init__.py"} <= members:
            raise ValueError("Expected a Hug wheel matching the installed version.")
        package = {
            name
            for name in installed
            if name.startswith(f"{package_folder}/") and "/__pycache__/" not in name
        }
        if package != {
            name for name in members if name.startswith(f"{package_folder}/")
        }:
            raise ValueError(
                "The installed Hug package file list differs from the wheel."
            )
        # Pip relocates the CLI, rewrites RECORD and adds installer metadata.
        for name in sorted(members - {f"{info}.dist-info/RECORD"}):
            if name not in installed or installed[name].read_bytes() != archive.read(
                name
            ):
                raise ValueError(
                    f"{name} differs from the wheel. Install the exact wheel in a fresh environment."
                )


SURFACE_ASSETS = (
    "MainActivity.kt",
    "main.dart",
    "collection_store.dart",
    "notebook.dart",
    "story.dart",
    "feed.dart",
    "local_service.dart",
    "register.dart",
    "temporal.dart",
    "style.dart",
    "widget_test.dart",
    "surface.js",
    "offline.js",
    "surface.css",
    "install.sh",
    "verify-install.sh",
    "update.sh",
)


def verify_payload(wheel: Path, checkout: Path = ROOT) -> int:
    """Catch stale builds and unexpected files before executing any wheel code."""
    with (checkout / "pyproject.toml").open("rb") as project:
        config = tomllib.load(project)["project"]
        version = config["version"]
    project_name, folder = layout(checkout)
    stem = project_name.replace("-", "_")
    if (
        not wheel.name.startswith(f"{stem}-{version}-cp311-abi3-")
        or wheel.suffix != ".whl"
    ):
        raise ValueError(
            "Expected this checkout's Hug version and cp311-abi3 wheel tag."
        )
    info = f"{stem}-{version}.dist-info"
    record = f"{info}/RECORD"
    sources = {
        path.relative_to(checkout / "python").as_posix(): path
        for path in (checkout / "python").rglob("*")
        if path.relative_to(checkout / "python").parts[0] in (folder, "hug-stubs")
        and (path.suffix in (".py", ".pyi") or path.name in ("py.typed", "SKILL.md"))
    }
    if (checkout / "python" / folder / "surface").is_dir():
        for filename in SURFACE_ASSETS:
            sources[f"{folder}/surface/{filename}"] = (
                checkout / "python" / folder / "surface" / filename
            )
    if "class ApplicationSources(" in (checkout / "setup.py").read_text():
        sources[f"{folder}/_app_session.py"] = checkout / "flutter/runtime.py"
        if (checkout / "python" / folder / "flutter_project.py").is_file():
            for name in (
                "lib/components.dart",
                "lib/controls.dart",
                "lib/appearance.dart",
                "lib/image_proof.dart",
                "lib/record_views.dart",
                "lib/record_clock.dart",
                "lib/browser.dart",
                "lib/pipe.dart",
                "web/index.html",
                "web/launch.js",
            ):
                sources[f"{folder}/_flutter_sources/{Path(name).name}"] = (
                    checkout / "flutter" / name
                )
    # Historical upgrade baselines have only the project license.
    licenses = ["LICENSE"]
    if (checkout / "THIRD_PARTY_NOTICES.txt").is_file():
        licenses.append("THIRD_PARTY_NOTICES.txt")
    if config.get("license-files", ["LICENSE"]) != licenses:
        raise ValueError("Review the declared wheel license files.")
    for name in licenses:
        sources[f"{info}/licenses/{name}"] = checkout / name
    executable = "hug.exe" if os.name == "nt" else "hug"
    script = f"{stem}-{version}.data/scripts/{executable}"
    expected = set(sources) | {
        script,
        f"{info}/METADATA",
        f"{info}/WHEEL",
        record,
    }
    with zipfile.ZipFile(wheel) as archive:
        members = set(archive.namelist())
        if len(members) != len(archive.namelist()):
            raise ValueError("Duplicate wheel members")
        # auditwheel emits explicit directories. RECORD covers only files.
        directories = {item.filename for item in archive.infolist() if item.is_dir()}
        members -= directories
        for directory in directories:
            if archive.getinfo(directory).file_size or not any(
                name.startswith(directory) for name in members
            ):
                raise ValueError("Unexpected wheel directory")
        extensions = members & {
            f"{folder}/_native.abi3.so",
            f"{folder}/_native.pyd",
            f"{folder}/_native.abi3.pyd",
        }
        if (
            len(extensions) != 1
            or members - extensions - {f"{info}/top_level.txt"} != expected
        ):
            raise ValueError(
                "Unexpected or missing wheel files. Rebuild from a clean checkout."
            )
        metadata = BytesHeaderParser().parsebytes(archive.read(f"{info}/METADATA"))
        if metadata["Name"] != project_name or metadata["Version"] != version:
            raise ValueError("Package name or version does not match this checkout.")

        verify_record(archive, record, sources)
        platform = wheel.stem.rsplit("-", 1)[1]
        extension = extensions.pop()
        verify_native_tags(archive, info, platform, extension, script)
        for name in (extension, script):
            verify_source_paths(archive.read(name), checkout)
        return sum(item.file_size for item in archive.infolist())


def sdist_sources(checkout: Path) -> set[Path]:
    """Select build and test inputs from the checkout, independent of MANIFEST.in."""
    expected = {
        path
        for pattern in (
            "Cargo.toml",
            "Cargo.lock",
            "LICENSE",
            "THIRD_PARTY_NOTICES.txt",
            "packaging/notices/ruff-LICENSE",
            "packaging/owner-guide.md",
            "tools/check_notices.py",
            "tools/check_reproducibility.py",
            "README.md",
            "MANIFEST.in",
            "pyproject.toml",
            "setup.py",
            "flutter/runtime.py",
            "benchmarks/ecosystem/*.py",
            "benchmarks/ecosystem/*.md",
            "benchmarks/ecosystem/*.txt",
            "benchmarks/ecosystem/*.json",
            "benchmarks/ecosystem/*.json.gz",
            "benchmarks/stdlib.py",
            "benchmarks/stdlib_families.py",
            "benchmarks/stdlib_inputs.py",
            "benchmarks/stdlib.md",
            "flutter/web/index.html",
            "flutter/web/launch.js",
            "flutter/web/install/icon-192.png",
            "flutter/web/install/icon-512.png",
            "setup.cfg",
            "crates/**/*",
            "python/_hug_dev/**/*.py",
            "python/_hug_dev/**/*.pyi",
            "python/_hug_dev/py.typed",
            "python/hug-stubs/**/*.pyi",
            "python/hug-stubs/py.typed",
            "python/_hug_dev/SKILL.md",
            *(f"python/_hug_dev/surface/{name}" for name in SURFACE_ASSETS),
            "examples/unique/*/surface.json",
            "examples/unique/bloom/leaf.jpg",
            "examples/unique/dispatch/dispatch.toml",
            "examples/unique/dispatch/orders.json",
            "examples/unique/orbit/missions.json",
            "examples/unique/plugins/pyproject.toml",
            "examples/unique/plugins/ledger_stamp/stamp.js",
            "examples/unique/ledger/client.js",
            "examples/unique/plugins/ledger_stamp/stamp.dart",
            "examples/unique/plugins/ledger_stamp/stamp.kt",
            "tools/check_surface_linux.py",
            "tools/check_pocket_linux.py",
            "tools/check_pulse_linux.py",
            "tools/check_surface_forms.py",
            "browser_tests/unique_*.py",
            "tests/**/*.py",
            "artwork/hug-3/banner.png",
            "artwork/hug-3/logo.png",
            "artwork/hug-3/icon.png",
            "docs/**/*.md",
            "tools/check_wheel.py",
            "tools/check_docs.py",
            "tools/check_proxy.py",
            "tools/beta/*.py",
            "tools/beta/*.bash",
            "research/authoring/*.hug.toml",
            "research/board-example/post.json",
            "research/usability/scores.csv",
            "research/**/*.py",
            "research/shared-core/*/Cargo.toml",
            "research/shared-core/*/Cargo.lock",
            "research/shared-core/load/*.rs",
            "research/shared-core/*/src/*.rs",
            "research/**/*.py.txt",
            "research/**/*.md",
            "examples/**/*.py",
            "examples/**/*.md",
            "examples/**/*.html",
            "examples/**/*.css",
            "designer/tools/check_form.py",
            "examples/**/*.examples.json",
            "examples/**/*.hug.json",
            "examples/**/*.hug.toml",
            "examples/inventory/pyproject.toml",
            "tools/check_extension_boundaries.py",
            "tools/build_hug.py",
            "tools/write_stubs.py",
            "packages/**/*.py",
            "packages/tests/*.json",
            "packages/tests/*.sql",
            "packages/*/pyproject.toml",
            "packages/*/LICENSE",
            "packages/*/README.md",
            "packages/**/py.typed",
            "docs/shared-core.patch",
            "docs/contract-prose.patch",
            "examples/field_notes/site.toml",
            "examples/hybrid/site.toml",
            "website/app.py",
            "website/site.toml",
            "website/templates/*.html",
            "website/assets/*.css",
            "website/assets/*.js",
            "website/assets/*.png",
            "website/shipping.py",
            "website/FONT-LICENSE",
            "website/assets/*.woff2",
            "flutter/mobile/MainActivity.kt",
            "flutter/mobile/offline.c",
            "flutter/mobile/check.py",
            "flutter/pubspec.*",
            "flutter/lib/**/*.dart",
            "browser_tests/test_static_sites.py",
            "tools/check_openapi_clients.py",
            "browser_tests/test_application_docs.py",
            "benchmarks/first_class/**/*.py",
            "benchmarks/first_class/*.md",
            "benchmarks/first_class/*.txt",
            "examples/postcards/file.pyi",
            "examples/managed_effects/gateway.pyi",
            "examples/managed_effects/services.toml",
            "flutter/check_managed_effects.py",
            "examples/composition/catalog.pyi",
            "examples/composition/services.toml",
            "flutter/check_composition.py",
            "examples/data_explorer/sales.csv",
            "examples/workshop_schedule/hug.layout.toml",
        )
        for path in checkout.glob(pattern)
        if path.is_file() and "__pycache__" not in path.parts
    }
    # Exercise drivers import selected browser helpers. Check their inputs
    # independently of the build manifest.
    for exercise, dependencies in {
        "adaptive-web.py": (
            "benchmarks/adaptive_discovery.py",
            "benchmarks/library.py",
            "browser_tests/test_library_browser.py",
        ),
        "numeric-entry.py": (
            "browser_tests/test_accessibility.py",
            "browser_tests/test_unstyled.py",
            "browser_tests/test_tracker.py",
            "browser_tests/dev_server.py",
        ),
    }.items():
        if (checkout / "research" / exercise).is_file():
            for name in (
                *dependencies,
                "browser_tests/test_shipping.py",
                "tests/test_runtime.py",
            ):
                expected.add(checkout / name)
    # The Flutter browser check imports these two sibling scripts. Keep
    # archived releases predating the check verifiable independently.
    accessibility = checkout / "browser_tests/test_flutter_accessibility.py"
    if accessibility.is_file():
        expected.update(
            (
                accessibility,
                checkout / "flutter/test_browser.py",
                checkout / "flutter/check_object_workspace_draft.py",
                checkout / "flutter/test_startup_hints.py",
            )
        )
    # Some tests import a driver at collection time. Older releases did not
    # ship these tests, even when they had standalone benchmark scripts.
    if (checkout / "tests/test_packaging_sdist.py").is_file():
        expected.add(checkout / "tools/compare_wheels.py")
    if (checkout / "tests/test_paired_install.py").is_file():
        expected.add(checkout / "tools/verify_pair.py")
    if (checkout / "tests/test_mobile_build.py").is_file():
        expected.add(checkout / "flutter/mobile/build_offline.py")
        expected.add(checkout / "flutter/mobile/mobile_entry.py")
    if (checkout / "tests/test_first_minutes.py").is_file():
        expected.add(checkout / "tools/check_first_minutes.py")
        expected.add(checkout / "flutter/native_smoke.py")
    if (checkout / "tests/test_upgrade.py").is_file():
        expected.add(checkout / "tools/check_upgrade.py")
    if (checkout / "tests/test_interruption.py").is_file():
        expected.add(checkout / "tools/check_interruption.py")
    for test in checkout.glob("tests/test_*_benchmark.py"):
        driver = test.stem.removeprefix("test_").removesuffix("_benchmark")
        expected.add(checkout / "benchmarks" / f"{driver}.py")
        if driver == "board":
            for helper in ("compare.py", "http.py", "profile.py"):
                expected.add(checkout / "benchmarks" / helper)
        if driver == "sustained":
            for helper in (
                "verify_sustained.py",
                "verify_retention.py",
                "retention.py",
            ):
                expected.add(checkout / "benchmarks" / helper)
        if driver in ("retention", "cpu", "sustained"):
            for helper in ("compare.py", "profile.py", "reload.py", "overload.py"):
                expected.add(checkout / "benchmarks" / helper)
    # The HTML preflight also stages a template and imports the JSON board
    # fixture. Keep the optional environment recipe out of wheel metadata.
    if (checkout / "tests/test_html_oracle.py").is_file():
        for name in (
            "board.py",
            "board_html.py",
            "summarize_html.py",
            "html_project.py",
            "html_oracle.py",
            "html_replay.py",
            "html_writes.py",
            "html_browser.py",
            "html_control.py",
            "html_control.html",
            "html-requirements.txt",
        ):
            expected.add(checkout / "benchmarks" / name)
    return expected


def verify_sdist(archive: Path, checkout: Path = ROOT):
    """Compare the expected regular files without extracting or importing them."""
    root = archive.name.removesuffix(".tar.gz")
    expected = {
        f"{root}/{path.relative_to(checkout).as_posix()}": path
        for path in sdist_sources(checkout)
    }
    generated = {f"{root}/PKG-INFO"} | {
        f"{root}/python/hug_dev.egg-info/{name}"
        for name in (
            "PKG-INFO",
            "SOURCES.txt",
            "dependency_links.txt",
            "requires.txt",
            "top_level.txt",
        )
    }
    with tarfile.open(archive, "r:gz") as source:
        members = {}
        for member in source:
            name = member.name
            if name in members:
                raise ValueError(f"Duplicate source archive member: {name}")
            members[name] = member
            parts = name.split("/")
            if (
                parts[0] != root
                or any(part in ("", ".", "..") for part in parts)
                or "\\" in name
                or ":" in name
            ):
                raise ValueError(f"Invalid source archive path: {name}")
            if member.isdir():
                continue
            if not member.isfile() or (name not in expected and name not in generated):
                raise ValueError(f"Unexpected source archive member: {name}")
        for name, path in sorted(expected.items()):
            if name not in members:
                raise ValueError(f"Missing source archive file: {name}")
            member = members[name]
            name = name.removeprefix(root + "/")
            if not member.isfile() or not path.is_file():
                raise ValueError(f"Source archive differs from checkout: {name}")
            actual = source.extractfile(member).read()
            original = path.read_bytes()
            if name == "setup.cfg":
                # setuptools appends its generated egg metadata to this file.
                actual = actual.replace(b"\r\n", b"\n").rstrip()
                original = original.replace(b"\r\n", b"\n").rstrip()
                if b"\n[egg_info]\n" not in original:
                    actual = actual.partition(b"\n[egg_info]\n")[0].rstrip()
            if actual != original:
                raise ValueError(f"Source archive differs from checkout: {name}")


def verify_record(archive: zipfile.ZipFile, record: str, sources: dict[str, Path]):
    """Catch accidental corruption. A matching RECORD cannot authenticate the builder."""
    pending = {record: ("", "")}
    for item in archive.infolist():
        name = item.filename
        if name == record or item.is_dir():
            continue
        data = archive.read(item)
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
        pending[name] = ("sha256=" + digest.decode().rstrip("="), str(len(data)))
        if name in sources:
            source = sources[name].read_bytes()
            if data.replace(b"\r\n", b"\n") != source.replace(b"\r\n", b"\n"):
                raise ValueError(
                    "Wheel contents differ from this checkout. Rebuild the wheel."
                )
    for row in csv.reader(io.StringIO(archive.read(record).decode("utf-8"))):
        if len(row) != 3 or pending.pop(row[0], None) != (row[1], row[2]):
            raise ValueError("Invalid wheel RECORD entry or checksum.")
    if pending:
        raise ValueError("Incomplete wheel RECORD.")


def clean_environment(directory: Path, scripts: Path) -> dict[str, str]:
    """Pass only platform essentials, with no caller credentials or project overrides."""
    keep = (
        "SYSTEMROOT",
        "WINDIR",
        "PATHEXT",
        "COMSPEC",
        "LANG",
        "LC_ALL",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "TMPDIR",
        "TMP",
        "TEMP",
    )
    return {
        **{k: os.environ[k] for k in keep if k in os.environ},
        "PATH": str(scripts),
        "VIRTUAL_ENV": str(directory),
        "HOME": str(directory),
        "USERPROFILE": str(directory),
        "PIP_CONFIG_FILE": os.devnull,
    }


def artifact(path: Path):
    with path.open("rb") as file:
        return {
            "name": path.name,
            "sha256": hashlib.file_digest(file, "sha256").hexdigest(),
        }


def manual_identity(root: Path):
    """Hash compact JSON pairs of sorted POSIX relative names and file hashes."""
    pairs = sorted(
        (path.relative_to(root).as_posix(), artifact(path)["sha256"])
        for path in root.rglob("*")
        if path.is_file()
    )
    if not pairs:
        raise ValueError("Empty manual")
    manifest = json.dumps(pairs, separators=(",", ":")).encode("ascii")
    return {"files": len(pairs), "sha256": hashlib.sha256(manifest).hexdigest()}


def distribution(path: Path, *, require_sdist=True):
    if not path.is_dir():
        return {"wheel": artifact(path)}
    # A folder from before the shared core has everything in one hug wheel.
    split = any(path.glob("hug_dev-3*.whl")) or any(path.glob("hug_cli-3*.whl"))
    stem = "hug_dev" if split else "hug"
    wheels = list(path.glob(f"{stem}-3*.whl"))
    if len(wheels) != 1:
        raise ValueError(
            f"Expected exactly one {stem} wheel in {path}, found {len(wheels)}"
        )
    wheel = wheels[0]
    source = wheel.with_name(wheel.name.split("-cp311-", 1)[0] + ".tar.gz")
    report = {"wheel": artifact(wheel)}
    for other in companions(wheel):
        report[other.name.split("-")[0]] = artifact(other)
    if require_sdist or source.exists():
        report["sdist"] = artifact(source)
    return report


# The pure wheels that hug-dev needs: the source of each and what it installs.
COMPANIONS = {
    "hug": ("core", "hug"),
    "hug_cli": ("cli", "_hug_cli"),
    "hug_storage": ("storage", "_hug_storage"),
    "hug_tui": ("tui", "_hug_tui"),
}


def companions(wheel: Path) -> list[Path]:
    """The pure Python wheels that hug-dev pins, from the same folder."""
    if not wheel.name.startswith("hug_dev-"):
        return []
    version = wheel.name.split("-")[1]
    return [
        wheel.with_name(f"{name}-{version}-py3-none-any.whl") for name in COMPANIONS
    ]


def verify_companion(wheel: Path, checkout: Path = ROOT):
    """Each pure wheel has exactly the files of its own folder."""
    version = wheel.name.split("-")[1]
    part, folder = COMPANIONS[wheel.name.split("-")[0]]
    source = checkout / "packages" / part / folder
    sources = {
        f"{folder}/{path.relative_to(source).as_posix()}": path
        for path in source.rglob("*")
        if path.suffix == ".py" or path.name == "py.typed"
    }
    info = f"{wheel.name.split('-')[0]}-{version}.dist-info"
    with zipfile.ZipFile(wheel) as archive:
        members = {n for n in archive.namelist() if not n.startswith(f"{info}/")}
        if members != set(sources):
            raise ValueError(f"Unexpected or missing files in {wheel.name}.")
        verify_record(archive, f"{info}/RECORD", sources)


def verify_unchanged(path: Path, report):
    current = distribution(path)
    if any(report.get(key) != value for key, value in current.items()):
        raise ValueError("Distribution changed during verification")


def check(wheel: Path, *, forms: bool = False, receipt: Path | None = None):
    path = wheel
    report = distribution(path, require_sdist=receipt is not None)
    if path.is_dir():
        wheel = path / report["wheel"]["name"]
        if "sdist" in report:
            verify_sdist(path / report["sdist"]["name"])
    installed_size = verify_payload(wheel)
    others = companions(wheel)
    for other in others:
        verify_companion(other)
    print(f"Wheel SHA-256: {report['wheel']['sha256']}")
    print(f"{wheel.name}: {wheel.stat().st_size:,} bytes, {installed_size:,} unpacked")

    with tempfile.TemporaryDirectory(prefix="hug wheel ") as work:
        directory = Path(work) / "test environment"
        venv.EnvBuilder(with_pip=False).create(directory)
        scripts = directory / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        hug = scripts / ("hug.exe" if os.name == "nt" else "hug")
        # A wheel install may only use local files. Keep the compiler off PATH.
        env = clean_environment(directory, scripts)

        def run(*args):
            subprocess.run(args, check=True, cwd=work, env=env, timeout=60)

        pip = (
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "--python",
            python,
        )
        install = (
            *pip,
            "install",
            "--no-deps",
            "--no-index",
            "--only-binary=:all:",
            *others,
            wheel,
        )
        start = time.perf_counter()
        run(*install)
        print(f"Offline install: {(time.perf_counter() - start) * 1000:.1f} ms")
        run(*pip, "check")
        run(python, "-IB", Path(__file__).resolve(), "--installed", wheel.resolve())
        run(python, "-I", ROOT / "tests/test_packaging.py", "-v")
        # Require both optional interfaces to be absent even if the build
        # interpreter has them installed. Older upgrade baselines lack this test.
        extras = ROOT / "tests/test_native_distribution.py"
        if extras.is_file():
            run(python, "-I", extras, "--base-only", "-v")
        # The macOS upgrade job also copies this checker into the pinned a1
        # checkout. verify_payload already required an exact version match.
        if not wheel.name.startswith("hug-3.0.0a1-"):
            # Exercise the guide in the clean core environment on every
            # platform, before installing any optional dependencies.
            run(
                python,
                "-IB",
                "-m",
                "unittest",
                "discover",
                "-s",
                ROOT / "tests",
                "-p",
                "test_first_minutes.py",
                "-v",
            )
            manual = Path(work) / "offline manual"
            run(hug, "docs", "--manual", "--build", manual)
            first = "docs/1.-first-steps/index.html"
            for page in ("index.html", first, "_hug/index.js"):
                if b"calculate_shipping" not in (manual / page).read_bytes():
                    raise RuntimeError(
                        f"Installed manual lacks the shipping example in {page}"
                    )
            if receipt:
                report["manual"] = manual_identity(manual)
                report["protocol"] = subprocess.check_output(
                    [hug, "--protocol"], cwd=work, env=env, text=True, timeout=15
                ).strip()
        elif receipt:
            raise ValueError("A receipt requires an embedded manual.")
        if forms:
            # Load Hug from the fresh environment before exposing the test
            # helpers. Require absence so a skipped Flutter check or an installed
            # Playwright with no Firefox binary cannot mask a dependency leak.
            run(
                python,
                "-IB",
                "-c",
                "import hug, importlib.util, sys, unittest\n"
                "for name in ('hug_flutter', 'PySide6', 'playwright'):\n"
                "    if importlib.util.find_spec(name) is not None:\n"
                "        raise SystemExit(f'Unexpected {name} in base installation')\n"
                "sys.path.append(sys.argv.pop(1))\n"
                "unittest.main(module=None, verbosity=2)",
                ROOT / "tests",
                "test_native_fixtures.NativeFixtures.test_missing_renderer_stops_before_doctest_or_other_adapters",
                "test_browser_availability.BrowserAvailability.test_missing_browser_stops_before_doctest_and_other_adapters",
                "test_runtime.RuntimeTests.test_session_and_validation",
                "test_store.CollectionTests.test_stored_bytes_preserve_encoding_detection_and_duplicate_checks",
                "test_docs_release.ReleaseReferences.test_each_example_builds_its_own_site_outside_the_checkout",
                "test_file_input.FileInput.test_binary_and_empty_file_reach_python_without_filename",
                "test_file_input.FileInput.test_missing_and_oversized_files_explain_how_to_retry",
                "test_reader_filters.ReaderFilters.test_two_independent_readers_and_retained_choices_after_write",
                "test_reader_filters.ReaderFilters.test_bad_choices_prevent_partial_reads_and_writes",
            )
        project = Path(work) / "plain project"
        project.mkdir()
        script = project / "file.py"
        source = (ROOT / "examples/shipping/file.py").read_bytes()
        script.write_bytes(source)
        quote = subprocess.check_output(
            [hug, "run", "calculate_shipping", "10", "--international"],
            cwd=project,
            env=env,
            text=True,
            timeout=15,
        )
        if (
            quote != "45.0\n"
            or list(project.iterdir()) != [script]
            or script.read_bytes() != source
        ):
            raise RuntimeError("Shipping quote was incorrect or changed the project.")
        run(*install, "--upgrade", "--force-reinstall")
        run(python, "-IB", Path(__file__).resolve(), "--installed", wheel.resolve())
        run(python, "-I", ROOT / "tests/test_packaging.py", "-v")
        run(
            *pip,
            "uninstall",
            "-y",
            "hug",
            "hug-cli",
            "hug-storage",
            "hug-tui",
            "hug-dev",
        )
        if hug.exists():
            raise RuntimeError("Uninstall left the executable on PATH")
        run(
            python,
            "-I",
            "-c",
            "import importlib.util; assert importlib.util.find_spec('hug') is None",
        )
    if receipt:
        verify_unchanged(path, report)
        with receipt.open("x", encoding="utf-8", newline="\n") as file:
            print(json.dumps(report, sort_keys=True), file=file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--installed",
        action="store_true",
        help="Compare the active environment with one trusted wheel without reinstalling",
    )
    parser.add_argument(
        "--forms",
        action="store_true",
        help="Check missing UI dependencies and exercise installed HTTP forms on loopback",
    )
    parser.add_argument(
        "--receipt",
        type=Path,
        help="Write verified wheel, protocol and manual hashes to a new JSON file. A directory requires its matching sdist.",
    )
    parser.add_argument(
        "wheel",
        type=Path,
        help="Hug wheel, source archive, or directory containing one wheel",
    )
    options = parser.parse_args()
    path = options.wheel.resolve()
    if options.installed:
        if options.forms or options.receipt or path.suffix != ".whl":
            parser.error("--installed requires one wheel and no other options.")
        try:
            verify_installed(path)
        except (ValueError, OSError, ImportError, zipfile.BadZipFile) as error:
            parser.error(str(error))
        print("Installed Hug files match the wheel.")
        raise SystemExit(0)
    if path.is_file() and path.name.endswith(".tar.gz"):
        if options.forms or options.receipt:
            parser.error("--forms and --receipt require an installable wheel.")
        verify_sdist(path)
        print(f"Verified source archive against checkout: {path.name}")
        raise SystemExit(0)
    check(path, forms=options.forms, receipt=options.receipt)
