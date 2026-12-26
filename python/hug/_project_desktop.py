"""Browse without imports. Trust and open a module or one reviewed local alias."""

import json
from pathlib import Path

from PySide6.QtCore import QProcess, QSignalBlocker, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ._desktop import Choice, NavigationList, _show, label
from ._library import _public

_SURFACES = ("GET", "POST", "Stream", "Page", "UI", "CLI")


class Project(QWidget):
    def __init__(self, cli: Path, root: Path):
        super().__init__()
        if not cli.is_absolute() or not root.is_absolute():
            raise ValueError("Choose a resolved Hug executable and project root.")
        self.cli = cli
        self.root = root
        self.module = ""
        self.catalog = None
        self.apps = {}
        self.setWindowTitle(root.name or "Project")
        layout = QVBoxLayout(self)
        layout.addWidget(label(str(root)))
        row = QHBoxLayout()
        layout.addLayout(row)
        self.up = QPushButton("Up")
        self.up.clicked.connect(self.parent_module)
        row.addWidget(self.up)
        self.path = label("Project", level=2)
        row.addWidget(self.path, 1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(lambda: self.fetch(self.module))
        row.addWidget(refresh)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.enter)
        search_row = QHBoxLayout()
        layout.addLayout(search_row)
        search_row.addWidget(self.search, 1)
        self.search_project = QPushButton("Search project")
        self.search_project.setEnabled(False)
        self.search_project.clicked.connect(
            lambda: self.fetch(self.module, query=self.search.text().strip())
        )
        search_row.addWidget(self.search_project)
        self.surface = Choice()
        self.surface.setAccessibleName("Filter by authored interface")
        self.surface.currentIndexChanged.connect(
            lambda: self.filter(self.search.text())
        )
        self.surface.hide()
        layout.addWidget(self.surface)
        self.items = NavigationList()
        self.items.setAccessibleName("Modules and declarations")
        self.items.currentItemChanged.connect(self.describe)
        self.items.itemActivated.connect(self.enter)
        layout.addWidget(self.items)
        self.review = QPlainTextEdit()
        self.review.setReadOnly(True)
        self.review.setTabChangesFocus(True)
        self.review.setAccessibleName("Source details")
        self.review.setMaximumHeight(self.fontMetrics().height() * 7)
        layout.addWidget(self.review)
        self.imports = label("")
        layout.addWidget(self.imports)
        self.module_tools = QPlainTextEdit()
        self.module_tools.setAccessibleName("Tools in this module")
        self.module_tools.setReadOnly(True)
        self.module_tools.setTabChangesFocus(True)
        self.module_tools.setMaximumHeight(self.fontMetrics().height() * 5)
        self.module_tools.hide()
        layout.addWidget(self.module_tools)
        self.trust = QCheckBox("I trust this module and its imports")
        self.trust.toggled.connect(self.buttons)
        layout.addWidget(self.trust)
        self.alias_button = QPushButton("Open alias")
        self.alias_button.clicked.connect(self.open_alias)
        layout.addWidget(self.alias_button)
        self.open_button = QPushButton("Open module")
        self.open_button.clicked.connect(self.open_module)
        layout.addWidget(self.open_button)
        self.status = label("")
        layout.addWidget(self.status)
        self.running = label("")
        layout.addWidget(self.running)

        self.reader = self.process()
        self.reader.finished.connect(self.received)
        self.reader.errorOccurred.connect(self.read_error)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.reader.kill)
        self.fetch("")

    def process(self):
        child = QProcess(self)
        child.setProgram(str(self.cli))
        child.setWorkingDirectory(str(self.root))
        child.setStandardInputFile(QProcess.nullDevice())
        child.setStandardErrorFile(QProcess.nullDevice())
        return child

    def fetch(self, module, *, verify=False, query=None, function=None):
        if module and not all(_public(part) for part in module.split(".")):
            return
        self.trust.setChecked(False)
        if query is not None and (not query.isprintable() or len(query) > 128):
            self.status.setText(
                "Enter 1 to 128 printable characters to search this project."
            )
            self.search.setFocus()
            return
        self.module = module
        self.function = function
        self.verifying = verify
        if not verify:
            self.module_tools.hide()
            self.set_surfaces(())
        self.searching = query is not None
        self.setEnabled(False)
        if self.searching:
            # Only the explicit button scans beyond this level. The child
            # always runs in the project root, even inside a package.
            self.status.setText("Searching project…")
            self.reader.setArguments(
                ["library", "--search", query, "--root", ".", "--json"]
            )
        else:
            self.status.setText("Checking source…" if verify else "Reading source…")
            self.reader.setArguments(
                ["library", module, "--root", str(self.root), "--project", "--json"]
            )
        self.timeout.start(15000)
        self.reader.start()

    def read_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.received(1, QProcess.ExitStatus.CrashExit)

    def received(self, code, status):
        self.timeout.stop()
        self.setEnabled(True)
        self.up.setEnabled(self.searching or bool(self.module))
        self.up.setText("Back" if self.searching else "Up")
        hint = (
            "Filter results or search project again"
            if self.searching
            else "Search this level"
        )
        self.search.setPlaceholderText(hint)
        self.search.setAccessibleName(hint)
        self.path.setText(
            "Project search"
            if self.searching
            else self.module.replace(".", " / ") or "Project"
        )
        raw = bytes(self.reader.readAllStandardOutput())
        try:
            data = json.loads(raw)
            if code or status != QProcess.ExitStatus.NormalExit or data["version"] != 1:
                raise ValueError
            if self.searching:
                self.show_results(data)
                return
            if (
                data["kind"] != "project"
                or data["target"] != self.module
                or data["module"] != self.module
                or data["function"] is not None
            ):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            self.catalog = None
            self.items.clear()
            self.review.clear()
            self.imports.clear()
            self.module_tools.hide()
            self.set_surfaces(())
            self.buttons()
            self.status.setText(
                "Cannot search the project. Try a shorter query or go back."
                if self.searching
                else "Cannot read this module. Refresh or go up."
            )
            return
        if self.verifying and data == self.catalog:
            self.start_module()
            return
        self.catalog = data
        parents = [
            rev["module"].replace(".", "/") + "/__init__.py"
            for rev in data["revisions"]
            if rev["kind"] == "source" and self.module.startswith(rev["module"] + ".")
        ]
        self.imports.setText(
            "Package initializers: " + ", ".join(parents) if parents else ""
        )
        sections = data.get("module_sections", [])
        visible = {name for section in sections for name in section["names"]}
        self.module_tools.setVisible(bool(sections))
        if sections:
            lines = [f"Opening {self.filename()} shows these tools"]
            if reason := data.get("layout_reason"):
                lines[0] += f" · {reason}"
            for section in sections:
                names = ", ".join(section["names"])
                group = section["label"]
                lines.append(f"{group} · {names}" if group else names)
            self.module_tools.setPlainText("\n".join(lines))
        self.search.clear()
        self.items.clear()
        self.review.clear()
        for item in data["modules"]:
            name = item["name"]
            detail = f"{name} · {item['kind']}"
            can_browse = item["kind"] in ("namespace", "package", "source")
            hint = (
                "Press Enter to browse."
                if can_browse
                else "No unambiguous Python source file."
            )
            self.add(detail, f"{detail}\n{hint}", name if can_browse else None)
        if data.get("module_capability") == "page":
            self.add(
                "Authored application",
                "Open this module to use its authored page and access checks.",
                None,
            )
        selected = None
        available = set()
        for item in data["callables"]:
            name = f"{self.module}.{item['name']}"
            text = name + (item["signature"] or "")
            if item["evidence"] != "source":
                text += f" · {item['evidence']} ({item['origin']})"
            surfaces = [
                label
                for label in _SURFACES
                if label.lower() in item.get("authored_surfaces", ())
            ]
            if surfaces:
                available.update(surfaces)
                text += " · " + ", ".join(surfaces)
            unresolved = [f["name"] for f in item["fields"] if not f["control"]]
            hint = "Unresolved controls: " + ", ".join(unresolved) if unresolved else ""
            alias = item.get("alias_form") and item.get("review")
            if alias:
                hint = (
                    "Open this alias separately to see its form. From the terminal, "
                    "run from the project root only if you trust the module and its imports. "
                    "This runs Python.\n"
                    f"hug ui {name} --library-root . --trust-library"
                )
            elif item.get("alias_requires_package"):
                hint = (
                    "Opening this alias requires an __init__.py in each parent package. "
                    "You can still browse it in a namespace package."
                )
            elif item["evidence"] == "alias" and not item.get("review"):
                hint = (
                    "No individual launch review is available for this alias. "
                    "Large modules can omit per-function reviews."
                )
            if sections and item["name"] not in visible:
                hint = ("Not shown when opening this module.\n" + hint).strip()
            if surfaces and data.get("module_capability") == "page":
                hint = (
                    "Opening this module starts its authored application with its access checks.\n"
                    + hint
                ).strip()
            row = self.add(
                text,
                "\n".join(filter(None, (text, hint, item["doc"]))),
                None,
                alias=item["name"] if alias else None,
                surfaces=surfaces,
            )
            if item["name"] == self.function and item["evidence"] in (
                "source",
                "alias",
            ):
                selected = row
        self.set_surfaces(available)
        self.filter("")
        note = "\n".join(data["warnings"])
        if self.function:
            self.items.setCurrentItem(selected)
            if selected is None:
                note = "This search result changed. Review the module again."
        if self.verifying:
            note = "Source changed. Review it again."
        elif (
            not note
            and (data["selected"] or {}).get("kind") == "source"
            and not data.get("module_review")
            and not any(item.get("alias_form") for item in data["callables"])
        ):
            note = (
                "Browse only. Select a module with an authored page or supported public "
                "functions. Check the project root, package files and settings."
            )
        self.status.setText(
            note
            or "Browsing reads source only. Opening runs the module and its imports."
        )
        self.buttons()
        (self.items if selected else self.search).setFocus()

    def show_results(self, data):
        self.catalog = None
        self.items.clear()
        self.imports.clear()
        for match in data["matches"]:
            module = match["module"]
            title = f"{module}.{match['name']}{match['signature']}"
            self.add(title, title + "\n" + match["doc"], module, match["name"])
        self.filter("")
        summary = (
            "Press Enter to browse a match. Typing filters these results."
            if self.items.count()
            else "No matching public functions. Try another term with Search project."
        )
        if data["truncated"]:
            summary += " Partial results. Narrow the search."
        if data["skipped"]:
            summary += f" Skipped sources: {data['skipped']}."
        self.status.setText(summary)
        (self.items if self.items.count() else self.search).setFocus()

    def set_surfaces(self, available):
        with QSignalBlocker(self.surface):
            self.surface.clear()
            if available:
                self.surface.addItem("All")
                self.surface.addItems([s for s in _SURFACES if s in available])
        self.surface.setVisible(bool(available))

    def add(self, title, details, module, function=None, *, alias=None, surfaces=()):
        item = QListWidgetItem(title)
        item.details = details
        item.module = module
        item.function = function
        item.alias = alias
        item.surfaces = surfaces
        self.items.addItem(item)
        return item

    def filter(self, text):
        self.trust.setChecked(False)
        query = text.casefold()
        # A freshly loaded result set is unfiltered, with the query still in the box.
        self.search_project.setEnabled(bool(self.search.text().strip()))
        surface = (
            self.surface.currentText() if self.surface.currentIndex() > 0 else None
        )
        first = None
        for index in range(self.items.count()):
            item = self.items.item(index)
            item.setHidden(
                query not in item.details.casefold()
                or (surface is not None and surface not in item.surfaces)
            )
            if not item.isHidden() and first is None:
                first = item
        self.items.setCurrentItem(first)
        if first is None:
            self.review.setPlainText("No matching public declarations.")
        self.buttons()

    def describe(self, current, _previous):
        self.trust.setChecked(False)
        self.review.setPlainText(current.details if current else "")
        self.buttons()

    def enter(self):
        item = self.items.currentItem()
        if item and not item.isHidden() and item.module:
            self.fetch(item.module, function=item.function)
        elif item:
            self.review.setFocus()

    def parent_module(self):
        self.fetch(self.module if self.searching else self.module.rpartition(".")[0])

    def buttons(self):
        source = self.catalog and self.catalog["selected"]
        current = self.items.currentItem()
        alias = current.alias if current else None
        available = bool(
            source
            and source["kind"] == "source"
            and self.catalog.get("module_review")
            and current
            and self.catalog.get("module_capability") in ("page", "forms")
        )
        self.trust.setVisible(available or bool(alias))
        self.alias_button.setVisible(bool(alias))
        if alias:
            self.alias_button.setText(f"Open {alias}")
        self.open_button.setVisible(available)
        if available:
            self.open_button.setText(f"Open {self.filename()}")
        self.trust.setEnabled(self.module not in self.apps)
        trusted = self.trust.isEnabled() and self.trust.isChecked()
        self.open_button.setEnabled(available and trusted)
        self.alias_button.setEnabled(bool(alias) and trusted)

    def filename(self):
        return self.module.replace(".", "/") + ".py"

    def open_module(self):
        if self.open_button.isEnabled() and self.trust.isChecked():
            self.fetch(self.module, verify=True)

    def open_alias(self):
        if self.alias_button.isEnabled() and self.trust.isChecked():
            self.fetch(
                self.module, verify=True, function=self.items.currentItem().alias
            )

    def start_module(self):
        name = self.module
        child = self.process()
        child.setStandardOutputFile(QProcess.nullDevice())
        if self.function is not None:
            # The identical catalog was checked again after explicit trust.
            # Pass the exact callable review to catch changes before import.
            alias = next(
                item
                for item in self.catalog["callables"]
                if item["name"] == self.function
            )
            child.setArguments(
                [
                    "ui",
                    f"{name}.{self.function}",
                    "--library-root",
                    str(self.root),
                    "--trust-library",
                    "--project-alias-review",
                    alias["review"],
                ]
            )
        else:
            child.setArguments(
                [
                    "ui",
                    "--project-review",
                    self.catalog["module_review"],
                    self.filename(),
                ]
            )
        self.apps[name] = child
        self.running_changed()
        self.status.setText("Opening the selected file. Hug checks its live bindings.")
        child.finished.connect(lambda code, status: self.closed(name, code, status))
        child.errorOccurred.connect(lambda error: self.failed(name, error))
        child.start()

    def failed(self, name, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.closed(name, 1, QProcess.ExitStatus.CrashExit)

    def closed(self, name, code, status):
        self.apps.pop(name).deleteLater()
        self.running_changed()
        if code or status != QProcess.ExitStatus.NormalExit:
            self.status.setText(
                f"Cannot open {name}. Check the module and its interfaces."
            )
        else:
            self.status.setText(f"Closed {name}.")

    def running_changed(self):
        self.setProperty("hugPending", bool(self.apps))
        self.running.setText(
            "Close these tools before leaving the project: " + ", ".join(self.apps)
            if self.apps
            else ""
        )
        self.buttons()

    def end_session(self):
        # A completed read delivered during teardown cannot grant a launch.
        self.verifying = False
        self.timeout.stop()
        if self.reader.state() != QProcess.ProcessState.NotRunning:
            self.reader.kill()
            self.reader.waitForFinished()
        for child in tuple(self.apps.values()):
            child.waitForFinished(-1)


def launch(cli: Path, root: Path) -> int:
    return _show(lambda: Project(cli, root))
