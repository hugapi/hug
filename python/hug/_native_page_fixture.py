"""Exercise a single linked form and table in the disposable offscreen child."""

import time

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QCheckBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
)

from . import _desktop, _desktop_page, _page_case
from ._native_fixture import _fill, _named


def _observed(table, controls, focus):
    rows = table.rows
    columns = list(table.columns)
    if rows.columnCount() != len(columns) or any(
        rows.horizontalHeaderItem(i).text() != name.replace("_", " ").title()
        or rows.isColumnHidden(i)
        for i, name in enumerate(columns)
    ):
        return None
    return {
        "fields": {
            name: widget.isChecked()
            if isinstance(widget, QCheckBox)
            else _desktop._value(widget)
            for name, widget in controls.items()
        },
        "focus": next((k for k, widget in controls.items() if focus is widget), None),
        "table": rows.objectName(),
        "columns": columns,
        "rows": [
            {key: rows.item(i, j).text() for j, key in enumerate(columns)}
            for i in range(rows.rowCount())
        ],
    }


def run(app, factory, await_result, case) -> bool:
    root = _desktop_page.prepare_page(factory, await_result)
    action, _ = _page_case.validate_tree(root, case)
    _, name, doc, fields = action[2]
    description = _desktop._describe(name, doc, fields, {})
    fields = description["fields"]
    types = {
        "checkbox": QCheckBox,
        "text": QLineEdit,
        "email": QLineEdit,
        "textarea": QPlainTextEdit,
        "integer": QLineEdit,
        "number": QLineEdit,
    }
    if case["draft"].keys() != {f["name"] for f in fields} or any(
        f["nullable"]
        or f["control"] not in types
        or (f["control"] == "checkbox") != (type(case["draft"][f["name"]]) is bool)
        for f in fields
    ):
        return False
    page = _desktop_page.render_page(root)
    try:
        button = page.findChild(QPushButton, "submit")
        form = button.parentWidget()
        table = page.findChild(_desktop_page._Table)
        read = table.read
        reads = 0

        def observe(*args):
            nonlocal reads
            reads += 1
            return read(*args)

        def settled():
            # The fixture parent bounds the process. Yield to the action and
            # reader threads while Qt delivers their completions.
            app.processEvents()
            while form.property("hugPending") or table.loading:
                time.sleep(0.005)
                app.processEvents()
            table.timer.stop()  # A periodic poll must never count as a linked refresh.
            return not (table.denied or table.failures or table.stale)

        table.read = observe
        page.show()
        page.activateWindow()
        if not settled() or reads != 1:
            return False
        controls = {}
        for field in fields:
            key = field["name"]
            widget = form.findChild(types[field["control"]], key)
            if not widget or not widget.isEnabled() or not widget.isVisible():
                return False
            controls[key] = widget
        controls[fields[0]["name"]].setFocus()
        if not _fill(fields, case["draft"]) or not _named(
            button, action[3] or description["button"]
        ):
            return False
        QTest.keyClick(button, Qt.Key.Key_Space)
        if (
            not settled()
            or reads != 2
            or form.findChild(QLabel, "status").text() not in ("Saved.", "Done.")
        ):
            return False
        return _page_case.check(
            _observed(table, controls, app.focusWidget()), case["expect"]
        )
    finally:
        page.close()
