"""Exercise fresh stdin checks and a persistent Hug editor over dirty documents."""

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns

CANARY = "hidden-editor-value"
GUARD = 'from pathlib import Path\nPath("executed").touch()\nimport unavailable_dependency\n'
ENV = {"PATH": "", "HUG_PYTHON": "unavailable-python"}
CODES = {"ready": [], "broken": ["HUG-SOURCE-001"], "stale": ["HUG-FORM-001"] * 2}


def fixture(helpers, old, new, phase):
    prefix = (
        GUARD
        + "import hug\n"
        + "".join(
            f"def quote_{i}(weight: float, express: bool = False): return weight * {i + 1}\n"
            for i in range(helpers)
        )
    )
    field = old if phase == "stale" else new
    signature = f'def save(email: str, {new}: str, _token="{CANARY}"): pass'
    call = f'    badge = "📦"; return hug.form(save, clear_on_success=["email", "{field}"], focus_on_success="{field}")'
    source = f'{prefix}{signature}\n@hug.page("/")\ndef home():\n{call}\n'
    if phase == "broken":
        source += "def unfinished(\n"
    # LSP counts UTF-16 code units. The emoji precedes the first field link.
    before = call[: call.index(f'"{field}"') + 1]
    start = len(before.encode("utf-16-le")) // 2
    site = {"line": prefix.count("\n") + 3, "character": start}
    declaration = {"line": prefix.count("\n"), "character": signature.index(f"{new}:")}
    return source.encode(), site, declaration


def require(valid, reason):
    if not valid:
        raise RuntimeError(reason)


def receive(stream):
    header = stream.readline(100)
    require(
        header.startswith(b"Content-Length: ") and stream.readline(4) == b"\r\n",
        "Missing LSP reply. Check that Hug was built with experimental-lsp.",
    )
    size = int(header.split(b":")[1])
    require(0 < size <= 1024 * 1024, "Unexpected reply size")
    body = stream.read(size)
    require(CANARY.encode() not in body, "Private value in editor reply")
    return json.loads(body)


class Client:
    def __init__(self, child):
        self.child = child
        self.serial = 0

    def send(self, method, params, **extra):
        body = json.dumps(
            {"jsonrpc": "2.0", "method": method, "params": params, **extra},
            ensure_ascii=False,
        ).encode()
        self.child.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        self.child.stdin.flush()

    def ask(self, method, params):
        self.serial += 1
        self.send(method, params, id=self.serial)
        response = receive(self.child.stdout)
        require(
            response.get("id") == self.serial and "result" in response,
            f"Invalid {method} response",
        )
        return response["result"]

    def update(self, action, uri, version=None, data=None):
        doc = {"uri": uri}
        params = {"textDocument": doc}
        if version is not None:
            doc["version"] = version
            if action == "didOpen":
                doc.update(languageId="python", text=data.decode())
            else:
                params["contentChanges"] = [{"text": data.decode()}]
        self.send("textDocument/" + action, params)
        response = receive(self.child.stdout)
        notice = response["params"]
        require(
            response["method"] == "textDocument/publishDiagnostics"
            and notice["uri"] == uri
            and notice.get("version") == version,
            "Wrong document or version",
        )
        return notice["diagnostics"]


