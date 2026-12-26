"""Optional Qt Widgets adapter. Import only for an explicit native interface."""

import json
import os
from functools import partial

from PySide6.QtCore import (
    QEvent,
    QObject,
    QSignalBlocker,
    Qt,
    QThreadPool,
    QTimer,
    QtMsgType,
    Signal,
    Slot,
    qInstallMessageHandler,
)
from PySide6.QtGui import (
    QAccessible,
    QAccessibleAnnouncementEvent,
    QFontDatabase,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionComboBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from ._desktop_file import FilePicker
from ._desktop_list import StringList
from ._desktop_result import Result


def label(text, *, level=0):
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setText(text)
    widget.setWordWrap(True)
    if level:
        widget.setProperty("hugLevel", level)
        font = widget.font()
        font.setBold(True)
        font.setPointSizeF(max(10, font.pointSizeF()) * (1.55 if level == 1 else 1.2))
        widget.setFont(font)
    return widget


class _Task(QObject):
    """Keep Python work off the UI thread and return to the owning event loop."""

    completed = Signal(object)

    def __init__(self, parent, work, finished):
        super().__init__(parent)
        self.work = work
        self.finished = finished
        self.completed.connect(self.deliver, Qt.ConnectionType.QueuedConnection)

    def run(self):
        try:
            value = self.work()
        except BaseException:  # noqa: BLE001 - application failures stay private
            value = None
        finally:
            self.work = None
        try:
            self.completed.emit(value)
        except RuntimeError:
            # The window closed while work was in flight.
            return

    @Slot(object)
    def deliver(self, value):
        try:
            self.finished(value)
        finally:
            self.deleteLater()


def run_task(parent_widget, work_callable, finished_callable):
    task = _Task(parent_widget, work_callable, finished_callable)
    QThreadPool.globalInstance().start(task.run)


def _focus(control):
    from ._desktop_window import Window

    control.setFocus()

    def reveal():
        # The result or validation rows have only just become visible. Let
        # Qt lay them out first, and respect any newer keyboard movement.
        window = control.window()
        if control.hasFocus() and isinstance(window, Window):
            window.ensureWidgetVisible(control, 8, 12)

    QTimer.singleShot(0, control, reveal)


def _title(name):
    return name.replace("_", " ").replace(".", " / ").title()


class NavigationList(QListWidget):
    """Activate a read-only row with Enter even where Qt uses it to edit."""

    def keyPressEvent(self, event):
        if event.key() not in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ) or event.modifiers() not in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.KeypadModifier,
        ):
            return super().keyPressEvent(event)
        event.accept()
        item = self.currentItem()
        if (
            not event.isAutoRepeat()
            and item is not None
            and not item.isHidden()
            and item.flags() & Qt.ItemFlag.ItemIsEnabled
        ):
            self.itemActivated.emit(item)


def _describe(name, doc, fields, settings):
    from ._invariants import control as scalar_control

    controls = []
    for key, kind, choices, default, _, nullable, required in fields:
        kind, choices, requirement = scalar_control(kind, choices)
        options = settings.get("fields", {}).get(key, {})
        rows = options.get("rows")
        if rows is not None and (choices or kind not in ("str", "nonempty")):
            raise ValueError(f"{key}: use rows only with a plain text field.")
        if kind in ("textarea", "nonempty_textarea"):
            rows = int(choices[0])
            choices = []
        metadata = {}
        if kind in ("email", "nonempty", "nonempty_textarea"):
            metadata["live_check"] = True
        if kind == "file":
            control = "file"
            metadata = {"max_bytes": int(choices[0]), "accept": choices[1] or None}
            choices = []
        elif kind == "bool":
            control = "select" if required else "checkbox"
            choices = ["true", "false"] if required else []
            if required:
                metadata["boolean"] = True
        elif choices:
            control = "select"
        elif rows:
            control = "textarea"
        else:
            control = {
                "float": "number",
                "int": "integer",
                "str": "text",
                "nonempty": "text",
                "datetime": "datetime-local",
            }.get(kind, kind)
        controls.append(
            {
                **metadata,
                "name": key,
                "label": options.get("label", _title(key)),
                "control": control,
                "required": required,
                "choices": choices,
                "default": default,
                "nullable": nullable,
                "rows": rows,
                "hint": " ".join(filter(None, (options.get("hint"), requirement))),
            }
        )
    if "order" in settings:
        controls.sort(key=lambda f: settings["order"].index(f["name"]))
    return {
        "button": _title(name),
        **settings,
        "title": settings.get("title", _title(name)),
        "description": doc.split("\n\n")[0],
        "fields": controls,
    }


