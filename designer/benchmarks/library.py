"""Benchmark the installed library browser's loopback service, without execution.

Run with --modules 1000 --functions 1000 --samples 100 for a full series.
One discarded launch warms filesystem caches. Each row starts a fresh web
editor and measures URL publication, the selected alias and two levels of
navigation. HTTP includes a fresh local connection, response transfer and
UTF-8 decoding. JSON parsing is timed separately. Payload bytes exclude HTTP
headers. Warm phases repeat a review in that editor. The driver checks
lazy responses, without tracing disk reads. It never loads browser assets,
renders a DOM, redeems an approval, saves, imports or runs the package.
"""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter_ns

DRIVER = Path(__file__).resolve()
sys.path.insert(0, str(DRIVER.parent))
from startup import DESIGNER, HUG, TESTS, api, fingerprint, server, summarize
from test_runtime import protocol_args, request

PACKAGE = "parcel_tariffs"
ALIAS = "calculate_shipping"
TARGET = f"{PACKAGE}.{ALIAS}"
ORIGIN = f"{PACKAGE}.rates.quote"
BRANCH = f"{PACKAGE}.zones"
PROBE = """from pathlib import Path as _Path
_Path(__file__).with_name("imported").touch()
_private = "private-canary"

"""
BODY = """    _Path(__file__).with_name("called").touch()
    raise AssertionError("A static review called the library")

"""


def generate(root, modules, functions):
    package = root / PACKAGE
    zones = package / "zones"
    zones.mkdir(parents=True)
    (package / "__init__.py").write_bytes(
        (PROBE + f"from .rates import quote as {ALIAS}\n").encode()
    )
    (package / "rates.py").write_bytes(
        (
            PROBE
            + '''def quote(weight, international=False):
    """Price a parcel in credits.

    Args:
        weight (float): Weight in kilograms.
        international (bool): Cross a border.
    """
'''
            + BODY
        ).encode()
    )
    (zones / "__init__.py").write_bytes(PROBE.encode())
    # The first child is intentionally incomplete. The last has the full
    # catalog. Each intermediate module is an independent, valid function.
    for i in range(modules):
        if i == 0:
            content = "def unfinished(  # broken-canary\n"
        elif i == modules - 1:
            content = "".join(
                f"def rate_{n:05}(weight: float, *, priority: bool = False):\n" + BODY
                for n in range(functions)
            )
        else:
            content = "def estimate(weight: float):\n" + BODY
        (zones / f"zone_{i:05}.py").write_bytes((PROBE + content).encode())


