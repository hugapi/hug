"""Compare real combined and split wheels in disposable offline environments."""

import argparse
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
import venv
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_wheel import clean_environment
from compare_wheels import compare


def size(root):
    return sum(
        path.stat().st_size
        for path in root.rglob("*")
        if not path.is_symlink() and path.is_file()
    )


def trial(folder, release, cache, work, *, run_first):
    """One new venv and a single pip request, even for the two-wheel case."""
    directory = work / "clean venv"
    venv.EnvBuilder(with_pip=False).create(directory)
    scripts = directory / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    hug = scripts / ("hug.exe" if os.name == "nt" else "hug")
    env = clean_environment(directory, scripts)

    def run(*args):
        start = time.perf_counter_ns()
        result = subprocess.run(
            args,
            env=env,
            cwd=work,
            text=True,
            check=True,
            stdout=subprocess.PIPE,
            timeout=60,
        )
        return (time.perf_counter_ns() - start) / 1e6, result.stdout

    pip = (
        sys.executable,
        "-I",
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "--python",
        python,
        "--cache-dir",
        cache,
    )
    (work / "file.py").write_bytes((ROOT / "examples/shipping/file.py").read_bytes())
    initial = size(directory)
    cache_before = size(cache)
    install, _ = run(
        *pip,
        "install",
        "--no-index",
        "--only-binary=:all:",
        "--find-links",
        folder,
        f"hug=={release}",
    )
    cache_after = size(cache)
    installed = size(directory) - initial
    commands = {"help": ("--help",), "run": ("run", "calculate_shipping", "10")}
    order = ("run", "help") if run_first else ("help", "run")
    measurements = {key: run(hug, *commands[key]) for key in order}
    help_time, help_text = measurements["help"]
    launch, result = measurements["run"]
    if "usage" not in help_text.lower() or result.strip() != "12.5":
        raise RuntimeError("Installed Hug failed its launch checks.")

    # Keep all verification processes outside the launch measurements.
    _, cli = run(hug, "--version")
    _, identity = run(
        python,
        "-I",
        "-c",
        "import json; from hug import _native, _worker; "
        "print(json.dumps([_worker._VERSION, _native.version(), "
        "_worker._PROTOCOL, _native.PROTOCOL]))",
    )
    adapter, native, protocol, extension_protocol = json.loads(identity)
    if (
        cli.strip() != f"hug {adapter}"
        or adapter != native
        or protocol != extension_protocol
    ):
        raise RuntimeError("The installed CLI, adapter and extension disagree.")

    run(*pip, "check")
    split = folder.name == "split"
    _, metadata = run(*pip, "inspect", "--local")
    packages = {
        p["metadata"]["name"]: p["metadata"] for p in json.loads(metadata)["installed"]
    }
    expected = {"hug", "hug-native-cli"} if split else {"hug"}
    if set(packages) != expected or any(
        p["version"] != release for p in packages.values()
    ):
        raise RuntimeError("Unexpected installed distributions.")
    if split and f"hug-native-cli=={release}" not in packages["hug"].get(
        "requires_dist", []
    ):
        raise RuntimeError("The CLI dependency must be exactly pinned.")

    run(*pip, "uninstall", "-y", "hug")
    retained = hug.exists()
    if split:
        run(*pip, "uninstall", "-y", "hug-native-cli")
    if hug.exists():
        raise RuntimeError("Executable survived full removal.")
    run(
        python,
        "-I",
        "-c",
        "import importlib.util; assert importlib.util.find_spec('hug') is None",
    )
    return {
        "installed_bytes": installed,
        "install_ms": install,
        "first_command": order[0],
        "help_ms": help_time,
        "run_ms": launch,
        "pip_cache_bytes_before": cache_before,
        "pip_cache_bytes": cache_after,
        "native_version": native,
        "protocol": protocol,
        "cli_after_uninstall_hug": retained,
    }


def benchmark(work, rounds):
    release = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"][
        "version"
    ]
    # The existing builder stages the same snapshot in separate Cargo targets,
    # validates both layouts and measures the native symbol overlap.
    os.environ.update(
        CARGO_NET_OFFLINE="true", PIP_NO_INDEX="1", PIP_CONFIG_FILE=os.devnull
    )
    layouts = compare(work)
    for name, layout in layouts.items():
        for wheel in (work / name).glob("*.whl"):
            with wheel.open("rb") as stream:
                layout[wheel.name]["sha256"] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
        layout["trials"] = {"empty": [], "reused": []}

    for index in range(rounds):
        # Each block of four rounds balances layout order and first command.
        order = ("combined", "split") if index % 2 == 0 else ("split", "combined")
        for name in order:
            cache = work / f"cache-{index}-{name}"
            cache.mkdir()
            for samples in layouts[name]["trials"].values():
                with tempfile.TemporaryDirectory(prefix="hug trial ", dir=work) as tmp:
                    samples.append(
                        trial(
                            work / name,
                            release,
                            cache,
                            Path(tmp),
                            run_first=index % 4 in (1, 2),
                        )
                    )
    for layout in layouts.values():
        layout["medians"] = {
            state: {
                key: statistics.median(x[key] for x in samples)
                for key in ("installed_bytes", "install_ms", "help_ms", "run_ms")
            }
            for state, samples in layout["trials"].items()
        }
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "rustc": subprocess.check_output(["rustc", "--version"], text=True).strip(),
        "tools": {
            name: version(name)
            for name in ("pip", "build", "setuptools", "setuptools-rust")
        },
        "rounds": rounds,
        "layouts": layouts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Use at least one round.")
    with tempfile.TemporaryDirectory(prefix="hug-wheel-benchmark-") as tmp:
        print(json.dumps(benchmark(Path(tmp), args.rounds), indent=2))