class Choice(QComboBox):
    """Let Qt paint a wrapped caption without changing the actual option."""

    _wrapped = None

    def __init__(self):
        super().__init__()
        self.setSizeAdjustPolicy(
            self.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.currentTextChanged.connect(self._fit)
        self.view().selectionModel().selectionChanged.connect(self._align_cursor)

    def _align_cursor(self):
        # Accessible selection can leave Return targeting the old popup row.
        # Move only the cursor. Qt still owns activation and cancellation.
        view = self.view()
        if not view.isVisible():
            return
        model = view.selectionModel()
        rows = model.selectedIndexes()
        if len(rows) == 1 and rows[0] != model.currentIndex():
            model.setCurrentIndex(rows[0], model.SelectionFlag.NoUpdate)

    def initStyleOption(self, option):
        super().initStyleOption(option)
        if self._wrapped is not None:
            option.currentText = self._wrapped

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            QTimer.singleShot(0, self, self._fit)

    def _fit(self):
        self._wrapped = self._wrapped_text()
        extra = self._wrapped.count("\n") if self._wrapped else 0
        self.setMinimumHeight(
            self.sizeHint().height() + extra * self.fontMetrics().height()
            if extra
            else 0
        )
        self.update()

    def _wrapped_text(self):
        text = self.currentText()
        if not text or len(text) > 1024 or not text.isprintable():
            return None
        option = QStyleOptionComboBox()
        super().initStyleOption(option)
        area = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            option,
            QStyle.SubControl.SC_ComboBoxEditField,
            self,
        )
        width = area.width() - 4
        if width <= 0 or self.fontMetrics().horizontalAdvance(text) <= width:
            return None

        # Qt handles word boundaries, unbroken words and Unicode cursor positions.
        doc = QTextDocument()
        doc.setDefaultFont(self.font())
        doc.setDocumentMargin(0)
        doc.setPlainText(text)
        doc.setTextWidth(width)
        doc.size()  # Resolve line breaks before inspecting the layout.
        lines = doc.firstBlock().layout()
        cursor = QTextCursor(doc)
        # Bound the control to four lines, even for an unusually long label.
        offsets = [
            lines.lineAt(i).textStart() for i in range(1, min(4, lines.lineCount()))
        ]
        if lines.lineCount() > 4:
            cursor.setPosition(offsets[-1])
            cursor.movePosition(
                QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor
            )
            cursor.insertText(
                self.fontMetrics().elidedText(
                    cursor.selectedText(), Qt.TextElideMode.ElideMiddle, width
                )
            )
        for start in reversed(offsets):
            cursor.setPosition(start)
            cursor.insertText("\n")
        return doc.toPlainText()


def _choice_caption(base, labels):
    """Keep generated labels distinct from real choices, even after HTML spacing."""
    caption = base
    number = 1
    while caption in labels:
        number += 1
        caption = f"{base} {number}"
    return caption


def _choice_label(value, labels):
    if not value:
        return _choice_caption("(empty)", labels)
    if not value.isspace():
        return value
    if not value.strip(" "):
        base = "(space)" if len(value) == 1 else f"({len(value)} spaces)"
    else:
        escapes = {"\t": r"\t", "\n": r"\n", "\r": r"\r"}
        text = "".join(escapes.get(ch, f"\\u{ord(ch):04x}") for ch in value)
        base = f"({text})"
    return _choice_caption(base, labels)


