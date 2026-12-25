"""Read Linux proportional memory for one running retention.py trial."""

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve()
PROC = Path("/proc")


def identity(proc):
    """PPID and birth ticks distinguish a new process that reuses a PID."""
    if proc.stat().st_uid != os.getuid():
        raise ValueError("Expected a process owned by this user.")
    fields = (proc / "stat").read_text().rpartition(") ")[2].split()
    return int(fields[1]), int(fields[19])


def driver(root):
    token = identity(root)
    command = (root / "cmdline").read_bytes().split(b"\0")
    if (
        len(command) < 3
        or command[1] != b"-IB"
        or not (root / "exe").samefile(sys.executable)
        or not (root / "cwd" / os.fsdecode(command[2])).samefile(
            HERE.with_name("retention.py")
        )
        or identity(root) != token
    ):
        raise ValueError("Expected this checkout's python -IB retention.py driver.")
    return token


def memory(proc):
    values = {}
    for line in (proc / "smaps_rollup").read_text().splitlines():
        key, _, rest = line.partition(":")
        if key in {
            "Pss",
            "Pss_Anon",
            "Pss_File",
            "Private_Clean",
            "Private_Dirty",
            "Rss",
        }:
            values[key] = int(rest.split()[0])
    return {
        "processes": 1,
        "pss_kib": values["Pss"],
        "anonymous_kib": values["Pss_Anon"],
        "file_kib": values["Pss_File"],
        "private_kib": values["Private_Clean"] + values["Private_Dirty"],
        "rss_kib": values["Rss"],
    }


def sample(root, token):
    if driver(root) != token:
        raise ValueError("The trial was replaced.")
    age = float((PROC / "uptime").read_text().split()[0]) - token[1] / os.sysconf(
        "SC_CLK_TCK"
    )
    editor, browser = Counter(), Counter()
    seen = set()
    pending = [(root, token[0])]
    skipped = 0
    while pending:
        proc, parent = pending.pop()
        if proc in seen:
            continue
        seen.add(proc)
        try:
            start = identity(proc)
            if start[0] != parent:
                skipped += 1
                continue
            name = (proc / "exe").resolve(strict=True).name
            target = None
            if name == "hug-designer":
                target = editor
            elif name in {"chrome-headless-shell", "headless_shell", "chrome"}:
                target = browser
            counters = memory(proc) if target is not None else {}
            children = set()
            for thread in (proc / "task").iterdir():
                try:
                    children.update((thread / "children").read_text().split())
                except FileNotFoundError:
                    continue
            if identity(proc) != start:
                skipped += 1
                continue
            if target is not None:
                target.update(counters)
            pending.extend((PROC / child, int(proc.name)) for child in children)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            skipped += 1
    if driver(root) != token:
        raise ValueError("The trial was replaced during sampling.")
    return {
        "driver_seconds": round(age, 2),
        "editor": editor,
        "chromium": browser,
        "skipped": skipped,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int, help="PID of this trial's Python driver")
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument(
        "--interval", type=int, default=60, help="Seconds between samples"
    )
    args = parser.parse_args()
    if min(vars(args).values()) <= 0:
        parser.error("Use positive counts and a positive process ID.")
    root = PROC / str(args.pid)
    try:
        token = driver(root)
        header = {
            "sha256": hashlib.sha256(HERE.read_bytes()).hexdigest(),
            "samples": args.samples,
            "interval": args.interval,
        }
        print(json.dumps(header), flush=True)
        start = time.monotonic()
        for i in range(args.samples):
            time.sleep(max(0, start + i * args.interval - time.monotonic()))
            print(json.dumps(sample(root, token)), flush=True)
        print(json.dumps({"complete": True}), flush=True)
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(
            f"Could not verify or sample the retention trial ({type(error).__name__})."
        ) from None


if __name__ == "__main__":
    main()
