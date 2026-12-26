"""Qt presentation for a trusted local page with public forms and readers."""

from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import _desktop
from ._pages import HTML, describe
from ._signatures import shape
from ._worker import _handler

_DENIED = object()


def _confirm(action, form, decide):
    """Only the action button counts. Enter, Escape and dismissal all cancel."""
    dialog = QMessageBox(form.window())
    dialog.setWindowTitle("Destructive action")
    dialog.setIcon(QMessageBox.Icon.Warning)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(f"Confirm “{action}”?")
    accept = dialog.addButton(
        action.replace("&", "&&"), QMessageBox.ButtonRole.DestructiveRole
    )
    accept.setAutoDefault(False)
    cancel = dialog.addButton(QMessageBox.StandardButton.Cancel)
    dialog.setEscapeButton(cancel)
    dialog.setDefaultButton(cancel)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.finished.connect(
        lambda _: decide(dialog.clickedButton() is accept),
        Qt.ConnectionType.SingleShotConnection,
    )
    dialog.open()


def _filter_controls(layout, filters, key, table_title):
    choices = {}
    for name, options, default in filters:
        title = name.replace("_", " ").title()
        choice = _desktop.Choice()
        choice.setObjectName(f"filter.{key}.{name}")
        choice.setAccessibleName(f"{title} · {table_title}")
        choice.addItems(options)
        choice.setCurrentText(default)
        choices[name] = choice
        caption = _desktop.label(title)
        caption.setBuddy(choice)
        layout.addWidget(caption)
        layout.addWidget(choice)

    apply = QPushButton("Apply")
    apply.setObjectName(f"{key}.apply")
    apply.setAccessibleName(f"Apply filters · {table_title}")
    layout.addWidget(apply)

    return choices, apply


class _Table(QGroupBox):
    def __init__(self, node):
        _, key, read, columns, limit, interval, _, invalidate, filters = node
        if not columns:
            raise ValueError("List the public columns= to display in a desktop table.")

        title = key.replace("_", " ").title()
        super().__init__(title)
        self.read, self.columns, self.limit = read, columns, limit
        self.invalidate_on = invalidate
        self.cursor = self.shown_cursor = self.next_cursor = None
        self.loading = self.pending = False
        self.stale = False
        self.denied = False
        self.exposed = False

        layout = QVBoxLayout(self)
        self.active = {name: default for name, _, default in filters}
        if filters:
            self.add_filters(layout, filters, key)
        self.rows = QTableWidget(0, len(columns))
        self.rows.setObjectName(key)
        self.rows.setTabKeyNavigation(False)
        self.rows.setAccessibleName(title)
        self.rows.setHorizontalHeaderLabels(
            [c.replace("_", " ").title() for c in columns]
        )
        self.rows.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        # Let Qt reflow wrapped messages as the stretched columns change width.
        self.rows.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.rows.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.rows.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.rows.setAlternatingRowColors(True)
        self.rows.verticalHeader().hide()
        layout.addWidget(self.rows)
        self.status = _desktop.label("")
        self.status.setObjectName(f"{key}.status")
        layout.addWidget(self.status)

        controls = QHBoxLayout()
        layout.addLayout(controls)

        def button(name, move):
            widget = QPushButton(name)
            widget.setObjectName(f"{key}.{name.lower()}")
            widget.setAccessibleName(f"{name} · {title}")
            widget.clicked.connect(move)
            controls.addWidget(widget)
            return widget

        self.newest = button("Newest", lambda: self.load(None))
        self.older = button("Older", lambda: self.load(self.next_cursor))
        self.reload = button("Refresh", self.refresh)
        self.newest.setEnabled(False)
        self.older.setEnabled(False)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.interval = interval
        self.failures = 0

    def _wait(self, milliseconds):
        # QTimer accepts signed 32-bit milliseconds. Preserve longer waits
        # without shortening the application's chosen interval.
        chunk = min(milliseconds, 2**31 - 1)
        self.remaining = milliseconds - chunk
        self.timer.start(chunk)

    def _tick(self):
        if self.remaining:
            self._wait(self.remaining)
        else:
            self.poll()

    def add_filters(self, layout, filters, key):
        self.choices, apply = _filter_controls(layout, filters, key, self.title())

        def draft():
            return {name: box.currentText() for name, box in self.choices.items()}

        def changed():
            apply.setEnabled(draft() != self.active)

        def commit():
            self.active = draft()
            self.cursor = self.shown_cursor = self.next_cursor = None
            self.rows.setRowCount(0)
            changed()
            self.refresh()

        for choice in self.choices.values():
            choice.currentTextChanged.connect(changed)
        apply.clicked.connect(commit)
        changed()

    def showEvent(self, event):
        super().showEvent(event)
        self.exposed = True
        # A pending response already triggers one fresh read on redisplay.
        # Use the same cancellable timer for initial and periodic reads.
        if not self.loading and not self.denied and not self.stale:
            self._wait(0)

    def hideEvent(self, event):
        # Qt still reports isVisible() during a spontaneous minimize.
        self.exposed = False
        self.timer.stop()
        self.rows.setRowCount(0)
        self.next_cursor = None
        self.older.setEnabled(False)
        self.newest.setEnabled(False)
        # Ignore any in-flight rows, even if redisplayed before they arrive.
        if self.loading:
            self.pending = True
        super().hideEvent(event)

    def poll(self):
        if self.exposed and not self.loading and not self.denied and not self.stale:
            self.load(self.cursor, polling=True)

    def invalidate(self):
        # Keep the visible page, not a page still being fetched. No queued
        # poll or earlier Apply should spend a read after this save.
        self.timer.stop()
        self.stale = True
        self.pending = False
        self.cursor = self.shown_cursor
        self.older.setEnabled(False)
        self.newest.setEnabled(False)
        message = "New data available. Refresh to update."
        self.status.setText(message)
        self.rows.setAccessibleDescription(message)

    def refresh(self):
        self.stale = False
        self.load(self.cursor)

    def load(self, cursor, *, polling=False):
        if not self.exposed:
            return
        self.timer.stop()
        self.cursor = cursor
        # Disabling a focused button moves keyboard focus to Refresh. Keep
        # the visible page's actions available throughout a background poll.
        if not polling:
            self.older.setEnabled(False)
            self.newest.setEnabled(False)
        if self.loading:
            # A page change, save or Apply overtook this read. Read once
            # with the latest requested cursor and applied choices.
            self.pending = True
            return
        self.loading = True
        self.status.setText("Loading…")

        read, limit, columns = self.read, self.limit, self.columns
        # A later Apply replaces this snapshot. Edits alone never affect a poll.
        selections = self.active

        def work():
            try:
                page = read(cursor, limit, selections)
            except PermissionError:
                return _DENIED
            return (
                [[str(row[name]) for name in columns] for row in page["items"]],
                page["next_cursor"],
            )

        _desktop.run_task(self, work, self.finished)

    def finished(self, result):
        self.loading = False
        self.denied = result is _DENIED
        if self.stale and not self.denied:
            self.pending = False
            return
        self.stale = False
        self.rows.setAccessibleDescription("")
        if self.pending:
            self.pending = False
            if not self.denied:
                if self.exposed:
                    self.refresh()
                return

        if result is None or self.denied:
            self.rows.setRowCount(0)
            self.next_cursor = None
        if self.denied:
            self.timer.stop()
            self.cursor = self.shown_cursor = None
            self.newest.setEnabled(False)
            self.older.setEnabled(False)
            self.status.setText("Access denied. Refresh to check access again.")
            return

        same_page = self.shown_cursor == self.cursor
        self.shown_cursor = self.cursor
        self.newest.setEnabled(self.cursor is not None)
        self.failures = min(5, self.failures + 1) if result is None else 0
        if self.interval and self.exposed:
            self._wait(self.interval * 1000 * 2**self.failures)
        if result is None:
            self.older.setEnabled(False)
            self.status.setText("Could not load rows. Choose Refresh to try again.")
            return

        rows, self.next_cursor = result
        self.older.setEnabled(self.next_cursor is not None)
        self.status.setText("" if rows else "No entries yet.")
        # Keep the current cell and scroll position only if the displayed
        # page is unchanged. A row number alone cannot identify a record.
        if (
            same_page
            and len(rows) == self.rows.rowCount()
            and all(
                self.rows.item(i, j).text() == value
                for i, cells in enumerate(rows)
                for j, value in enumerate(cells)
            )
        ):
            return
        self.rows.setRowCount(0)
        self.rows.setRowCount(len(rows))
        for i, cells in enumerate(rows):
            for j, value in enumerate(cells):
                self.rows.setItem(i, j, QTableWidgetItem(value))


