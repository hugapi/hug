"""Time one static review, one trusted assertion and a Qt example load on Linux."""

import argparse
import inspect
import json
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns as now

START = runpy.run_path(str(Path(__file__).with_name("native_startup.py")))
TARGET = "parcel/file.py:shipping"
SOURCE = """from pathlib import Path
from time import perf_counter_ns
import hug

AUDIT = Path({root!r})
(AUDIT / "imported").touch()

@hug.example(weight=5).named("Nearby").returns(6.25)
@hug.example(weight=10, international=True).named("International").returns(45.0)
def shipping(weight: float, international: bool = False):
    with (AUDIT / "calls").open("a") as log:
        print(weight, international, perf_counter_ns(), file=log)
    return weight * (4.5 if international else 1.25)
"""


def schedule():
    from pathlib import Path
    from time import perf_counter_ns as tick

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
    )

    app = QApplication.instance()

    def drive():
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        choice = window.findChild(QComboBox, "@examples")
        load = window.findChild(QPushButton, "@loadExample")
        weight = window.findChild(QLineEdit, "weight")
        abroad = window.findChild(QCheckBox, "international")
        submit = window.findChild(QPushButton, "submit")
        result = window.findChild(QPlainTextEdit, "result")
        if choice.currentText() != "Nearby" or not load.isVisible():
            return app.exit(1)
        choice.setFocus()
        app.processEvents()
        if not choice.hasFocus():
            return app.exit(1)
        ready = tick()
        QTest.keyClick(choice, Qt.Key.Key_Down)
        if choice.currentText() != "International" or weight.text():
            return app.exit(1)
        QTest.keyClick(choice, Qt.Key.Key_Tab)
        if not load.hasFocus():
            return app.exit(1)
        QTest.keyClick(load, Qt.Key.Key_Space)
        if weight.text() != "10" or not abroad.isChecked() or not weight.hasFocus():
            return app.exit(1)
        loaded = tick()
        if result.toPlainText() or Path("calls").exists():
            return app.exit(1)

        def finish():
            if not result.isVisible() or result.toPlainText() != "45.0":
                return app.exit(1)
            print(ready, loaded, sent, tick(), flush=True)
            window.close()

        result.textChanged.connect(
            lambda: result.toPlainText() and QTimer.singleShot(0, finish)
        )
        submit.setFocus()
        sent = tick()
        QTest.keyClick(submit, Qt.Key.Key_Space)

    QTimer.singleShot(0, drive)


def run(root, *args):
    env = START["environment"]()
    start = now()
    completed = subprocess.run(
        [START["CLI"], *args],
        env=env,
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    end = now()
    return start, end, completed.stdout


def invocation(root):
    (root / "imported").unlink()
    calls = root / "calls"
    weight, abroad, invoked = calls.read_text().split()
    calls.unlink()
    if (float(weight), abroad) != (10, "True"):
        raise ValueError("Wrong case invoked")
    return int(invoked)


def reviewed(root):
    args = ("test", TARGET, "--interfaces")
    start, end, response = run(root, *args, "--plan")
    plan = json.loads(response)
    if plan["executed"] or (root / "imported").exists() or (root / "calls").exists():
        raise ValueError("Planning ran project code")
    results = {"plan": end - start}
    for adapter in ("cli", "native"):
        start, end, response = run(
            root,
            *args,
            "--case",
            "2",
            "--adapter",
            adapter,
            "--review",
            plan["revision"],
            "--json",
        )
        invoked = invocation(root)
        if not start < invoked < end or json.loads(response) != {
            "version": 1,
            "case": 2,
            "adapter": adapter,
            "passed": True,
        }:
            raise ValueError("Reviewed case failed")
        results[f"reviewed_{adapter}"] = end - start
        results[f"reviewed_{adapter}_before_call"] = invoked - start
    return results


def sample(root):
    start, end, response = run(root, "inspect", TARGET, "--json", "--examples")
    example = json.loads(response)["examples"]
    selected = example["cases"][1]
    if (
        (root / "imported").exists()
        or (root / "calls").exists()
        or example["issues"]
        or selected["name"] != "International"
        or selected["inputs"] != {"weight": 10, "international": True}
        or selected["expectation"] != {"kind": "returns", "value": 45.0}
    ):
        raise ValueError("Static example review changed")
    begin, done, response = run(root, "test", TARGET, "--example", selected["name"])
    invoked = invocation(root)
    if "PASS" not in response or not begin < invoked < done:
        raise ValueError("Trusted assertion failed")
    flag = root / "desktop"
    flag.touch()
    launched, exited, response = run(root, "ui", TARGET)
    flag.unlink()
    ready, loaded, sent, shown = map(int, response.split())
    called = invocation(root)
    if not launched < ready <= loaded <= sent < called < shown < exited:
        raise ValueError("Unexpected Qt timing order")
    return {
        "review": end - start,
        "assertion": done - begin,
        "cli_before_call": invoked - begin,
        "qt_ready": ready - launched,
        "qt_loaded": loaded - launched,
        "load_keys": loaded - ready,
        "submit_to_result": shown - sent,
        "qt_before_call": called - sent,
        **reviewed(root),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("Choose 1–100 samples.")
    from PySide6.QtCore import qVersion

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        package = root / "parcel"
        package.mkdir()
        (package / "file.py").write_text(SOURCE.format(root=str(root)))
        (package / "__init__.py").write_text(
            inspect.getsource(schedule)
            + '\nfrom pathlib import Path\nif Path("desktop").exists(): schedule()\n'
        )
        fixture = {
            "version": 1,
            "cases": [
                {"example": "Nearby", "adapters": ["python"]},
                {
                    "cli": ["10", "--international"],
                    "native": {"weight": "10", "international": True},
                    "expect": 45.0,
                },
            ],
        }
        (package / "file.shipping.hug.json").write_text(json.dumps(fixture))
        rows = [sample(root) for _ in range(args.samples)]
    print(
        json.dumps(
            {
                "python": sys.version.split()[0],
                "qt": qVersion(),
                "cpus": sorted(os.sched_getaffinity(0)),
                "cli": START["digest"](START["CLI"]),
                "driver": START["digest"](Path(__file__)),
                "samples_ns": rows,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
