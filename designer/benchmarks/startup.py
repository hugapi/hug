"""Measure the installed `hug design` protocol on disposable local projects."""

import argparse
import hashlib
import json
import math
import os
import platform
import sys
import tempfile
from http.client import HTTPConnection
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

# Use the same loopback client, environment selection and cleanup as the tests.
TESTS = Path(__file__).resolve().parents[1] / "tests"
sys.path.insert(0, str(TESTS))
from test_runtime import EXAMPLES, HUG, NAME, SCRIPTS, SUFFIX, api, server

DESIGNER = SCRIPTS / f"hug-studio{SUFFIX}"


def assets():
    """Snapshot the project shell and every directly served asset."""
    directory = TESTS.parent / "static"
    files = {"/": (directory / "index.html").read_bytes()}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("Unexpected symlink in the asset directory.")
        if path.is_file() and path not in (
            directory / "index.html",
            directory / "library.html",
        ):
            files["/" + path.relative_to(directory).as_posix()] = path.read_bytes()
    if b"hug studio" not in files["/"] or not all(files.values()):
        raise ValueError("Missing editor shell or empty local asset.")
    return files


def fetch_assets(url, files):
    for path, expected in files.items():
        connection = HTTPConnection(url.hostname, url.port, timeout=5)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            if response.status != 200 or response.read(len(expected) + 1) != expected:
                raise ValueError(
                    f"Missing or changed editor asset {path}. Rebuild both wheels."
                )
        finally:
            connection.close()


def fingerprint(root):
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Unexpected symlink in generated project.")
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        if path.is_file():
            digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def generate(root, count):
    """One public function per file. Repeated names make identity observable."""
    shipping = (EXAMPLES / "shipping/file.py").read_text(encoding="utf-8")
    selected = count // 2
    for i in range(count):
        directory = root / "rates" / f"zone_{i // 100:04}"
        directory.mkdir(exist_ok=True, parents=True)
        module = directory / ("__init__.py" if i % 100 == 0 else f"rate_{i:05}.py")
        text = 'open("imported", "w").close()\n'
        if i == selected:
            text += shipping
            target = module.relative_to(root)
        else:
            text += "def quote(weight: float): return weight * 2\n"
        text += "def _internal(): pass\n"
        text += "".join(f"RATE_{n} = {i + n}\n" for n in range(text.count("\n"), 100))
        module.write_bytes(text.encode())
    return target


def launch(root, target, count, mode, files, *, hug=HUG, python=sys.executable):
    selection = NAME if mode == "function" else "."
    start = perf_counter_ns()
    with server(root, hug, "design", selection, "--no-open", python=python) as url:
        ready = perf_counter_ns()
        fetch_assets(url, files)
        if api(url, "historyinfo") != {}:
            raise ValueError("Unexpected prior history in the temporary project.")
        project = api(url, "project")
        listed = perf_counter_ns()
        targets = project["targets"]
        if project["version"] != 1 or len(targets) != (
            1 if mode == "function" else count
        ):
            raise ValueError("Incorrect project or protocol version.")
        matches = [i for i, item in enumerate(targets) if item["name"] == NAME]
        if len(matches) != 1 or any(
            item["name"] not in (NAME, "quote") for item in targets
        ):
            raise ValueError("Wrong public functions.")
        index = matches[0]
        file = Path(targets[index]["file"])
        if file != (Path(target.name) if mode == "function" else target):
            raise ValueError("Wrong shipping module.")
        opened = api(url, "open", target=index)
        available = perf_counter_ns()
        fields = [(f["name"], f["control"]) for f in opened["fields"]]
        if (
            opened["name"] != NAME
            or fields != [("weight", "number"), ("international", "checkbox")]
            or opened["overrides"]
            or "Example result" not in opened["html"]
            or "<form" in opened["html"]
        ):
            raise ValueError("Expected an inferred, inert shipping form.")
        edit_start = perf_counter_ns()
        edited = api(
            url,
            "preview",
            target=index,
            revision=opened["revision"],
            overrides={"fields": {"weight": {"label": "Weight (kg)"}}},
        )
        edited_at = perf_counter_ns()
        if "Weight (kg)" not in edited["html"] or "<form" in edited["html"]:
            raise ValueError("Draft preview did not apply the edit safely.")
    if (root / "imported").exists():
        raise ValueError("hug studio imported application code.")
    return {
        "url": ready - start,
        "project": listed - start,
        "open": available - start,
        "preview_request": edited_at - edit_start,
    }


def summarize(rows):
    percentiles = (50, 95, 99) if len(rows) >= 100 else (50,)
    result = {}
    for key in rows[0]:
        ordered = sorted(row[key] for row in rows)
        result[key] = {
            f"p{p}": ordered[math.ceil(p * len(rows) / 100) - 1] / 1_000_000
            for p in percentiles
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=100)
    parser.add_argument("--samples", type=int, default=100, help="Launches per mode")
    args = parser.parse_args()
    if min(args.files, args.samples) < 1:
        parser.error("Use a positive number of files and samples.")
    if not DESIGNER.is_file() or not HUG.is_file():
        parser.error("Install both release wheels into the driver's environment.")
    files = assets()
    library = (TESTS.parent / "static/library.html").read_bytes()
    if not library:
        raise ValueError("Missing library shell.")
    environment = {
        "library_shell_sha256": hashlib.sha256(library).hexdigest(),
        "assets": {
            path: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for path, data in files.items()
        },
        "system": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": os.cpu_count(),
        "hug": version("hug"),
        "hug_studio": version("hug-studio"),
        "sha256": {
            file.name: hashlib.sha256(file.read_bytes()).hexdigest()
            for file in (HUG, DESIGNER, Path(__file__), TESTS / "test_runtime.py")
        },
    }
    if hasattr(os, "sched_getaffinity"):
        environment["affinity"] = sorted(os.sched_getaffinity(0))
    if hasattr(os, "getloadavg"):
        environment["load_start"] = os.getloadavg()
    samples = {"function": [], "project": []}
    with tempfile.TemporaryDirectory(prefix="hug-studio benchmark ") as folder:
        root = Path(folder)
        target = generate(root, args.files)
        digest = fingerprint(root)
        # Both editors serve their document at /. Verify the other shell
        # separately so a project launch never requests a nonexistent URL.
        with server(
            root,
            HUG,
            "design",
            "--web",
            "--library",
            "calendar.isleap",
            "--no-open",
            python=sys.executable,
        ) as url:
            fetch_assets(url, {"/": library})
        for mode in samples:
            launch(root, target, args.files, mode, files)
        for index in range(args.samples):
            for mode in samples if index % 2 == 0 else reversed(samples):
                samples[mode].append(launch(root, target, args.files, mode, files))
        if fingerprint(root) != digest:
            raise ValueError("Preview changed the project.")
    if hasattr(os, "getloadavg"):
        environment["load_end"] = os.getloadavg()
    print(
        json.dumps(
            {
                "environment": environment,
                "files": args.files,
                "lines_per_file": 100,
                "tree_sha256": digest,
                "smoke": args.samples < 100,
                "milliseconds": {
                    mode: summarize(rows) for mode, rows in samples.items()
                },
                "samples_ns": samples,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
