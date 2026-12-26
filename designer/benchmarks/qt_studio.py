"""Measure installed native editing in an existing offscreen QApplication."""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
import tomllib
from contextlib import contextmanager
from functools import partial
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns, sleep

from hug import _desktop
from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QEvent, Qt, qVersion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
)

from hug_studio import canvas, desktop, session

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from startup import DESIGNER, HUG, NAME, TESTS, summarize
from test_runtime import EXAMPLES, protocol_args, source_argument

SIZE = (1180, 760)
LABEL = "Weight (kg)"
SHIPPING = EXAMPLES / "shipping/file.py"


def project(fields):
    middle = [f"extra_{i:04}" for i in range(fields - 2)]
    parameters = "".join(f"{name}: str, " for name in middle)
    source = SHIPPING.read_bytes().replace(
        b"international:", parameters.encode() + b"international:"
    )
    source += (
        b'\nfrom pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
    )
    return source, ["weight", *middle, "international"]


def wait_for(check):
    deadline = perf_counter_ns() + 20_000_000_000
    while perf_counter_ns() < deadline:
        QApplication.processEvents()
        if check():
            # Let queued layout and scroll events settle, then verify again.
            QApplication.processEvents()
            if check():
                return
        # Release the GIL while the Python pipe reader is working.
        sleep(0.001)
    raise TimeoutError("Expected editor state did not appear")


def selected(w, key, label):
    if w.saving or w.pending or w.preview_timer.isActive() or w.selection != key:
        return False
    item = w.rows[key]
    if w.tree.currentItem() is not item or item.text(0) != label:
        return False
    edit = w.inspector.widget().findChild(QLineEdit, "prop-label")
    if (
        not edit
        or not edit.isVisible()
        or not edit.isEnabled()
        or edit.isReadOnly()
        or edit.text() != label
    ):
        return False
    # Use the canvas' index so measurement adds no full-tree lookup.
    widget, handle = w.canvas._handles[key]
    caption = widget.findChild(QCheckBox, key) or widget.findChild(QLabel)
    viewport = w.canvas.viewport()
    point = handle.mapTo(viewport, handle.rect().center())
    return (
        handle.isChecked()
        and handle.accessibleName() == label
        and caption.isVisible()
        and caption.text().removesuffix(" (required)") == label
        and viewport.childAt(point) is handle
    )


def check_canvas(w, names):
    handles = w.canvas._handles
    if [k for k in handles if not k.startswith("@")] != names or any(
        handles[k][0].isEnabled() for k in [*names, "@button"]
    ):
        raise ValueError("Incorrect or active canvas")


@contextmanager
def window(args):
    with session.Session(DESIGNER, args, native=True) as child:
        w = desktop.Studio(child)
        w.resize(*SIZE)
        w.show()
        try:
            yield w
        finally:
            # Never trigger a discard prompt if verification failed mid-edit.
            w.watch.stop()
            w.preview_timer.stop()
            w.hide()
            w.pool.waitForDone()
            w.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def edit(w, settings, names, row):
    for step, key, label in [
        ("select_last", "international", "International"),
        ("select_first", "weight", "Weight"),
    ]:
        start = perf_counter_ns()
        item = w.rows[key]
        w.tree.scrollToItem(item)
        point = w.tree.visualItemRect(item).center()
        QTest.mouseClick(w.tree.viewport(), Qt.MouseButton.LeftButton, pos=point)
        wait_for(partial(selected, w, key, label))
        row[step] = perf_counter_ns() - start

    field = w.inspector.widget().findChild(QLineEdit, "prop-label")
    start = perf_counter_ns()
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, LABEL)
    wait_for(lambda: selected(w, "weight", LABEL))
    row["edit_preview"] = perf_counter_ns() - start

    for step, action, label in [
        ("undo", w.undo_action, "Weight"),
        ("redo", w.redo_action, LABEL),
    ]:
        start = perf_counter_ns()
        action.trigger()
        wait_for(partial(selected, w, "weight", label))
        row[step] = perf_counter_ns() - start

    start = perf_counter_ns()
    w.review_action.trigger()
    wait_for(lambda: QApplication.activeModalWidget() is not None)
    dialog = QApplication.activeModalWidget()
    diff = dialog.findChild(QPlainTextEdit)
    save = dialog.findChild(QDialogButtonBox).button(
        QDialogButtonBox.StandardButton.Save
    )
    if (
        not diff.isReadOnly()
        or f'label = "{LABEL}"' not in diff.toPlainText()
        or not save.isEnabled()
    ):
        raise ValueError("Missing reviewed override")
    row["review"] = perf_counter_ns() - start
    if settings.exists():
        raise ValueError("Wrote settings before approval")

    start = perf_counter_ns()
    QTest.mouseClick(save, Qt.MouseButton.LeftButton)
    wait_for(lambda: not w.draft.dirty and selected(w, "weight", LABEL))
    row["save"] = perf_counter_ns() - start
    check_canvas(w, names)


