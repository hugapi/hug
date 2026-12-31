"""Interleave fresh installed interpreter probes and gate correct command execution."""

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

PROBE = """
import sys,time
start=time.perf_counter_ns()
import MODULE as api
elapsed=(time.perf_counter_ns()-start)/1e6
modules=sorted(sys.modules)
import json
with open("/proc/self/status") as file:
    rss=int(next(line for line in file if line.startswith("VmRSS:")).split()[1])
print(json.dumps([elapsed,rss, modules]))
"""
COMMAND = """
from MODULE import Command
def greet(count:int=1):
    print('hello'*count)
command=Command(greet)
"""
RATE = (
    COMMAND
    + """
import time
start=time.perf_counter()
for _ in range(10000):
    assert command.parse_args(['--count','2'])=={'count':2}
print(10000/(time.perf_counter()-start))
"""
)


def summary(values):
    med = statistics.median(values)
    return [
        round(v, 3)
        for v in (
            med,
            sorted(values)[int(0.95 * len(values))],
            statistics.median(abs(v - med) for v in values),
        )
    ]


def measure(folder, full, count):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        results = {}
        programs = {}
        for name in ["core", "cli", "tui", "http", "mcp", "hug"]:
            module = "hug_" + name if name != "hug" else name
            (wheel,) = (full if name == "hug" else folder).glob(f"{module}-*.whl")
            wheels = [wheel]
            if name not in ("core", "hug"):
                wheels.extend(folder.glob("hug_core-*.whl"))
            env = root / name
            subprocess.run(
                [sys.executable, "-m", "venv", "--without-pip", env], check=True
            )
            python = env / "bin/python"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "--python",
                    python,
                    "install",
                    "-q",
                    "--no-index",
                    "--no-compile",
                    *wheels,
                ],
                check=True,
            )
            installed = [
                p
                for p in env.rglob("*")
                if p.is_file()
                and not p.is_symlink()
                and p.name != "pyvenv.cfg"
                and not p.name.lower().startswith("activate")
            ]

            def payload(path):
                with zipfile.ZipFile(path) as z:
                    return sum(entry.file_size for entry in z.infolist())

            results[module] = {
                "wheel": wheel.name,
                "bytes": wheel.stat().st_size,
                "unpacked": payload(wheel),
                "closure": sum(w.stat().st_size for w in wheels),
                "closure_unpacked": sum(payload(w) for w in wheels),
                "installed": sum(p.stat().st_size for p in installed),
                "disk": sum(p.stat().st_blocks * 512 for p in installed),
                "samples": {"import_ms": [], "process_ms": [], "rss_KiB": []},
            }
            programs[module] = python
        for i in range(count):
            for module, python in list(programs.items())[:: (-1 if i % 2 else 1)]:
                record = results[module]
                samples = record["samples"]

                def run(code, python=python, module=module):
                    start = time.perf_counter_ns()
                    out = subprocess.check_output(
                        [python, "-IB", "-c", code.replace("MODULE", module)],
                        cwd=root,
                        text=True,
                    )
                    return out, (time.perf_counter_ns() - start) / 1e6

                output, total = run(PROBE)
                elapsed, rss, modules = json.loads(output)
                samples["import_ms"].append(elapsed)
                samples["process_ms"].append(total)
                samples["rss_KiB"].append(rss)
                record["modules"] = modules
                if module != "hug":
                    assert not {
                        "hug",
                        "hug._native",
                        "curses",
                        "orjson",
                        "http.server",
                    } & set(modules)
                    assert len(modules) < 180
                if module in ("hug_cli", "hug"):
                    for label, code, expected in [
                        (
                            "help_ms",
                            COMMAND + "print(command.format_help())",
                            "--count",
                        ),
                        (
                            "command_ms",
                            COMMAND + "raise SystemExit(command.main(['--count','2']))",
                            "hellohello\n",
                        ),
                        ("parses_sec", RATE, None),
                    ]:
                        out, duration = run(code)
                        if expected:
                            assert expected in out
                        samples.setdefault(label, []).append(
                            duration if expected else float(out)
                        )
        for record in results.values():
            record["median_p95_mad"] = {
                k: summary(v) for k, v in record.pop("samples").items()
            }
        print(json.dumps(results, indent=2), flush=True)
        cli, full = (
            results["hug_cli"]["median_p95_mad"],
            results["hug"]["median_p95_mad"],
        )
        for key in ("help_ms", "command_ms"):
            assert cli[key][0] <= full[key][0] * 1.5 + 5
        assert cli["parses_sec"][0] >= full["parses_sec"][0] * 0.65


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("full", type=Path)
    parser.add_argument("--count", type=int, default=15)
    args = parser.parse_args()
    measure(args.folder.resolve(), args.full.resolve(), args.count)
