"""Read source in a CLI child. Require separate trust for inspection and launch."""

import json
import os
import signal
import subprocess
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ._desktop import Choice, NavigationList, _show, label
from ._library import _TYPES, _public
from ._signatures import _hide_default

_PAIRS = (
    "Use each public name once, for example x=float, y=int. "
    "Choose str, int, float or bool."
)
_SCALAR_HELP = (
    "str passes one text value, even with commas. "
    "For a list of numbers, use a typed Python wrapper."
)


def reserve_launch():
    """Reserve the catalog's pipes before the trusted import can read or print."""
    ready = os.fdopen(os.dup(1), "wb", buffering=0)
    grant = os.fdopen(os.dup(0), "rb", buffering=0)
    with open(os.devnull, "r+b", buffering=0) as sink:
        os.dup2(sink.fileno(), 0)
        os.dup2(sink.fileno(), 1)

    def activate():
        # No window can become interactive until the catalog stops accepting
        # cancellation. The catalog may have exited while the module loaded.
        with ready, grant:
            ready.write(b"R")
            if grant.read(1) != b"G":
                raise ValueError("Library form opening cancelled.")

    return activate


def _stop(child):
    pid = child.processId()
    if pid:
        try:
            if os.name == "nt":
                root = Path(os.environ.get("SystemRoot", ""))
                if root.is_absolute():
                    subprocess.run(
                        [root / "System32/taskkill.exe", "/T", "/F", "/PID", str(pid)],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=2,
                        check=False,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
            elif pid > 1 and os.getpgid(pid) == pid:
                os.killpg(pid, signal.SIGKILL)
        except (OSError, subprocess.TimeoutExpired):
            pass
    child.kill()


class Browser(QWidget):
    def __init__(self, cli: Path, root: Path, target: str, kind: str):
        super().__init__()
        if not cli.is_absolute() or not root.is_absolute():
            raise ValueError("Use a resolved Hug executable and library directory.")
        self.root = str(root)
        self.setWindowTitle("Library")
        panel = QVBoxLayout(self)
        self.controls = QWidget()
        panel.addWidget(self.controls)
        layout = QVBoxLayout(self.controls)
        layout.setContentsMargins(0, 0, 0, 0)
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
        self.items = NavigationList()
        self.items.setAccessibleName("Modules and functions")
        layout.addWidget(self.items)
        self.review = QPlainTextEdit()
        self.review.setReadOnly(True)
        self.review.setTabChangesFocus(True)
        self.review.setAccessibleName("Selection details")
        self.review.setFixedHeight(self.review.fontMetrics().lineSpacing() * 6 + 14)
        layout.addWidget(self.review)
        self.inspect_trust = QCheckBox("I trust this import for inspection")
        self.inspect_button = QPushButton("Inspect signature")
        for control in (self.inspect_trust, self.inspect_button):
            control.hide()
            layout.addWidget(control)
        self.inspect_button.setEnabled(False)
        self.inspect_trust.toggled.connect(self.inspect_button.setEnabled)
        self.inspect_button.clicked.connect(self.inspect_signature)
        self.fields = QFormLayout()
        layout.addLayout(self.fields)
        layout.addWidget(label("Opening a form runs the module's top-level code."))
        self.trust = QCheckBox("I trust this library and its imports")
        layout.addWidget(self.trust)
        self.open_form = QPushButton("Open form")
        layout.addWidget(self.open_form)
        self.status = label("")
        panel.addWidget(self.status)
        self.cancel = QPushButton("Cancel opening")
        self.cancel.hide()
        self.cancel.clicked.connect(self.cancel_open)
        panel.addWidget(self.cancel)

        self.child = QProcess(self)
        if os.name == "posix":
            self.child.setUnixProcessParameters(
                QProcess.UnixProcessFlag.CreateNewSession
            )
        self.child.setProgram(str(cli))
        self.child.setStandardErrorFile(QProcess.nullDevice())
        self.child.readyReadStandardOutput.connect(self.ready)
        self.child.finished.connect(self.finished)
        self.child.errorOccurred.connect(self.failed)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.expired)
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

    def inspect_signature(self):
        if self.mode or not self.inspect_trust.isChecked() or None not in self.inputs:
            return
        item = self.items.currentItem().data(Qt.ItemDataRole.UserRole)
        self.inspect_trust.setChecked(False)
        self.trust.setChecked(False)
        self.status.setText("Importing for inspection…")
        self.start(
            "inspect",
            [
                "library",
                self.function,
                "--root",
                self.root,
                "--library-review",
                item["review"],
                "--inspect",
                "--trust-library",
                "--json",
            ],
        )

    def invalidate(self):
        self.catalog = None
        self.address.setAccessibleDescription("")
        self.items.setAccessibleDescription("")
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
            self.message("Choose a dotted module or function name.", self.address)
            return
        args = ["library", target, "--root", self.root, "--json"]
        self.status.setText("Checking the catalog…" if verify else "Reading source…")
        self.start("verify" if verify else "browse", args)

    def start(self, mode, args):
        self.mode = mode
        self.controls.setEnabled(False)
        env = QProcessEnvironment.systemEnvironment()
        if mode == "opening":
            env.insert("HUG_INTERNAL_NATIVE_OPEN", "1")
            self.status.setText("Opening form…")
        if mode in ("opening", "inspect"):
            self.cancel.setText(
                "Cancel inspection" if mode == "inspect" else "Cancel opening"
            )
            self.cancel.setShortcut("Esc")
            self.cancel.show()
            self.cancel.setFocus()
        self.child.setProcessEnvironment(env)
        self.child.setArguments(args)
        self.timeout.start(15000)
        self.child.start()

    def ready(self):
        if self.mode != "opening":
            return
        if bytes(self.child.read(1)) != b"R" or self.child.write(b"G") != 1:
            self.cancel_open()
            return
        self.mode = "form"
        self.timeout.stop()
        self.cancel.hide()
        self.setProperty("hugPending", True)
        self.status.setText("Close the form before closing this window.")

    def cancel_open(self, *, timeout=False):
        if self.mode == "inspect":
            self.mode = "inspection_cancelled"
            self.cancel.hide()
            self.timeout.stop()
            # The inspector owns a separate worker group. Let it reap that
            # group on SIGTERM, or stop the full process tree on Windows.
            if os.name == "posix":
                self.child.terminate()
            else:
                _stop(self.child)
        elif self.mode == "opening":
            self.mode = "timeout" if timeout else "cancelled"
            self.cancel.hide()
            self.timeout.stop()
            _stop(self.child)

    def expired(self):
        if self.mode == "opening":
            self.cancel_open(timeout=True)
        elif self.mode in ("browse", "verify"):
            self.child.kill()

    def failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finished(1, QProcess.ExitStatus.CrashExit)

    def message(self, text, control):
        self.status.setText(text)
        hint = "" if control is self.address else control.accessibleDescription()
        if not hint.startswith(text):
            control.setAccessibleDescription(f"{text} {hint}".strip())
        control.setFocus()

    def finished(self, code, status):
        mode, self.mode = self.mode, None
        if mode is None:
            return
        self.timeout.stop()
        self.controls.setEnabled(True)
        self.cancel.hide()
        self.setProperty("hugPending", False)
        self.trust.setChecked(False)
        failed = code != 0 or status != QProcess.ExitStatus.NormalExit
        if mode == "inspection_cancelled":
            self.message("Inspection cancelled.", self.inspect_trust)
            return
        if mode in ("cancelled", "timeout"):
            self.message(
                "Opening cancelled."
                if mode == "cancelled"
                else "Opening timed out. Check the library's startup code.",
                self.trust,
            )
            return
        if mode in ("opening", "form"):
            if failed or mode == "opening":
                self.message(
                    "Cannot open the form. Review its live signature and environment.",
                    next(iter(self.inputs.values()), self.trust),
                )
            else:
                self.message("Form closed.", self.trust)
            return
        try:
            if failed:
                raise ValueError
            data = json.loads(bytes(self.child.readAllStandardOutput()))
            if mode == "inspect":
                item = self.items.currentItem().data(Qt.ItemDataRole.UserRole)
                if (
                    data["version"] != 1
                    or data["status"] != "inspected"
                    or data["target"] != self.function
                    or data["origin"] != item["origin"]
                    or data["kind"] != self.catalog["kind"]
                ):
                    raise ValueError
                self.select(receipt=data)
                self.message("Signature inspected. Review before opening.", self.review)
                return
            if data["version"] != 1 or data["target"] != self.address.text().strip():
                raise ValueError
            if mode == "verify" and data == self.catalog:
                self.start("opening", self.command)
                return
            self.populate(data)
            if mode == "verify":
                self.message(
                    "Library changed. Review the new selection before opening.",
                    self.items,
                )
        except (ValueError, TypeError, KeyError):
            if mode == "inspect":
                self.message(
                    "Cannot inspect this function. Browse again to check for changes.",
                    self.inspect_trust,
                )
                return
            self.invalidate()
            self.message(
                "Cannot read this selection. Check the library directory and public name.",
                self.address,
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

    def select(self, *, receipt=None):
        self.function = None
        self.inputs = {}
        self.review.clear()
        self.review.setAccessibleDescription("")
        self.inspect_trust.setChecked(False)
        self.inspect_trust.hide()
        self.inspect_button.hide()
        while self.fields.rowCount():
            self.fields.removeRow(0)
        self.trust.setEnabled(False)
        self.trust.setAccessibleDescription("")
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
        fields = item["fields"]
        previous = self.review
        if receipt is not None:
            self.review.appendPlainText("Live signature from trusted inspection.")
            fields = receipt["fields"]
            for field in fields:
                required = "required" if field["required"] else "optional"
                binding = field["binding"].replace("_", " ")
                self.review.appendPlainText(
                    f"{field['name']} · {field['annotation'] or 'choose type'} · {binding} · {required}"
                )
            self.review.moveCursor(self.review.textCursor().MoveOperation.Start)
        elif item["evidence"] == "unverified":
            self.review.appendPlainText(
                "The compiled function is unverified. "
                "To skip inspection, enter name=type for each parameter, separated by commas."
            )
            if item.get("review"):
                warning = (
                    f"Inspecting {self.function} runs the module's top-level code."
                )
                self.review.appendPlainText(warning)
                self.inspect_trust.setAccessibleDescription(warning)
                self.inspect_trust.show()
                self.inspect_button.show()
                QWidget.setTabOrder(self.review, self.inspect_trust)
                QWidget.setTabOrder(self.inspect_trust, self.inspect_button)
                previous = self.inspect_button
            types = QLineEdit()
            types.setPlaceholderText("x=float, y=float")
            types.setAccessibleName("Confirm parameter types")
            self.fields.addRow("Confirm types", types)
            self.inputs[None] = types
            types.textChanged.connect(self.changed)
        else:
            self.review.appendPlainText(f"Evidence from {item['evidence']}.")
        for field in fields:
            if (
                field.get("type" if receipt is None else "annotation") in _TYPES
                and item["evidence"] != "stub"
            ):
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
        if self.inputs:
            self.fields.insertRow(0, label(_SCALAR_HELP))
        for control in self.inputs.values():
            QWidget.setTabOrder(previous, control)
            previous = control
        QWidget.setTabOrder(previous, self.trust)
        self.buttons()

    def changed(self):
        self.inspect_trust.setChecked(False)
        self.trust.setChecked(False)
        self.buttons()
        self.status.setText(
            _PAIRS
            if None in self.inputs and self.types() is None
            else "Review the selected types before opening the form."
        )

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
        if self.function:
            self.trust.setAccessibleDescription(
                f"Opening {self.function} runs the module's top-level code."
            )
            # Qt exposes a selected combo's value as its accessible name.
            for index, (name, field) in enumerate(self.inputs.items()):
                hint = _PAIRS if name is None else f"Type for {name}."
                if index == 0:
                    hint += f" {_SCALAR_HELP}"
                field.setAccessibleDescription(hint)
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
            if self.mode == "inspect":
                self.cancel_open()
            elif self.mode not in ("form", "inspection_cancelled"):
                self.mode = None
                _stop(self.child)
            self.child.waitForFinished(-1)


def launch(cli: Path, root: Path, target: str, kind: str):
    return _show(lambda: Browser(cli, root, target, kind))
