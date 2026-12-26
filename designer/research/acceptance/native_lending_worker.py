"""Drive a trusted copy of the saved site under hug ui --native."""

import traceback
from pathlib import Path
from time import monotonic

from PySide6 import QtWidgets as qt
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest


def observe():
    app = qt.QApplication.instance() or qt.QApplication([])
    if app.platformName() != "offscreen" or not __debug__:
        raise RuntimeError("Use Qt offscreen with assertions enabled.")

    def wait(check):
        deadline = monotonic() + 6
        while monotonic() < deadline:
            if check():
                return
            QTest.qWait(10)
        raise AssertionError("The expected desk state never appeared.")

    def press(button):
        assert button.isEnabled()
        button.setFocus()
        QTest.keyClick(button, Qt.Key.Key_Space)

    def run(window):
        def current(kind, name=""):
            found = [
                w
                for w in window.findChildren(kind)
                if w.isVisible() and (not name or w.objectName() == name)
            ]
            assert len(found) == 1, (name, len(found))
            return found[0]

        def rows():
            table = current(qt.QTableWidget)
            assert [
                table.horizontalHeaderItem(i).text() for i in range(table.columnCount())
            ] == ["Tool", "Status"]
            return [
                [table.item(i, j).text() for j in range(2)]
                for i in range(table.rowCount())
            ]

        def first(status):
            wait(
                lambda: rows() == [["Bike pump", "Available"], ["Fruit picker", status]]
            )

        def move(action):
            key = current(qt.QTableWidget).objectName()
            press(current(qt.QPushButton, key + "." + action))

        def navigate(path):
            link = current(qt.QPushButton, "link." + path)
            press(link)
            wait(lambda: link.accessibleDescription() == "Current page")
            labels = [w.text() for w in window.findChildren(qt.QLabel) if w.isVisible()]
            assert labels.count("Ask the desk lead for help.") == 1
            assert ("Attach a note and tell the desk lead." in labels) == (
                path == "/returns"
            )
            assert "naming a borrower" not in " ".join(labels)

        def submit(action, slip_number, *, denied=False):
            tool = current(qt.QComboBox, "tool")
            tool.setCurrentText("Fruit picker")
            slip = current(qt.QLineEdit, "slip")
            slip.setFocus()
            slip.selectAll()
            QTest.keyClicks(slip, str(slip_number))
            button = current(qt.QPushButton, "submit")
            assert button.text() == action
            press(button)
            wait(button.isEnabled)
            status = current(qt.QLabel, "status").text()
            if denied:
                assert status == "Access required.", status
                assert slip.text() == str(slip_number) and button.hasFocus()
                return
            assert status == "Done.", status
            assert slip.hasFocus() and not slip.text()
            assert tool.currentText() == "Fruit picker"

        def older():
            move("older")
            wait(lambda: rows() == [["Tile cutter", "Available"]])

        first("On loan")
        if (
            current(qt.QPushButton, "link./returns").accessibleDescription()
            == "Current page"
        ):
            submit("Record return", 72418, denied=True)
            return "refusal.checked"
        older()
        checkout = current(qt.QLineEdit, "slip")
        checkout.setText("72419")
        navigate("/returns")
        first("On loan")
        submit("Record return", 72418)
        first("Available")
        navigate("/")
        wait(lambda: rows() == [["Tile cutter", "Available"]])
        assert current(qt.QLineEdit, "slip").text() == "72419"
        move("newest")
        first("Available")
        submit("Lend tool", 72419)
        first("On loan")
        navigate("/returns")
        first("On loan")
        return "handoff.checked"

    def drive():
        windows = [
            w
            for w in app.topLevelWidgets()
            if w.isVisible() and w.inherits("QScrollArea")
        ]
        if not windows:
            QTimer.singleShot(10, drive)
            return
        try:
            (window,) = windows
            QTest.qWait(10)
            Path(run(window)).touch()
        except Exception:  # noqa: BLE001 - relay Qt callback failures to the parent
            traceback.print_exc()
            app.exit(1)
        else:
            app.quit()

    QTimer.singleShot(0, drive)
    yield
