"""Build one insertion intent from a saved page and its visible catalog."""

import re

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QListWidget,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .new_page import _module, _note, _public, _row


def _layers(node, key="0"):
    yield key, node
    for i, child in enumerate(node.get("children", [])):
        yield from _layers(child, f"{key}.{i}")


def _combo():
    combo = QComboBox()
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    return combo


def _number(low, high, value):
    field = QSpinBox()
    field.setRange(low, high)
    field.setValue(value)
    return field


def _candidate(t):
    return (
        not t.get("removed")
        and not t.get("standalone_only")
        and not t.get("surfaces")
        and _module(t["file"])
        and _public(t["name"])
    )


class _Palette(QDialog):
    """Find an existing choice. Only accepting a row changes the insertion dialog."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Find a component or function")
        self.resize(560, 400)
        self.entries = list(parent._entries())
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search components and functions")
        self.search.setPlaceholderText("Try heading, table or a function or file name")
        self.search.setClearButtonEnabled(True)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.status = _note()
        layout.addWidget(self.status)
        self.results = QListWidget()
        self.results.setAccessibleName("Matching components and functions")
        self.results.setUniformItemSizes(True)
        layout.addWidget(self.results)
        note = _note()
        note.setText(
            "Choose a candidate to configure it. Check its source and permissions during review."
        )
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use = buttons.addButton(
            "Use selection", QDialogButtonBox.ButtonRole.AcceptRole
        )
        for button in buttons.buttons():
            button.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.search.textChanged.connect(self._filter)
        self.results.itemSelectionChanged.connect(self._changed)
        self.results.itemActivated.connect(self.accept)
        self._filter("")
        self.search.setFocus()

    def _filter(self, text):
        words = text.casefold().split()
        self.matches = [
            e for e in self.entries if all(w in e[0].casefold() for w in words)
        ]
        self.results.clear()
        self.results.addItems([title for title, _, _ in self.matches])
        self.use.setEnabled(False)
        if self.matches:
            message = f"{len(self.matches)} of {len(self.entries)} · Down to browse, Enter to choose."
        elif "image" in words and not self.parent().doc.get("asset_prefixes"):
            message = "No matches. Images need a declared asset mount."
        elif "link" in words and not self.parent().doc.get("site_routes"):
            message = "No matches. Links need a verified destination page."
        elif not self.parent().targets:
            message = "No matches. Open a project folder with public functions beside this page."
        elif ("table" in words or "reader" in words) and not any(
            kind == "table" for _, kind, _ in self.entries
        ):
            message = "No matches. A table reader can take only cursor, limit and declared filters."
        else:
            message = "No matches. Try fewer words or look for shared sections in the Page menu."
        self.status.setText(message)
        self.search.setAccessibleDescription(message)
        self.results.setAccessibleDescription(message)

    def eventFilter(self, watched, event):
        if (
            watched is self.search
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            if self.matches:
                self.results.setFocus()
                self.results.setCurrentRow(0)
            return True
        return super().eventFilter(watched, event)

    def _changed(self):
        self.use.setEnabled(bool(self.results.selectedItems()))

    def accept(self):
        current = self.results.currentItem()
        if current and current.isSelected():
            _, self.kind, self.index = self.matches[self.results.currentRow()]
            super().accept()


class InsertDialog(QDialog):
    """Collect an explicit choice. The installed editor verifies the proposal."""

    def __init__(self, parent, doc, key, targets):
        super().__init__(parent)
        self.setWindowTitle("Insert component")
        self.resize(560, 550)
        self.doc = doc
        self.selected = key
        self.nodes = dict(_layers((doc.get("page") or {}).get("root", {})))
        self.blocked = (
            key not in self.nodes
            or doc.get("source_only")
            or doc.get("repair")
            or doc.get("shared")
            or (doc.get("readonly") and not doc.get("edit_display"))
            or any(
                node.get("kind") in (None, "opaque", "section")
                for node in self.nodes.values()
            )
        )
        self.used = {"hug", doc.get("name"), (doc.get("actor") or {}).get("name")}
        self.targets = [
            t for t in targets if _candidate(t) and t["name"] not in self.used
        ]
        for node in self.nodes.values():
            self.used.update((node.get("target"), node.get("binding")))

        box = QVBoxLayout(self)
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        panel = QWidget()
        panel.setObjectName("panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        form = self.form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        title = _note()
        title.setObjectName("heading")
        title.setText(f"{doc.get('name', '')} · {doc.get('settings', '')}")
        form.addRow(title)
        find = QKeySequence(QKeySequence.StandardKey.Find)
        keys = find.toString(QKeySequence.SequenceFormat.NativeText)
        self.browse = QPushButton(f"Find a component or function…  {keys}")
        QShortcut(find, self.browse, self._browse)
        self.browse.clicked.connect(self._browse)
        form.addRow(self.browse)
        self.kind = _row(form, "&Component", _combo())
        for kind in ("text", "heading", "row", "column", "form", "table"):
            self.kind.addItem(kind.title(), kind)
        self.group = _row(form, "&Parent", _combo())
        for path, node in self.nodes.items():
            if node.get("kind") in ("row", "column"):
                self.group.addItem(f"{path} · {node['kind'].title()}", path)
        if not self.group.count():
            self.group.addItem("Wrap the page in a column", "0")
        if key in self.nodes:
            index = self.group.findData(key)
            if index < 0:
                index = self.group.findData(key.rpartition(".")[0])
            self.group.setCurrentIndex(max(0, index))
        self.position = _row(form, "P&osition", _combo())

        self.text = _row(form, "&Text", QLineEdit())
        self.level = _row(form, "Heading &level", _number(1, 6, 2))
        self.route = _row(form, "&Destination page", _combo())
        self.route.addItem("Choose a page")
        if doc.get("site_routes"):
            self.kind.addItem("Page link", "link")
            for route in doc["site_routes"]:
                guarded = " · Guarded" if route["guarded"] else ""
                self.route.addItem(
                    f"{route['name']} · {route['route']}{guarded}", route
                )

        self.mount = _row(form, "Asset &mount", _combo())
        self.mount.addItem("Choose a mount")
        if doc.get("asset_prefixes"):
            self.kind.addItem("Image", "image")
            for prefix in doc["asset_prefixes"]:
                self.mount.addItem(prefix, prefix)
        self.filename = _row(form, "Image &file", QLineEdit())
        self.filename.setPlaceholderText("photos/desk.png")
        self.alt = _row(form, "Text &alternative", QLineEdit())
        self.decorative = QCheckBox("&Decorative image")
        form.addRow(self.decorative)

        self.target = _row(form, "Python &function", _combo())
        self.binding = _row(form, "Local &binding", QLineEdit())
        self.caption = _row(form, "Button capt&ion", QLineEdit())
        self.caption.setPlaceholderText("Use the function’s default")
        self.columns = _row(form, "P&ublic columns", QLineEdit())
        self.columns.setPlaceholderText("Column names separated by commas")
        self.add = QPushButton("Add declared &name")
        self.add.setAutoDefault(False)
        self.add.setMenu(QMenu(self.add))
        self.add.menu().triggered.connect(self._add_column)
        form.addRow(self.add)
        self.rows = _row(form, "Ro&ws per page", _number(1, 100, 20))
        self.refresh = _row(form, "Refresh &after", _combo())
        self.refresh.addItem("No event")
        for node in self.nodes.values():
            if node.get("kind") == "form" and node.get("binding"):
                self.refresh.addItem(node["binding"] + ".success", node["binding"])
        self.repeat = QCheckBox("Use another cop&y of this function")
        form.addRow(self.repeat)
        self.summary = _note()
        form.addRow(self.summary)
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton(
            "Review insertion", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.review.setDefault(True)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        QWidget.setTabOrder(self.repeat, self.review)
        QWidget.setTabOrder(self.review, cancel)

        self.kind.currentIndexChanged.connect(self._configure)
        self.group.currentIndexChanged.connect(self._place)
        self.target.currentIndexChanged.connect(self._choose)
        for field in (self.route, self.mount, self.refresh):
            field.currentIndexChanged.connect(self._update)
        for edit in (
            self.text,
            self.filename,
            self.alt,
            self.binding,
            self.caption,
            self.columns,
        ):
            edit.textChanged.connect(self._update)
        self.decorative.toggled.connect(self.alt.setDisabled)
        self.repeat.toggled.connect(self._update)
        self.decorative.toggled.connect(self._update)
        self._place()
        self._configure()
        if self.blocked:
            panel.setEnabled(False)
            self.summary.hide()
            cancel.setFocus()
        else:
            self.kind.setFocus()

    def _functions(self, kind):
        for target in self.targets:
            if kind == "form" or set(target["fields"]) <= {
                "cursor",
                "limit",
                *target.get("filters", []),
            }:
                yield target

    def _entries(self):
        # Match the exact order of the two combo boxes, including the
        # function placeholder. A public name can occur in several modules.
        for i in range(self.kind.count()):
            kind = self.kind.itemData(i)
            if kind in ("form", "table"):
                role = "Form action" if kind == "form" else "Table reader"
                for index, target in enumerate(self._functions(kind), 1):
                    yield f"{role} · {target['name']} · {target['file']}", kind, index
            else:
                yield self.kind.itemText(i), kind, None

    def _browse(self):
        if self.blocked:
            return
        self.previous = self.focusWidget()
        self.palette = _Palette(self)
        self.palette.finished.connect(self._picked)
        self.palette.open()

    def _picked(self, result):
        palette, self.palette = self.palette, None
        palette.deleteLater()
        self.activateWindow()
        if not result:
            (self.previous or self.kind).setFocus()
            return
        kind, index = palette.kind, palette.index
        self.kind.setCurrentIndex(self.kind.findData(kind))
        if index is not None:
            self.target.setCurrentIndex(index)
        field = {"form": self.binding, "table": self.columns, "image": self.mount}.get(
            kind, self.text
        )
        field.setFocus()
        # Changing roles can resize both the form and its validation note.
        self.layout().activate()
        self.form.activate()
        self.scroll.ensureWidgetVisible(field)
        if isinstance(field, QLineEdit):
            field.selectAll()

    def _place(self):
        group = self.group.currentData()
        node = self.nodes[group]
        children = node.get("children") or [node]
        self.position.clear()
        self.position.addItem("First", 0)
        selected = len(children)
        for i, child in enumerate(children):
            title = (
                child.get("properties", {}).get("text", {}).get("value")
                or child.get("binding")
                or child.get("target")
                or child.get("kind")
            )
            self.position.addItem(f"After {title} · {i + 1}", i + 1)
            if self.selected == f"{group}.{i}":
                selected = i + 1
        self.position.setCurrentIndex(selected)
        self.repeat.setChecked(False)

    def _configure(self):
        kind = self.kind.currentData()
        data = kind in ("form", "table")
        for control, visible in (
            (self.text, not data and kind != "image"),
            (self.level, kind == "heading"),
            (self.route, kind == "link"),
            (self.mount, kind == "image"),
            (self.filename, kind == "image"),
            (self.alt, kind == "image"),
            (self.decorative, kind == "image"),
            (self.target, data),
        ):
            self.form.setRowVisible(control, visible)
        hint = {
            "row": "First text in the row",
            "column": "First text in the column",
            "link": "Link text",
        }.get(kind, "")
        self.text.setPlaceholderText(hint)
        self.text.setAccessibleDescription(hint)
        with QSignalBlocker(self.target):
            self.target.clear()
            if data:
                self.target.addItem(
                    "Choose a form action"
                    if kind == "form"
                    else "Choose a table reader"
                )
                for t in self._functions(kind):
                    self.target.addItem(f"{t['name']} · {t['file']}", t)
        self._choose()

    def _choose(self):
        kind = self.kind.currentData()
        target = self.target.currentData()
        writer, reader = (
            bool(target and kind == "form"),
            bool(target and kind == "table"),
        )
        self.repeated = bool(
            target
            and any(
                n.get("kind") == kind and n.get("target") == target["name"]
                for n in self.nodes.values()
            )
        )
        self.repeat.setChecked(False)
        self.form.setRowVisible(self.repeat, self.repeated)
        for field in (self.binding, self.caption):
            self.form.setRowVisible(field, writer)
        for field in (self.columns, self.rows, self.refresh):
            self.form.setRowVisible(field, reader)
        self.caption.clear()
        if writer:
            base = binding = target["name"] + "_form"
            suffix = 2
            while binding in self.used:
                binding = f"{base}_{suffix}"
                suffix += 1
            self.binding.setText(binding)
        # Changing the function never transfers public columns or success links.
        self.columns.clear()
        self.refresh.setCurrentIndex(0)
        menu = self.add.menu()
        menu.clear()
        if reader:
            for name in target.get("table_columns", []):
                if _public(name):
                    menu.addAction(name)
        self.form.setRowVisible(self.add, bool(menu.actions()))
        self._update()

    def _names(self):
        return [part.strip() for part in self.columns.text().split(",")]

    def _add_column(self, action):
        current = self.columns.text().rstrip()
        if current:
            current += " " if current.endswith(",") else ", "
        self.columns.setText(current + action.text())
        self.columns.setFocus()

    def _problem(self):
        if self.blocked:
            return "Select an editable layer on a saved page without shared or computed content."
        kind = self.kind.currentData()
        if kind == "image":
            if not self.mount.currentData():
                return "Choose a declared asset mount."
            path = self.filename.text()
            if not re.fullmatch(
                r"[A-Za-z0-9_./-]+\.(?:png|jpg|jpeg|gif|webp)",
                path,
                re.IGNORECASE | re.ASCII,
            ) or any(
                not p or p.startswith(".") or p.endswith(".") for p in path.split("/")
            ):
                return "Enter a relative PNG, JPEG, GIF or WebP path such as photos/desk.png."
            if not self.decorative.isChecked() and not self.alt.text().strip():
                return "Describe the image or mark it as decorative."
        elif kind in ("form", "table"):
            target = self.target.currentData()
            if not target:
                if self.target.count() <= 1:
                    return "Open a project with an eligible function beside this page."
                return "Select a function to review its inputs and effects."
            if kind == "form":
                binding = self.binding.text().strip()
                if (
                    not _public(binding)
                    or binding in self.used
                    or binding == target["name"]
                ):
                    return "Choose a distinct public Python name for the local binding."
                if self.caption.text() and not self.caption.text().strip():
                    return "Enter a button caption or leave it empty."
            else:
                columns = self._names()
                if not all(map(_public, columns)) or len(set(columns)) != len(columns):
                    return "Enter distinct public column names separated by commas."
            if self.repeated and not self.repeat.isChecked():
                return "Confirm that you want another copy of this function."
        elif not self.text.text().strip():
            return "Enter text for this component."
        elif kind == "link" and not self.route.currentData():
            return "Choose a destination page."
        return ""

    def _update(self):
        kind = self.kind.currentData()
        target = self.target.currentData()
        actor = self.doc.get("actor")
        lines = [
            f"This page uses {actor['name']} from {actor['path']}. Verify access for each action and reader."
            if actor
            else "No access provider is attached. Anyone reaching this page can use its controls."
        ]
        if target:
            if kind == "form":
                fields = ", ".join(target["fields"])
                lines.append(
                    f"Submitting the form calls {target['name']}({fields}). Check permissions in Python."
                )
            else:
                names = self._names()
                for action in self.add.menu().actions():
                    action.setEnabled(action.text() not in names)
                event = self.refresh.currentData()
                when = "on load" + (f" and after {event} succeeds" if event else "")
                lines.append(f"The table calls {target['name']} {when}.")
                if all(map(_public, names)):
                    lines.append(f"Visitors can read {', '.join(names)}.")
            if self.repeated:
                lines.append(
                    "Another copy can make the existing key explicit. Review both placements and their success events."
                )
        elif kind == "link":
            if (self.route.currentData() or {}).get("guarded"):
                lines.append(
                    "This link reveals a guarded page’s address to every viewer. Check access at the destination."
                )
            else:
                lines.append(
                    "Viewers see the link and its address. Check access at the destination."
                )
        elif kind == "image":
            lines.append(
                "The page guard does not protect mounted files. No image is loaded or verified."
            )
        self.summary.setText("\n".join(lines))
        self.review.setAccessibleDescription(self.summary.text())
        problem = self._problem()
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.review.setEnabled(not problem)

    def accept(self):
        if not self._problem():
            super().accept()

    def operation(self):
        """Return the exact manage operation. No Python source or authority is supplied."""
        if problem := self._problem():
            raise ValueError(problem)
        kind = self.kind.currentData()
        component = {"kind": kind}
        text = self.text.text()
        if kind in ("row", "column"):
            component["children"] = [{"kind": "text", "text": text}]
        elif kind == "link":
            component.update(label=text, path=self.route.currentData()["route"])
        elif kind == "image":
            component.update(
                path=self.mount.currentData() + "/" + self.filename.text(),
                alt="" if self.decorative.isChecked() else self.alt.text(),
            )
        elif kind in ("form", "table"):
            target = self.target.currentData()
            component["target"] = {"name": target["name"], "path": target["file"]}
            if kind == "form":
                component.update(
                    binding=self.binding.text().strip(),
                    button=self.caption.text() or None,
                    clear_on_success=[],
                    focus_on_success=None,
                )
            else:
                component.update(
                    columns=self._names(),
                    page_size=self.rows.value(),
                    refresh_on=self.refresh.currentData(),
                    refresh_every=None,
                )
        else:
            component["text"] = text
            if kind == "heading":
                component["level"] = self.level.value()
        return {
            "kind": "insert",
            "parent": [int(i) for i in self.group.currentData().split(".")[1:]],
            "index": self.position.currentData(),
            "repeat": self.repeated and self.repeat.isChecked(),
            "component": component,
        }
