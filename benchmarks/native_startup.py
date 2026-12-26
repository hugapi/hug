"""Measure fresh installed CLI processes and an offscreen Qt event loop on Linux."""

import argparse
import hashlib
import inspect
import json
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from importlib.metadata import distribution
from pathlib import Path
from time import perf_counter_ns

FIXTURE = Path(__file__).resolve().parents[1] / "examples/shipping/file.py"
CLI = Path(sysconfig.get_path("scripts")) / "hug"


def schedule(repeat=None):
    """Instrument the temporary package initializer, without importing the handler."""
    import json
    from time import perf_counter_ns as now

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
    )

    app = QApplication.instance() or QApplication([])
    timer = QTimer(app)
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    beats, calls = [], []
    timer.timeout.connect(lambda: beats.append(now()))

    def start():
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        weight = window.findChild(QLineEdit, "weight")
        abroad = window.findChild(QCheckBox, "international")
        button = window.findChild(QPushButton, "submit")
        result = window.findChild(QPlainTextEdit, "result")
        if not all(w.isVisible() and w.isEnabled() for w in (weight, abroad, button)):
            app.exit(1)
            return
        if repeat:
            abroad.click()
            repeat(window, weight, button, result)
            return
        ready = now()

        def finish():
            done = now()
            timer.stop()
            print(
                json.dumps(
                    {
                        "ready": ready,
                        "submit": submit,
                        "done": done,
                        "beats": beats,
                        "calls": calls,
                        "result": result.toPlainText(),
                        "visible": result.isVisible() and button.isEnabled(),
                    }
                ),
                flush=True,
            )
            window.close()

        result.textChanged.connect(
            lambda: result.toPlainText() and QTimer.singleShot(0, finish)
        )
        weight.setText("10")
        abroad.click()
        timer.start(10)
        submit = now()
        button.click()

    QTimer.singleShot(0, start)
    return app, calls


def project(root, slow):
    package = root / "parcel"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        inspect.getsource(schedule) + "\napp, calls = schedule()\n"
    )
    script = package / "file.py"
    if slow:
        marker = "    return weight"
        probe = """    from time import perf_counter_ns, sleep
    from . import calls
    begin = perf_counter_ns()
    sleep(0.25)
    calls.append([begin, perf_counter_ns()])
"""
        script.write_text(FIXTURE.read_text().replace(marker, probe + marker))
    else:
        shutil.copyfile(FIXTURE, script)
    return script


def sample(root, env, slow, *, cli=CLI, explicit=True, started=None):
    command = [cli, "ui", *(["--native"] if explicit else []), "calculate_shipping"]
    if started is None:
        started = perf_counter_ns()
    child = subprocess.run(
        command,
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    row = json.loads(child.stdout)
    for key in ("ready", "submit", "done"):
        row[key] -= started
    row["beats"] = [tick - started for tick in row["beats"]]
    row["calls"] = [[a - started, b - started] for a, b in row["calls"]]
    if (
        row["result"] != "45.0"
        or not row["visible"]
        or not 0 < row["ready"] <= row["submit"] < row["done"]
        or len(row["calls"]) != int(slow)
    ):
        raise RuntimeError("Invalid native interaction")
    return row


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def environment():
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("HUG_", "PYTHON", "QT_"))
        and k not in ("DISPLAY", "WAYLAND_DISPLAY")
    }
    env.update(HUG_PYTHON=sys.executable, PATH="", QT_QPA_PLATFORM="offscreen")
    return env


def main(count):
    from PySide6 import __version__
    from PySide6.QtCore import qVersion

    env = environment()
    wheel = json.loads(distribution("hug").read_text("direct_url.json"))
    report = {
        "system": platform.platform(),
        "python": platform.python_version(),
        "qt": qVersion(),
        "pyside": __version__,
        "hug": distribution("hug").version,
        "affinity": sorted(os.sched_getaffinity(0)),
        "wheel_sha256": wheel["archive_info"]["hashes"]["sha256"],
        "cli_sha256": digest(CLI),
        "driver_sha256": digest(Path(__file__)),
        "load_before": os.getloadavg(),
    }
    with tempfile.TemporaryDirectory() as work:
        for mode in ("shipping", "sleep"):
            root = Path(work) / mode
            script = project(root, mode == "sleep")
            report[mode + "_sha256"] = digest(script)
            report[mode] = [sample(root, env, mode == "sleep") for _ in range(count)]
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("Use at least one sample")
    main(args.samples)
