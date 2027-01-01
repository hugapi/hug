"""Stage standalone source projects from the same files as the platform wheel."""

import argparse
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "python/_hug_dev"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
MODULES = {
    "core": ("_errors", "_sensitive"),
    "cli": ("_command", "_argument", "_unset", "console"),
    "tui": (
        "_ui",
        "_ui_session",
        "_terminal_view",
        "tui",
        "terminal_interop",
        "surface/extensions",
    ),
    "http": (),
    "mcp": (),
}


def stage(name, folder):
    project = folder / name
    package = project / f"hug_{name}"
    package.mkdir(parents=True)
    for path in (ROOT / "runtimes" / name).glob("*.py"):
        shutil.copyfile(path, package / path.name)
    if name == "tui":
        (package / "surface").mkdir()
        shutil.copyfile(
            ROOT / "runtimes/tui/surface/__init__.py", package / "surface/__init__.py"
        )
    for module in MODULES[name]:
        shutil.copyfile(SOURCE / f"{module}.py", package / f"{module}.py")
    shutil.copyfile(SOURCE / "py.typed", package / "py.typed")
    shutil.copyfile(ROOT / "LICENSE", project / "LICENSE")
    init = package / "__init__.py"
    init.write_text(init.read_text().replace("@VERSION@", VERSION))
    dependencies = [] if name == "core" else [f"hug-core=={VERSION}"]
    metadata = f"""[build-system]
requires = ["hatchling>=1.27"]
build-backend = "hatchling.build"

[project]
name = "hug-{name}"
version = "{VERSION}"
description = "Standalone Hug {name} runtime"
requires-python = ">=3.11"
license = "MIT"
license-files = ["LICENSE"]
dependencies = {dependencies!r}
"""
    if name in ("http", "mcp"):
        metadata += '\n[project.optional-dependencies]\nfast = ["orjson>=3.10,<4"]\n'
    if name == "tui":
        metadata += '\n[project.optional-dependencies]\nrich = ["rich>=13"]\ntextual = ["textual>=1"]\n'
    (project / "pyproject.toml").write_text(metadata)
    return project


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    for name in args.names or MODULES:
        if name not in MODULES:
            parser.error(f"Unknown runtime {name}")
        if (args.output / "source" / name).exists():
            parser.error(
                f"Choose a fresh output directory. The staged {name} project already exists."
            )
        path = stage(name, args.output / "source")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "build",
                "--no-isolation",
                "-o",
                str(args.output.resolve()),
                str(path),
            ],
            check=True,
        )
