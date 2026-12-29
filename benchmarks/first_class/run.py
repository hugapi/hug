"""Compare the pinned suites in disposable installations. See README.md."""

import argparse
import ast
import hashlib
import http.client
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns

import psutil
from adapters import ROOT, fixture
from cases import CASES, check, double
from changes import add_author
from load import LEVELS, MODES, measure_load
from migration import PROBES
from report import write

STACKS = ("native", "reference")
PROBE_ERRORS = (
    AssertionError,
    OSError,
    EOFError,
    RuntimeError,
    ValueError,
    KeyError,
    subprocess.SubprocessError,
    http.client.HTTPException,
    psutil.Error,
)
INVENTORY = """
import json, platform
from importlib.metadata import distributions
packages = {}
for dist in distributions():
    files = (dist.locate_file(path) for path in dist.files or ())
    size = sum(path.stat().st_size for path in files if path.is_file() and path.suffix != ".pyc")
    packages[dist.name.lower().replace("_", "-")] = dict(version=dist.version, bytes=size)
print(json.dumps(dict(python=platform.python_version(), packages=packages)))
"""


def install(stack, directory, wheel):
    pins = dict(
        line.split("==")
        for line in (ROOT / "requirements.txt").read_text().splitlines()
    )
    if stack == "native":
        pins = {"hug": "3.0.0a2", "idna": pins["idna"]}
        packages = [str(wheel), f"idna=={pins['idna']}"]
    else:
        tests = ROOT / "requirements-test.txt"
        pins.update(line.split("==") for line in tests.read_text().splitlines())
        packages = ["-r", str(ROOT / "requirements.txt"), "-r", str(tests)]
    if stack == "fast":
        fast = ROOT / "requirements-fast.txt"
        pins.update(line.split("==") for line in fast.read_text().splitlines())
        packages.extend(["-r", str(fast)])
    python = directory / "bin/python"
    subprocess.run(["uv", "venv", "--python", sys.executable, directory], check=True)
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            python,
            "--only-binary",
            ":all:",
            *packages,
        ],
        check=True,
    )
    subprocess.run(["uv", "pip", "check", "--python", python], check=True)
    inventory = json.loads(subprocess.check_output([python, "-I", "-c", INVENTORY]))
    actual = {name: data["version"] for name, data in inventory["packages"].items()}
    check(actual == pins, f"unexpected {stack} installation: {actual}")
    check(inventory["python"] == platform.python_version(), "different Python")
    inventory["testing_only"] = (
        []
        if stack == "native"
        else [line.split("==")[0] for line in tests.read_text().splitlines()]
    )
    return inventory


def install_command(stack, venv):
    # Build a real console script. Keep application packaging out of runtime bytes.
    with fixture(stack, "users", venv) as app:
        (app.cwd / "inventory_users.py").write_text(app.source)
        target = "app.main" if app.native else "app"
        (app.cwd / "pyproject.toml").write_text(f"""
[build-system]
requires = ["setuptools==84.2.1"]
build-backend = "setuptools.build_meta"

[project]
name = "inventory-users"
version = "1.0"

[project.scripts]
inventory = "inventory_users:{target}"

[tool.setuptools]
py-modules = ["inventory_users"]
""")
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--python",
                app.bin / "python",
                "--no-deps",
                app.cwd,
            ],
            check=True,
        )
    with fixture(stack, "users", venv) as app:
        app.cli("users", "list", "--help", help_terms=["--role", "-r"], installed=True)
        app.cli("users", "list", "--unknown", error="unknown", installed=True)
        app.cli("users", "list", "-r", "reader", expected=["moon"], installed=True)
    return f"inventory_users:{target} · help, unknown option and filtered JSON passed"


def size(source):
    tree = ast.parse(source)
    return {
        "lines": sum(bool(line.strip()) for line in source.splitlines()),
        "bytes": len(source.encode()),
        "decorators": sum(
            isinstance(decorator, ast.Call)
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            for decorator in node.decorator_list
        ),
    }


def follow_up(app):
    before, after = ("le=10", "le=12") if app.native else ("LIMIT = 10", "LIMIT = 12")
    check(app.source.count(before) == 1, "bound declaration changed")
    changed = app.source.replace(before, after)
    (app.cwd / "app.py").write_text(changed)
    double(app, limit=12)
    return {
        "lines_replaced": sum(
            a != b
            for a, b in zip(app.source.splitlines(), changed.splitlines(), strict=True)
        ),
        "before": before,
        "after": after,
    }


def documentation(app):
    if app.native:
        result = app.run(
            [app.bin / "hug", "inspect", "--runtime", "app.py", "--openapi"]
        )
        check(result.returncode == 0, result.stderr)
        schema = json.loads(result.stdout)
    else:
        with app.serve() as api:
            _, data = api.request("/openapi.json")
            schema = json.loads(data)
    operation = schema["paths"]["/hello"]["get"]
    check(
        any(
            p["name"] == "name" and p["in"] == "query" and p["required"]
            for p in operation["parameters"]
        ),
        "required name missing",
    )
    return {
        "openapi": schema["openapi"],
        "required_query": "name",
        "responses": sorted(operation["responses"]),
    }


