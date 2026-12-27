"""Check trusted protocol 24–28 Hug and Studio wheels offline, without editing the project."""

import argparse
import hashlib
import inspect
import json
import os
import runpy
import subprocess
import sys
import tempfile
import time
import venv
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
clean_environment = runpy.run_path(str(ROOT / "tools/check_wheel.py"))[
    "clean_environment"
]
server_process = runpy.run_path(str(ROOT / "tests/test_runtime.py"))["server_process"]
NAME = "calculate_shipping"


def watch_window():
    """Run only in the disposable editor venv, before the native launch."""
    import os
    from pathlib import Path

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
                    Path(os.environ["PAIR_READY"]).touch()
                    window.close()
                    return
            QTimer.singleShot(30, verify)

        QTimer.singleShot(0, verify)
        return original()

    QApplication.exec = staticmethod(start)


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


def web_preview(line):
    url = urlsplit(line)
    if (
        url.scheme != "http"
        or url.hostname != "127.0.0.1"
        or not url.port
        or url.netloc != f"127.0.0.1:{url.port}"
        or not url.fragment
    ):
        raise RuntimeError("Expected Studio's loopback launch URL.")
    conn = HTTPConnection(url.hostname, url.port, timeout=5)
    try:
        conn.request(
            "POST",
            "/api",
            json.dumps({"op": "open", "target": 0}),
            {
                "Content-Type": "application/json",
                "X-GuiBuilder": url.fragment,
                "Origin": f"http://{url.netloc}",
            },
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Studio did not open the shipping project.")
        opened = json.loads(response.read())
    finally:
        conn.close()
    preview = ShippingPreview()
    preview.feed(opened["html"])
    preview.close()
    if (
        opened["name"] != NAME
        or preview.fields
        not in (
            [("weight", "text", "decimal"), ("international", "checkbox", None)],
            # Older protocol 26 studios used the browser's number control.
            [("weight", "number", None), ("international", "checkbox", None)],
        )
        or preview.buttons != [True]
    ):
        raise RuntimeError("Expected the inert shipping preview in Studio.")


def launch(command, project, env, *, native):
    root = project.parent
    output = root / "stdout"
    with server_process(
        command, cwd=project, output=output, errors=root / "stderr", env=env
    ) as child:
        if native:
            if child.wait(timeout=20) != 0 or not (root / "ready").is_file():
                raise RuntimeError("Native Studio did not show the shipping controls.")
            return
        deadline = time.monotonic() + 15
        while child.poll() is None and time.monotonic() < deadline:
            line = output.read_bytes()
            if b"\n" in line:
                web_preview(line.splitlines()[0].decode())
                return
            time.sleep(0.02)
        raise RuntimeError("Studio did not start. Check the wheel pair and protocol.")


def verify(core, studio, qt, *, flutter=None):
    if flutter and (qt or sys.platform != "linux"):
        raise ValueError("Use a dedicated Linux Flutter installation.")
    paths = [core, studio, *qt]
    names = ["hug", "hug_studio", *(["pyside6_essentials", "shiboken6"] if qt else [])]
    if flutter:
        paths.append(flutter)
        names.append("hug_flutter")
    hashes = {}
    for path, name in zip(paths, names, strict=True):
        if path.suffix != ".whl" or path.name.split("-")[0].lower() != name:
            raise RuntimeError(f"Expected a local {name} wheel.")
        with path.open("rb") as stream:
            hashes[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    with tempfile.TemporaryDirectory(prefix="hug pair ") as temp:
        root = Path(temp).resolve()
        project = root / "shipping"
        project.mkdir()
        source = (
            b'from pathlib import Path\nPath("imported").touch()\n\n'
            + (ROOT / "examples/shipping/file.py").read_bytes()
        )
        script = project / "file.py"
        script.write_bytes(source)
        directory = root / "installed"
        venv.EnvBuilder(with_pip=False).create(directory)
        scripts = directory / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python = scripts / f"python{suffix}"
        cli = scripts / f"hug{suffix}"
        env = clean_environment(directory, scripts)
        env["QT_QPA_PLATFORM"] = "offscreen"

        def run(*args):
            return subprocess.check_output(
                args, cwd=root, env=env, timeout=90, stderr=subprocess.PIPE, text=True
            ).strip()

        pip = (
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "--python",
            python,
        )
        extra = "[studio,native]" if qt else "[studio]"
        run(
            *pip,
            "install",
            "--report",
            "install.json",
            "--no-index",
            "--only-binary=:all:",
            f"{core.resolve()}{extra}",
            f"{studio.resolve()}" + ("[native]" if qt else ""),
            *(p.resolve() for p in paths[2:]),
        )
        report = json.loads((root / "install.json").read_bytes())
        installed = [
            entry["download_info"]["archive_info"]["hashes"]["sha256"]
            for entry in report["install"]
        ]
        if sorted(installed) != sorted(hashes.values()):
            raise RuntimeError("pip did not install exactly the requested wheel bytes.")
        run(*pip, "check")
        protocol = run(cli, "--protocol")
        tag = protocol.partition("+protocol.")[2]
        if tag not in {"24", "25", "26", "27", "28"}:
            raise RuntimeError("Expected Hug protocol 24, 25, 26, 27 or 28.")
        if flutter:
            subprocess.run(
                [python, "-IB", ROOT / "tools/beta/smoke.py", protocol],
                cwd=root,
                env=env,
                timeout=60,
                check=True,
            )
            subprocess.run(
                ["/usr/bin/python3", "-IB", ROOT / "flutter/check_native_pair.py", cli],
                cwd=root,
                env=env,
                timeout=120,
                check=True,
            )
        else:
            launch(
                [cli, "design", "--web", "--no-open", NAME], project, env, native=False
            )
        if qt:
            env["PAIR_READY"] = str(root / "ready")
            site = Path(
                run(
                    python,
                    "-I",
                    "-c",
                    "import sysconfig; print(sysconfig.get_path('purelib'))",
                )
            )
            with (site / "sitecustomize.py").open("x", encoding="utf-8") as stream:
                stream.write(inspect.getsource(watch_window) + "\nwatch_window()\n")
            flags = ["--native"] if tag in {"24", "25"} else []
            launch([cli, "design", *flags, NAME], project, env, native=True)
        if list(project.iterdir()) != [script] or script.read_bytes() != source:
            raise RuntimeError("The preview imported or modified the project.")
    return {
        "wheels": hashes,
        "protocol": protocol,
        "web": "ready",
        "native": "ready" if qt or flutter else "not requested",
    }


def owner_kit(output, core, studio, report):
    """Package the checked Linux pair and disposable examples, excluding Qt."""
    protocol = report["protocol"]
    if (
        protocol
        not in {
            "3.0.0-alpha.2+protocol.26",
            "3.0.0-alpha.2+protocol.27",
            "3.0.0-alpha.2+protocol.28",
        }
        or report["native"] != "ready"
        or report["web"] != "ready"
        or not all(p.name.endswith("-linux_x86_64.whl") for p in (core, studio))
    ):
        raise RuntimeError(
            "The owner kit requires both Linux x86-64 previews on protocol 26, 27 or 28."
        )
    if protocol.endswith(".26"):
        guide = (ROOT / "research/studio-pair26.md").read_bytes()
        _, instructions, _ = guide.split(b"<!-- owner-guide -->")
    else:
        instructions = (ROOT / "packaging/owner-guide.md").read_bytes()
        instructions = instructions.replace(b"{{protocol}}", protocol.encode())
    if protocol.endswith(".28"):
        instructions += (
            b"\n## Compare four shipping examples\n\n"
            b"From the kit root, run `cd quotes` and follow [the walkthrough](quotes/README.md). "
            b"Try `hug test quote_shipping --example International` "
            b"to check the expected price of 45.0.\n"
        )
    files = {"README.md": instructions.strip() + b"\n", "blank/": b""}
    for name in (
        "shipping/file.py",
        "shipping/file.calculate_shipping.hug.json",
        "board/board.py",
        "library/books.py",
    ):
        files[name] = (ROOT / "examples" / name).read_bytes()
    if protocol.endswith(".28"):
        for name in ("README.md", "file.py", "file.quote_shipping.hug.json"):
            files["quotes/" + name] = (ROOT / "examples/quotes" / name).read_bytes()
    for wheel in (core, studio):
        data = wheel.read_bytes()
        if hashlib.sha256(data).hexdigest() != report["wheels"][wheel.name]:
            raise RuntimeError("A wheel changed after verification.")
        files["wheelhouse/" + wheel.name] = data
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in files.items()
        if not name.endswith("/")
    ).encode()
    with ZipFile(output, "x") as archive:
        for name, data in files.items():
            item = ZipInfo(name)
            item.create_system = 3
            item.external_attr = (
                (0o40700 << 16) | 0x10 if item.is_dir() else 0o100600 << 16
            )
            archive.writestr(item, data)
    return hashlib.sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("core", type=Path)
    parser.add_argument("studio", type=Path)
    parser.add_argument(
        "--qt", nargs=2, type=Path, metavar=("ESSENTIALS", "SHIBOKEN"), default=[]
    )
    parser.add_argument(
        "--owner-kit",
        type=Path,
        metavar="NEW.zip",
        help="Build a private Linux x86-64 walkthrough after both previews pass.",
    )
    args = parser.parse_args()
    try:
        report = verify(args.core, args.studio, args.qt)
        if args.owner_kit:
            report["kit_sha256"] = owner_kit(
                args.owner_kit, args.core, args.studio, report
            )
        print(json.dumps(report, indent=2))
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(
            1,
            f"Pair verification failed: {exc if isinstance(exc, RuntimeError) else type(exc).__name__}\n",
        )
