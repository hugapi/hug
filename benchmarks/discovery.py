"""Time fresh native Hug discovery in a deterministic warm Python tree on Linux."""

import argparse
import hashlib
import json
import math
import os
import platform
import sys
import sysconfig
import tempfile
from contextlib import chdir
from pathlib import Path
from time import perf_counter_ns

FIXTURE = Path(__file__).resolve().parents[1] / "examples/shipping/file.py"
NAME = "calculate_shipping"
COMMAND = ["inspect", NAME, "--json"]
# A native scan needs neither a Python interpreter nor an installed worker.
ENV = {"PATH": "/dev/null", "HUG_PYTHON": "/dev/null/python"}


def module(index):
    package, slot = divmod(index, 1000)
    directory = Path(f"pkg_{package:04}")
    if not slot:
        return directory / "__init__.py"
    branch, number = divmod(slot - 1, 100)
    filename = f"module_{number:02}.py" if number else "__init__.py"
    return directory / f"branch_{branch:02}" / filename


def generate(root, count):
    source = FIXTURE.read_text(encoding="utf-8")
    if not source.endswith("\n") or source.count("\n") != 3:
        raise ValueError("Expected a three-line shipping fixture.")
    selected = min(count - 1, count // 2 + 2)
    digest = hashlib.sha256()
    for index in range(count):
        path = module(index)
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        prefix = source if index == selected else ""
        content = prefix + "".join(
            f"def f_{index}_{line}(): return {line}\n"
            for line in range(prefix.count("\n"), 100)
        )
        data = content.encode("utf-8")
        digest.update(path.as_posix().encode("ascii") + b"\x00" + data + b"\x00")
        destination.write_bytes(data)
    return f"{module(selected)}:{NAME}", digest.hexdigest()


def launch(root, binary, *args, expected=0):
    # Regular files avoid deadlock on a full pipe before wait4 returns.
    with chdir(root), tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        actions = [
            (os.POSIX_SPAWN_DUP2, out.fileno(), 1),
            (os.POSIX_SPAWN_DUP2, err.fileno(), 2),
        ]
        argv = [str(binary), *args]
        start = perf_counter_ns()
        pid = os.posix_spawn(binary, argv, ENV, file_actions=actions)
        _, status, usage = os.wait4(pid, 0)
        elapsed = perf_counter_ns() - start
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()
    if os.waitstatus_to_exitcode(status) != expected or (
        stdout if expected else stderr
    ):
        raise RuntimeError(f"Unexpected outcome for {args}: {stderr[:500]!r}")
    return stderr if expected else stdout, {
        "wall_ns": elapsed,
        "peak_rss_kib": usage.ru_maxrss,
        "cpu_ms": (usage.ru_utime + usage.ru_stime) * 1000,
    }


def verify(report, target):
    result = json.loads(report)
    fields = [
        (field["name"], field["type"], field["required"], field["control"])
        for field in result["fields"]
    ]
    if (
        result["target"] != target
        or result["evidence"] != "source"
        or result["name"] != NAME
        or not result["public"]
        or fields
        != [
            ("weight", "float", True, "number"),
            ("international", "bool", False, "checkbox"),
        ]
        or result["fields"][1]["default"] != "False"
    ):
        raise ValueError("The selected target or inferred fields differ from shipping.")


def probes(root, binary):
    package = root / "parcel" / "rates"
    package.mkdir(parents=True)
    marker = 'open("imported", "w").close()\n'
    (root / "parcel/__init__.py").write_text(marker)
    (package / "__init__.py").write_text(marker)
    source = marker + FIXTURE.read_text(encoding="utf-8")
    (package / "quote.py").write_text(source)
    target = f"parcel/rates/quote.py:{NAME}"
    verify(launch(root, binary, *COMMAND)[0], target)
    other = root / "other.py"
    other.write_text(source)
    message = launch(root, binary, *COMMAND, expected=2)[0].decode()
    if message.index(f"other.py:{NAME}") >= message.index(target):
        raise ValueError("Ambiguous candidates are out of order.")
    other.write_text("def broken(:\n")
    if b"other.py:1:" not in launch(root, binary, *COMMAND, expected=2)[0]:
        raise ValueError("Incomplete scan failed to identify malformed source.")
    verify(launch(root, binary, "inspect", target, "--json")[0], target)
    if (root / "imported").exists():
        raise ValueError("Discovery executed Python module code.")


def percentiles(rows, key, scale=1):
    values = sorted(row[key] for row in rows)
    return {
        f"p{p}": values[math.ceil(len(values) * p / 100) - 1] / scale
        for p in (50, 95, 99)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--binary", type=Path, default=Path(sysconfig.get_path("scripts")) / "hug"
    )
    parser.add_argument("--files", type=int, default=10_000)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        parser.error("Use Linux for wait4 and peak RSS in KiB.")
    if min(args.files, args.samples) < 1:
        parser.error("Use positive file and sample counts.")
    binary = args.binary.resolve(strict=True)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        probes(root / "probes", binary)
        version = launch(root, binary, "--version")[0].decode().strip()
        tree = root / "tree"
        target, fingerprint = generate(tree, args.files)
        reference, _ = launch(tree, binary, *COMMAND)
        verify(reference, target)
        samples = []
        for _ in range(args.samples):
            report, sample = launch(tree, binary, *COMMAND)
            verify(report, target)
            if report != reference:
                raise ValueError("Timed report differs from warm-up.")
            samples.append(sample)

    print(
        json.dumps(
            {
                "environment": {
                    "system": platform.platform(),
                    "driver_python": platform.python_version(),
                    "logical_cpus": os.cpu_count(),
                    "affinity": sorted(os.sched_getaffinity(0)),
                    "version": version,
                    "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                    "harness_sha256": hashlib.sha256(
                        Path(__file__).read_bytes()
                    ).hexdigest(),
                },
                "command": ["hug", *COMMAND],
                "files": args.files,
                "lines_per_file": 100,
                "functions": args.files * 100 - 2,
                "target": target,
                "tree_sha256": fingerprint,
                "smoke": args.samples < 100,
                "wall_ms": percentiles(samples, "wall_ns", 1e6),
                "peak_rss_kib": percentiles(samples, "peak_rss_kib"),
                "samples": samples,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
