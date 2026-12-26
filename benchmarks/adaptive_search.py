"""Explicit project search over the same nested trees as adaptive_discovery.py."""

import argparse
import json
import os
import platform
import random
import runpy
import statistics
import sysconfig
import tempfile
from pathlib import Path

discovery = runpy.run_path(str(Path(__file__).with_name("adaptive_discovery.py")))


def expected(term, broken=False):
    truncated = term == "weight"
    return {
        "version": 1,
        "truncated": truncated,
        "skipped": int(broken and not truncated),
        "matches": [
            {
                "module": f"tools.g000.m{i:02}",
                "name": f"cost000_{i:02}" if i else "shipping",
                "signature": "(weight: float)",
                "doc": "",
            }
            for i in range(100 if truncated else 1)
        ],
    }


def trial(cli, root, groups, repeats):
    tree = discovery["generate"](root, groups)
    terms = ["shipping", "weight"]
    samples = {term: [] for term in terms}
    sizes = {}
    rng = random.Random(329)
    for i in range(repeats + 1):
        if i:
            rng.shuffle(terms)
        for term in terms:
            args = ["library", "--search", term, "--root", "."]
            result, ns, size = discovery["invoke"](cli, root, args)
            if result != expected(term) or size != sizes.setdefault(term, size):
                raise ValueError(f"Unexpected result for {term}.")
            samples[term].append(ns)

    # The rare match is first. Only the full scan should notice a broken last leaf.
    (root / f"tools/g{groups - 1:03}/m99.py").write_bytes(b"def broken(\n")
    for term in terms:
        args = ["library", "--search", term, "--root", "."]
        if discovery["invoke"](cli, root, args)[0] != expected(term, broken=True):
            raise ValueError(
                f"Unexpected coverage after breaking the last leaf for {term}."
            )
    return {
        "tree_sha256": tree,
        "bytes": sizes,
        "ns": samples,
        "median_ms": {
            term: statistics.median(times[1:]) / 1e6 for term, times in samples.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Choose at least one repeat.")
    cli = Path(sysconfig.get_path("scripts")) / "hug"
    report = {
        **discovery["artifact"](cli, args.wheel),
        "affinity": sorted(os.sched_getaffinity(0)),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "load_before": os.getloadavg(),
        "runs": {},
    }
    for groups in [2] if args.smoke else [10, 100]:
        with tempfile.TemporaryDirectory() as folder:
            report["runs"][groups * 100] = trial(
                cli, Path(folder), groups, args.repeats
            )
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
