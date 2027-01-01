"""Time fresh offline installs and the first two checked launches of the shipping form."""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
import zipfile
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
from check_install import companions, environment, verify_editor, verify_payload
from startup import SUFFIX, assets, fingerprint, generate, launch, summarize


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wheel_details(wheel):
    with zipfile.ZipFile(wheel) as archive:
        size = sum(item.file_size for item in archive.infolist())
    return {
        "wheel": wheel.name,
        "sha256": digest(wheel),
        "bytes": wheel.stat().st_size,
        "unpacked_bytes": size,
    }


def size(root):
    return sum(
        path.stat().st_size
        for path in root.rglob("*")
        if not path.is_symlink() and path.is_file()
    )


def sample(mode, core, editor, files):
    with tempfile.TemporaryDirectory(prefix="install trial ") as folder:
        root = Path(folder).resolve(strict=True)
        project = root / "project"
        project.mkdir()
        target = generate(project, 1)
        before = fingerprint(project)
        directory = root / "environment"
        start = perf_counter_ns()
        # Pipes let communicate() wait for EOF instead of polling the child
        # throughout its run when this Python uses timed waitpid checks.
        python, env, pip = environment(directory, sys.executable, capture_output=True)
        times = {"venv": perf_counter_ns() - start}
        sizes = {"venv": size(directory)}
        cli = python.with_name("hug" + SUFFIX)
        addon = python.with_name("hug-studio" + SUFFIX)

        def install(name, *wheels):
            start = perf_counter_ns()
            pip("--quiet", "install", "--no-index", "--only-binary=:all:", *wheels)
            times[name] = perf_counter_ns() - start

        if mode == "together":
            install("pair", *companions(core), core, editor)
        else:
            install("hug", *companions(core), core)
            pip("--quiet", "check")
            if not cli.is_file() or addon.exists():
                raise ValueError("Unexpected commands after installing hug alone.")
            sizes["hug"] = size(directory) - sizes["venv"]
            install("add_editor", editor)
        if not cli.is_file() or not addon.is_file():
            raise ValueError("Expected both installed commands.")

        # Start in the new environment without probing either executable first.
        with patch.dict(os.environ, env, clear=True):
            for phase in ("first", "repeat"):
                result = launch(
                    project, target, 1, "function", files, hug=cli, python=python
                )
                for key, ns in result.items():
                    times[f"{phase}_{key}"] = ns
        pip("--quiet", "check")
        if fingerprint(project) != before:
            raise ValueError("The installer or editor changed the project.")
        sizes["pair"] = size(directory) - sizes["venv"]
        if mode == "separate":
            sizes["add_editor"] = sizes["pair"] - sizes["hug"]
        return times, sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "wheels", type=Path, help="One trusted pair built from this checkout."
    )
    parser.add_argument(
        "--samples", type=int, default=100, help="Fresh installations per mode."
    )
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("Choose at least one sample.")
    folder = args.wheels.resolve(strict=True)
    (core,) = folder.glob("hug_dev-*.whl")
    (editor,) = folder.glob("hug_studio-*.whl")
    verify_payload(core)
    verify_editor(editor)
    files = assets()
    metadata = {
        "system": platform.platform(),
        "python": platform.python_version(),
        "pip": version("pip"),
        "wheels": [wheel_details(wheel) for wheel in (*companions(core), core, editor)],
        "sha256": {
            p.name: digest(p)
            for p in (
                Path(__file__),
                HERE / "startup.py",
                HERE.parent / "tests/test_runtime.py",
                HERE.parent / "tools/check_install.py",
                HERE.parents[1] / "tools/check_wheel.py",
            )
        },
    }
    if hasattr(os, "sched_getaffinity"):
        metadata["affinity"] = sorted(os.sched_getaffinity(0))
    if hasattr(os, "getloadavg"):
        metadata["load_start"] = os.getloadavg()
    rows = {"together": [], "separate": []}
    sizes = {mode: [] for mode in rows}
    for i in range(args.samples):
        for mode in rows if i % 2 == 0 else reversed(rows):
            times, counts = sample(mode, core, editor, files)
            rows[mode].append(times)
            sizes[mode].append(counts)
    if hasattr(os, "getloadavg"):
        metadata["load_end"] = os.getloadavg()
    print(
        json.dumps(
            {
                "environment": metadata,
                "smoke": args.samples < 100,
                "milliseconds": {mode: summarize(data) for mode, data in rows.items()},
                "samples_ns": rows,
                "installed_bytes": sizes,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
