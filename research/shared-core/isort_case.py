"""Install the Hug version of isort four ways, from a checkout it only reads.

python isort_case.py ISORT_CHECKOUT SMALL_WHEELS LAYOUT_WHEELS OUTPUT

today   imports hug_cli and runs isort.cli:sort_main, as it does now
native  imports hug and starts from a launch module outside the package
pure    native, with the launcher in Python and no compiled code loaded
split   native, with the handler in a module that declares no options
Each gets its own environment under OUTPUT.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from layout import write_wheel

VERSION = "10.0.0b4"
TODAY = "3.0.0a3"
CORE = "3.0.0a9"
SPLIT = '''"""Start sorting without importing the option declarations."""

from isort.main import _run


def sort(**options):
    _run(options)
'''


def package(checkout):
    return {
        str(path.relative_to(checkout)): path.read_bytes()
        for path in sorted((checkout / "isort").rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def run(*command):
    subprocess.run([str(part) for part in command], check=True)


def install(python, *packages, links):
    run(
        "uv", "pip", "install", "-q", "--no-index", "--prerelease=allow", "--reinstall",
        "--python", python, *(f"--find-links={link}" for link in links), *packages,
    )  # fmt: skip


def prepare(name, files, output, links):
    """Build, install, generate the launch modules, then install the result."""
    folder = output / name
    shutil.rmtree(folder, ignore_errors=True)
    python = folder / "env/bin/python"
    run("uv", "venv", "-q", "-p", sys.executable, folder / "env")
    if name == "today":
        needs = [f"hug-cli=={TODAY}"]
        scripts = {
            "isort": "isort.cli:sort_main",
            "isort-identify-imports": "isort.cli:identify_main",
        }
    else:
        needs = [f"hug-cli=={CORE}"]
        files = {
            **files,
            "isort/cli.py": files["isort/cli.py"].replace(b"hug_cli", b"hug"),
        }
        scripts = {
            "isort": "launch_isort:main",
            "isort-identify-imports": "launch_isort_identify:main",
        }
        if name == "split":
            files["isort/_sort.py"] = SPLIT
        wheel = write_wheel(folder / "draft", "isort", VERSION, files, requires=needs)
        install(python, wheel, links=links)
        tool = Path(__file__).with_name("saved_plan.py")
        moved = ["--handler", "isort._sort:sort"] if name == "split" else []
        if name == "pure":
            moved = ["--pure"]
        for source, module, extra in (
            ("isort.cli:sorting", "launch_isort.py", moved),
            (
                "isort.cli:identification",
                "launch_isort_identify.py",
                moved if name == "pure" else [],
            ),
        ):
            run(python, "-I", tool, source, folder / module, *extra)
            run(python, "-I", tool, source, folder / module, *extra, "--check")
            files[module] = (folder / module).read_bytes()
    wheel = write_wheel(
        folder / "wheel", "isort", VERSION, files, requires=needs, scripts=scripts
    )
    install(python, wheel, links=links)
    run(python, "-m", "compileall", "-q", folder / "env/lib")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("checkout", "small", "layout", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    for name in ("today", "native", "pure", "split"):
        prepare(
            name,
            package(args.checkout),
            args.output.resolve(),
            (args.small, args.layout),
        )