def _control(field):
    kind = field["control"]
    default = field.get("default")
    initial = "" if default is None else str(default)
    if kind == "checkbox":
        widget = QCheckBox()
        widget.setChecked(default is True)
    elif kind == "select":
        widget = Choice()
        choices = field.get("choices", [])
        labels = {" ".join(value.split()) for value in choices}
        widget.setPlaceholderText(_choice_caption("Choose an option", labels))
        if field.get("boolean"):
            widget.addItem("Yes", "true")
            widget.addItem("No", "false")
        else:
            for value in choices:
                widget.addItem(_choice_label(value, labels), value)
        widget.setCurrentIndex(-1 if default is None else widget.findData(initial))
    elif kind in ("strings", "repeatable_text", "nullable_repeatable_text"):
        widget = StringList(field.get("label") or _title(field["name"]), default or [])
    elif kind == "textarea":
        widget = QPlainTextEdit()
        widget.setTabChangesFocus(True)
        widget.setPlainText(initial)
        widget.setFixedHeight(
            (field.get("rows") or 4) * widget.fontMetrics().lineSpacing() + 18
        )
    elif kind == "file":
        widget = FilePicker(
            field.get("label") or _title(field["name"]),
            field.get("max_bytes"),
            field.get("accept"),
        )
    else:
        widget = QLineEdit()
        widget.setMaxLength(2**31 - 1)
        widget.setText(initial)
        widget.setPlaceholderText(
            {
                "date": "YYYY-MM-DD",
                "time": "HH:MM",
                "datetime-local": "YYYY-MM-DDTHH:MM",
            }.get(kind, "")
        )
    widget.setObjectName(field["name"])
    widget.setAccessibleName(field.get("label") or _title(field["name"]))
    return widget


def control_widget(field):
    """Build one inert native control for the studio canvas."""
    widget = _control(field)
    widget.setEnabled(False)
    return widget


def _value(control):
    if isinstance(control, FilePicker):
        return control.take()
    if isinstance(control, StringList):
        return control.values()
    if isinstance(control, QCheckBox):
        return "true" if control.isChecked() else "false"
    if isinstance(control, QComboBox):
        if control.currentIndex() < 0:
            return None
        return control.currentData()
    if isinstance(control, QPlainTextEdit):
        return control.document().toRawText().replace("\u2029", "\n")
    return control.text()


def _field(field):
    key = field["name"]
    group = QWidget()
    group.setProperty("hugKey", key)
    row = QVBoxLayout(group)
    row.setContentsMargins(0, 0, 0, 0)
    control = _control(field)
    if isinstance(control, QCheckBox):
        control.setText(control.accessibleName().replace("&", "&&"))
    else:
        caption = label(
            control.accessibleName() + (" (required)" if field.get("required") else "")
        )
        caption.setBuddy(control)
        row.addWidget(caption)
    row.addWidget(control)
    toggle = None
    if field.get("nullable"):
        toggle = QCheckBox("Use null")
        toggle.setAccessibleName("Use null for " + control.accessibleName())
        toggle.toggled.connect(control.setDisabled)
        toggle.setChecked(not field.get("required") and field.get("default") is None)
        row.addWidget(toggle)
    hint = field.get("hint")
    description = "Required." if field.get("required") else ""
    if hint:
        row.addWidget(label(hint))
        description = f"{description} {hint}" if description else hint
    control.setAccessibleDescription(description)
    error = label("")
    error.hide()
    row.addWidget(error)
    return group, control, toggle, error


def field_widget(field):
    """Build a single disabled preview group for a studio property edit."""
    group, *_ = _field(field)
    group.setEnabled(False)
    return group


