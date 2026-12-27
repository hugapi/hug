"""Check a staged Linux installation in a private directory before activation."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from html.parser import HTMLParser
from http.client import HTTPConnection
from importlib.metadata import distribution, version
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit

CLI = Path(sys.executable).with_name("hug")
NAME = "calculate_shipping"
SOURCE = """from pathlib import Path

Path("imported").touch()

def calculate_shipping(weight: float, international: bool = False):
    return weight * (4.50 if international else 1.25)
"""


def observe(protocol):
    """Drive the installed native Studio entry without modifying the installation."""
    from hug_studio.__main__ import main
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QCheckBox, QLineEdit, QMainWindow

    original = QApplication.exec

    def start():
        def verify():
            for window in QApplication.topLevelWidgets():
                if not isinstance(window, QMainWindow) or not window.isVisible():
                    continue
                if "calculate_shipping" not in window.windowTitle():
                    continue
                fields = (
                    window.findChild(QLineEdit, "weight"),
                    window.findChild(QCheckBox, "international"),
                )
                if all(w and w.isVisible() and not w.isEnabled() for w in fields):
                    Path("../ready").touch()
                    window.close()
                    return
            QTimer.singleShot(30, verify)

        QTimer.singleShot(0, verify)
        return original()

    QApplication.exec = staticmethod(start)
    sys.argv[1:] = [
        "--source",
        str(Path.cwd() / "file.py"),
        "--function",
        NAME,
        "--hug",
        str(CLI),
        "--hug-protocol",
        protocol,
        "--native",
    ]
    main()


class ShippingPreview(HTMLParser):
    """Web previews allow sample edits locally, with no submission path."""

    def __init__(self):
        super().__init__()
        self.fields = []
        self.buttons = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "form":
            raise RuntimeError("Expected an inert preview without a form.")
        if tag == "input":
            self.fields.append(
                (attrs.get("name"), attrs.get("type"), attrs.get("inputmode"))
            )
        if tag == "button":
            self.buttons.append(attrs.get("type") == "button" and "disabled" in attrs)


def post(line, path, header, payload):
    url = urlsplit(line)
    if (
        url.scheme != "http"
        or url.hostname != "127.0.0.1"
        or not url.port
        or url.netloc != f"127.0.0.1:{url.port}"
        or not url.fragment
    ):
        raise RuntimeError("Expected a local launch URL.")
    conn = HTTPConnection(url.hostname, url.port, timeout=5)
    try:
        conn.request(
            "POST",
            path,
            json.dumps(payload),
            {
                "Content-Type": "application/json",
                header: url.fragment,
                "Origin": f"http://{url.netloc}",
            },
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("The local shipping check failed.")
        return json.loads(response.read())
    finally:
        conn.close()


def web_preview(line, *, flutter):
    opened = post(line, "/api", "X-GuiBuilder", {"op": "open", "target": 0})
    if flutter:
        if opened["ok"] is not True or [
            (f["name"], f["control"]) for f in opened["result"]["fields"]
        ] != [("weight", "number"), ("international", "checkbox")]:
            raise RuntimeError("Expected the shipping controls in Flutter studio.")
        return
    preview = ShippingPreview()
    preview.feed(opened["html"])
    preview.close()
    if (
        opened["name"] != NAME
        or preview.fields
        != [("weight", "text", "decimal"), ("international", "checkbox", None)]
        or preview.buttons != [True]
    ):
        raise RuntimeError("Expected the inert shipping preview in Studio.")


def quote(line):
    def send(message):
        return post(line, "/session", "X-Hug-Session", message)

    if send({"action": "open"})["root"]["id"] != NAME:
        raise RuntimeError("Expected the Flutter shipping form.")
    result = send(
        {
            "action": "submit",
            "id": NAME,
            "values": {"weight": "10", "international": True},
        }
    )
    if result != {"result": "45.0"}:
        raise RuntimeError("Unexpected Flutter shipping quote.")


def launch(project, command, verify=None):
    output = project.parent / "stdout"
    with output.open("wb") as stream:
        child = subprocess.Popen(
            command,
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    try:
        if verify is None:
            if child.wait(timeout=20) or not (project.parent / "ready").is_file():
                raise RuntimeError("Native Studio did not show the shipping controls.")
            return
        deadline = time.monotonic() + 15
        while child.poll() is None and time.monotonic() < deadline:
            line = output.read_bytes()
            if b"\n" in line:
                return verify(line.splitlines()[0].decode())
            time.sleep(0.02)
        raise RuntimeError(
            "Local session did not start. Check installed wheels and protocol."
        )
    finally:
        with suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=5)


def check(project, protocol):
    import hug_studio

    def run(*args):
        return subprocess.check_output(
            [CLI, *args],
            cwd=project,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=15,
        ).strip()

    if (
        run("--protocol") != protocol
        or hug_studio.PROTOCOL_TAG != protocol
        or hug_studio.PROTOCOL_HANDOFF != 1
        or version("hug") != "3.0.0a2"
        or version("hug-studio") != "0.1.0a1"
    ):
        raise RuntimeError("Unexpected Hug or Studio build.")
    flutter = find_spec("hug_flutter") is not None
    if flutter:
        if version("hug-flutter") != "0.1.0a1" or find_spec("PySide6") is not None:
            raise RuntimeError("Expected a Qt-free Flutter installation.")
        for package, path in (
            ("hug-flutter", "hug_flutter/build/linux/x64/release/bundle/hug_flutter"),
            ("hug-studio", "hug_studio/linux/hug_studio_flutter"),
        ):
            binary = distribution(package).locate_file(path)
            if not binary.is_file() or not os.access(binary, os.X_OK):
                raise RuntimeError(f"Missing or non-executable {package} Linux client.")
        os.environ["HUG_APP_RENDERER"] = "flutter"
    script = project / "file.py"
    script.write_text(SOURCE)
    if (
        run("run", NAME, "10") != "12.5"
        or run("run", NAME, "10", "--international") != "45.0"
    ):
        raise RuntimeError("Unexpected shipping quote.")
    (project / "imported").unlink()

    def assert_inert():
        if list(project.iterdir()) != [script] or script.read_text() != SOURCE:
            raise RuntimeError("Studio imported or changed the project.")

    launch(
        project,
        [CLI, "design", "--web", "--no-open", NAME],
        lambda line: web_preview(line, flutter=flutter),
    )
    assert_inert()
    if flutter:
        launch(project, [CLI, "web", "--no-open", NAME], quote)
        print(
            "Verified inert Flutter studio preview, Linux executables and live web quote."
        )
    else:
        launch(project, [sys.executable, "-IB", __file__, protocol, "--observe"])
        assert_inert()
        print("Verified shipping quotes and inert web and native Studio previews.")


if __name__ == "__main__":
    if not sys.flags.isolated or sys.prefix == sys.base_prefix:
        sys.exit("Use the staged environment's python -IB.")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    if sys.argv[2:] == ["--observe"]:
        observe(sys.argv[1])
    if len(sys.argv) != 2:
        sys.exit("Expected the protocol tag.")
    os.environ.pop("HUG_APP_RENDERER", None)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        project = Path(folder) / "shipping"
        project.mkdir()
        try:
            check(project, sys.argv[1])
        except (
            OSError,
            ImportError,
            subprocess.SubprocessError,
            ValueError,
            TypeError,
            KeyError,
            RuntimeError,
        ) as exc:
            sys.exit(
                str(exc)
                if isinstance(exc, RuntimeError)
                else "Staged Hug check failed."
            )