def trial(count, row):
    source, names = project(count)
    with tempfile.TemporaryDirectory(prefix="hug studio qt ") as folder:
        root = Path(folder)
        script, settings = root / "file.py", root / "file.hug.toml"
        script.write_bytes(source)
        args = [
            "--source",
            source_argument(script),
            "--function",
            NAME,
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        for step, label in [("open", "Weight"), ("reopen", LABEL)]:
            start = perf_counter_ns()
            with window(args) as w:
                wait_for(partial(selected, w, "weight", label))
                row[step] = perf_counter_ns() - start
                check_canvas(w, names)
                if step == "open":
                    edit(w, settings, names, row)
            if (
                set(root.iterdir()) != {script, settings}
                or script.read_bytes() != source
            ):
                raise ValueError("Unexpected import or file change")
            if tomllib.loads(settings.read_text(encoding="utf-8")) != {
                NAME: {"fields": {"weight": {"label": LABEL}}}
            }:
                raise ValueError("Unexpected saved overrides")


def environment():
    files = [
        DESIGNER,
        HUG,
        Path(__file__),
        HERE / "startup.py",
        TESTS / "test_runtime.py",
        SHIPPING,
        *(Path(m.__file__) for m in (canvas, desktop, session, _desktop)),
    ]
    return {
        "system": platform.platform(),
        "python": platform.python_version(),
        "qt": qVersion(),
        "pyside": pyside_version,
        "hug": version("hug"),
        "hug_studio": version("hug-studio"),
        "window": SIZE,
        "style": QApplication.style().objectName(),
        "platform": QApplication.platformName(),
        "pixel_ratio": QApplication.primaryScreen().devicePixelRatio(),
        "protocol": protocol_args()[1],
        "logical_cpus": os.cpu_count(),
        "affinity": sorted(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else None,
        "sha256": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--fields", type=int, nargs="+", default=[2, 200, 1000])
    args = parser.parse_args()
    if (
        args.samples < 1
        or min(args.fields) < 2
        or len(set(args.fields)) != len(args.fields)
    ):
        parser.error(
            "Choose positive samples and distinct sizes of at least two fields."
        )
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(["hug studio benchmark"])
    if app.platformName() != "offscreen":
        parser.error("Use an offscreen display.")
    app.setApplicationName("hug studio")
    app.setQuitOnLastWindowClosed(False)
    info = environment()
    if hasattr(os, "getloadavg"):
        info["load_start"] = os.getloadavg()
    samples = {n: [] for n in args.fields}
    errors = []
    for index in range(-1 if args.samples > 1 else 0, args.samples):
        for count in samples if index % 2 == 0 else reversed(samples):
            row = {}
            try:
                trial(count, row)
            except (OSError, RuntimeError, ValueError, KeyError, AttributeError) as exc:
                errors.append(
                    {
                        "fields": count,
                        "trial": index + 1,
                        "completed": list(row),
                        "error": type(exc).__name__,
                    }
                )
                continue
            if index >= 0:
                samples[count].append(row)
    if hasattr(os, "getloadavg"):
        info["load_end"] = os.getloadavg()
    print(
        json.dumps(
            {
                "environment": info,
                "smoke": args.samples < 100,
                "requested": args.samples,
                "errors": errors,
                "milliseconds": {
                    n: summarize(rows) for n, rows in samples.items() if rows
                },
                "samples_ns": samples,
            },
            indent=2,
        )
    )
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