def form_widget(
    description,
    *,
    submit=None,
    examples=(),
    confirm=None,
    validate=None,
    heading_level=1,
    clear_on_success=(),
    focus_on_success=None,
    on_success=None,
    adaptive=False,
):
    """Build a native form. Omitting submit produces a disabled preview."""
    form = QWidget()
    form.setProperty("hugLayout", True)
    stack = QVBoxLayout(form)
    # Keep inputs in place when a result appears in a tall window.
    stack.setAlignment(Qt.AlignmentFlag.AlignTop)
    stack.setSpacing(12)
    title = description["title"]
    form.setWindowTitle(title)
    heading = label(title, level=heading_level)
    heading.setProperty("hugKey", "@form")
    stack.addWidget(heading)
    if description.get("description"):
        stack.addWidget(label(description["description"]))
    controls = {}
    number_defaults = {}
    descriptions = {}
    errors = {}
    nulls = {}
    picker = None
    if examples and submit is not None:
        from . import _desktop_examples

        picker = _desktop_examples.picker(stack, description["fields"], examples)
    for field in description["fields"]:
        key = field["name"]
        group, control, toggle, error = _field(field)
        controls[key] = control
        if field["control"] in ("number", "integer") and type(field.get("default")) in (
            int,
            float,
        ):
            # A blank defaulted number would reject the next submission.
            number_defaults[key] = control.text()
        descriptions[key] = control.accessibleDescription()
        errors[key] = error
        if toggle is not None:
            nulls[key] = toggle
        stack.addWidget(group)
    button = QPushButton((description.get("button") or "Submit").replace("&", "&&"))
    button.setObjectName("submit")
    button.setProperty("hugKey", "@button")
    if confirm:
        warning = "Destructive action"
        stack.addWidget(label(warning))
        button.setAccessibleDescription(warning)
    stack.addWidget(button)
    status = label("")
    status.setObjectName("status")
    stack.addWidget(status)
    output = QWidget()
    output.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    output.setProperty("hugKey", "@result")
    area = QVBoxLayout(output)
    area.setContentsMargins(0, 0, 0, 0)
    area.addWidget(label(description.get("result_label") or "Result", level=2))
    if description.get("result_hint"):
        area.addWidget(label(description["result_hint"]))
    result = Result()
    result.setObjectName("result")
    result.setAccessibleName(description.get("result_label") or "Result")
    result.setReadOnly(True)
    result.setTabChangesFocus(True)
    result.setFixedHeight(result.fontMetrics().lineSpacing() * 3 + 15)
    if description.get("wrap_result") is False:
        result.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        result.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        result.setFixedHeight(result.fontMetrics().lineSpacing() * 8 + 24)
    area.addWidget(result)
    stack.addWidget(output)
    output.setVisible(submit is None)
    if submit is None:
        form.setEnabled(False)
        return form

    def focus_target(key):
        if key in nulls and nulls[key].isChecked():
            return nulls[key]
        return controls[key]

    if picker is not None:

        def loaded():
            for key, error in errors.items():
                error.clear()
                error.hide()
                controls[key].setAccessibleDescription(descriptions[key])
                if key in nulls:
                    nulls[key].setAccessibleDescription("")
            result.clear()
            output.hide()
            status.setText("Example loaded.")
            _focus(focus_target(next(iter(controls))))

        _desktop_examples.connect(picker, form, controls, nulls, loaded)

    def check(key, *_):
        # Bind just this edit locally. Never read other drafts, pick up files
        # or call application code. The full submission is still authoritative.
        control = controls[key]
        reply = validate({key: _value(control)})
        message = reply.get("errors", {}).get(key)
        errors[key].setText(message or "")
        errors[key].setVisible(bool(message))
        control.setAccessibleDescription(message or descriptions[key])
        if status.text() == "Check your submission." and all(
            error.isHidden() for error in errors.values()
        ):
            status.clear()

    if validate is not None:
        for field in description["fields"]:
            if field.get("live_check"):
                key = field["name"]
                control = controls[key]
                signal = (
                    control.textEdited
                    if isinstance(control, QLineEdit)
                    else control.textChanged
                )
                signal.connect(partial(check, key))

    def finish(reply):
        form.setProperty("hugPending", False)
        form.setEnabled(True)
        window = form.window()
        return_focus = not adaptive or (
            window.hasFocus()
            and window.property("hugPendingFocus") == form.objectName()
            and form.isVisible()
        )
        if not reply or reply["status"] != "ok":
            messages = (reply or {}).get("errors", {})
            first = None
            hints = {f["name"]: f.get("hint") for f in description["fields"]}
            for key, message in messages.items():
                if key in controls:
                    spoken = message
                    if reply.get("codes", {}).get(key) == "invalid_float":
                        hint = hints[key]
                        if hint:
                            spoken = f"{message} {hint}"
                        else:
                            spoken = message = (
                                f"{message} Use a decimal point, for example 1.25."
                            )
                    errors[key].setText(message)
                    errors[key].show()
                    focus_target(key).setAccessibleDescription(spoken)
                    if first is None:
                        first = focus_target(key)
            if return_focus:
                _focus(first if first is not None else button)
            status.setText(
                {
                    "invalid": "Check your submission.",
                    "busy": "Busy. Try again.",
                    "denied": "Access required.",
                }.get(
                    (reply or {}).get("status"),
                    "Check the outcome before submitting again.",
                )
            )
            QAccessible.updateAccessibility(
                QAccessibleAnnouncementEvent(form, status.text())
            )
            return
        value = reply["value"]
        if value is not None:
            result.setPlainText(
                value
                if isinstance(value, str)
                else json.dumps(value, ensure_ascii=False, indent=2)
            )
            output.show()
        status.setText("Saved." if on_success and value is None else "Done.")
        for key in clear_on_success:
            control = controls[key]
            if isinstance(control, QComboBox):
                control.setCurrentIndex(-1)
            elif isinstance(control, QCheckBox):
                control.setChecked(False)
            elif key in number_defaults:
                control.setText(number_defaults[key])
                if key in nulls:
                    nulls[key].setChecked(False)
            elif isinstance(control, QPlainTextEdit):
                # A successful reset is untouched, even for required text.
                with QSignalBlocker(control):
                    control.clear()
            else:
                control.clear()
        if return_focus:
            if focus_on_success:
                _focus(focus_target(focus_on_success))
            else:
                _focus(result if value is not None else button)
        QAccessible.updateAccessibility(
            QAccessibleAnnouncementEvent(form, status.text())
        )
        if on_success:
            on_success()

    def send():
        if not form.isEnabled():
            return
        values = {}
        for field in description["fields"]:
            key = field["name"]
            errors[key].hide()
            controls[key].setAccessibleDescription(descriptions[key])
            if key in nulls:
                nulls[key].setAccessibleDescription("")
            if key in nulls and nulls[key].isChecked():
                values["_hug_null." + key] = "true"
                continue
            value = _value(controls[key])
            if value is not None:
                values[key] = value
        if adaptive:
            # Disabling a focused form normally transfers focus to a sibling.
            # Park it on the window until the user navigates or another tool runs.
            window = form.window()
            window.setProperty("hugPendingFocus", form.objectName())
            window.setFocus()
        form.setEnabled(False)
        result.clear()
        output.hide()
        status.setText("Working…")

        files = [
            key for key, control in controls.items() if isinstance(control, FilePicker)
        ]

        def submit_once():
            try:
                return submit(values)
            finally:
                for key in files:
                    values.pop(key, None)

        if not confirm:
            form.setProperty("hugPending", True)
            run_task(form, submit_once, finish)
            return

        decided = False

        def decide(accepted):
            nonlocal decided
            if decided:
                return
            decided = True
            if accepted:
                status.setText("Working…")
                form.setProperty("hugPending", True)
                run_task(form, submit_once, finish)
            else:
                form.setEnabled(True)
                status.setText("Cancelled.")
                _focus(button)

        def checked(reply):
            if not reply or reply["status"] != "ok":
                finish(reply)
                return
            status.setText("Awaiting confirmation.")
            confirm(form, decide)

        run_task(form, lambda: validate(values), checked)

    button.clicked.connect(send)
    for control in controls.values():
        if isinstance(control, QLineEdit):
            control.returnPressed.connect(send)
    return form