def build_page(factory, await_result, *, session=None, images=None):
    """Build one standalone page without navigation."""
    root = prepare_page(factory, await_result, session=session)
    return render_page(root, session=session, images=images)


def prepare_page(
    factory, await_result, *, session=None, destinations=(), arguments=None
):
    """Evaluate the selected factory and prepare its bindings without touching Qt."""
    arguments = arguments or {}
    if isinstance(factory, partial) or (
        session is None and shape(factory).parameters.keys() != arguments.keys()
    ):
        raise ValueError(
            "Use a public page without parameters on desktop or supply typed link arguments."
        )
    build = describe(
        factory,
        await_result,
        _handler,
        desktop=True,
        session=session,
        destinations=destinations,
    )
    return build(**arguments) if session is None else build(_actor=session.actor)


def render_page(root, *, session=None, navigate=None, images=None):
    """Create widgets only on the Qt thread."""
    listeners = {}
    title = None

    def saved(key):
        for table in listeners.get(key, ()):
            if table.denied and not table.loading:
                continue
            if table.invalidate_on == key:
                table.invalidate()
            else:
                table.refresh()

    def render(node):
        nonlocal title
        kind = node[0]
        if kind in ("row", "column"):
            group = QWidget()
            group.setProperty("hugLayout", True)
            layout = QHBoxLayout(group) if kind == "row" else QVBoxLayout(group)
            for child in node[1]:
                layout.addWidget(render(child))
            return group
        if kind == "heading" and node[2] == 1 and title is None:
            title = node[1]
        if kind == "heading" or (kind == "text" and not isinstance(node[1], HTML)):
            caption = _desktop.label(node[1], level=node[2] if kind == "heading" else 0)
            if session is not None:
                session.captions.append(caption)
            return caption
        if kind == "image":
            from ._desktop_image import Image

            return Image(images, node[1], node[2])
        if kind in ("link", "page_link") and navigate is not None:
            return navigate(*node[1:])
        if kind == "table":
            table = _Table(node)
            event = node[6] or node[7]
            if event is not None:
                listeners.setdefault(event, []).append(table)
            return table
        if kind == "form":
            _, key, plan, button, clear, focus, _, destructive, _ = node
            return _desktop.action_widget(
                *plan,
                button=button,
                clear_on_success=clear,
                focus_on_success=focus,
                on_success=partial(saved, key),
                confirm=partial(_confirm, button) if destructive else None,
            )
        raise ValueError(f"Desktop pages do not support {kind} components.")

    widget = render(root)
    if title:
        widget.setWindowTitle(title)
    return widget
