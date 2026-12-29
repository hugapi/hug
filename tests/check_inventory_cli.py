"""Run after installing the Hug wheel and examples/inventory into one clean venv."""

import os
import subprocess
import sysconfig
import tempfile
from pathlib import Path

from inventory import app

import hug

binary = Path(sysconfig.get_path("scripts")) / (
    "inventory.exe" if os.name == "nt" else "inventory"
)
runner = hug.CliRunner(app)
with tempfile.TemporaryDirectory() as root:
    for args, expected, fragment in (
        (["--help"], 0, "users"),
        (["users", "--help"], 0, "list"),
        (["users", "list", "--help"], 0, "-s, --status"),
        (["users", "list"], 0, '["Ada","Lin"]'),
        (["users", "ls", "-s", "active"], 0, '["Ada"]'),
        (["users", "list", "--status=inactive"], 0, '["Lin"]'),
        (["users", "list", "--unknown"], 2, "Unknown option"),
        (["users", "list", "-s"], 2, "Missing value"),
    ):
        actual = subprocess.run(
            [binary, *args],
            check=False,
            cwd=root,
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=10,
        )
        result = runner.invoke(args, cwd=root, prog_name=binary.name)
        assert (actual.returncode, actual.stdout, actual.stderr) == (
            result.exit_code,
            result.stdout,
            result.stderr,
        ), (actual, result)
        assert actual.returncode == expected and fragment in (
            actual.stderr if expected else actual.stdout
        ), actual
        print(*args, "OK", actual.returncode)
