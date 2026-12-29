"""Time a local wheel and an empty directory through a working shipping form."""

import argparse
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns as now
from urllib.parse import urlsplit

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)  # Keep benchmarks/http.py out of stdlib imports.

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from check_wheel import clean_environment

from test_runtime import FIXTURE, request, server_process


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def quote(host):
    status, cookie, form = request(host)
    token = re.search(r'name="_hug_csrf" value="([^"]+)"', form)
    if (
        status != 200
        or not cookie
        or not token
        or 'name="weight"' not in form
        or 'name="international"' not in form
        or "Calculate Shipping" not in form
    ):
        raise RuntimeError("Incomplete shipping form")
    ready = now()
    fields = {"_hug_csrf": token[1], "weight": "10", "international": "true"}
    status, _, page = request(host, fields, Cookie=cookie.split(";")[0])
    if status != 200 or '<pre id="hug-result">45.0</pre>' not in page:
        raise RuntimeError("Unexpected shipping response")
    return ready, now()


def sample(wheel, work):
    root = work / "empty project"
    root.mkdir()
    env = root / ".venv"
    scripts = env / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    hug = scripts / ("hug.exe" if os.name == "nt" else "hug")
    settings = clean_environment(env, scripts)
    output = work / "url"
    start = now()
    venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(env)
    created = now()
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--python",
            python,
            "install",
            "--no-index",
            "--no-cache-dir",
            "--only-binary=:all:",
            wheel,
        ],
        cwd=root,
        env=settings,
        capture_output=True,
        timeout=60,
        check=True,
    )
    installed = now()
    shutil.copyfile(FIXTURE, root / "file.py")
    launch = now()
    ready, answer = web(root, settings, hug, work, output, launch)
    return {
        "venv": created - start,
        "install": installed - created,
        "copy": launch - installed,
        "launch_form": ready - launch,
        "launch_result": answer - launch,
        "total": answer - start,
    }


def web(root, settings, hug, work, output, launch):
    with server_process(
        [hug, "ui", "--no-open", "calculate_shipping"],
        cwd=root,
        env=settings,
        output=output,
        errors=work / "errors",
    ) as child:
        while child.poll() is None and now() - launch < 10_000_000_000:
            line, newline, _ = output.read_bytes().partition(b"\n")
            if newline:
                url = urlsplit(line.decode().strip())
                if url.hostname != "127.0.0.1" or not url.port or url.scheme != "http":
                    raise RuntimeError("Expected a loopback URL")
                return quote(url.netloc)
            time.sleep(0.001)
        raise RuntimeError("Shipping form failed to launch")


def percentiles(samples):
    return {
        key: {
            f"p{p}": sorted(row[key] for row in samples)[
                math.ceil(len(samples) * p / 100) - 1
            ]
            / 1e6
            for p in (50, 95, 99)
            if len(samples) >= 100 // (100 - p)
        }
        for key in samples[0]
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    if args.samples < 1 or wheel.suffix != ".whl":
        parser.error("Supply a local wheel and a positive sample count")
    files = [wheel, FIXTURE, Path(__file__)]
    hashes = {f.name: digest(f) for f in files}
    rows = []
    load = []
    for i in range(args.samples):
        if hasattr(os, "getloadavg"):
            load.append(os.getloadavg()[0])
        with tempfile.TemporaryDirectory() as work:
            rows.append(sample(wheel, Path(work)))
    if any(digest(f) != hashes[f.name] for f in files):
        raise RuntimeError("Input changed during measurements")
    print(
        json.dumps(
            {
                "system": platform.platform(),
                "python": platform.python_version(),
                "pip": version("pip"),
                "affinity": sorted(os.sched_getaffinity(0))
                if hasattr(os, "sched_getaffinity")
                else None,
                "wheel": wheel.name,
                "sha256": hashes[wheel.name],
                "fixture_sha256": hashes[FIXTURE.name],
                "inputs_sha256": hashes,
                "load_1m": load,
                "smoke": args.samples < 100,
                "percentiles_ms": percentiles(rows),
                "samples_ns": rows,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
