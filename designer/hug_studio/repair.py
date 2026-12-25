"""Repair literal form success options. Rust verifies the current writer and calls."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .insert import _combo, _layers
from .new_page import _note, _public, _row
from .sections import _value


def _rows(opened):
    """Never fall back to a single choice when the grouped evidence is incomplete."""
    local = opened.get("field_repairs") or []
    if not local or opened.get("actor"):
        return []
    batch = opened.get("field_batch")
    if batch is None:
        if len(local) != 1:
            return []
        items = [dict(local[0], file=opened["settings"], page=opened["name"])]
    else:
        items = batch.get("items", [])
        if not batch.get("baseline") or not 2 <= len(items) <= 256:
            return []
        if {item.get("id") for item in items} != set(range(len(items))):
            return []
        here = [
            {
                key: value
                for key, value in row.items()
                if key not in ("id", "file", "page")
            }
            for row in items
            if row.get("file") == opened["settings"]
            and row.get("page") == opened["name"]
        ]
        if here != local:
            return []
    baseline = local[0].get("baseline")
    if not baseline or baseline == opened["revision"]:
        return []
    for item in items:
        if (
            item.get("baseline") != baseline
            or not item.get("file")
            or not (item.get("clear") or item.get("focus"))
            or not item.get("choices")
            or not all(
                _public(item.get(k, "")) for k in ("old", "binding", "function", "page")
            )
            or not all(_public(n) and n != item["old"] for n in item["choices"])
        ):
            return []
    return items


def _historical(opened, targets, previous):
    """A missing input can make an entire shared helper disappear from the catalog."""
    if (
        not previous
        or not previous.get("shared")
        or not previous.get("revision")
        or opened["revision"] == previous["revision"]
        or any(opened.get(k) != previous.get(k) for k in ("name", "settings"))
        or not previous.get("page")
        or previous["page"].get("name") != previous["name"]
        or opened["page"].get("route") != previous["page"].get("route")
        or not any(n["kind"] == "opaque" for _, n in _layers(opened["page"]["root"]))
    ):
        return {}
    # The launch scope can narrow historical evidence. Never use the target
    # list's field names as evidence of the writer's current signature.
    visible = [
        t for t in targets if t["file"] == opened["settings"] and not t.get("removed")
    ]
    pages = {t["name"] for t in visible if "page" in t["surfaces"]}
    helpers = {t["name"] for t in visible if not t["surfaces"]}
    helpers.difference_update(s["name"] for s in opened.get("sections", []))
    placements = {
        _value(node, "section")
        for _, node in _layers(previous["page"]["root"])
        if node["kind"] == "form_section"
    }
    found = {}
    for helper in previous.get("sections", []):
        writer = helper.get("writer")
        calls = {u["page"] for u in helper["uses"]}
        name = helper["name"]
        if (
            not writer
            or helper.get("partial")
            or not _public(name)
            or name not in helpers
            or name not in placements
            or opened["name"] not in calls
            or not calls <= pages
            or (writer["receives_actor"] and not previous.get("actor"))
        ):
            continue
        children = helper["root"]["children"]
        if len(children) != 2:
            continue
        form = children[1]
        if (
            form["kind"] != "form"
            or not _value(form, "key")
            or form["target"] != writer["target"]
        ):
            continue
        clear = (_value(form, "clear_on_success") or "").split(", ")
        focus = _value(form, "focus_on_success")
        fields = {
            n: _effects(n in clear, n == focus)
            for n in form["fields"]
            if _public(n) and (n in clear or n == focus)
        }
        if fields:
            found[name] = (writer, sorted(calls), fields, _value(form, "key"))
    return found


def _effects(clear, focus):
    return " and ".join(
        k
        for k, active in (("clear_on_success", clear), ("focus_on_success", focus))
        if active
    )


def _evidence(opened, targets, previous):
    if (
        not opened.get("page")
        or not opened.get("revision")
        or not opened.get("settings")
        or opened.get("name") != opened["page"].get("name")
        or opened.get("repair")
        or opened.get("source_only")
        or opened.get("site_error")
        or opened.get("site_repair")
    ):
        return [], {}
    if "field_repairs" in opened or "field_batch" in opened:
        return _rows(opened), {}
    return [], _historical(opened, targets, previous)


def can_repair(opened, targets, previous=None):
    return any(_evidence(opened, targets, previous))


class RepairDialog(QDialog):
    """Choose every mapping explicitly, then send one intent to the shell for review."""

    def __init__(self, parent, opened, targets, previous=None):
        super().__init__(parent)
        self.items, self.helpers = _evidence(opened, targets, previous)
        self.batch = opened.get("field_batch")
        self.replacements = []
        self.setWindowTitle(
            "Repair shared form" if self.helpers else "Repair form references"
        )
        self.resize(550, 455)
        box = QVBoxLayout(self)
        self.summary = _note()
        box.addWidget(self.summary)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        panel = QWidget(objectName="panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        if self.helpers:
            self.summary.setText(
                f"{opened['settings']} · {opened['name']}\n"
                "Historical settings from your last view of this page. The writer, callers and access may have changed. "
                "Enter the matching input from the current Python source. Review every use and its permissions."
            )
            if actor := previous.get("actor"):
                self.summary.setText(
                    self.summary.text()
                    + f"\nEarlier provider on {opened['name']} · {actor['name']} from {actor['path']}"
                )
            self.section = _row(form, "Previous &helper", _combo())
            self.section.addItem("Choose a shared form")
            for name in self.helpers:
                self.section.addItem(name, name)
            self.details = _note()
            form.addRow(self.details)
            self.old = _row(form, "&Missing input", _combo())
            self.new = _row(form, "&Replacement input", QLineEdit())
            self.new.setClearButtonEnabled(True)
            self.new.setPlaceholderText("Current public input name")
            self.section.currentIndexChanged.connect(self._select)
            self.old.currentIndexChanged.connect(self._update)
            self.new.textChanged.connect(self._update)
        elif self.items:
            self.summary.setText(
                "Choose an input with the same purpose for each missing name. This changes what clears or receives focus after success. "
                "The functions and stored data stay unchanged. Check other callers in Python."
            )
            for row in self.items:
                heading = _note()
                heading.setObjectName("heading")
                heading.setText(f"{row['file']} · {row['page']}")
                form.addRow(heading)
                details = _note()
                details.setText(
                    f"{row['binding']} calls {row['function']} · "
                    + _effects(row["clear"], row["focus"])
                )
                form.addRow(details)
                title = f"Replacement input for {row['binding']}.{row['old']}"
                combo = _row(form, title, _combo())
                combo.setAccessibleDescription(heading.text() + " · " + details.text())
                combo.addItem("Choose the matching input")
                for name in row["choices"]:
                    combo.addItem(name, name)
                self.replacements.append(combo)
                combo.currentIndexChanged.connect(self._update)
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton(
            "Review repair", QDialogButtonBox.ButtonRole.AcceptRole
        )
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        box.addWidget(buttons)
        self.review.setDefault(True)
        self.review.setAccessibleDescription(self.summary.text())
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        QWidget.setTabOrder(self.review, cancel)
        if self.helpers:
            self._select()
            self.section.setFocus()
        else:
            self._update()
            (self.replacements[0] if self.replacements else cancel).setFocus()

    def _select(self):
        self.old.clear()
        self.old.addItem("Choose the missing name")
        evidence = self.helpers.get(self.section.currentData())
        self.details.clear()
        if evidence:
            writer, pages, fields, key = evidence
            account = (
                "received _actor" if writer["receives_actor"] else "received no account"
            )
            self.details.setText(
                f"Earlier writer · {writer['path']} · {writer['target']} {account}\n"
                f"Earlier form key · {key}\nEarlier pages · {', '.join(pages)}"
            )
            for name, effects in fields.items():
                self.old.addItem(f"{name} · {effects}", name)
        self._update()

    def _problem(self):
        if self.helpers:
            old = self.old.currentData()
            new = self.new.text().strip()
            if not old:
                return "Choose the shared form and the missing input."
            if not _public(new) or old == new:
                return "Enter a different public Python input name."
            return ""
        if not self.items:
            return "No verified mapping is available. Review the success settings in Python."
        chosen = set()
        for row, combo in zip(self.items, self.replacements, strict=True):
            if value := combo.currentData():
                key = (row["file"], row["page"], row["binding"], value)
                if key in chosen:
                    return (
                        "Use a different replacement for each input on the same form."
                    )
                chosen.add(key)
        return (
            ""
            if len(chosen) == len(self.items)
            else f"{len(chosen)} of {len(self.items)} chosen"
        )

    def _update(self):
        if self.helpers:
            lock = bool(self.new.text())
            self.section.setEnabled(not lock)
            self.old.setEnabled(not lock and bool(self.section.currentData()))
            self.new.setEnabled(bool(self.old.currentData()))
        problem = self._problem()
        self.problem.setText(
            problem
            or (
                "Clear the replacement to change the helper or missing name."
                if self.helpers
                else ""
            )
        )
        self.review.setEnabled(not problem)

    def accept(self):
        if not self._problem():
            super().accept()

    def operation(self):
        if problem := self._problem():
            raise ValueError(problem)
        if self.helpers:
            return {
                "kind": "repair_form_section",
                "section": self.section.currentData(),
                "old": self.old.currentData(),
                "new": self.new.text().strip(),
            }
        if self.batch:
            return {
                "kind": "repair_fields",
                "baseline": self.batch["baseline"],
                "choices": [
                    {"id": row["id"], "new": combo.currentData()}
                    for row, combo in zip(self.items, self.replacements, strict=True)
                ],
            }
        row = self.items[0]
        return {
            "kind": "repair_field",
            "baseline": row["baseline"],
            "old": row["old"],
            "binding": row["binding"],
            "new": self.replacements[0].currentData(),
        }
