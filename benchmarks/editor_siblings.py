"""Time propagation of a single unsaved edit to every open board that imports it."""

import argparse
import hashlib
import json
import os
import platform
import runpy
import tempfile
from pathlib import Path
from time import perf_counter_ns

HELPER = Path(__file__).with_name("editor.py")
EDITOR = runpy.run_path(str(HELPER))
require = EDITOR["require"]
memory = EDITOR["memory"]
GUARD = EDITOR["GUARD"]
CANARY = EDITOR["CANARY"]
SIGNATURE = f'def post(email: str, text: str, _token="{CANARY}"): pass\n'
ACTIONS = {
    "stale": (GUARD + SIGNATURE.replace("text:", "message:")).encode(),
    "broken": (GUARD + "def post(").encode(),
    "ready": (GUARD + SIGNATURE).encode(),
}
CALL = '    badge = "📦"; return hug.form(save, clear_on_success=["email", "text"], focus_on_success="text")'
BOARD = (
    GUARD + "import hug\nfrom actions import post as save\n"
    '@hug.page("/")\ndef home():\n' + CALL + "\n"
).encode()
POSITION = {
    "line": BOARD.count(b"\n") - 1,
    "character": len(CALL[: CALL.index("text")].encode("utf-16-le")) // 2,
}
DECLARATION = {"line": GUARD.count("\n"), "character": SIGNATURE.index("text:")}
UNRESOLVED = ["HUG-FORM-002"] * 2
SAVED = b"# Saved revision\n" + ACTIONS["ready"]


def check_dependents(stream, boards, phase):
    pending = boards.copy()
    expected = UNRESOLVED if phase in ("broken", "closed") else EDITOR["CODES"][phase]
    for _ in boards:
        reply = EDITOR["receive"](stream)
        notice = reply["params"]
        uri = notice["uri"]
        require(
            reply["method"] == "textDocument/publishDiagnostics"
            and uri in pending
            and notice.get("version") == pending.pop(uri),
            "Unexpected dependent, duplicate, or stale version",
        )
        require(
            [d["code"] for d in notice["diagnostics"]] == expected,
            f"Wrong dependent diagnostics after {phase}",
        )


def check_links(client, boards, action, phase):
    for uri in boards:
        params = {"textDocument": {"uri": uri}, "position": POSITION}
        link = client.ask("textDocument/definition", params)
        if phase == "ready":
            require(
                link
                and link["uri"] == action
                and link["range"]["start"] == DECLARATION,
                "Missing recovered sibling definition",
            )
        else:
            require(link is None, "Stale sibling definition")


def run(binary, root, count, rounds, warmup):
    path = root / "actions.py"
    action = path.as_uri()
    # A disk fallback would incorrectly restore a valid declaration.
    path.write_bytes(SAVED)
    boards = {(root / f"board_{n}.py").as_uri(): n + 1 for n in range(count)}
    initialize = {
        "capabilities": {},
        "rootUri": root.as_uri(),
        "initializationOptions": {"hug": {"openSiblings": True}},
    }
    rows = []
    with EDITOR["editor"](binary, root, initialize=initialize) as client:
        pid = client.child.pid
        rss = {"initialized": memory(pid)}
        version = 1
        require(
            not client.update("didOpen", action, version, ACTIONS["ready"]),
            "Invalid writer",
        )
        for uri, number in boards.items():
            source = BOARD.replace(b'"/"', f'"/board-{number:02}"'.encode())
            require(not client.update("didOpen", uri, number, source), "Invalid board")
        check_links(client, boards, action, "ready")
        rss["opened"] = memory(pid)
        for cycle in range(warmup + rounds):
            if cycle == warmup:
                rss["warmed"] = memory(pid)
            for phase, source in ACTIONS.items():
                version += 1
                start = perf_counter_ns()
                findings = client.update("didChange", action, version, source)
                EDITOR["check_codes"](
                    "broken" if phase == "broken" else "ready", findings
                )
                check_dependents(client.child.stdout, boards, phase)
                seen = perf_counter_ns()
                check_links(client, boards, action, phase)
                end = perf_counter_ns()
                if cycle >= warmup:
                    rows.append(
                        {
                            "phase": phase,
                            "version": version,
                            "diagnostics_ns": seen - start,
                            "definitions_ns": end - seen,
                        }
                    )
        rss["measured"] = memory(pid)
        require(
            not client.update("didClose", action), "Did not clear writer diagnostics"
        )
        check_dependents(client.child.stdout, boards, "closed")
        check_links(client, boards, action, "closed")
        for uri in boards:
            require(
                not client.update("didClose", uri), "Did not clear board diagnostics"
            )
        rss["closed"] = memory(pid)
    require(
        list(root.iterdir()) == [path] and path.read_bytes() == SAVED,
        "Project changed",
    )
    return {
        "forms": count,
        "worker_kib": rss,
        "summary_ns": EDITOR["summary"](rows, modes=("diagnostics", "definitions")),
        "samples": rows,
    }


def fingerprints(binary):
    return {
        name: hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in [
            ("hug", binary),
            ("driver", Path(__file__)),
            ("editor", HELPER),
        ]
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hug", required=True, type=Path)
    parser.add_argument("--rounds", type=int, default=100)
    parser.add_argument("--warmup", type=int, default=8)
    args = parser.parse_args()
    if not (1 <= args.rounds <= 1000 and 0 <= args.warmup <= 100):
        parser.error("Use 1–1000 rounds and 0–100 warmups.")
    binary = args.hug.resolve(strict=True)
    before = fingerprints(binary)
    load = os.getloadavg() if hasattr(os, "getloadavg") else None
    runs = []
    for count in (1, 8, 32):
        with tempfile.TemporaryDirectory() as folder:
            runs.append(run(binary, Path(folder), count, args.rounds, args.warmup))
    require(before == fingerprints(binary), "CLI or benchmark changed")
    print(
        json.dumps(
            {
                "sha256": before,
                "loadavg_before": load,
                "logical_cpus": os.cpu_count(),
                "rounds": args.rounds,
                "warmup": args.warmup,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "affinity": sorted(os.sched_getaffinity(0))
                if hasattr(os, "sched_getaffinity")
                else None,
                "runs": runs,
            }
        )
    )


if __name__ == "__main__":
    main()