def page_widget(root, *, site=None):
    """Render only explicit preview content. Never resolve a function or URL."""

    def build(node, path):
        kind = node["kind"]
        if kind in ("column", "row"):
            widget = QWidget()
            widget.setProperty("hugLayout", True)
            box = (QVBoxLayout if kind == "column" else QHBoxLayout)(widget)
            for index, child in enumerate(node.get("children", [])):
                box.addWidget(build(child, f"{path}.{index}"))
        elif kind == "form":
            widget = form_widget(node["form"], heading_level=2)
            for child in widget.findChildren(QWidget):
                if child.property("hugKey") is not None:
                    child.setProperty("hugKey", None)
        elif kind == "table":
            columns = node.get("columns", [])
            table = QTableWidget(0, len(columns))
            table.setHorizontalHeaderLabels(columns)
            widget = table
            if filters := node.get("filters"):
                from ._desktop_page import _filter_controls

                widget = QWidget()
                layout = QVBoxLayout(widget)
                selected = ((f["name"], f["choices"], f["default"]) for f in filters)
                _filter_controls(layout, selected, path, node.get("title") or "Table")
                layout.addWidget(table)
            widget.setEnabled(False)
        else:
            widget = label(
                node.get("text") or kind.title(),
                level=node.get("level", 1) if kind == "heading" else 0,
            )
        widget.setProperty("hugKey", path)
        return widget

    from ._desktop_theme import apply_theme

    widget = build(root, "0")
    apply_theme(widget, site)
    return widget


