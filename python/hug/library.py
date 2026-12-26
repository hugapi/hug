"""Browse declarations or bind an explicitly imported Python function."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .docs import _executable

__all__ = ["bind", "browse"]


def bind(function, /, **types):
    """Prepare an imported function for hug.form without calling it.

    Bind once at module scope, e.g. leap = hug.library.bind(isleap, year=int).
    Name every input, including optional ones, using str, int, float or bool. A page controls access.
    """
    from ._library import bind as prepare

    return prepare(function, **types)


def browse(
    target: str, *, root: str | Path | None = None, only: bool = False
) -> dict[str, Any]:
    """Return a fresh version-one catalog for a module or qualified function.

    By default, search the current directory and this interpreter's library
    roots. Pass the directory containing a package to select its origin.
    Set only=True for a qualified name to omit siblings and launch reviews.
    Suggestions are advisory. This function never imports the target.
    """
    if (
        not isinstance(target, str)
        or not target.isascii()
        or len(target) > 1024
        or target.count(".") >= 32
        or any(
            not part.isidentifier() or part.startswith("_")
            for part in target.split(".")
        )
    ):
        raise ValueError("Choose a public Python name such as calendar.isleap.")
    command = [str(_executable()), "library", target, "--json"]
    if only:
        if "." not in target:
            raise ValueError("Choose a qualified function such as calendar.isleap.")
        command.append("--only")
    if root is not None:
        command.extend(("--root", str(Path(root).absolute())))
    # Select the environment of this caller, independent of shell activation
    # and any private settings inherited from a worker or editor.
    env = {"HUG_PYTHON": sys.executable}
    if os.name == "nt":
        env["SystemRoot"] = os.environ["SystemRoot"]
    try:
        result = subprocess.run(
            command,
            check=False,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError(
            "Library inspection timed out. Choose a smaller root."
        ) from None
    if result.returncode:
        if b"Ambiguous library origin" in result.stderr:
            raise ValueError(
                "Multiple library origins found. Pass the containing directory as root."
            )
        raise ValueError("No public module or function found. Check the name and root.")
    try:
        catalog = json.loads(result.stdout)
    except ValueError:
        catalog = None
    if (
        not isinstance(catalog, dict)
        or type(catalog.get("version")) is not int
        or catalog["version"] != 1
        or catalog.get("target") != target
        or not isinstance(catalog.get("callables"), list)
    ):
        raise RuntimeError("Incompatible library catalog. Reinstall the Hug wheel.")
    return catalog
