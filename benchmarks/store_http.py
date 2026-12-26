"""Compare two installed Hug builds on the same protected, populated HTML board."""

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fingerprint(pages):
    """Only normalize matching style/script nonces. Capture already masks CSRF."""
    normalized = []
    for path, fragment, body, cookie, policy in pages:
        if not fragment:
            match = re.search(r'<style nonce="([a-f0-9]{64})">', body)
            if not match or not policy:
                raise ValueError("Missing nonce or policy")
            nonce = match[1]
            if (
                body.count(nonce) != 2
                or f'<script nonce="{nonce}">' not in body
                or policy.count(f"'nonce-{nonce}'") != 2
            ):
                raise ValueError("Mismatched nonce")
            body = body.replace(nonce, "0" * 64)
            policy = policy.replace(nonce, "0" * 64)
        normalized.append((path, fragment, body, cookie, policy))
    return hashlib.sha256(json.dumps(normalized).encode()).hexdigest()


async def worker(folder, preflight, seconds):
    import aiohttp
    import psutil

    import hug.store

    os.environ["HUG_PYTHON"] = sys.executable
    html = runpy.run_path(str(HERE / "board_html.py"))
    board = html["BOARD"]
    capture = runpy.run_path(str(HERE / "html_replay.py"))["capture"]
    login = runpy.run_path(str(HERE / "html_writes.py"))["login"]
    digest = runpy.run_path(str(HERE / "profile.py"))["digest"]
    args = argparse.Namespace(
        browser=False, connections=4, measure="full", server_cpus=[5, 21]
    )
    result = {
        "python": sys.version.split()[0],
        "aiohttp": aiohttp.__version__,
        "psutil": psutil.__version__,
        "store": digest(hug.store.__file__),
        "launcher": digest(html["BINARY"]),
    }
    if preflight:
        result["access"] = await html["preflight"]("hug", folder / "check", args)
    root = folder / "trial"
    tokens = html["stage"](root, "hug")[:2]
    html["members"](root, tokens)
    db = root / "board.sqlite3"
    result["database"] = digest(db)
    async with board["server"]("hug", root, args, html["BINARY"], html=True) as (
        client,
        origin,
        process,
    ):
        paths = await html["walk"](client, origin, tokens[0])
        pages = await capture(client, origin, tokens[0], paths)
        result["html"] = fingerprint(pages)
        jars = []
        for slot in range(args.connections):
            headers, form = await login(client, origin, tokens[slot % 2])
            jars.append((headers, form["_hug_csrf"].encode()))
        for phase, duration in (("warm", 1), ("fixed", seconds)):
            report = await html["read_phase"](
                client, origin, process, args, paths, jars, duration, 50
            )
            html["require"](report["all_verified"], "Failed scheduled board read")
            result[phase] = report
    html["require"](digest(db) == result["database"], "Database changed")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--preflight", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("paths", nargs="*", type=Path, metavar="PATH")
    args = parser.parse_args()
    if os.sched_getaffinity(0) != {4, 20}:
        parser.error("Pin client to cores 4,20. Server uses 5,21.")
    if args.worker:
        with tempfile.TemporaryDirectory() as tmp:
            print(
                json.dumps(
                    asyncio.run(
                        worker(Path(tmp), args.preflight, 1 if args.smoke else 5)
                    )
                )
            )
        return
    if len(args.paths) != 3:
        parser.error("Supply before and after venv directories and report.json.gz")
    before, after, output = args.paths
    rows = []
    for pair in range(1 if args.smoke else 6):
        for label, env in (("before", before), ("after", after))[:: (-1) ** pair]:
            command = [env.absolute() / "bin/python", "-IB", __file__, "--worker"]
            if args.smoke:
                command.append("--smoke")
            if pair == 0:
                command.append("--preflight")
            row = json.loads(subprocess.check_output(command, timeout=60))
            if rows and any(
                row[k] != rows[0][k]
                for k in ("html", "database", "python", "aiohttp", "psutil")
            ):
                raise RuntimeError("Mismatched board contents or client settings")
            rows.append({"pair": pair + 1, "label": label, **row})
            print(pair + 1, label, row["fixed"]["body_total"], flush=True)
    output.write_bytes(
        gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0)
    )


if __name__ == "__main__":
    main()
