"""Check trusted protocol 24, 25 or 26 Hug and Studio wheels offline, without editing the project."""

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
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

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
    html = opened["html"]
    if (
        opened["name"] != NAME
        or "<form" in html
        or not all(f'name="{field}"' in html for field in ("weight", "international"))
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


def verify(core, studio, qt):
    paths = [core, studio, *qt]
    names = ["hug", "hug_studio", *(["pyside6_essentials", "shiboken6"] if qt else [])]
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
        env.update(HUG_PYTHON=str(python), QT_QPA_PLATFORM="offscreen")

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
            *(p.resolve() for p in qt),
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
        if not protocol.endswith(("+protocol.24", "+protocol.25", "+protocol.26")):
            raise RuntimeError("Expected Hug protocol 24, 25 or 26.")
        launch([cli, "design", "--web", "--no-open", NAME], project, env, native=False)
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
            flags = [] if protocol.endswith("+protocol.26") else ["--native"]
            launch([cli, "design", *flags, NAME], project, env, native=True)
        if list(project.iterdir()) != [script] or script.read_bytes() != source:
            raise RuntimeError("The preview imported or modified the project.")
    return {
        "wheels": hashes,
        "protocol": protocol,
        "web": "ready",
        "native": "ready" if qt else "not requested",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("core", type=Path)
    parser.add_argument("studio", type=Path)
    parser.add_argument(
        "--qt", nargs=2, type=Path, metavar=("ESSENTIALS", "SHIBOKEN"), default=[]
    )
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.core, args.studio, args.qt), indent=2))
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
