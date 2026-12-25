"""Use only the native editor installed in this interpreter's scripts directory."""

import os
import sys
import sysconfig
from pathlib import Path


def main():
    if not sys.flags.isolated:
        sys.exit("Start hug studio with hug design.")
    binary = Path(sysconfig.get_path("scripts")) / (
        "hug-studio.exe" if os.name == "nt" else "hug-studio"
    )
    if not binary.is_file():
        sys.exit("hug studio is missing. Reinstall hug-studio in this environment.")
    command = [str(binary), *sys.argv[1:]]
    if os.name == "nt":
        # The Windows CRT execv can split a project path at spaces. Let
        # subprocess quote the argv sequence and wait for the editor.
        import subprocess

        sys.exit(subprocess.run(command, check=False).returncode)
    os.execv(binary, command)


if __name__ == "__main__":
    main()