@contextmanager
def editor(binary, root, *, initialize=None):
    with (
        tempfile.TemporaryFile() as err,
        subprocess.Popen(
            [binary, "lsp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
            cwd=root,
            env=ENV,
        ) as child,
    ):
        watchdog = threading.Timer(180, child.kill)
        watchdog.start()
        try:
            client = Client(child)
            client.ask("initialize", initialize or {"capabilities": {}})
            client.send("initialized", {})
            yield client
            client.ask("shutdown", None)
            client.send("exit", None)
            require(
                child.wait(timeout=5) == 0 and not err.tell(),
                "Editor exit or stderr error",
            )
        finally:
            watchdog.cancel()
            if child.poll() is None:
                child.kill()


def check_codes(phase, findings):
    require(
        [item["code"] for item in findings] == CODES[phase],
        f"Incorrect {phase} diagnostics",
    )


def check_cli(binary, path, phase, data):
    result = subprocess.run(
        [binary, "check", "--stdin", "--json", path.name],
        cwd=path.parent,
        input=data,
        capture_output=True,
        env=ENV,
        timeout=10,
        check=False,
    )
    require(
        result.returncode == int(bool(CODES[phase]))
        and not result.stderr
        and CANARY.encode() not in result.stdout,
        "Unexpected CLI output or status",
    )
    check_codes(phase, json.loads(result.stdout)["diagnostics"])


def check_links(client, uri, phase, site, declaration, new):
    params = {"textDocument": {"uri": uri}, "position": site}
    if phase == "stale":
        options = client.ask("textDocument/completion", params)
        require(
            [item["label"] for item in options] == [new]
            and options[0]["textEdit"]["newText"] == new
            and options[0]["textEdit"]["range"]["start"] == site,
            "Wrong UTF-16 replacement",
        )
    link = client.ask("textDocument/definition", params)
    if phase == "ready":
        require(
            link and link["uri"] == uri and link["range"]["start"] == declaration,
            "Missing repaired definition",
        )
    else:
        require(link is None, "Stale definition survived edit")
    hover = client.ask("textDocument/hover", params | {"position": declaration})
    if phase == "broken":
        require(hover is None, "Stale hover survived invalid source")
    else:
        require(
            hover and hover["contents"]["value"].split()[0] == new, "Wrong field hover"
        )


def memory(pid):
    path = Path(f"/proc/{pid}/status")
    if not path.exists():
        return None
    return {
        key: int(value.split()[0])
        for line in path.read_text().splitlines()
        for key, _, value in [line.partition(":")]
        if key in ("VmRSS", "VmHWM")
    }


def run(binary, root, documents, helpers, rounds, warmup):
    paths = [root / f"board_{i}.py" for i in range(documents)]
    saved = (GUARD + "def disk_only(): pass\n").encode()
    samples = []
    digest = hashlib.sha256()
    with editor(binary, root) as client:
        pid = client.child.pid
        rss = {"initialized": memory(pid)}
        for i, path in enumerate(paths):
            path.write_bytes(saved)
            data = fixture(helpers, "", f"text_{i}", "ready")[0]
            require(
                not client.update("didOpen", path.as_uri(), 1, data),
                "Invalid initial board",
            )
        rss["opened"] = memory(pid)
        for cycle in range(rounds + warmup):
            i = cycle % documents
            path = paths[i]
            uri = path.as_uri()
            old, new = f"text_{i}", f"message_{i}"
            if cycle // documents % 2:
                old, new = new, old
            for offset, phase in enumerate(("stale", "broken", "ready")):
                version = 2 + 3 * cycle + offset
                data, site, decl = fixture(helpers, old, new, phase)
                digest.update(data)
                row = {
                    "phase": phase,
                    "document": i,
                    "version": version,
                    "bytes": len(data),
                }
                for mode in ("cli", "lsp") if version % 2 else ("lsp", "cli"):
                    start = perf_counter_ns()
                    if mode == "cli":
                        check_cli(binary, path, phase, data)
                    else:
                        check_codes(
                            phase, client.update("didChange", uri, version, data)
                        )
                    row[mode + "_ns"] = perf_counter_ns() - start
                start = perf_counter_ns()
                check_links(client, uri, phase, site, decl, new)
                row["links_ns"] = perf_counter_ns() - start
                if cycle >= warmup:
                    samples.append(row)
            if cycle + 1 == warmup:
                rss["warm"] = memory(pid)
        rss["edited"] = memory(pid)
        for path in paths:
            require(
                not client.update("didClose", path.as_uri()),
                "Diagnostics survived close",
            )
        rss["closed"] = memory(pid)
    require(
        set(root.iterdir()) == set(paths)
        and all(p.read_bytes() == saved for p in paths),
        "Project code ran or dirty buffers changed disk",
    )
    return {"samples": samples, "worker_kib": rss, "edits_sha256": digest.hexdigest()}


def summary(rows, modes=("cli", "lsp", "links")):
    result = {}
    for phase in CODES:
        result[phase] = {}
        for mode in modes:
            values = sorted(r[mode + "_ns"] for r in rows if r["phase"] == phase)
            result[phase][mode] = {
                f"p{p}": values[math.ceil(p * len(values) / 100) - 1]
                for p in (50, 95, 99)
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hug", type=Path, required=True)
    parser.add_argument("--documents", type=int, default=8)
    parser.add_argument("--helpers", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=100)
    parser.add_argument("--warmup", type=int, default=8)
    args = parser.parse_args()
    binary = args.hug.resolve(strict=True)
    if not (
        1 <= args.documents <= 32
        and 0 <= args.helpers <= 1000
        and 1 <= args.rounds <= 1000
        and 0 <= args.warmup <= 100
    ):
        parser.error(
            "Use 1–32 documents, 0–1000 helpers, 1–1000 rounds and 0–100 warmups."
        )
    with tempfile.TemporaryDirectory() as directory:
        report = run(
            binary,
            Path(directory),
            args.documents,
            args.helpers,
            args.rounds,
            args.warmup,
        )
    report.update(
        summary_ns=summary(report["samples"]),
        documents=args.documents,
        helpers=args.helpers,
        rounds=args.rounds,
        warmup=args.warmup,
        python=platform.python_version(),
        platform=platform.platform(),
        affinity=sorted(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else None,
        hug_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
        driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
