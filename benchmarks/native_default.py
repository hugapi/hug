"""Recheck paired native launch observations or collect them from two Linux venvs."""

import argparse
import inspect
import json
import os
import runpy
import subprocess
import tempfile
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "results/linux-native-default-36f9d8ac.json"
DRIVER = HERE / "native_startup.py"
START = runpy.run_path(str(DRIVER))
POINTS = (0, 1, 100, 500, 1000, 2000)
MODES = ("default", "native")
SAMPLE_UNITS = ["ready_us", "result_us", "cpu_to_exit_us"]
MEMORY_UNITS = ["quotes", ["rss_KiB", "pss_KiB"]]


def repeat(window, weight, button, result):
    """Injected into the same temporary Qt project as the single quote."""
    import json
    from pathlib import Path

    from PySide6.QtCore import QCoreApplication, QTimer

    quotes = 0
    rows = []

    def checkpoint():
        memory = {}
        for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
            if line.startswith(("Rss:", "Pss:")):
                name, value, unit = line.split()
                if unit != "kB":
                    raise ValueError("Unknown memory unit")
                memory[name] = int(value)
        rows.append([quotes, [memory["Rss:"], memory["Pss:"]]])
        if quotes == POINTS[-1]:
            print(json.dumps(rows), flush=True)
            window.close()
        else:
            QTimer.singleShot(0, send)

    def send():
        weight.setText("12" if quotes % 2 else "10")
        button.click()

    def done():
        nonlocal quotes
        quotes += 1
        expected = "45.0" if quotes % 2 else "54.0"
        if (
            result.toPlainText() != expected
            or not result.isVisible()
            or not button.isEnabled()
        ):
            QCoreApplication.exit(2)
            return
        if quotes in POINTS:
            QTimer.singleShot(250, checkpoint)
        else:
            QTimer.singleShot(0, send)

    result.textChanged.connect(
        lambda: result.toPlainText() and QTimer.singleShot(0, done)
    )
    QTimer.singleShot(250, checkpoint)


def cpu():
    import resource

    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def collect(root, venvs):
    paths = {v.name: v.resolve() / "bin" for v in venvs}
    if len(paths) != 2:
        raise ValueError("Give the two environments distinct directory names")
    builds = list(paths)
    env = START["environment"]()
    wheel = {}
    versions = set()
    for name, folder in paths.items():
        metadata = subprocess.check_output(
            [
                folder / "python",
                "-IB",
                "-c",
                """
import json, platform
from importlib.metadata import distribution, version
wheel = json.loads(distribution('hug').read_text('direct_url.json'))
print(platform.python_version(), version('PySide6-Essentials'), wheel['archive_info']['hashes']['sha256'])
""",
            ],
            env=env,
            text=True,
        )
        python, qt, wheel[name] = metadata.split()
        versions.add((python, qt))
    if len(versions) != 1 or len(set(wheel.values())) != 2:
        raise ValueError("Use matching Python and Qt with two distinct Hug wheels")
    script = START["project"](root, False)
    samples = {b: {mode: [] for mode in MODES} for b in builds}
    memory = {b: [] for b in builds}
    load = [os.getloadavg()[0]]
    for i in range(20):
        for name in builds if i % 4 in (0, 3) else reversed(builds):
            folder = paths[name]
            env["HUG_PYTHON"] = str(folder / "python")
            for mode in MODES if i % 2 == 0 else reversed(MODES):
                before = cpu()
                row = START["sample"](
                    root, env, False, cli=folder / "hug", explicit=mode == "native"
                )
                samples[name][mode].append(
                    [
                        round(row["ready"] / 1000),
                        round(row["done"] / 1000),
                        round((cpu() - before) * 1e6),
                    ]
                )
    load.append(os.getloadavg()[0])
    script.with_name("__init__.py").write_text(
        f"POINTS = {POINTS!r}\n"
        + inspect.getsource(repeat)
        + inspect.getsource(START["schedule"])
        + "\napp, calls = schedule(repeat)\n"
    )
    for i in range(3):
        for name in builds if i % 2 == 0 else reversed(builds):
            folder = paths[name]
            env["HUG_PYTHON"] = str(folder / "python")
            output = subprocess.check_output(
                [folder / "hug", "ui", "calculate_shipping"],
                cwd=root,
                env=env,
                timeout=90,
            )
            memory[name].append(json.loads(output))
    load.append(os.getloadavg()[0])
    return {
        "python": python,
        "qt": qt,
        "cpus": sorted(os.sched_getaffinity(0)),
        "load": load,
        "harness": START["digest"](DRIVER),
        "wrapper": START["digest"](Path(__file__)),
        "fixture": START["digest"](script),
        "wheel": wheel,
        "order": builds,
        "samples": samples,
        "memory": memory,
        "sample_units": SAMPLE_UNITS,
        "memory_units": MEMORY_UNITS,
    }


def summary(report):
    if report["sample_units"] != SAMPLE_UNITS or report["memory_units"] != MEMORY_UNITS:
        raise ValueError("Unexpected units")
    old, new = report.get("order", report["wheel"])
    tables = {}
    for name in (old, new):
        times = {}
        for mode in MODES:
            rows = report["samples"][name][mode]
            if len(rows) != 20 or any(not (0 < a < b and c > 0) for a, b, c in rows):
                raise ValueError("Expected 20 complete launches per mode")
            times[mode] = [
                [median(column) / 1000, sorted(column)[18] / 1000]
                for column in zip(*rows)
            ]
        runs = report["memory"][name]
        if len(runs) != 3 or any(
            tuple(n for n, _ in run) != POINTS
            or any(not 0 < pss <= rss for _, (rss, pss) in run)
            for run in runs
        ):
            raise ValueError("Missing or invalid memory checkpoint")
        tables[name] = {
            "ready_result_cpu_ms_p50_p95": times,
            "median_rss_pss_KiB": [
                [median(r[1][j] for r in rows) for j in (0, 1)] for rows in zip(*runs)
            ],
            "rss_growth_100_to_2000_KiB": [
                run[-1][1][0] - run[2][1][0] for run in runs
            ],
        }
    tables["paired_ready_delta_ms"] = {
        mode: median(
            y[0] - x[0]
            for x, y in zip(report["samples"][old][mode], report["samples"][new][mode])
        )
        / 1000
        for mode in MODES
    }
    return tables


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", nargs=2, type=Path, metavar=("OLD_VENV", "NEW_VENV"))
    action.add_argument("--check", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.run:
        with tempfile.TemporaryDirectory() as work:
            data = collect(Path(work), args.run)
        summary(data)
        print(json.dumps(data, separators=(",", ":")))
    else:
        print(json.dumps(summary(json.loads(args.check.read_text())), indent=2))