def evaluate(stack, case, venv):
    with fixture(stack, case.__name__, venv) as app:
        record = {**size(app.source), "observations": app.observations}
        try:
            case(app)
            record["outcome"] = "pass"
        except PROBE_ERRORS as exc:
            record.update(outcome="failed", error=diagnostic(exc, app))
        return record


def client(app):
    imports = (
        "from hug import TestClient"
        if app.native
        else "from fastapi.testclient import TestClient"
    )
    raw = app.python(
        "-c",
        imports
        + """
from app import app
import json
with TestClient(app) as client:
    before = client.get("/shelves/1/items/7")
    result = client.post("/shelves/1/items", json={"item": 7, "title": "seed"})
    print(json.dumps([before.status_code, result.status_code, result.headers["location"], result.json()]))
""",
    )
    check(json.loads(raw) == [404, 201, "/shelves/1/items/7", "seed"], raw)
    return "TestClient · missing item, create, Location and JSON passed"


def runner(app):
    imports = (
        "from hug import CliRunner"
        if app.native
        else "from typer.testing import CliRunner"
    )
    invoke = (
        "CliRunner(app).invoke"
        if app.native
        else "lambda args: CliRunner().invoke(app, args)"
    )
    raw = app.python(
        "-c",
        imports
        + f"""
from app import app
import json
run = {invoke}
bad = run(["users", "list", "--unknown"])
good = run(["users", "list", "-r", "reader"])
print(json.dumps([bad.exit_code != 0, good.exit_code, json.loads(good.stdout)]))
""",
    )
    check(json.loads(raw) == [True, 0, ["moon"]], raw)
    return "CliRunner · bad option and filtered JSON passed"


def diagnostic(exc, app):
    detail = (
        str(exc)
        .replace(str(app.cwd), "<fixture>")
        .replace(str(app.bin.parent), "<venv>")
    )
    return f"{type(exc).__name__}: {detail[:800]}"


def elapsed(start):
    return (perf_counter_ns() - start) / 1e6


def measure(stack, venv, requests):
    with fixture(stack, "shipping", venv) as app:
        start = perf_counter_ns()
        app.cli("--help", help_terms=["weight", "--rate"])
        help_ms = elapsed(start)
        start = perf_counter_ns()
        app.cli("3", expected=3.75)
        quote_ms = elapsed(start)
    with fixture(stack, "users", venv) as app:
        start = perf_counter_ns()
        app.cli("users", "list", "-r", "reader", expected=["moon"], installed=True)
        installed_ms = elapsed(start)
    with fixture(stack, "hello", venv) as app:
        start = perf_counter_ns()
        with app.serve() as api:
            ready_ms = elapsed(start)
            api.get("/hello?name=Sun", "Hello, Sun!")
            first_ms = elapsed(start)
            connection = api.connection.sock
            check(connection is not None, "keep-alive not available")
            latencies = []
            start = perf_counter_ns()
            for _ in range(requests):
                tick = perf_counter_ns()
                api.get("/hello?name=Sun", "Hello, Sun!")
                latencies.append(elapsed(tick))
                check(api.connection.sock is connection, "connection changed")
            rate = requests * 1000 / elapsed(start)
            server = psutil.Process(api.pid)
            processes = [server, *server.children(recursive=True)]
            rss = sum(p.memory_info().rss for p in processes)
    return {
        "help_ms": help_ms,
        "installed_ms": installed_ms,
        "quote_ms": quote_ms,
        "ready_ms": ready_ms,
        "first_ms": first_ms,
        "latency_ms": latencies,
        "requests_per_second": rate,
        "rss_bytes": rss,
        "processes": len(processes),
    }


