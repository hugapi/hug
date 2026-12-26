"""Read the selected library catalog in a CLI child. Import only in a trusted form."""

import json
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ._desktop import Choice, _show, label
from ._library import _TYPES, _public
from ._signatures import _hide_default


class Browser(QWidget):
    def __init__(self, cli: Path, root: Path, target: str, kind: str):
        super().__init__()
        if not cli.is_absolute() or not root.is_absolute():
            raise ValueError("Use a resolved Hug executable and library directory.")
        self.root = str(root)
        self.setWindowTitle("Library")
        layout = QVBoxLayout(self)
        layout.addWidget(label("Library", level=1))
        source = {
            "stdlib": "Python standard library",
            "installed": "Installed packages",
        }.get(kind, "Project")
        layout.addWidget(label(f"{source} · {root}"))
        self.address = QLineEdit(target)
        self.address.setAccessibleName("Module or function")
        self.address.setPlaceholderText("Module or function, e.g. calendar.isleap")
        self.browse = QPushButton("Browse")
        self.up = QPushButton("Up")
        self.up.setAccessibleName("Up to parent module")
        row = QHBoxLayout()
        for control in (self.up, self.address, self.browse):
            row.addWidget(control)
        layout.addLayout(row)
        self.search = QLineEdit()
        self.search.setAccessibleName("Filter this module")
        self.search.setPlaceholderText("Filter this module")
        layout.addWidget(self.search)
        self.items = QListWidget()
        self.items.setAccessibleName("Modules and functions")
        layout.addWidget(self.items)
        self.review = QPlainTextEdit()
        self.review.setReadOnly(True)
        self.review.setTabChangesFocus(True)
        self.review.setAccessibleName("Selection details")
        self.review.setFixedHeight(self.review.fontMetrics().lineSpacing() * 6 + 14)
        layout.addWidget(self.review)
        self.fields = QFormLayout()
        layout.addLayout(self.fields)
        layout.addWidget(label("Opening a form runs the module's top-level code."))
        self.trust = QCheckBox("I trust this library and its imports")
        layout.addWidget(self.trust)
        self.open_form = QPushButton("Open form")
        layout.addWidget(self.open_form)
        self.status = label("")
        layout.addWidget(self.status)

        self.child = QProcess(self)
        self.child.setProgram(str(cli))
        self.child.setStandardErrorFile(QProcess.nullDevice())
        self.child.finished.connect(self.finished)
        self.child.errorOccurred.connect(self.failed)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.child.kill)
        self.up.clicked.connect(self.parent_module)
        self.browse.clicked.connect(self.fetch)
        self.address.returnPressed.connect(self.fetch)
        self.address.textChanged.connect(self.invalidate)
        self.items.currentRowChanged.connect(self.select)
        self.items.itemActivated.connect(self.enter)
        self.search.textChanged.connect(self.filter)
        self.trust.toggled.connect(self.buttons)
        self.open_form.clicked.connect(self.open)
        self.mode = None
        self.catalog = None
        self.fetch()

    def invalidate(self):
        self.catalog = None
        self.items.clear()
        self.search.clear()
        self.select()

    def fetch(self, *, verify=False):
        if self.mode:
            return
        if not verify:
            self.invalidate()
        target = self.address.text().strip()
        if target and not all(_public(part) for part in target.split(".")):
            self.status.setText("Choose a dotted module or function name.")
            return
        args = ["library", target, "--root", self.root, "--json"]
        self.status.setText("Checking the catalog…" if verify else "Reading source…")
        self.start("verify" if verify else "browse", args)

    def start(self, mode, args):
        self.mode = mode
        self.setEnabled(False)
        form = mode == "form"
        self.setProperty("hugPending", form)
        self.child.setStandardOutputFile(QProcess.nullDevice() if form else "")
        self.child.setArguments(args)
        if not form:
            self.timeout.start(15000)
        self.child.start()

    def failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finished(1, QProcess.ExitStatus.CrashExit)

    def finished(self, code, status):
        mode, self.mode = self.mode, None
        if mode is None:
            return
        self.timeout.stop()
        self.setEnabled(True)
        self.setProperty("hugPending", False)
        self.trust.setChecked(False)
        failed = code != 0 or status != QProcess.ExitStatus.NormalExit
        if mode == "form":
            self.status.setText(
                "Cannot open the form. Review its live signature and environment."
                if failed
                else "Form closed."
            )
            return
        try:
            if failed:
                raise ValueError
            data = json.loads(bytes(self.child.readAllStandardOutput()))
            if data["version"] != 1 or data["target"] != self.address.text().strip():
                raise ValueError
            if mode == "verify" and data == self.catalog:
                self.status.setText("Close the form before closing this window.")
                self.start("form", self.command)
                return
            self.populate(data)
            if mode == "verify":
                self.status.setText(
                    "Library changed. Review the new selection before opening."
                )
        except (ValueError, TypeError, KeyError):
            self.invalidate()
            self.status.setText(
                "Cannot read this selection. Check the library directory and public name."
            )

    def populate(self, data):
        self.invalidate()
        self.catalog = data
        chosen = None
        for item in [*data["modules"], *data["callables"]]:
            module = "kind" in item
            entry = QListWidgetItem(item["name"] + ("  /" if module else ""))
            entry.setData(Qt.ItemDataRole.UserRole, item)
            self.items.addItem(entry)
            if not module and item["name"] == data["function"]:
                chosen = entry
        self.status.setText(
            "\n".join(data["warnings"])
            or "Browse without importing. Review the signature before choosing types."
        )
        self.up.setEnabled(bool(data["module"]))
        if chosen:
            self.items.setCurrentItem(chosen)
        elif self.items.count() == 0:
            self.review.setPlainText(
                "No public declarations found. For compiled functions, type the full name, e.g. math.sqrt."
            )
        self.items.setFocus()

    def parent_module(self):
        module = self.catalog["module"]
        self.address.setText(
            module if self.catalog.get("function") else module.rpartition(".")[0]
        )
        self.fetch()

    def filter(self, text):
        for i in range(self.items.count()):
            item = self.items.item(i)
            item.setHidden(text.casefold() not in item.text().casefold())
        if self.items.currentItem() and self.items.currentItem().isHidden():
            self.items.setCurrentRow(-1)

    def enter(self, entry):
        item = entry.data(Qt.ItemDataRole.UserRole)
        if "kind" in item:
            self.address.setText(item["name"])
            self.fetch()
        elif self.inputs:
            next(iter(self.inputs.values())).setFocus()
        else:
            self.trust.setFocus()

    def select(self):
        self.function = None
        self.inputs = {}
        self.review.clear()
        while self.fields.rowCount():
            self.fields.removeRow(0)
        self.trust.setEnabled(False)
        self.trust.setChecked(False)
        self.open_form.setEnabled(False)
        if not self.catalog:
            self.up.setEnabled(False)
            return
        selected = self.items.currentItem()
        if not selected:
            return
        item = selected.data(Qt.ItemDataRole.UserRole)
        if "kind" in item:
            self.review.setPlainText(
                f"{item['name']} · {item['kind']}\nPress Enter to browse."
            )
            return
        self.function = f"{self.catalog['module']}.{item['name']}"
        details = [self.function + (item.get("signature") or "")]
        if item["origin"] != self.function:
            details.append(f"Defined by {item['origin']}")
        if item.get("stub_signature"):
            details.append(f"Stub signature {item['stub_signature']}")
        details.append(item.get("doc"))
        for suggestion in item["suggestions"]:
            conflict = " (conflict)" if suggestion["conflict"] else ""
            details.append(
                f"{suggestion['style']} suggestion for {suggestion['name']}: {suggestion['annotation']}{conflict}"
            )
        self.review.setPlainText("\n".join(filter(None, details)))
        if item["evidence"] == "unverified":
            self.review.appendPlainText(
                "The compiled function is unverified. Enter name=type for each parameter, separated by commas."
            )
            types = QLineEdit()
            types.setPlaceholderText("x=float, y=float")
            types.setAccessibleName("Confirm parameter types")
            self.fields.addRow("Confirm types", types)
            self.inputs[None] = types
            types.textChanged.connect(self.changed)
        else:
            self.review.appendPlainText(f"Evidence from {item['evidence']}.")
        for field in item["fields"]:
            if field.get("type") in _TYPES and item["evidence"] != "stub":
                continue
            name = field["name"]
            choice = Choice()
            choice.setAccessibleName(f"Type for {name}")
            choice.setPlaceholderText("Choose a type")
            choice.addItems(list(_TYPES))
            choice.setCurrentIndex(-1)
            self.fields.addRow(name, choice)
            self.inputs[name] = choice
            choice.currentIndexChanged.connect(self.changed)
        previous = self.review
        for control in self.inputs.values():
            QWidget.setTabOrder(previous, control)
            previous = control
        QWidget.setTabOrder(previous, self.trust)
        self.buttons()

    def changed(self):
        self.trust.setChecked(False)
        self.buttons()

    def types(self):
        if None in self.inputs:
            pairs = self.inputs[None].text().split(",")
            result = {}
            for pair in pairs:
                key, _, value = pair.strip().partition("=")
                if (
                    not _public(key)
                    or _hide_default(key)
                    or value not in _TYPES
                    or key in result
                ):
                    return None
                result[key] = value
            return result
        if any(widget.currentIndex() < 0 for widget in self.inputs.values()):
            return None
        return {name: widget.currentText() for name, widget in self.inputs.items()}

    def buttons(self):
        ready = bool(self.function) and self.types() is not None
        self.trust.setEnabled(ready)
        self.open_form.setEnabled(ready and self.trust.isChecked())

    def open(self):
        if self.mode or not self.trust.isChecked() or not self.open_form.isEnabled():
            return
        self.command = [
            "ui",
            self.function,
            "--library-root",
            self.root,
            "--trust-library",
        ]
        review = self.items.currentItem().data(Qt.ItemDataRole.UserRole).get("review")
        if isinstance(review, str):
            self.command.extend(["--library-review", review])
        for name, value in self.types().items():
            self.command.extend(["--type", f"{name}={value}"])
        self.fetch(verify=True)

    def end_session(self):
        if self.mode:
            if self.mode != "form":
                self.mode = None
                self.child.kill()
            self.child.waitForFinished(-1)


def launch(cli: Path, root: Path, target: str, kind: str):
    return _show(lambda: Browser(cli, root, target, kind))
