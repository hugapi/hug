"""Offscreen observer for disposable, known expense fixtures only."""

import time
import traceback
from pathlib import Path

from PySide6 import QtWidgets as qt
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest


def wait(condition):
    end = time.monotonic() + 5
    while not condition():
        if time.monotonic() >= end:
            raise AssertionError("The expected native control did not become ready.")
        QTest.qWait(10)


def field(form, name, value):
    line = form.findChild(qt.QLineEdit, name)
    line.setFocus()
    line.selectAll()
    QTest.keyClicks(line, str(value))
    return line


def choose(form, name, value):
    box = form.findChild(qt.QComboBox, name)
    box.setFocus()
    index = box.findText(value)
    assert index >= 0
    QTest.keyClick(box, Qt.Key.Key_Home)
    for _ in range(index):
        QTest.keyClick(box, Qt.Key.Key_Down)
    assert box.currentText() == value


def submit(form, invalid=None, *, denied=False):
    button = form.findChild(qt.QPushButton, "submit")
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    wait(button.isEnabled)
    status = form.findChild(qt.QLabel, "status").text()
    result = form.findChild(qt.QPlainTextEdit, "result")
    if denied:
        assert status == "Access required.", status
        assert button.hasFocus() and not result.isVisible()
        return None
    if invalid is not None:
        assert status == "Check your submission.", status
        assert invalid.hasFocus() and not result.isVisible()
        return invalid.accessibleDescription()
    assert status == "Done." and result.isVisible(), status
    return result.toPlainText()


def rows(table, count):
    wait(lambda: table.rowCount() == count)
    return [
        [table.item(i, j).text() for j in range(table.columnCount())]
        for i in range(count)
    ]


def personal(window, forms, mode):
    assert any(
        t.isVisible() and t.text() == "My travel and supplies"
        for t in window.findChildren(qt.QLabel)
    )
    assert set(forms) == {"Record expense", "Set category", "Show report"}
    table = window.findChild(qt.QTableWidget, "mine")
    assert [
        table.horizontalHeaderItem(i).text() for i in range(table.columnCount())
    ] == ["Id", "Purpose", "Amount Cents", "Status"]
    report = forms["Show report"]
    if mode == "totals":
        assert rows(table, 2) == [
            ["2", "Hotel", "50001", "Approved"],
            ["1", "Train", "50000", "Approved"],
        ]
        result = submit(report)
        assert "100,001 cents" in result and "Showing 2 of 2" in result, result
        assert "Taxi" not in result
        choose(report, "status", "Approved")
        choose(report, "category", "Travel")
        assert submit(report).splitlines() == [
            "Status Approved · Category Travel · 50,000 cents",
            "Travel  50,000 cents",
            "Showing 1 of 1",
            "#1 Approved · Travel · Filing revision 2 · 50,000 cents · Train",
        ]
        return

    wait(lambda: window.findChild(qt.QLabel, "mine.status").text() == "No entries yet.")
    record = forms["Record expense"]
    purpose = field(record, "purpose", "Train")
    amount = field(record, "amount_cents", -1)
    assert "nonnegative amount" in submit(record, amount)
    assert purpose.text() == "Train" and amount.text() == "-1"
    assert table.rowCount() == 0
    for i, (text, price) in enumerate([("Train", 50000), ("Hotel", 50001)], 1):
        field(record, "purpose", text)
        field(record, "amount_cents", price)
        assert f"Recorded expense {i}." in submit(record)
        assert purpose.hasFocus() and not purpose.text() and not amount.text()
        assert rows(table, i)[0] == [str(i), text, str(price), "Pending"]

    filing = forms["Set category"]
    number = field(filing, "expense_id", 1)
    choose(filing, "category", "Supplies")
    assert "Filing revision 1." in submit(filing)
    assert not number.text() and number.hasFocus()
    field(filing, "expense_id", 1)
    choose(filing, "category", "Travel")
    revision = filing.findChild(qt.QLineEdit, "filing_revision")
    assert "Filing changed" in submit(filing, revision)
    assert number.text() == "1"
    assert "Supplies · Filing revision 1" in submit(report)
    field(filing, "filing_revision", 1)
    assert "Filing revision 2." in submit(filing)
    choose(report, "status", "Pending")
    choose(report, "category", "Travel")
    result = submit(report)
    assert result.splitlines() == [
        "Status Pending · Category Travel · 50,000 cents",
        "Travel  50,000 cents",
        "Showing 1 of 1",
        "#1 Pending · Travel · Filing revision 2 · 50,000 cents · Train",
    ], result


def review(window, forms):
    assert set(forms) == {"Approve expense"}
    table = window.findChild(qt.QTableWidget, "eligible")
    assert [
        table.horizontalHeaderItem(i).text() for i in range(table.columnCount())
    ] == ["Id", "Purpose", "Amount Cents", "Submitted By"]
    assert rows(table, 1) == [["1", "Train", "50000", "alex"]]
    approve = forms["Approve expense"]
    for refused in (2, 3):
        number = field(approve, "expense_id", refused)
        submit(approve, denied=True)
        assert number.text() == str(refused)
    number = field(approve, "expense_id", 1)
    assert submit(approve) == "Approved"
    assert number.hasFocus() and not number.text()
    wait(
        lambda: (
            window.findChild(qt.QLabel, "eligible.status").text() == "No entries yet."
        )
    )
    assert table.rowCount() == 0
    field(approve, "expense_id", 1)
    submit(approve, denied=True)


def schedule(mode):
    app = qt.QApplication.instance() or qt.QApplication([])
    if app.platformName() != "offscreen" or not __debug__:
        raise RuntimeError("Use offscreen Qt with assertions enabled.")

    def drive():
        try:
            window = next(
                (
                    w
                    for w in app.topLevelWidgets()
                    if w.isVisible() and w.inherits("QScrollArea")
                ),
                None,
            )
            if not window:
                # The provider may still be running in the opening event loop.
                QTimer.singleShot(20, drive)
                return
            assert window.findChild(qt.QLabel, "accessStatus")
            assert not window.findChild(qt.QWidget, "_actor")
            forms = {
                b.text(): b.parentWidget()
                for b in window.findChildren(qt.QPushButton, "submit")
            }
            if mode == "review":
                review(window, forms)
            elif mode == "link":
                link = window.findChild(qt.QPushButton, "link.unavailable")
                assert not link.isEnabled() and "unavailable on desktop" in link.text()
                assert "Approve expense" not in forms
            else:
                personal(window, forms, mode)
            Path("checked").write_text(mode, encoding="utf-8")
        except Exception:  # noqa: BLE001 - report a Qt callback failure to the test
            traceback.print_exc()
            app.exit(1)
        else:
            app.quit()

    def prompt():
        try:
            dialog = app.activeModalWidget()
            entry = dialog.findChild(qt.QLineEdit, "authorization")
            assert entry.echoMode() == qt.QLineEdit.EchoMode.Password
            # The original provider reads the fictional operator account.
            # This text satisfies only the guard prompt's nonempty input check.
            QTest.keyClicks(entry, "fixture")
            QTest.keyClick(entry, Qt.Key.Key_Return)
            QTimer.singleShot(20, drive)
        except Exception:  # noqa: BLE001 - stop this private modal loop on failure
            traceback.print_exc()
            app.exit(1)

    QTimer.singleShot(0, prompt)
    return app
