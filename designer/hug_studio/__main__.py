"""Use only the native editor installed in this interpreter's scripts directory."""

import os
import subprocess
import sys
import sysconfig
from pathlib import Path

from . import PROTOCOL_TAG


def check_native(binary, args):
    # Query only our own installed executable. Never launch the supplied
    # --hug path or a project executable to inspect a project.
    error = "Incompatible hug protocol. Reinstall hug and hug-studio together from matching builds."
    if args[-2:] != ["--hug-protocol", PROTOCOL_TAG]:
        sys.exit(error)
    try:
        tag = subprocess.check_output(
            [binary, "--protocol"],
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        sys.exit(error)
    if tag.strip() != PROTOCOL_TAG.encode("ascii"):
        sys.exit(error)


def main():
    if not sys.flags.isolated:
        sys.exit("Start hug studio with hug design.")
    binary = Path(sysconfig.get_path("scripts")) / (
        "hug-studio.exe" if os.name == "nt" else "hug-studio"
    )
    if not binary.is_file():
        sys.exit("hug studio is missing. Reinstall hug-studio in this environment.")
    if sys.argv[-1] == "--native":
        check_native(binary, sys.argv[1:-1])
        try:
            from hug._desktop import form_widget, page_widget

            from .desktop import run
        except (ImportError, OSError):
            sys.exit(
                'Native hug studio needs matching desktop packages. Install "hug-studio[native]" with the matching hug wheel, or select hug design --web.'
            )
        if not callable(form_widget) or not callable(page_widget):
            sys.exit("Reinstall matching hug and hug-studio desktop builds.")
        sys.exit(run(binary, sys.argv[1:-1]))
    command = [str(binary), *sys.argv[1:]]
    if os.name == "nt":
        # The Windows CRT execv can split a project path at spaces. Let
        # subprocess quote the argv sequence and wait for the editor.
        sys.exit(subprocess.run(command, check=False).returncode)
    os.execv(binary, command)


if __name__ == "__main__":
    main()
