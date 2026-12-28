"""Value-free suite evidence for disposable interface checks."""

import json
import sys
from collections import Counter
from pathlib import Path

EVIDENCE = {
    "python": "direct_call",
    "cli": "cli_process",
    "http": "in_memory_http",
    "browser": "rendered_html",
    "native": "flutter_session",
    "tui": "terminal_session",
    "flutter": "flutter_session",
    "flutter_web": "flutter_web_loopback",
    "mcp": "mcp_stdio",
    "test": "doctest",
    "docs": "documentation",
}


class Report:
    def __init__(self, machine):
        self.machine = machine
        self.rows = []
        self.excluded = None

    def record(self, index, adapter, status, reason=""):
        row = {
            "case": index,
            "adapter": adapter,
            "evidence": EVIDENCE[adapter],
            "status": status,
        }
        if status == "failed" and reason:
            row["reason"] = reason
        self.rows.append(row)
        if self.machine:
            return
        label = "doctest" if adapter == "test" else adapter
        if index is not None:
            label = f"case {index} {label}"
        outcome = {"passed": "PASS", "failed": "FAIL", "skipped": "SKIP"}.get(
            status, status.upper()
        )
        if reason:
            outcome += f" ({reason})"
        print(
            f"{label}: {outcome}", file=sys.stderr if status == "failed" else sys.stdout
        )

    def finish(self, status, revision=None, diagnostic=""):
        counts = Counter(row["status"] for row in self.rows)
        if self.machine:
            print(
                json.dumps(
                    {
                        "version": 1,
                        "revision": revision,
                        "status": status,
                        "counts": counts,
                        "checks": self.rows,
                        **(
                            {"excluded": self.excluded}
                            if self.excluded is not None
                            else {}
                        ),
                    }
                )
            )
        elif diagnostic:
            print(diagnostic, file=sys.stderr)
        elif self.rows:
            print(
                f"{counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped"
            )
        return {"passed": 0, "failed": 1}.get(status, 2)


if __name__ == "__main__":
    from ._fixtures import run
    from ._worker import _handshake

    file, function, executable, tag, script = sys.argv[1:]
    _handshake(tag)
    sys.exit(
        run(
            Path(file),
            function,
            Path(executable),
            machine=True,
            metadata=json.loads(script),
        )
    )
