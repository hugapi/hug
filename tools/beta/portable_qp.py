"""Install the private Linux QuickPython companion without touching the hug venv.

The kit contains QuickPython 0.2.1 from timothycrosley/quickpython commit
2386501e43c6b99637305a3b2fb75f4bea6e8504 plus 21 pinned dependency wheels.
Keep all original license notices in the wheels and installed distributions.
"""

import hashlib
import json
import os
import runpy
import subprocess
import tempfile
from pathlib import Path

WHEELSET = "7f78ed32b2db9c2b891752a5dda2ff10641d1436ce4f5bf96a5600c3780ca61f"

START = """#!/bin/bash
set -eu
cd -P -- "$(dirname -- "$0")"
exec ./start python -IB -c 'import os
os.environ["INPUTRC"]="/dev/null"
os.execv("/bin/bash", ["bash","--noprofile","--rcfile",os.environ["HUG_BETA_HOME"]+"/quickpython/shell.bash","-i"])'
"""

SHELL = r"""source "$HUG_BETA_HOME/shell.bash"
export PATH="$HUG_BETA_HOME/quickpython/bin:$PATH"
cd -- "$HUG_BETA_HOME/projects/blank" || return
printf '\n  %s   %s\n  qp file.py   Open editor   Ctrl+S save   F5 run\n  hug design .   Open studio   hug ui .   Desktop   hug web .   Browser\n\n' "$(qp --version)" "$PWD"
"""

EDITOR = """#!/bin/bash
set -eu
lib="$HUG_BETA_HOME/quickpython/lib"
export PYTHONPATH="$lib" PATH="$lib/bin:$PATH"
export QUICKPYTHON_PLUGINS="${QUICKPYTHON_PLUGINS-$HUG_BETA_HOME/quickpython/hug.json}"
unset NO_COLOR
case "${COLORTERM:-}" in
  truecolor|24bit) export PROMPT_TOOLKIT_COLOR_DEPTH=DEPTH_24_BIT ;;
esac
if [[ ${1:-} == --version ]]; then
    exec "$HUG_PYTHON" -BP -c 'import quickpython; print("QuickPython", quickpython.__version__)'
fi
exec "$HUG_PYTHON" -BP "$lib/bin/qp" "$@"
"""

PROBE = """
import os, sys
lib = sys.argv[1]
sys.path.insert(0, lib)
os.environ["PYTHONPATH"] = lib
os.environ["PATH"] = lib + "/bin:" + os.environ["PATH"]
from quickpython.runner import run_source
from ruff import find_ruff_bin
find_ruff_bin()
raise SystemExit(run_source("import hug, hug_flutter, hug_studio, quickpython.extensions"))
"""


def checked_wheels(qp: Path) -> list[Path]:
    wheels = sorted(qp.glob("*.whl"))
    digest = hashlib.sha256()
    for wheel in wheels:
        if wheel.is_symlink() or not wheel.is_file():
            raise ValueError("Use ordinary QuickPython wheels.")
        digest.update(
            wheel.name.encode() + b"\0" + hashlib.sha256(wheel.read_bytes()).digest()
        )
    if digest.hexdigest() != WHEELSET:
        raise ValueError(
            "Missing or changed QuickPython wheels. Restore the original kit."
        )
    return wheels


def install(home: Path, qp: Path) -> None:
    """Called after stage and update have verified the private beta home."""
    home = home.absolute()
    launcher = home / "start-quickpython"
    tools = home / "quickpython"
    if launcher.is_symlink() or tools.is_symlink():
        raise ValueError("Choose a QuickPython installation without links.")
    if launcher.is_file():
        print("Keeping existing QuickPython launcher.", launcher)
        return
    if launcher.exists() or tools.exists():
        raise ValueError("QuickPython path already in use. Existing files preserved.")
    wheels = checked_wheels(qp.absolute())
    with tempfile.TemporaryDirectory(dir=home) as scratch:
        stage = Path(scratch)
        root = stage / "quickpython"
        lib = root / "lib"
        binary = root / "bin"
        binary.mkdir(parents=True)

        def run(*args):
            subprocess.run(
                [home / "start", "python", "-IB", *args],
                cwd=stage,
                env={"HOME": scratch, "PATH": os.defpath, "LANG": "C.UTF-8"},
                check=True,
            )

        run(
            "-m",
            "pip",
            "--isolated",
            "install",
            "--quiet",
            "--no-index",
            "--only-binary=:all:",
            "--no-compile",
            "--target",
            lib,
            *wheels,
        )
        run("-c", PROBE, lib)
        for name in ("qp", "quickpython", "qpython"):
            (binary / name).write_text(EDITOR)
            (binary / name).chmod(0o700)
        menu = runpy.run_path(str(Path(__file__).with_name("quickpython_hug.py")))[
            "MENU"
        ]
        (root / "hug.json").write_text(json.dumps(menu, indent=2) + "\n")
        (root / "shell.bash").write_text(SHELL)
        entry = stage / "start-quickpython"
        entry.write_text(START)
        entry.chmod(0o700)
        root.rename(tools)
        os.link(entry, launcher)
