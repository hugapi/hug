"""Time the installed Linux studio child using the core nested project fixture."""

import argparse
import hashlib
import json
import os
import platform
import runpy
import statistics
import subprocess
import sysconfig
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from time import perf_counter_ns

DRIVER = Path(__file__).resolve()
FIXTURE = DRIVER.parents[2] / "benchmarks" / DRIVER.name
CORE = runpy.run_path(str(FIXTURE))
MODULE, NAME = CORE["SHIPPING"].split(":")
BIN = Path(sysconfig.get_path("scripts"))
HUG, STUDIO = BIN / "hug", BIN / "hug-studio"


def artifact(binary, wheel):
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    with zipfile.ZipFile(wheel) as archive:
        suffix = ".data/scripts/" + binary.name
        (name,) = [key for key in archive.namelist() if key.endswith(suffix)]
        if hashlib.sha256(archive.read(name)).hexdigest() != digest:
            raise ValueError(f"Installed {binary.name} differs from supplied wheel.")
    return {
        "binary_sha256": digest,
        "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
    }


def command(root, tag, *, file=False):
    selection = ["--source", root / MODULE] if file else ["--project", root]
    return [
        STUDIO,
        "--studio-native-pipe",
        *selection,
        "--hug",
        HUG,
        "--hug-protocol",
        tag,
    ]


def inert(root):
    if (root / "imported").exists():
        raise ValueError("Discovery ran project code.")