def compare(args, directory):
    venvs = {stack: directory / stack for stack in STACKS}
    with args.wheel.open("rb") as archive:
        wheel_digest = hashlib.file_digest(archive, "sha256").hexdigest()
    result = {
        "utc": datetime.now(UTC).isoformat(),
        "revision": args.revision,
        "wheel_sha256": wheel_digest,
        "suite_sha256": {
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(ROOT.rglob("*"))
            if path.suffix in (".py", ".txt", ".md")
        },
        "host": {
            "os": platform.system(),
            "kernel": platform.release(),
            "arch": platform.machine(),
            "logical_cpus": os.cpu_count(),
            "memory_bytes": psutil.virtual_memory().total,
            "cpu": next(
                (
                    s.split(":", 1)[1].strip()
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                platform.processor(),
            ),
            "psutil": psutil.__version__,
            "uv": subprocess.check_output(["uv", "--version"], text=True).strip(),
        },
        "launches": args.launches,
        "requests": args.requests,
        "install": {},
        "cases": {},
        "docs": {},
        "client": {},
        "runner": {},
        "change": {},
        "migration": {label: {} for label in PROBES},
        "resource_change": {},
        "installed_cli": {},
        "load_seconds": args.load_seconds,
        "load_rounds": args.load_rounds,
        "load": {str(n): [] for n in LEVELS},
        "samples": [],
        "failures": [],
    }
    for stack, venv in venvs.items():
        result["install"][stack] = install(stack, venv, args.wheel.resolve())
        for case in CASES:
            record = evaluate(stack, case, venv)
            result["cases"].setdefault(case.__name__, {})[stack] = record
            print(
                stack,
                case.__name__,
                record["outcome"],
                record.get("error", ""),
                flush=True,
            )
            if record["outcome"] != "pass":
                result["failures"].append(f"{stack} {case.__name__}")
        for key, name, probe in (
            ("docs", "hello", documentation),
            ("client", "crud", client),
            ("runner", "users", runner),
            ("change", "double", follow_up),
            ("resource_change", "crud", add_author),
        ):
            with fixture(stack, name, venv) as app:
                try:
                    result[key][stack] = probe(app)
                except PROBE_ERRORS as exc:
                    result[key][stack] = {"error": diagnostic(exc, app)}
                    result["failures"].append(f"{stack} {key}")

        for label, probe in PROBES.items():
            with fixture(stack, "users", venv) as app:
                try:
                    probe(app)
                    result["migration"][label][stack] = "pass"
                except PROBE_ERRORS as exc:
                    result["migration"][label][stack] = diagnostic(exc, app)
                    if stack == "reference":
                        result["failures"].append(f"reference migration: {label}")
        try:
            result["installed_cli"][stack] = install_command(stack, venv)
        except PROBE_ERRORS as exc:
            result["installed_cli"][stack] = str(exc).replace(
                str(directory), "<scratch>"
            )[:800]
            result["failures"].append(f"{stack} installed_cli")

    if args.fast:
        venvs["fast"] = directory / "fast"
        result["install"]["fast"] = install("fast", venvs["fast"], args.wheel.resolve())

    if all(
        result["cases"][name][stack]["outcome"] == "pass"
        for name in ("hello", "shipping", "users")
        for stack in STACKS
    ) and all(v.endswith("passed") for v in result["installed_cli"].values()):
        for i in range(args.launches):
            if i % 10 == 0:
                print(f"Launch pair {i + 1}/{args.launches}", flush=True)
            order = STACKS if i % 2 == 0 else STACKS[::-1]
            try:
                pair = {
                    stack: measure(stack, venvs[stack], args.requests)
                    for stack in order
                }
            except PROBE_ERRORS as exc:
                result["failures"].append(
                    f"measurement {i + 1}: {type(exc).__name__}: {str(exc).replace(str(directory), '<scratch>')[:800]}"
                )
                break
            result["samples"].append(pair)
        modes = MODES if args.fast else STACKS
        for i in range(args.load_rounds):
            for n in LEVELS:
                print(
                    f"Load round {i + 1}/{args.load_rounds} · {n} connections",
                    flush=True,
                )
                samples = {}
                offset = i % len(modes)
                for mode in modes[offset:] + modes[:offset]:
                    try:
                        sample = measure_load(mode, venvs[mode], n, args.load_seconds)
                        samples[mode] = sample
                        check(
                            sample["requests_per_second"] > 0, "no successful greetings"
                        )
                        if n < 64:
                            check(
                                not any(s["503"] for s in sample["latency_ms"]),
                                "unexpected 503",
                            )
                    except PROBE_ERRORS as exc:
                        detail = str(exc).replace(str(directory), "<scratch>")[:800]
                        result["failures"].append(
                            f"{mode} load {n} round {i + 1}: {type(exc).__name__}: {detail}"
                        )
                result["load"][str(n)].append(samples)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument(
        "--revision", required=True, help="source commit used for this wheel"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--launches", type=int, default=100)
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--load-seconds", type=int, default=2)
    parser.add_argument("--load-rounds", type=int, default=6)
    parser.add_argument(
        "--fast", action="store_true", help="also run uvloop + httptools"
    )
    args = parser.parse_args()
    if (
        not re.fullmatch("[0-9a-f]{8,40}", args.revision)
        or min(args.requests, args.launches, args.load_seconds, args.load_rounds) < 1
    ):
        parser.error("require a Git SHA and positive sample sizes")
    if not args.wheel.is_file() or args.wheel.suffix != ".whl":
        parser.error("supply a local Hug wheel")
    args.output.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=args.output.resolve()) as scratch:
        result = compare(args, Path(scratch))
    write(result, args.output)
    if result["failures"]:
        raise SystemExit(", ".join(result["failures"]))


if __name__ == "__main__":
    main()
