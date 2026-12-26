"""Offscreen observer appended only to an isolated copy of the known board."""


def _observe(step, repair):
    import json
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
        QTableWidget,
    )

    history = json.loads(Path("expected.json").read_text(encoding="utf-8"))
    app = QApplication.instance() or QApplication([])
    if app.platformName() != "offscreen":
        raise RuntimeError("Maintenance checks require offscreen Qt.")

    def until(condition):
        deadline = monotonic() + 6
        while not condition():
            if monotonic() >= deadline:
                raise TimeoutError(condition.__code__.co_firstlineno)
            QTest.qWait(10)

    def exercise(window):
        table = window.findChild(QTableWidget, "recent_posts")
        email = window.findChild(QLineEdit, "email")
        body = window.findChild(QPlainTextEdit, "message" if repair else "text")
        submit = window.findChild(QPushButton, "submit")
        assert submit.text() == ("Share a post" if step == 2 else "Share")
        column = 1 if step == 2 else 0

        def press(button):
            until(button.isEnabled)
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)

        def page(expected):
            until(
                lambda: (
                    table.rowCount() == len(expected)
                    and table.item(0, column)
                    and table.item(0, column).text() == expected[0]
                )
            )
            assert table.columnCount() == 2
            headers = [table.horizontalHeaderItem(i).text() for i in range(2)]
            assert headers == (
                ["Created", "Text"] if step == 2 else ["Text", "Created"]
            )
            assert [
                table.item(i, column).text() for i in range(len(expected))
            ] == expected
            assert all(
                "@example.org" not in table.item(i, 1 - column).text()
                for i in range(len(expected))
            )

        page(history[:10])
        assert not email.text() and not body.toPlainText()
        descriptions = email.accessibleDescription(), body.accessibleDescription()
        QTest.keyClicks(email, "invalid")
        QTest.keyClicks(body, "   ")
        press(submit)
        until(
            lambda: (
                email.hasFocus() and email.accessibleDescription() != descriptions[0]
            )
        )
        assert body.accessibleDescription() != descriptions[1]
        assert email.text() == "invalid" and body.toPlainText() == "   "
        page(history[:10])
        email.selectAll()
        QTest.keyClicks(email, "native@example.org")
        body.selectAll()
        message = f"Native at {step} <b>literal</b>"
        QTest.keyClicks(body, message)
        press(submit)
        contents = [message, *history]
        page(contents[:10])
        assert body.hasFocus() and not body.toPlainText()
        assert email.text() == "native@example.org"
        assert (
            email.accessibleDescription(),
            body.accessibleDescription(),
        ) == descriptions
        QTest.keyClicks(body, "Keep draft")
        for start in range(10, len(contents), 10):
            press(window.findChild(QPushButton, "recent_posts.older"))
            page(contents[start : start + 10])
            assert body.toPlainText() == "Keep draft"
        if len(contents) > 10:
            press(window.findChild(QPushButton, "recent_posts.newest"))
            page(contents[:10])
            assert body.toPlainText() == "Keep draft"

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
            exercise(windows[0])
        except Exception:  # noqa: BLE001 - return callback failures to the test process
            traceback.print_exc()
            app.exit(1)
        else:
            Path("finished").touch()
            app.quit()

    QTimer.singleShot(0, drive)
    return app
