"""Independent frozen calls. Run in an isolated, trusted wheel environment."""

import argparse
import hashlib
import json
import runpy
import tempfile
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module, metadata
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
DIGEST = "52e7e0650e9e940168fdeabc3f1a9f16381cdfaac381b25d0693d62622a3ddaf"
LOCK = "123e0bc52093b6fad3f64288b302b29203ff8e0cf21c76a88af858dda7ee92d4"
audit = SimpleNamespace(**runpy.run_path(str(ROOT / "audit.py")))


def cases(target=None):
    data = (ROOT / "holdout.json").read_bytes()
    lock = (ROOT / "requirements.txt").read_bytes()
    if (
        hashlib.sha256(data).hexdigest() != DIGEST
        or hashlib.sha256(lock).hexdigest() != LOCK
    ):
        raise ValueError(
            "Review changed holdout inputs or dependencies before execution."
        )
    groups = json.loads(data)["cases"]
    if target is not None and not any(target in group for group in groups.values()):
        return {}
    for line in lock.decode().splitlines():
        package, version = line.split("==")
        if metadata.version(package) != version:
            raise ValueError(f"Expected {line}")
    return groups


def reference(name, values):
    """Only for these reviewed inputs, never an arbitrary presentation hook."""
    module, _, leaf = name.rpartition(".")
    if name == "dateutil.parser.isoparser.parse_isodate":
        owner = import_module("dateutil.parser").isoparser()
    elif module.split(".")[-1][0].isupper() and module != "PIL.ImageMode":
        parent, _, cls = module.rpartition(".")
        owner = getattr(import_module(parent), cls)
    else:
        owner = import_module(module)
    result = getattr(owner, leaf)(*values)
    if name == "PIL.ImageMode.getmode":
        return str(result)
    if name == "pandas.DataFrame.from_records":
        return result.to_dict("records")
    if name.startswith(("numpy.", "pandas.")):
        return result.tolist()
    if name.startswith(("pendulum.", "dateutil.")):
        return result.isoformat()
    if name.startswith(("more_itertools.", "toolz.", "yaml.")):
        return json.loads(json.dumps(result, default=list))
    return json.loads(json.dumps(result, default=str))


def matches(value, expected):
    return json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True)


def probe(case):
    package, name, values, expected = case
    row = {"package": package, "target": name, "inputs": values, "expected": expected}
    try:
        row["python"] = reference(name, values)
        row["python_match"] = matches(row["python"], expected)
    except Exception as exc:  # noqa: BLE001 - retain the failed control
        row.update(python_match=False, python_error=str(exc))
    with tempfile.TemporaryDirectory() as directory:
        row["static"] = form = audit.static(directory, name)
        row["discovery"] = form["inspect"] or form["library"]
        row["signature"] = bool(form["signatures"])
        row["typed_input"] = form["typed_input"]
        row["enabled"] = form["enabled"]
        row["direct"] = direct = audit.direct(directory, name, values, str(expected))
        row["invoked"] = direct["cli"]
        row["useful"] = bool(
            direct["cli"]
            and not direct["truncated"]
            and matches(direct["output"], expected)
        )
        row["generated"], row["adapt_error"] = audit.generated(directory, name)
    with tempfile.TemporaryDirectory() as directory:
        row["terminal"] = audit.terminal(directory, values, name=name)
        row["displayed"] = row["terminal"] == "displayed"
        row["transports"] = audit.transport_results(directory, name, str(expected))
        for key, result in row["transports"].items():
            row[key] = (
                result["success"]
                and not result.get("truncated")
                and matches(result["output"], expected)
            )
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    tasks = [
        (pkg, name, *pair)
        for pkg, group in cases().items()
        for name, pair in group.items()
    ]
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(probe, tasks))
    counts = {
        key: sum(row[key] is True for row in rows)
        for key in rows[0]
        if isinstance(rows[0][key], bool)
    }
    report = {
        "manifest_sha256": DIGEST,
        "lock_sha256": LOCK,
        "cli_sha256": hashlib.sha256(audit.HUG.read_bytes()).hexdigest(),
        "cases": len(rows),
        "counts": counts,
        "rows": rows,
    }
    with args.output.open("x") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
    print(counts)


if __name__ == "__main__":
    main()
