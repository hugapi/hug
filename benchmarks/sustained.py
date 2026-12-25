"""Sample Linux worker and supervisor memory under sustained local saturation."""

import argparse
import gzip
import json
import os
import runpy
import signal
import socket
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMAND = ["profile", "app.py", "--export", "counts.jsonl"]


def children(pid):
    result = []
    for task in Path(f"/proc/{pid}/task").iterdir():
        try:
            result.extend(map(int, (task / "children").read_text().split()))
        except FileNotFoundError:
            continue
    return sorted(result)


def trial(root, retention, args, keep):
    load = retention["LOAD"]
    (root / "app.py").write_bytes(retention["APP"].encode())
    if keep:
        (root / "keep").touch()
    (root / "public").mkdir()
    (root / "public/site.css").write_bytes(load["CSS"])
    start = time.monotonic_ns()
    with socket.socket() as listener, ThreadPoolExecutor(args.clients) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        (root / "port").write_text(str(listener.getsockname()[1]))
        command = [load["PROFILE"]["HUG"], *COMMAND] if not args.dev else None
        with load["SUPERVISOR"](
            root,
            command=command,
            shutdown=signal.SIGTERM if args.dev else signal.SIGINT,
        ) as (
            child,
            port,
        ):
            worker = load["audit"](port)["worker"]

            def sample():
                return {
                    "time_ns": time.monotonic_ns() - start,
                    "worker": retention["snapshot"](worker),
                    "supervisor": retention["snapshot"](child.pid)
                    if child.pid != worker
                    else None,
                    "children": children(child.pid),
                    "grandchildren": children(worker) if child.pid != worker else [],
                }

            warmup = load["phase"](pool, port, worker, args, 2)
            if warmup["errors"]:
                raise RuntimeError("Bad warmup")
            retention["check_audit"](port, worker, 0, keep)
            warm = sample()
            rounds = []
            for number in range(1, args.rounds + 1):
                result = retention["cycle"](
                    pool,
                    port,
                    worker,
                    listener,
                    args,
                    number,
                    keep,
                    duration=args.seconds,
                    sample=sample,
                )
                rounds.append(result)
                print(
                    "growing" if keep else "bounded",
                    number,
                    result["idle"]["worker"]["rss_kib"],
                    flush=True,
                )
            quiet = []
            for _ in range(args.tail):
                time.sleep(1)
                quiet.append(sample())
            final = retention["check_audit"](
                port, worker, args.rounds, keep, after_quiet=True
            )
    exported = (
        []
        if args.dev
        else [
            json.loads(line)
            for line in (root / "counts.jsonl").read_text().splitlines()
        ]
    )
    if child.returncode or Path(f"/proc/{worker}").exists():
        raise RuntimeError(f"Process did not exit cleanly: {child.returncode}")
    if b"export " in (root / "err").read_bytes():
        raise RuntimeError("Export reported an error")
    return {
        "mode": "growing" if keep else "bounded",
        "worker_pid": worker,
        "launcher_pid": child.pid,
        "warm": warm,
        "warmup": warmup["routes"],
        "rounds": rounds,
        "quiet": quiet,
        "after_quiet": final,
        "export": exported,
        "elapsed_ns": time.monotonic_ns() - start,
        "worker_exited": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument(
        "--dev", action="store_true", help="Run a shorter unprofiled supervisor control"
    )
    args = parser.parse_args()
    if sys.platform != "linux" or not sys.flags.isolated or args.output.exists():
        parser.error("Use Linux, python -I, and a fresh output path")
    args.rounds, args.seconds, args.tail = (1, 2, 2) if args.smoke else (6, 60, 30)
    if args.dev and not args.smoke:
        args.rounds, args.seconds, args.tail = 3, 20, 15
    args.rate, args.disconnect, args.idle, args.clients = 150, 0, 2, 32
    retention = runpy.run_path(str(HERE / "retention.py"))
    profile = retention["LOAD"]["PROFILE"]
    hashes = retention["fingerprints"]()
    env = profile["environment"]()
    env.update(
        commands={"dev": ["hug", "dev", "app.py"]}
        if args.dev
        else {"export": ["hug", *COMMAND]},
        loadavg=os.getloadavg(),
    )
    runs = []
    for keep in (False, True):
        with tempfile.TemporaryDirectory() as directory:
            runs.append(trial(Path(directory), retention, args, keep))
    if hashes != retention["fingerprints"]():
        raise RuntimeError("Build or helper changed")
    hashes["helpers"]["retention.py"] = hashes["driver"]
    hashes["driver"] = profile["digest"](__file__)
    output = vars(args).pop("output")
    with output.open("xb") as destination:
        destination.write(
            gzip.compress(
                json.dumps(
                    {
                        "environment": env,
                        "sha256": hashes,
                        "options": vars(args),
                        "trials": runs,
                    },
                    separators=(",", ":"),
                ).encode(),
                mtime=0,
            )
        )
    if any(cycle["errors"] for run in runs for cycle in run["rounds"]):
        raise SystemExit("Unexpected scheduled outcomes. See saved report.")


if __name__ == "__main__":
    main()
