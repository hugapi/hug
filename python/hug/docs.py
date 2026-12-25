"""Build an offline documentation site using the installed Hug executable."""

import os
import subprocess
import sysconfig
from pathlib import Path


def build(root: str | Path = ".", *, output: str | Path) -> Path:
    """Export a project to a new directory and return its absolute path."""
    project = Path(root).resolve(strict=True)
    if not project.is_dir():
        raise NotADirectoryError(project)
    destination = Path(output).absolute()
    exe = Path(sysconfig.get_path("scripts")) / (
        "hug.exe" if os.name == "nt" else "hug"
    )
    result = subprocess.run(
        [exe, "docs", project, "--build", destination],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Could not export documentation.")
    return destination
