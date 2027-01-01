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


def binding_notes(named):
    return [
        {
            "case": index,
            "parameter": position,
            "message": "Direct Python calls preserve this str. Typed adapters bind an enum member. Use an explicit member when identity matters."
            if kind == "enum"
            else (
                "Direct Python calls preserve this int. Typed adapters bind a float. "
                "Use a float literal such as 10.0 if you want float behavior across interfaces."
            ),
        }
        for index, positions in named.items()
        for position, kind in positions
    ]


class Report:
    def __init__(self, machine):
        self.machine = machine
        self.rows = []
        self.excluded = None
        self.notes = []

    def binding_notes(self, named):
        self.notes = binding_notes(named)
        if not self.machine:
            for note in self.notes:
                print(
                    f"case {note['case']} parameter {note['parameter']}: {note['message']}"
                )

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
                        **({"notes": self.notes} if self.notes else {}),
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