@contextmanager
def pipe(root, argv, row):
    start = perf_counter_ns()
    with subprocess.Popen(
        argv,
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as child:
        watchdog = Timer(30, child.kill)
        watchdog.start()

        def ask(op, *, denied=False, **data):
            message = (
                json.dumps({"op": op, **data}, separators=(",", ":")).encode() + b"\n"
            )
            sent = start if op == "project" else perf_counter_ns()
            child.stdin.write(message)
            child.stdin.flush()
            line = child.stdout.readline()
            received = perf_counter_ns()
            if not line.endswith(b"\n"):
                raise ValueError(
                    f"Incomplete {op} reply or 30-second watchdog expired."
                )
            answer = json.loads(line.decode("utf-8"))
            parsed = perf_counter_ns()
            inert(root)
            if answer.get("ok") is not (not denied):
                raise ValueError(f"Unexpected {op} result.")
            if denied:
                return answer["error"]
            row[op] = {
                "wire_ns": received - sent,
                "decode_ns": parsed - received,
                "total_ns": parsed - sent,
                "bytes": len(line),
            }
            return answer["result"]

        try:
            yield ask
        finally:
            child.stdin.close()
            child.wait()
            watchdog.cancel()
        if child.returncode or child.stderr.read() or child.stdout.read():
            raise ValueError("Unexpected output or nonzero studio exit.")
        inert(root)


def catalog(data, groups):
    targets = [(item["file"], item["name"]) for item in data["targets"]]
    if groups:
        expected = [(f"tools/g{i:03}/m00.py", "add") for i in range(2)]
        if (
            len(set(targets)) != len(targets)
            or len(targets) != groups * 100 + 2
            or [t for t in targets if t[1] == "add"] != expected
            or data["recovery"]
        ):
            raise ValueError(
                "Incorrect project inventory or duplicate function identities."
            )
        selected = targets.index((MODULE, NAME))
    else:
        if targets != [("m00.py", NAME), ("m00.py", "add")]:
            raise ValueError("File scope expanded outside selected module.")
        selected = 0
    model = data["adaptive"]
    if (
        {e["target"] for e in model["entries"]} != set(range(len(targets)))
        or len(model["entries"]) != len(targets)
        or any(
            (e["file"], e["name"]) != targets[e["target"]] or not e["eligible"]
            for e in model["entries"]
        )
    ):
        raise ValueError("Unexpected overview identity or eligibility.")
    return selected


def check_open(data):
    if (
        data["name"] != NAME
        or [f["name"] for f in data["fields"]] != ["weight"]
        or "html" in data
    ):
        raise ValueError("Unexpected selected form.")


def sample(root, tag, groups, scoped, *, broken=None):
    row = {}
    with pipe(root, command(root, tag), row) as ask:
        project = ask("project")
        target = catalog(project, groups)
        check_open(ask("open", target=target))
        refreshed = ask("rescan")
        if refreshed != project | {"added": [], "updated": [], "removed": []}:
            raise ValueError("Unexpected changes on unchanged rescan.")
        if scoped:
            revision = project["adaptive"].get("scope_revision")
            cache = {"scope_revision": revision} if revision else {}
            model = ask("adaptive_scope", scope=MODULE, **cache)["adaptive"]
            if revision and ("scopes" in model or model["scope_revision"] != revision):
                raise ValueError("Expected a compact scope reply.")
            row["adaptive_scope"]["listed_scopes"] = len(model.get("scopes", ()))
            if (
                model["scope"] != MODULE
                or [e["name"] for e in model["entries"]] != [NAME, "add"]
                or model["entries"][0]["target"] != target
            ):
                raise ValueError("Incorrect nested module selection.")
        if broken:
            broken.write_bytes(b"def broken(\n")
            problem = ask("rescan", denied=True)
            if "previous list is unchanged" not in problem:
                raise ValueError("Missing incomplete scan diagnostic.")
            check_open(ask("open", target=target))
    file_row = {}
    with pipe(root, command(root, tag, file=True), file_row) as ask:
        target = catalog(ask("project"), 0)
        check_open(ask("open", target=target))
    return row | {"file_" + key: step for key, step in file_row.items()}


def trial(root, tag, groups, repeats, scoped):
    fingerprint = CORE["generate"](root, groups)
    first, *rows = [sample(root, tag, groups, scoped) for _ in range(repeats + 1)]
    for case in first:
        if any(row[case]["bytes"] != first[case]["bytes"] for row in rows):
            raise ValueError(f"Inconsistent {case} response size.")
    malformed = root / f"tools/g{groups - 1:03}/m99.py"
    original = malformed.read_bytes()
    sample(root, tag, groups, scoped, broken=malformed)
    failed = subprocess.run(
        command(root, tag),
        cwd=root,
        capture_output=True,
        input=b'{"op":"project"}\n',
        timeout=30,
        check=False,
    )
    if (
        failed.returncode != 1
        or failed.stdout
        or malformed.relative_to(root).as_posix().encode() not in failed.stderr
        or b"unexpected EOF" not in failed.stderr
    ):
        raise ValueError("Opening an incomplete project did not fail clearly.")
    inert(root)
    malformed.write_bytes(original)
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(
                path.relative_to(root).as_posix().encode()
                + b"\0"
                + path.read_bytes()
                + b"\0"
            )
    if digest.hexdigest() != fingerprint:
        raise ValueError("Fixture changed unexpectedly.")
    median_ms = {
        case: {
            k.removesuffix("_ns"): statistics.median(row[case][k] for row in rows) / 1e6
            for k in ("wire_ns", "decode_ns", "total_ns")
        }
        for case in first
    }
    return {
        "tree_sha256": fingerprint,
        "first": first,
        "samples": rows,
        "median_ms": median_ms,
        "import_marker": False,
        "broken_refresh": "rejected, selected form retained",
        "broken_start": "rejected, file launch works",
        "incomplete_index_hint": b"Cannot establish a complete index" in failed.stderr,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--smoke", action="store_true", help="Use 200 leaves only.")
    parser.add_argument(
        "--scoped", action="store_true", help="Require and time adaptive_scope."
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Choose a positive repeat count.")
    (hug,) = args.wheelhouse.glob("hug-*.whl")
    (studio,) = args.wheelhouse.glob("hug_studio-*.whl")
    report = {
        "hug": artifact(HUG, hug),
        "studio": artifact(STUDIO, studio),
        "driver_sha256": hashlib.sha256(DRIVER.read_bytes()).hexdigest(),
        "generator_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "affinity": sorted(os.sched_getaffinity(0)),
        "python": platform.python_version(),
        "kernel": platform.release(),
        "load_before": os.getloadavg(),
        "runs": {},
    }
    (tag,) = {
        subprocess.check_output([exe, "--protocol"], text=True, timeout=5).strip()
        for exe in (HUG, STUDIO)
    }
    report["protocol"] = tag
    for groups in [2] if args.smoke else [10, 100]:
        with tempfile.TemporaryDirectory() as tmp:
            report["runs"][groups * 100] = trial(
                Path(tmp).resolve(), tag, groups, args.repeats, args.scoped
            )
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
