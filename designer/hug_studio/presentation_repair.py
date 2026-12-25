"""Explicit repair of a previously valid form presentation through the editor."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QPlainTextEdit,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .canvas import Canvas, _public
from .insert import _combo
from .new_page import _note, _row


def _notice(opened):
    """A failed open is not a source of preview text, labels or inferred matches."""
    notice = opened.get("repair")
    if (
        not isinstance(notice, dict)
        or not opened.get("revision")
        or not opened.get("settings")
        or not opened.get("name")
        or opened.get("source_only")
        or opened.get("page")
    ):
        return None
    stale = notice.get("stale")
    fields = notice.get("fields")
    candidates = notice.get("candidates")
    order = notice.get("order")

    def names(values):
        return (
            isinstance(values, list)
            and all(isinstance(n, str) and _public(n) for n in values)
            and len(set(values)) == len(values)
        )

    if (
        not isinstance(stale, dict)
        or not names(fields)
        or not names(candidates)
        or not set(candidates) <= set(fields)
        or (order is not None and not names(order))
        or (not stale and order is None)
    ):
        return None
    for name, props in stale.items():
        if (
            not isinstance(name, str)
            or not _public(name)
            or not isinstance(props, list)
            or not props
            or any(p not in ("label", "hint", "order", "rows") for p in props)
            or (name in fields and props != ["rows"])
        ):
            return None
    return notice


class _Choices(QScrollArea):
    def reveal(self):
        field = self.focusWidget()
        if field and self.isAncestorOf(field):
            self.ensureWidgetVisible(field)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reveal()


class PresentationRepair(QDialog):
    """Accept only after the reviewed save returns the reopened public form."""

    def __init__(self, parent, target, opened):
        super().__init__(parent)
        self._request = parent.request
        self._pending = self._review = None
        self.saving = False
        self.saved = None
        self.target = target
        self.name = opened.get("name")
        self.settings = opened.get("settings")
        self.revision = opened.get("revision")
        self.notice = _notice(opened)
        self.fields = {}
        self.order = None
        self.setWindowTitle("Repair saved settings")
        self.resize(610, 510)
        box = QVBoxLayout(self)
        self.summary = _note()
        box.addWidget(self.summary)
        self.steps = QStackedWidget()
        box.addWidget(self.steps)
        scroll = _Choices()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        panel = QWidget(objectName="panel")
        scroll.setWidget(panel)
        self.steps.addWidget(scroll)
        form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        if self.notice:
            self._choices(form)

        self.tabs = QTabWidget()
        self.steps.addWidget(self.tabs)
        self.diff = QPlainTextEdit()
        self.diff.setAccessibleName("Proposed TOML changes")
        self.diff.setReadOnly(True)
        self.diff.setTabChangesFocus(True)
        self.diff.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.tabs.addTab(self.diff, "Settings diff")
        self.canvas = Canvas()
        self.tabs.addTab(self.canvas, "Form preview")

        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox()
        self.back = buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.primary = buttons.addButton(
            "Review repair", QDialogButtonBox.ButtonRole.AcceptRole
        )
        box.addWidget(buttons)
        self.primary.clicked.connect(self._submit)
        self.back.clicked.connect(self.reject)
        self.finished.connect(self._closed)
        QWidget.setTabOrder(self.primary, self.back)
        self._edit()

    def _choices(self, form):
        current = self.notice["fields"]
        names = _note()
        names.setText("Current Python inputs · " + (", ".join(current) or "None"))
        form.addRow(names)
        for name, properties in self.notice["stale"].items():
            combo = _row(form, f"{name} · {', '.join(properties)}", _combo())
            combo.addItem("Choose an action", "")
            if name in current:
                combo.addItem("Remove incompatible row count", None)
            else:
                for candidate in self.notice["candidates"]:
                    combo.addItem("Use " + candidate, candidate)
                combo.addItem("Discard settings", None)
            self.fields[name] = combo
            combo.currentIndexChanged.connect(self._changed)
        if self.notice.get("order") is not None:
            order = _note()
            order.setText("Previous order · " + ", ".join(self.notice["order"]))
            form.addRow(order)
            self.order = _row(form, "Saved &order", _combo())
            self.order.addItem("Choose an action", "")
            self.order.addItem("Keep order with new names", "remap")
            self.order.addItem("Use Python order", "reset")
            self.order.currentIndexChanged.connect(self._changed)

    def plan(self):
        if not self.notice:
            raise ValueError(
                "No verified repair is available. Check the saved settings in a text editor."
            )
        fields = {k: combo.currentData() for k, combo in self.fields.items()}
        if "" in fields.values() or (self.order and not self.order.currentData()):
            raise ValueError("Choose an action for each field and any saved order.")
        assigned = [v for v in fields.values() if v is not None]
        if len(set(assigned)) != len(assigned):
            raise ValueError("Choose each replacement at most once.")
        plan = {"fields": fields}
        if self.order:
            plan["order"] = self.order.currentData()
            if plan["order"] == "remap":
                current = set(self.notice["fields"])
                remapped = {
                    name if name in current else fields.get(name)
                    for name in self.notice["order"]
                }
                if remapped - {None} != current:
                    raise ValueError(
                        "The remapped order misses a current input. Change the mapping or use Python order."
                    )
        return plan

    def _changed(self):
        if self._pending is not None:
            return
        if self._review:
            self._edit("The choices changed. Review the repair again.")
            return
        try:
            self.plan()
        except ValueError as error:
            problem = str(error)
        else:
            problem = ""
        self.problem.setText(problem)
        self.primary.setEnabled(not problem)

    def _edit(self, error=""):
        self._review = None
        self.steps.setCurrentIndex(0)
        self.steps.setEnabled(True)
        self.diff.clear()
        self.canvas.clear_view()
        self.summary.setText(
            f"{self.name} · {self.settings}\n"
            "Choose where each saved property belongs. Only the TOML settings will change."
            if self.notice
            else ""
        )
        self.primary.setText("Review repair")
        self.primary.setDefault(True)
        self.back.setText("Cancel")
        self.back.setEnabled(True)
        self._changed()
        if error:
            self.problem.setText(error)
        (next(iter(self.fields.values()), None) or self.order or self.back).setFocus()
        self.steps.widget(0).reveal()

    def _submit(self):
        if self._pending is not None or not self.primary.isEnabled():
            return
        try:
            plan = self.plan()
        except ValueError as error:
            self._edit(str(error))
            return
        payload = {
            "target": self.target,
            "revision": self.revision,
            "plan": plan,
            "mode": "review",
        }
        self.saving = self._review is not None
        if self.saving:
            reviewed, data = self._review
            if plan != reviewed:
                self.saving = False
                self._edit("The choices changed. Review the repair again.")
                return
            payload.update(mode="save", digest=data["digest"])
        ticket = self._pending = object()
        self.steps.setEnabled(False)
        self.primary.setEnabled(False)
        self.back.setEnabled(not self.saving)
        self.problem.setText(
            "Saving settings…" if self.saving else "Checking with hug…"
        )

        def finished(data, error):
            if self._pending is not ticket:
                return
            self._pending = None
            saving, self.saving = self.saving, False
            if error:
                self._edit(
                    error + (" Check the file before retrying." if saving else "")
                )
            elif saving:
                self._saved(data)
            else:
                self._reviewed(plan, data)

        self._request("repair", payload, finished)

    def _matches(self, form):
        return (
            isinstance(form, dict)
            and form.get("name") == self.name
            and not any(k in form for k in ("page", "repair", "source_only"))
            and isinstance(form.get("overrides"), dict)
            and isinstance(form.get("fields"), list)
            and [item.get("name") for item in form["fields"]] == self.notice["fields"]
            and form["defaults"]["order"]["value"] == self.notice["fields"]
        )

    def _reviewed(self, plan, data):
        try:
            if plan != self.plan() or not all(
                isinstance(data[k], str) and data[k] for k in ("digest", "diff")
            ):
                raise ValueError
            if "form" in data:
                form = data["form"]
                if not self._matches(form):
                    raise ValueError
                self.canvas.show_model(form, form["overrides"], form, "@form")
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            self._edit(
                "Could not verify this repair. Check the choices and review again."
            )
            return
        self._review = (plan, data)
        self.summary.setText(
            f"{self.name} · {self.settings}\nReview these settings before saving. Your Python file stays unchanged."
        )
        self.diff.setPlainText(data["diff"])
        self.tabs.setTabVisible(1, "form" in data)
        self.tabs.setCurrentIndex(0)
        self.steps.setCurrentIndex(1)
        self.steps.setEnabled(True)
        self.problem.clear()
        self.primary.setText("Save settings")
        self.primary.setEnabled(True)
        self.back.setText("Back to choices")
        self.back.setDefault(True)
        self.back.setFocus()

    def _saved(self, data):
        preview = self._review[1].get("form")
        try:
            ok = (
                self._matches(data)
                and data.get("settings") == self.settings
                and isinstance(data.get("revision"), str)
                and data["revision"]
                and data["revision"] != self.revision
                and (
                    not preview
                    or all(data[key] == value for key, value in preview.items())
                )
            )
        except (AttributeError, KeyError, TypeError):
            ok = False
        if not ok:
            self._edit(
                "Could not verify the saved form. Check the settings on disk before trying again."
            )
            return
        self.saved = data
        super().accept()

    def _closed(self):
        self._pending = None

    def accept(self):
        # Only the explicit Save button can submit a reviewed write.
        if self._review is None:
            self._submit()

    def reject(self):
        if self.saving:
            return
        if self._review:
            self._edit()
        else:
            super().reject()
