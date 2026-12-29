"""Run only in a disposable installed Hug environment with pip and fixture extras."""

import argparse
import importlib.metadata
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def run(*args, ok=True):
    result = subprocess.run(
        args, check=False, cwd=root, text=True, capture_output=True, timeout=150
    )
    if (result.returncode == 0) != ok:
        raise RuntimeError(result.stdout + result.stderr)
    print(result.stdout.strip())
    return result.stdout


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--base-only",
    action="store_true",
    help="Exercise CLI, HTTP and terminal in core-only CI.",
)
adapters = ["cli", "http", "tui"]
if not parser.parse_args().base_only:
    adapters.extend(["native", "browser", "mcp"])
if sys.prefix == sys.base_prefix or any(
    d.name == "meter-demo" for d in importlib.metadata.distributions()
):
    raise SystemExit("Use a disposable venv without meter-demo installed.")
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    run("hug", "extensions", "new", "meter_demo")
    project = root / "meter_demo"
    package = project / "meter_demo"
    marker = root / "imported"
    (package / "__init__.py").write_text(f"""
from pathlib import Path
from hug.extensions import execution
Path({str(marker)!r}).touch()
def decorate():
    def mark(function):
        function.measure=execution
        return function
    return mark
""")
    run(sys.executable, "-m", "build", "--no-isolation", str(project))
    pip = [sys.executable, "-m", "pip"]
    run(*pip, "install", "--no-deps", str(next((project / "dist").glob("*.whl"))))
    try:
        run("hug", "extensions", "check")
        run("hug", "extensions", "inspect", "meter-demo")
        (root / "app.py").write_text("""import hug
@hug.example(number=2).named("Double").returns(4)
@hug.meter_demo()
def double(number: int) -> int:
    events=[]
    with double.measure(events.append):
        for value in hug.progress(range(2)):
            pass
    assert [event.fraction for event in events]==[0.5,1]
    return number*2
""")
        (root / "app.double.hug.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "cases": [
                        {
                            "example": "Double",
                            "adapters": adapters,
                        }
                    ],
                }
            )
        )
        command = ["hug", "test", "double", "--interfaces"]
        run(*command, "--plan")
        assert not marker.exists()
        run(*command)
        assert marker.exists()
        (root / "pyproject.toml").write_text(
            '[tool.hug.extensions]\ndisabled=["meter-demo"]'
        )
        run("hug", "extensions", "inspect", "meter-demo", ok=False)
    finally:
        run(*pip, "uninstall", "-y", "meter-demo")
    (root / "pyproject.toml").unlink()
    run("hug", "extensions", "inspect", "meter-demo", ok=False)
