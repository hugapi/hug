"""Use only the native editor installed in this interpreter's scripts directory."""

import os
import subprocess
import sys
import sysconfig
import tempfile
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


def launch_mode(args):
    """Consume only the CLI's trailing interface flags, preserving target values."""
    no_open = args[-1:] == ["--no-open"]
    if no_open:
        args = args[:-1]
    if args[-1:] == ["--web"]:
        return "web", args[:-1] + (["--no-open"] if no_open else [])
    if args[-1:] == ["--native"]:
        if no_open:
            sys.exit("Use --no-open with hug design --web.")
        args = args[:-1]
    elif no_open:
        return "web", [*args, "--no-open"]
    return "native", args


def main():
    if not sys.flags.isolated:
        sys.exit("Start hug studio with hug design.")
    binary = Path(sysconfig.get_path("scripts")) / (
        "hug-studio.exe" if os.name == "nt" else "hug-studio"
    )
    if not binary.is_file():
        sys.exit("hug studio is missing. Reinstall hug-studio in this environment.")
    mode, args = launch_mode(sys.argv[1:])
    if mode == "web" and args[:1] == ["--surface"]:
        from .surface import launch

        return launch("--no-open" in args)
    if mode == "native":
        if args[:1] == ["--surface"]:
            sys.exit("Use the Flutter Studio wheel or hug design surface.json --web.")
        check_native(binary, args)
        try:
            from hug.rendering import form_widget, page_widget

            from .desktop import run
        except (ImportError, OSError):
            sys.exit(
                'Native hug studio needs matching desktop packages. Install "hug-studio[native]" with the matching hug wheel, or select hug design --web.'
            )
        if not callable(form_widget) or not callable(page_widget):
            sys.exit("Reinstall matching hug and hug-studio desktop builds.")
        if sys.platform.startswith("linux") and not any(
            os.getenv(key) for key in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")
        ):
            sys.exit(
                "No desktop display found. Start hug design in a desktop session or use hug design --web."
            )
        sys.exit(run(binary, args))
    from .panels import snapshot

    # Pass a bounded snapshot through stdin, keeping project data and wheel
    # text out of argv, the environment and the static editor assets.
    command = [str(binary), "--studio-panels", *args]
    data = snapshot()
    if os.name == "nt":
        # The Windows CRT execv can split a project path at spaces. Let
        # subprocess quote the argv sequence and wait for the editor.
        sys.exit(subprocess.run(command, input=data, check=False).returncode)
    with tempfile.TemporaryFile() as stream:
        stream.write(data)
        stream.seek(0)
        os.dup2(stream.fileno(), 0, inheritable=True)
        os.execv(binary, command)


if __name__ == "__main__":
    main()
