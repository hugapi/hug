"""Compare fresh base and native installs from a trusted local Linux wheelhouse."""

import argparse
import hashlib
import json
import os
import platform
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = runpy.run_path(str(ROOT / "benchmarks/native_startup.py"))
AT_EXIT = """
import atexit

@atexit.register
def report_memory():
    import sys
    from pathlib import Path
    status = Path("/proc/self/status").read_text().splitlines()
    peak = next(line.split()[1] for line in status if line.startswith("VmHWM:"))
    Path("rss").write_text(peak + " " + str("PySide6" in sys.modules))
"""
CHECK = """
import importlib.metadata, json, sys
from pathlib import Path
libraries = {}
for dist in importlib.metadata.distributions():
    if not Path(dist.locate_file("")).resolve().is_relative_to(sys.prefix):
        raise RuntimeError("Distribution outside the venv")
    libraries[dist.name.lower().replace("_", "-")] = dist.version
import hug
assert "PySide6" not in sys.modules
if "pyside6-essentials" in libraries:
    from PySide6 import QtCore, QtTest, QtWidgets
    libraries["qt"] = QtCore.qVersion()
print(json.dumps(libraries))
"""


def disk(folder):
    return sum(
        p.stat().st_size
        for p in folder.rglob("*")
        if not p.is_symlink() and p.is_file()
    )


def invoke(folder, scripts, env, *, desktop):
    project = folder / ("native" if desktop else "cli")
    if desktop:
        module = PROBE["project"](project, False)
        command = ["ui", "--native", "calculate_shipping"]
    else:
        package = project / "parcel"
        package.mkdir(parents=True)
        module = package / "file.py"
        shutil.copyfile(PROBE["FIXTURE"], module)
        command = ["run", "calculate_shipping", "10"]
    with (module.parent / "__init__.py").open("a") as stream:
        stream.write(AT_EXIT)
    response = subprocess.run(
        [scripts / "hug", *command],
        env=env,
        cwd=project,
        stdout=subprocess.PIPE,
        text=True,
        check=True,
        timeout=20,
    )
    if desktop:
        reply = json.loads(response.stdout)
        if not reply["visible"] or reply["result"] != "45.0":
            raise RuntimeError("Wrong Qt result")
    elif response.stdout.strip() != "12.5":
        raise RuntimeError("Wrong CLI result")
    peak, loaded = (project / "rss").read_text().split()
    if loaded != str(desktop):
        raise RuntimeError("Unexpected Qt import")
    return int(peak)


def trial(folder, wheels, requirement, native):
    root = folder / ".venv"
    venv.EnvBuilder(with_pip=False, symlinks=True).create(root)
    scripts = root / "bin"
    python = scripts / "python"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("HUG_", "PYTHON", "QT_", "PIP_"))
        and k not in ("DISPLAY", "WAYLAND_DISPLAY", "VIRTUAL_ENV")
    }
    env.update(HUG_PYTHON=str(python), QT_QPA_PLATFORM="offscreen")
    before = disk(root)
    start = time.perf_counter_ns()
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--python",
            python,
            "install",
            "--no-index",
            "--find-links",
            wheels,
            "--only-binary=:all:",
            "--no-cache-dir",
            "--quiet",
            requirement,
        ],
        cwd=folder,
        stdout=subprocess.PIPE,
        env=env,
        timeout=90,
        check=True,
    )
    row = {
        "install_ns": time.perf_counter_ns() - start,
        "bytes": disk(root) - before,
        "cli_peak_kib": invoke(folder, scripts, env, desktop=False),
    }
    if native:
        row["qt_peak_kib"] = invoke(folder, scripts, env, desktop=True)
    installed = json.loads(
        subprocess.check_output(
            [python, "-IB", "-c", CHECK],
            cwd=folder,
            env=env,
            text=True,
        )
    )
    expected = {"hug", "qt", "shiboken6", "pyside6-essentials"} if native else {"hug"}
    if installed.keys() != expected:
        raise RuntimeError("Unexpected dependencies")
    return {"installed": installed, **row}


def metadata(wheel):
    with wheel.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"bytes": wheel.stat().st_size, "sha256": digest}


def main(wheels, samples):
    [hug] = wheels.glob("hug-*.whl")
    release = hug.name.split("-")[1]
    report = {
        "system": platform.platform(),
        "python": platform.python_version(),
        "pip": version("pip"),
        "affinity": sorted(os.sched_getaffinity(0)),
        "wheels": {p.name: metadata(p) for p in sorted(wheels.glob("*.whl"))},
        "samples": [],
    }
    for index in range(samples):
        for native in (False, True) if index % 2 == 0 else (True, False):
            requirement = ("hug[native]" if native else "hug") + "==" + release
            with tempfile.TemporaryDirectory() as folder:
                row = trial(Path(folder), wheels, requirement, native)
            report["samples"].append(row)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("--samples", type=int, default=5)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("Use at least one sample")
    main(args.wheelhouse.resolve(), args.samples)