def action_widget(
    plan,
    name,
    doc,
    fields,
    *,
    button,
    clear_on_success,
    focus_on_success,
    on_success,
    confirm=None,
):
    return form_widget(
        _describe(name, doc, fields, {"button": button or _title(name)}),
        heading_level=2,
        submit=plan.submit,
        confirm=confirm,
        validate=partial(plan.submit, validate_only=True),
        clear_on_success=clear_on_success,
        focus_on_success=focus_on_success,
        on_success=on_success,
    )


def initialize(recovery):
    """Start the worker's actual event loop application before importing user code."""
    app = QApplication.instance()
    if app is not None:
        if not isinstance(app, QApplication):
            raise ValueError("The existing Qt application does not support widgets.")
        return app

    failure = f"Cannot open a desktop window. Check the display and Qt platform plugin. {recovery}\n".encode()

    # Without an attached console, Windows Qt can display a modal dialog
    # before qFatal. Leave explicit fallback plugin lists to Qt.
    single_platform = os.name == "nt" and ";" not in os.environ.get(
        "QT_QPA_PLATFORM", ""
    )

    def startup_message(level, context, message):
        missing_platform = (
            single_platform
            and context.category == "qt.qpa.plugin"
            and message.startswith(
                (
                    "Could not find the Qt platform plugin",
                    "Could not load the Qt platform plugin",
                )
            )
        )
        if level == QtMsgType.QtFatalMsg or missing_platform:
            # Returning from Qt's fatal handler aborts the process. No user
            # code, event loop or application lifespan has started yet.
            try:
                os.write(2, failure)
            finally:
                os._exit(2)
        if previous is not None:
            previous(level, context, message)

    previous = qInstallMessageHandler(startup_message)
    try:
        return QApplication([])
    finally:
        qInstallMessageHandler(previous)


def _show(build):
    app = QApplication.instance() or QApplication([])
    from ._desktop_stop import interrupts
    from ._desktop_window import Window

    window = Window()
    with interrupts(window):
        return _run_window(app, window, build)


def _run_window(app, window, build):
    window.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    window.setWidgetResizable(True)
    body = build()
    if body is None:
        return 0
    window.setWidget(body)
    window.setWindowTitle(body.windowTitle())
    body.windowTitleChanged.connect(window.setWindowTitle)
    screen = window.screen().availableGeometry()
    # Leave space for a first answer without forcing a scroll or resizing
    # after the user starts typing.
    height = body.sizeHint().height() + (
        150 if body.findChild(QPlainTextEdit, "result") else 40
    )
    window.resize(
        min(getattr(body, "preferred_width", 580), int(screen.width() * 0.9)),
        min(height, int(screen.height() * 0.9)),
    )
    window.show()
    try:
        return app.exec()
    finally:
        QThreadPool.globalInstance().waitForDone()
        if hasattr(body, "end_session"):
            body.end_session()


def _planned_form(plan, settings, *, examples=(), adaptive=False):
    from . import _native

    prepared = _native.desktop_form(plan)
    description = _describe(*plan[1:], json.loads(settings))

    body = form_widget(
        description,
        submit=prepared.submit,
        examples=examples,
        adaptive=adaptive,
        validate=partial(prepared.submit, validate_only=True),
    )
    body.setObjectName(plan[1])
    body.setAccessibleName(description["title"])
    return body


def launch(plan, settings, *, examples=(), activate=None):
    def build():
        body = _planned_form(plan, settings, examples=examples)
        if activate is not None:
            activate()
        return body

    return _show(build)


def launch_protected(root, bindings, site, await_result, *, images=None):
    from ._desktop_guard import protected_page
    from ._desktop_theme import apply_theme

    def build():
        body = protected_page(
            bindings,
            site,
            await_result,
            root.provide["_actor"],
            images=images,
            start=root.name,
        )
        if body is not None:
            apply_theme(body, site)
            if root.title:
                body.setWindowTitle(root.title)
        return body

    return _show(build)


def launch_site(bindings, site, await_result, *, images=None, start="/"):
    from ._desktop_navigation import build_site

    return _show(
        lambda: build_site(bindings, site, await_result, images=images, start=start)
    )
