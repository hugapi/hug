"""Test package initializer for a trusted local issue desk, with offscreen Qt only."""

import os
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

if os.environ.get("QT_QPA_PLATFORM") != "offscreen" or __name__ != "reception":
    raise RuntimeError("Run native_issue.py with an offscreen display.")

import desk
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QWidget,
)

qt = QApplication.instance() or QApplication([])
case = os.environ["ISSUE_CASE"]
key = Qt.Key
first = ["1", "Lobby display", "open", "1"]
second = ["2", "Lift", "open", "1"]


def account(name):
    return SimpleNamespace(authorization="Bearer " + os.environ["TRIAGE_TRIAL_" + name])


def wait(check):
    end = monotonic() + 4
    while not check():
        if monotonic() >= end:
            raise AssertionError("Expected desktop state did not arrive")
        QTest.qWait(10)


def press(button):
    wait(button.isEnabled)
    QTest.keyClick(button, key.Key_Space)


def run(window):
    table = window.findChild(QTableWidget)
    submit = window.findChild(QPushButton, "submit")
    assert not window.findChild(QWidget, "_actor")
    assert [
        table.horizontalHeaderItem(i).text() for i in range(table.columnCount())
    ] == ["Number", "Title", "Status", "Revision"]

    def rows(expected):
        def values():
            return [
                [table.item(i, j).text() for j in range(4)]
                for i in range(table.rowCount())
            ]

        wait(lambda: values() == expected)

    def field(name):
        return window.findChild(QLineEdit, name)

    # Seed through the original provider and writer, then refresh the desktop.
    def report(user, title):
        desk.submit(
            title, user.lower() + "@example.org", _actor=desk.reporter(account(user))
        )

    if case == "report":
        report("SAM", "Lift")
        press(window.findChild(QPushButton, "mine.refresh"))
        wait(
            lambda: window.findChild(QLabel, "mine.status").text() == "No entries yet."
        )
        assert submit.text() == "Open report"
        title, contact = field("title"), field("contact")
        QTest.keyClicks(title, "Lobby display")
        QTest.keyClicks(contact, "lin@example.org")
        press(submit)
        rows([["2", "Lobby display", "open", "1"]])
        assert not title.text() and not contact.text() and title.hasFocus()
        [theirs] = desk.mine(_actor=desk.reporter(account("SAM")))
        assert theirs["title"] == "Lift" and "contact" not in theirs
        return

    report("LIN", "Lobby display")
    report("SAM", "Lift")
    press(window.findChild(QPushButton, "worklist.refresh"))
    rows([first, second])
    assert submit.text() == "Update status"
    status = window.findChild(QComboBox, "status")
    filters = window.findChild(QComboBox, "filter.worklist.status")
    apply = window.findChild(QPushButton, "worklist.apply")
    result = window.findChild(QPlainTextEdit, "result")
    actor = desk.reviewer(account("ADA"))
    field("number").setText("1")
    field("revision").setText("1")
    status.setCurrentText("resolved")
    filters.setCurrentText("all")
    press(apply)
    rows([first, second])
    assert field("revision").text() == field("number").text() == "1"
    assert status.currentText() == "resolved"

    # An independent reviewer updates the record after the form was filled.
    desk.update(1, 1, "investigating", _actor=actor)
    press(submit)
    wait(lambda: "No change." in result.toPlainText())
    rows([["1", "Lobby display", "investigating", "2"], second])
    field("revision").setText("2")
    press(submit)
    rows([["1", "Lobby display", "resolved", "3"], second])

    field("revision").setText("3")
    status.setCurrentText("investigating")
    Path("review-paused").touch()
    press(submit)
    wait(lambda: window.windowTitle() == "Access required")
    assert not submit.isVisible() and not table.isVisible()
    assert not table.rowCount()
    [item] = desk.mine(_actor=desk.reporter(account("LIN")))
    assert item["status"] == "resolved" and item["revision"] == 3


def exercise():
    try:
        windows = [
            w
            for w in qt.topLevelWidgets()
            if w.isVisible() and w.inherits("QScrollArea")
        ]
        if not windows:
            QTimer.singleShot(10, exercise)
            return
        [window] = windows
        run(window)
        wait(
            lambda: (
                not any(w.property("hugPending") for w in window.findChildren(QWidget))
            )
        )
        assert window.close()
        Path("checked").touch()
        qt.exit(0)
    except Exception:  # noqa: BLE001 - release the child event loop after a failed check
        import traceback

        traceback.print_exc()
        qt.exit(1)


def sign_in():
    prompt = qt.activeModalWidget()
    try:
        entry = prompt.findChild(QLineEdit, "authorization")
        assert entry.echoMode() == QLineEdit.EchoMode.Password and not entry.text()
        if case == "cancel":
            QTest.keyClick(entry, key.Key_Escape)
        else:
            entry.setText(account(os.environ["ISSUE_ROLE"]).authorization)
            QTest.keyClick(entry, key.Key_Return)
        Path("prompted").touch()
        if case in ("report", "review"):
            QTimer.singleShot(10, exercise)
    except Exception:  # noqa: BLE001 - release the child event loop after a failed check
        if prompt:
            prompt.reject()


QTimer.singleShot(0, sign_in)
