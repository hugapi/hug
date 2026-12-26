"""Build an offline documentation site using the installed Hug executable."""

import os
import subprocess
import sysconfig
from pathlib import Path


def _executable() -> Path:
    # Match the imported SDK, even when a system install also exists.
    site = Path(__file__).resolve().parents[1]
    for scheme in (
        sysconfig.get_default_scheme(),
        sysconfig.get_preferred_scheme("user"),
    ):
        paths = sysconfig.get_paths(scheme)
        if any(Path(paths[key]).resolve() == site for key in ("purelib", "platlib")):
            scripts = Path(paths["scripts"])
            break
    else:
        # pip --target relocates the scripts alongside the package.
        scripts = site / ("Scripts" if os.name == "nt" else "bin")
    executable = scripts / ("hug.exe" if os.name == "nt" else "hug")
    if not executable.is_absolute() or not executable.is_file():
        raise FileNotFoundError(
            f"Missing Hug executable at {executable}. Reinstall the Hug wheel with this Python."
        )
    return executable


def build(root: str | Path = ".", *, output: str | Path) -> Path:
    """Export a project to a new directory and return its absolute path."""
    project = Path(root).resolve(strict=True)
    if not project.is_dir():
        raise NotADirectoryError(project)
    destination = Path(output).absolute()
    result = subprocess.run(
        [_executable(), "docs", project, "--build", destination],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Could not export documentation.")
    return destination
