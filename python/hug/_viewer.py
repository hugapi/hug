"""Explicit desktop actions for trusted targets in local commands."""

import os
import platform
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


def launch(target: str | Path, *, wait: bool = False, locate: bool = False) -> int:
    """Open a trusted HTTP(S) URL or local path. Return the opener's status if waited."""
    if type(wait) is not bool or type(locate) is not bool:
        raise TypeError("Use booleans for wait and locate.")
    if not isinstance(target, (str, Path)):
        raise TypeError("Use a URL, an absolute path or a Path object.")
    text = str(target)
    if not text or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError("Use a nonempty target without control characters.")
    system = platform.system()
    url = isinstance(target, str) and text.lower().startswith(("http://", "https://"))
    if url:
        address = urlsplit(text)
        if (
            not address.hostname
            or address.username is not None
            or any(c.isspace() or c == "\\" for c in text)
        ):
            raise ValueError("Use an HTTP(S) URL without credentials or spaces.")
        if locate:
            raise ValueError("Only local files can be located.")
    else:
        if isinstance(target, str) and not Path(text).is_absolute():
            raise ValueError("Use an absolute path or pass a Path object.")
        text = str(Path(target).absolute())
    try:
        if system == "Darwin":
            args = ["open"]
            if wait and not url:
                args.append("-W")
            if locate:
                args.append("-R")
            args.append(text)
        elif url and (system == "Windows" or shutil.which("xdg-open") is None):
            import webbrowser

            return 0 if webbrowser.open(text) else 1
        elif system == "Windows":
            if locate:
                windows = Path(os.environ.get("SystemRoot", ""))
                if not windows.is_absolute():
                    return 127
                args = [str(windows / "explorer.exe"), "/select," + text]
            else:
                if wait:
                    raise ValueError(
                        "Windows file associations cannot report a wait status."
                    )
                os.startfile(text)
                return 0
        else:
            args = ["xdg-open", str(Path(text).parent) if locate else text]
        process = subprocess.Popen(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT
        )
        if wait:
            return process.wait()
        # A long-lived command must reap the opener without blocking its
        # caller. A short-lived CLI need not stay alive for the desktop.
        from threading import Thread

        Thread(target=process.wait, daemon=True).start()
        return 0
    except OSError:
        return 127