def trial(root, modules, functions):
    row, sizes = {}, {}
    names = [f"{BRANCH}.zone_{i:05}" for i in range(modules)]
    rates = [f"rate_{i:05}" for i in range(functions)]
    start = perf_counter_ns()
    with server(
        root,
        HUG,
        "design",
        "--web",
        "--library",
        TARGET,
        "--no-open",
        python=sys.executable,
    ) as url:
        row["launch_to_url"] = perf_counter_ns() - start
        if not url.fragment:
            raise ValueError("Missing private editor session.")
        headers = {
            "Content-Type": "application/json",
            "X-GuiBuilder": url.fragment,
            "Origin": f"http://{url.netloc}",
        }

        def measure(stage, op="library", **payload):
            body = json.dumps({"op": op, **payload})
            sent = perf_counter_ns()
            raw, _ = request(url, "/api", body, headers, timeout=15)
            received = perf_counter_ns()
            data = json.loads(raw)
            parsed = perf_counter_ns()
            if stage == "root":
                row["launch_to_catalog"] = parsed - start
            row[stage + "_http"] = received - sent
            row[stage + "_json"] = parsed - received
            sizes[stage] = len(raw.encode())
            if "private-canary" in raw or "broken-canary" in raw:
                raise ValueError("A library response disclosed unrelated source.")
            return data

        top = measure("root")
        [alias] = top["callables"]
        if (
            top["module"] != PACKAGE
            or top["selected"] != ALIAS
            or top["warnings"]
            or alias["origin"] != ORIGIN
            or alias["target"] != TARGET
            or alias["evidence"] != "reexport"
            or not any(
                h["name"] == "weight" and h["annotation"] == "float"
                for h in alias["suggestions"]
            )
            or [m["name"] for m in top["modules"]] != [PACKAGE + ".rates", BRANCH]
        ):
            raise ValueError("Incorrect root, re-export, origin or type suggestion.")
        listing = measure("branch", module=BRANCH)
        if (
            listing["parent"] != PACKAGE
            or listing["warnings"]
            or listing["callables"]
            or [m["name"] for m in listing["modules"]] != names
        ):
            raise ValueError("Expected exactly the immediate children.")
        leaf = measure("leaf", module=names[-1])
        if (
            leaf["parent"] != BRANCH
            or leaf["modules"]
            or leaf["warnings"]
            or [c["name"] for c in leaf["callables"]] != rates
            or any(
                [f["name"] for f in c["fields"]] != ["weight", "priority"]
                for c in leaf["callables"]
            )
        ):
            raise ValueError("Missing, unordered or partial child definitions.")
        back = measure("return", module=PACKAGE)
        if back != top | {"selected": None}:
            raise ValueError("The public catalog changed during navigation.")

        def review(stage, catalog, call, types):
            # First review primes this operation. A second must get a new
            # approval without running anything. Never log either approval.
            draft = {
                "module": catalog["module"],
                "revision": catalog["revision"],
                "name": call["name"],
                "types": types,
            }
            first = api(url, "libraryreview", surface="web", **draft)
            warm = measure(stage, "libraryreview", surface="web", **draft)
            if (
                first["approval"] == warm["approval"]
                or warm["target"] != call["target"]
                or warm["origin"] != call["origin"]
                or warm["types"] != types
                or warm["source"] != "project"
                or "import" not in warm["review"].lower()
            ):
                raise ValueError("Wrong function, types or launch review.")
            return draft

        review("warm_leaf_review", leaf, leaf["callables"][-1], {})
        draft = review(
            "warm_alias_review",
            top,
            alias,
            {"weight": "float", "international": "bool"},
        )
        form = draft | {
            "action": "estimate",
            "binding": "calculator",
            "mode": "review",
            "destination": {
                "kind": "new",
                "path": "app.py",
                "page": "home",
                "title": "Shipping desk",
                "route": "/",
            },
        }
        first = api(url, "libraryform", **form)
        proposal = measure("warm_page_review", "libraryform", **form)
        if (
            proposal != first
            or proposal["guarded"]
            or proposal["layout"]["route"] != "/"
            or f"from {PACKAGE} import {ALIAS}" not in proposal["diff"]
            or "hug.library.bind(" not in proposal["diff"]
            or "Shipping desk" not in proposal["html"]
            or "<form" in proposal["html"]
        ):
            raise ValueError("Unexpected or active page proposal.")
        # Check refusal and the unfinished sibling outside the timed phases.
        api(
            url,
            "libraryreview",
            surface="web",
            status=409,
            **(draft | {"revision": "stale"}),
        )
        broken = api(url, "library", module=names[0])
        if (
            not broken["warnings"]
            or broken["callables"]
            or "broken-canary" in json.dumps(broken)
            or api(url, "runstatus") != {"running": False}
        ):
            raise ValueError("Unsafe diagnostic or unexpected library execution.")
    return row, sizes


def installed_version(package):
    # Development overlays can have the exact pair of executables without
    # distribution metadata. Always record the binary hashes separately.
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modules",
        type=int,
        default=1000,
        help="Sibling modules, including the broken and dense children",
    )
    parser.add_argument(
        "--functions",
        type=int,
        default=1000,
        help="Public functions in the final child",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=1,
        help="Fresh editor launches after one discarded warmup",
    )
    args = parser.parse_args()
    if (
        not 2 <= args.modules <= 32767
        or not 1 <= args.functions <= 4096
        or args.samples < 1
    ):
        parser.error("Use 2–32767 modules, 1–4096 functions and positive samples.")
    if not DESIGNER.is_file() or not HUG.is_file():
        parser.error(
            "Install matching hug and hug-studio wheels beside this interpreter."
        )
    env = {
        "system": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": os.cpu_count(),
        "hug": installed_version("hug"),
        "hug_studio": installed_version("hug-studio"),
        "protocol": protocol_args()[1],
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                DRIVER,
                DRIVER.with_name("startup.py"),
                TESTS / "test_runtime.py",
                HUG,
                DESIGNER,
            )
        },
    }
    if hasattr(os, "sched_getaffinity"):
        env["affinity"] = sorted(os.sched_getaffinity(0))
    with tempfile.TemporaryDirectory(prefix="hug studio library ") as folder:
        root = Path(folder)
        generate(root, args.modules, args.functions)
        digest = fingerprint(root)
        _, sizes = trial(root, args.modules, args.functions)
        if hasattr(os, "getloadavg"):
            env["load_start"] = os.getloadavg()
        samples = []
        for _ in range(args.samples):
            row, payloads = trial(root, args.modules, args.functions)
            if payloads != sizes:
                raise ValueError("Changed response size between trials.")
            samples.append(row)
        if hasattr(os, "getloadavg"):
            env["load_end"] = os.getloadavg()
        if fingerprint(root) != digest:
            raise ValueError("Unexpected import, invocation or project change.")
    print(
        json.dumps(
            {
                "environment": env,
                "workload": vars(args),
                "smoke": args.samples < 100,
                "tree_sha256": digest,
                "response_bytes": sizes,
                "milliseconds": summarize(samples),
                "samples_ns": samples,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
