"""See what mypy and pyright make of `import hug` with one interface and all.

python check_types.py LAYOUT_WHEELS FOLDER_WITH_MYPY_AND_PYRIGHT
"""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "3.0.0a9"
APP = """\
import hug
from hug import Argument, InputError, Option


def greet(*, name: str = "you") -> None: ...


reveal_type(hug.Command)
reveal_type(hug.Command(greet).main([]))
reveal_type(Option("-n"))
reveal_type(InputError("name", "No."))
reveal_type(hug.View)
hug.Command(greet, nonsense=1)
hug.Commnd
"""


def check(tool, python, folder):
    strict = ["--strict"] if tool.name == "mypy" else []
    which = "--python-executable" if tool.name == "mypy" else "--pythonpath"
    result = subprocess.run(
        [tool, *strict, which, python, "app.py"],
        check=False,
        cwd=folder,
        capture_output=True,
        text=True,
    )
    lines = []
    for line in result.stdout.splitlines():
        found = re.search(r"app\.py:(\d+)(?::\d+)?(?: -|:) (.*)", line)
        if found:
            lines.append(f"{found[1]:>3}  {found[2]}")
    return lines or [result.stdout + result.stderr]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("layout", type=Path)
    parser.add_argument("tools", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "app.py").write_text(APP)
        for extra in ("cli", "dev"):
            env = Path(folder, extra)
            python = env / "bin/python"
            subprocess.run(["uv", "venv", "-q", "-p", sys.executable, env], check=True)
            subprocess.run(
                [
                    "uv", "pip", "install", "-q", "--no-index", "--prerelease=allow",
                    f"--find-links={args.layout}", "--python", python,
                    f"hug[{extra}]=={VERSION}",
                ],
                check=True,
            )  # fmt: skip
            for name in ("mypy", "pyright"):
                print(f"{name} with hug[{extra}]")
                tool = (args.tools / name).absolute()
                print(*check(tool, python, folder), sep="\n")


if __name__ == "__main__":
    main()
