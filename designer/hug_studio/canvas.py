"""Inert Qt canvas for the editor's validated source projections."""

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)


def _public(name):
    return all(part.strip() and not part.startswith("_") for part in name.split("."))


def _caption(name):
    return " ".join(part[:1].upper() + part[1:] for part in name.split("_"))


def _input(field, label, hint, rows, index):
    name = field["name"]
    # Source defaults can be computed or redacted. Never evaluate or copy them.
    samples = {
        "integer": 10,
        "number": 10.0,
        "text": "Example",
        "textarea": "Example",
        "email": "sample@example.org",
        "checkbox": False,
        "date": "2026-01-15",
        "time": "10:30",
        "datetime-local": "2026-01-15T10:30",
        "strings": ["Example"],
    }
    kind = field["control"]
    control = kind.removeprefix("nullable_")
    if control == "text" and rows:
        control = "textarea"
    elif control == "number" and (
        field.get("integer") or (field.get("type") or "").startswith("int")
    ):
        control = "integer"
    elif control == "repeatable_text":
        control = "strings"
    choices = field.get("choices", [])
    if control == "select" and not choices:
        choices = ["true", "false"]
    item = {
        "name": name,
        "label": label,
        "hint": hint,
        "control": control,
        "nullable": kind.startswith("nullable_"),
        "required": field["required"],
        "choices": choices,
    }
    if rows:
        item["rows"] = rows
    if control == "file" and field.get("file"):
        item["max_bytes"] = field["file"]["max_bytes"]
        item["accept"] = field["file"].get("accept")
    if choices:
        if field.get("choices"):
            item["default"] = (
                choices[index]
                if type(index) is int and 0 <= index < len(choices)
                else choices[0]
            )
        else:
            item["boolean"] = True
            item["default"] = "false"
    elif control in samples:
        item["default"] = samples[control]
    return item


def _form(opened, overrides, example_inputs=None):
    """Build the same inert description for a draft or a reopened form."""
    defaults = opened["defaults"]
    title = defaults["button"]["value"]
    fields = {field["name"]: field for field in opened["fields"]}
    inputs = []
    for name in overrides.get("order", defaults["order"]["value"]):
        if not _public(name):
            continue
        field = fields[name]
        props = overrides.get("fields", {}).get(name, {})
        inferred = defaults["fields"][name]
        item = _input(
            field,
            props.get("label", inferred["label"]["value"]),
            props.get("hint", inferred["hint"]["value"]) or "",
            props.get("rows", opened.get("preview_rows", {}).get(name)),
            opened.get("preview_choices", {}).get(name),
        )
        if example_inputs is not None:
            value = example_inputs.get(name)
            if item.get("boolean") and type(value) is bool:
                value = "true" if value else "false"
            item["default"] = value
            if name not in example_inputs:
                hint = "Omitted from this preview."
            elif value is None:
                hint = "Explicit null."
            elif value == "":
                hint = "Empty string."
            else:
                hint = ""
            item["hint"] = " ".join(filter(None, [hint, item["hint"]]))
        inputs.append(item)
    return {
        "title": overrides.get("title", title),
        "description": opened.get("description", ""),
        "button": overrides.get("button", title),
        "fields": inputs,
        "result_label": overrides.get("result_label", "Result"),
        "result_hint": overrides.get("result_hint", ""),
        "wrap_result": overrides.get("wrap_result", True),
    }


def _placements(opened, projected):
    """Use only verified helpers at the placements in this page's catalog."""
    page = projected["page"].get("name")
    return {
        "0" + "".join(f".{i}" for i in use["path"]): section
        for section in projected.get("sections", opened.get("sections", []))
        for use in section["uses"]
        if use["page"] == page
    }


def _connections(root):
    """Match declared local success events, never function names or inferred effects."""
    forms, tables, links = {}, [], {}

    def scan(node, key):
        kind = node["kind"]
        if kind == "form" and node.get("binding"):
            event = node["binding"] + ".success"
            forms[event] = None if event in forms else key
        elif kind == "table":
            tables.append((key, node["properties"]))
        elif kind in ("row", "column"):
            for index, child in enumerate(node["children"]):
                scan(child, f"{key}.{index}")

    scan(root, "0")
    for table, props in tables:
        for effect in ("refresh_on", "invalidate_on"):
            event = props.get(effect, {}).get("value")
            if writer := forms.get(event):
                links.setdefault(writer, {})[table] = effect
                links.setdefault(table, {})[writer] = effect
    return links


def _page(node, labels, key="0", placements=None, arguments=None):
    kind = node["kind"]
    props = {k: v["value"] for k, v in node["properties"].items()}
    target = _caption(node.get("target") or kind)
    labels[key] = target
    if kind in ("column", "row"):
        return {
            "kind": kind,
            "children": [
                _page(child, labels, f"{key}.{i}", placements, arguments)
                for i, child in enumerate(node["children"])
            ],
        }
    if kind in ("form", "table"):
        names = [name for name in node["fields"] if _public(name)]
        if kind == "table":
            return {
                "kind": kind,
                "text": target,
                "title": target,
                "filters": node.get("preview_filters", []),
                "columns": [_caption(k) for k in names],
            }
        inputs = []
        unsupported = []
        for field in node.get("preview_inputs", []):
            name = field["name"]
            if name not in names:
                continue
            if not field.get("control"):
                unsupported.append(name)
                continue
            inputs.append(
                _input(
                    field, _caption(name), "", field.get("rows"), field.get("selected")
                )
            )
        if "preview_inputs" not in node:
            unsupported = names
        form = {
            "title": target,
            "description": "Check input types in Python · " + ", ".join(unsupported)
            if unsupported
            else "",
            "button": props.get("button", target),
            "fields": inputs,
        }
        labels[key] = form["button"]
        return {"kind": kind, "form": form}
    if kind in ("section", "form_section", "table_section"):
        name = props["section"]
        helper = (placements or {}).get(key)
        if helper and helper["name"] == name:
            # Descendants belong to the helper, not the caller's layer tree.
            labels[key] = name
            return _page(helper["root"], {}, arguments=props)
    if kind in ("heading", "text"):
        text = props.get("text", "")
        if "parameter" in props:
            text = (arguments or {}).get("arg." + props["parameter"], "")
    elif kind == "link":
        text = props["label"]
    elif kind == "image":
        text = props.get("alt") or "Decorative image"
    else:
        kind = "opaque"
        text = props.get("section", "Read-only section")
    labels[key] = text or target
    item = {"kind": kind, "text": text}
    if kind == "heading":
        item["level"] = int(props.get("level", 1))
    return item


def _table(widget, name):
    header = widget.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.Stretch)
    width = max((header.sectionSizeHint(i) for i in range(header.count())), default=0)
    widget.setMinimumWidth(max(94, width + 20) * header.count() + 16)
    widget.setFixedHeight(130)
    widget.setAccessibleName(name)
    empty = QLabel("No live rows")
    empty.setAlignment(Qt.AlignCenter)
    QVBoxLayout(widget.viewport()).addWidget(empty)


_STYLE = """
QScrollArea#canvas { background: #f2f7fc; border: 0; }
QFrame#sheet { background: #fff; border: 1px solid #c6d8e9; border-radius: 10px; }
QFrame#sheet QLabel, QFrame#sheet QCheckBox { color: #17324b; }
QFrame#sheet QLabel { padding: 1px 2px; }
QFrame#sheet QLineEdit, QFrame#sheet QComboBox, QFrame#sheet QPlainTextEdit,
QFrame#sheet QTableWidget { background: #f8fbfe; color: #2e506e;
    border: 1px solid #94aec5; border-radius: 5px; padding: 6px; }
QFrame#sheet QHeaderView::section { background: #e6f1fc; color: #19456c;
    border: 0; border-right: 1px solid #fff; padding: 7px; font-weight: 600; }
QFrame#sheet QPushButton:disabled { background: #e6f1fc; color: #19456c;
    border: 1px solid #89a9c7; border-radius: 5px; padding: 7px; }
QFrame#sheet QPushButton#submit { background: #245c90; color: white;
    border-color: #245c90; font-weight: 600; padding: 9px; }
QFrame#sheet QLabel#previewNote { color: #245c90; font-weight: 600;
    padding-bottom: 10px; border-bottom: 1px solid #dbe6f1; }
QPushButton#canvasLayer { background: transparent; border: 2px solid transparent;
    min-height: 0; min-width: 0; padding: 0; margin: 0; border-radius: 5px; }
QPushButton#canvasLayer:hover { border-color: #8cb7dc; }
QPushButton#canvasLayer[effect="refresh_on"] { border: 2px dashed #245c90; }
QPushButton#canvasLayer[effect="invalidate_on"] { border: 3px dotted #245c90; }
QPushButton#canvasLayer:checked { border-color: #2676bf; }
QPushButton#canvasLayer:focus { border-color: #17324b; border-style: dashed; }
"""


class PagePreviews(QWidget):
    """Build only the selected proposed page, including its own site and helpers."""

    def __init__(self, review):
        super().__init__()
        from PySide6.QtWidgets import QComboBox

        self.pages = [review, *review.get("affected", [])]
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        if len(self.pages) > 1:
            picker = QComboBox()
            picker.setAccessibleName("Affected pages")
            for item in self.pages:
                guarded = " · guarded" if item.get("guarded") else ""
                file = item.get("file", review["settings"])
                picker.addItem(f"{file} · {item['page']['name']}{guarded}")
            box.addWidget(picker)
            picker.currentIndexChanged.connect(self.display)
        self.canvas = Canvas()
        box.addWidget(self.canvas)
        self.display(0)

    def display(self, index):
        data = self.pages[index]
        self.canvas.show_model(data, {}, data, "0")
        # A disabled submit button can still intercept Return in a dialog.
        for button in self.canvas.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setDefault(False)


class Canvas(QScrollArea):
    """Present real disabled widgets. Only the selection handles accept input."""

    selected = Signal(str)
    place = Signal(str, str, str)

    def __init__(self, parent=None, *, movable=False):
        super().__init__(parent)
        self.movable = movable
        self._press = None
        self._dragging = False
        self._groups = {}
        self.connections = {}
        self._traced = set()
        self.guide = QWidget(self.viewport())
        self.guide.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.guide.setStyleSheet(
            "border:2px solid #245c90; background:rgba(68,145,216,0.13)"
        )
        self.guide.hide()
        self.setObjectName("canvas")
        self.setAccessibleName("Design canvas")
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet(_STYLE)
        self._handles = {}
        self._form = None
        self._group = None
        self._place = QTimer(self, singleShot=True)
        self._place.timeout.connect(self._position)

    def _reset_page(self):
        self.cancel_move()
        self._groups.clear()
        self.connections = {}
        self._traced.clear()

    def clear_view(self):
        self._reset_page()
        self._handles = {}
        self._form = None
        # Replacing the sheet destroys its button group.
        self._group = None
        self.setWidget(QWidget())
        self._place.stop()

    def _update_inputs(self, form, selection):
        """Keep unchanged disabled fields and their selection buttons in place."""
        from hug import rendering

        previous = self._form
        if previous is None or not hasattr(rendering, "field_widget"):
            return False
        if any(previous[k] != value for k, value in form.items() if k != "fields"):
            return False
        fields = form["fields"]
        old = previous["fields"]
        if len(fields) != len(old):
            return False
        changed = []
        for before, after in zip(old, fields, strict=True):
            # The renderer uses str(value). Python compares 0, 0.0 and
            # -0.0 as equal even though the capture review distinguishes them.
            if before == after and str(before.get("default")) == str(
                after.get("default")
            ):
                continue
            key = after["name"]
            if key != before["name"] or key not in self._handles:
                return False
            group, handle = self._handles[key]
            stack = group.parentWidget().layout()
            index = stack.indexOf(group)
            if index < 0:
                return False
            changed.append((after, group, handle, stack, index))
        # Large structural edits use the ordinary construction path.
        if len(changed) > 16:
            return False
        for field, group, handle, stack, index in changed:
            key = field["name"]
            replacement = rendering.field_widget(field)
            group.removeEventFilter(self)
            stack.removeWidget(group)
            group.hide()
            group.setParent(None)
            group.deleteLater()
            stack.insertWidget(index, replacement)
            replacement.installEventFilter(self)
            handle.setAccessibleName(field["label"])
            self._handles[key] = replacement, handle
        self._form = form
        if changed:
            layout = self.widget().layout()
            self.widget().setMaximumWidth(max(900, layout.minimumSize().width()))
            self._place.start(0)
        self.select(selection)
        return True

    def show_model(
        self,
        opened: dict,
        overrides: dict,
        projected: dict,
        selection: str,
        *,
        example_inputs=None,
    ):
        from hug.rendering import form_widget, page_widget

        self._reset_page()
        labels = {}
        navigation = ()
        form = None
        if opened.get("source_only") or opened.get("repair"):
            view = QLabel()
            view.setTextFormat(Qt.PlainText)
            view.setWordWrap(True)
            view.setText(opened.get("source_only") or "Repair this form to preview it.")
        elif "page" in projected:
            self.connections = _connections(projected["page"]["root"])
            tree = _page(
                projected["page"]["root"],
                labels,
                placements=_placements(opened, projected),
            )
            if self.movable:

                def groups(node, key):
                    if node["kind"] in ("row", "column"):
                        self._groups[key] = node["kind"]
                        for i, child in enumerate(node.get("children", ())):
                            groups(child, f"{key}.{i}")

                groups(projected["page"]["root"], "0")
            site = projected.get("site", opened.get("site"))
            if site:
                if not (opened.get("site_repair") or projected.get("site_repair")):
                    navigation = tuple(
                        tuple(pair) for pair in site.get("navigation", ())
                    )
                theme = (
                    navigation,
                    site.get("accent"),
                    site.get("font"),
                    site.get("spacing"),
                )
                view = page_widget(tree, site=theme)
            else:
                view = page_widget(tree)
        else:
            form = _form(opened, overrides, example_inputs)
            if self._update_inputs(form, selection):
                self._show_nulls(example_inputs)
                return
            labels = {
                "@form": form["title"] + " · Form",
                **{field["name"]: field["label"] for field in form["fields"]},
                "@button": form["button"] + " · Submit button",
                "@result": form["result_label"] + " · Result",
            }
            view = form_widget(form)

        self._form = form
        had_focus = self.isAncestorOf(QApplication.focusWidget())
        sheet = QFrame(objectName="sheet")
        layout = QVBoxLayout(sheet)
        layout.setContentsMargins(22, 16, 22, 22)
        layout.setSpacing(18)
        notice = (
            "Actions disabled   ·   No live data"
            if "page" in projected
            else "Sample data only"
        )
        note = QLabel("Design preview   ·   " + notice, objectName="previewNote")
        note.setTextFormat(Qt.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)
        if navigation:
            menu = QLabel(objectName="siteNavigation")
            menu.setTextFormat(Qt.PlainText)
            menu.setWordWrap(True)
            menu.setText("   ·   ".join(title for title, _ in navigation))
            menu.setAccessibleDescription(
                "Site navigation preview. Links are disabled."
            )
            layout.addWidget(menu)
        layout.addWidget(view)
        layout.addStretch()
        self._handles = {}
        self._group = QButtonGroup(sheet)
        targets = [view, *view.findChildren(QWidget)]
        for widget in targets:
            if isinstance(widget, QTableWidget):
                _table(widget, labels.get(widget.property("hugKey"), "Table"))
            elif (
                isinstance(widget, QPlainTextEdit)
                and widget.isReadOnly()
                and widget.objectName() == "result"
            ):
                widget.setPlainText(
                    "No results loaded" if "page" in projected else "Example result"
                )
            elif isinstance(widget, QLabel) and widget.objectName() == "status":
                widget.hide()
            key = widget.property("hugKey")
            if key not in labels:
                continue
            handle = QPushButton(sheet, objectName="canvasLayer")
            handle.setProperty("canvasKey", key)
            handle.setAccessibleName(labels[key])
            handle.setAccessibleDescription("Use arrow keys to select a layer.")
            handle.setCheckable(True)
            handle.setAutoDefault(False)
            handle.setCursor(Qt.PointingHandCursor)
            handle.setFocusPolicy(Qt.ClickFocus)
            handle.installEventFilter(self)
            self._group.addButton(handle)
            self._handles[key] = (widget, handle)
            widget.installEventFilter(self)
        self._group.buttonClicked.connect(self._choose)
        sheet.setMaximumWidth(max(900, layout.minimumSize().width()))
        self.setWidget(sheet)
        self._show_nulls(example_inputs)
        self._position()
        self.select(selection)
        if had_focus and self._group.checkedButton():
            self._group.checkedButton().setFocus()

    def _show_nulls(self, inputs):
        # The renderer normally checks "Use null" for an optional default
        # of None. A case can instead supply null to a required field.
        if inputs is None or not self._form:
            return
        for field in self._form["fields"]:
            if field["nullable"]:
                name = field["name"]
                group, _ = self._handles[name]
                toggle = group.findChild(QCheckBox, "")
                if toggle:
                    toggle.setChecked(name in inputs and inputs[name] is None)

    def _position(self):
        if self._group is None:
            return
        for widget, handle in self._handles.values():
            pos = widget.mapTo(self.widget(), QPoint())
            handle.setGeometry(QRect(pos, widget.size()).adjusted(-4, -4, 4, 4))
        if handle := self._group.checkedButton():
            self._reveal(handle)

    def select(self, key: str):
        """Mirror external selection without emitting or stealing inspector focus."""
        if not self._handles:
            return
        if key not in self._handles:
            key = next(iter(self._handles))
        links = self.connections.get(key, {})
        for other in self._traced.union(links):
            if other not in self._handles:
                continue
            peer = self._handles[other][1]
            peer.setProperty("effect", links.get(other, ""))
            peer.style().unpolish(peer)
            peer.style().polish(peer)
            peer.update()
        self._traced = set(links)
        previous = self._group.checkedButton()
        if previous:
            previous.setFocusPolicy(Qt.ClickFocus)
        _, handle = self._handles[key]
        handle.setChecked(True)
        handle.setFocusPolicy(Qt.StrongFocus)
        if previous and previous.hasFocus():
            handle.setFocus()
        self._reveal(handle)

    def _reveal(self, handle):
        if handle.property("canvasKey") in ("0", "@form"):
            self.verticalScrollBar().setValue(0)
            self.horizontalScrollBar().setValue(0)
        elif (
            handle.height() > self.viewport().height()
            or handle.width() > self.viewport().width()
        ):
            self.ensureVisible(handle.x(), handle.y(), 8, 12)
        else:
            self.ensureWidgetVisible(handle, 8, 12)

    def _choose(self, handle):
        key = handle.property("canvasKey")
        self.select(key)
        handle.setFocus()
        self.selected.emit(key)

    def cancel_move(self):
        if self._press:
            self._press[0].setDown(False)
        self._press = None
        self._dragging = False
        self.guide.hide()

    def _destination(self, source, point):
        self.guide.hide()
        if not self.viewport().rect().contains(point):
            return None
        handle = self.viewport().childAt(point)
        key = handle.property("canvasKey") if handle else None
        if (
            not key
            or key == source
            or key.startswith("@")
            or (self._groups and key.startswith(source + "."))
        ):
            return None
        rect = QRect(handle.mapTo(self.viewport(), QPoint()), handle.size())
        horizontal = self._groups.get(key.rpartition(".")[0]) == "row"
        if key in self._groups and (
            key == "0" or rect.adjusted(8, 8, -8, -8).contains(point)
        ):
            where = "inside"
        elif horizontal:
            before = point.x() < rect.center().x()
            x = rect.left() if before else rect.right()
            rect.setWidth(3)
            rect.moveLeft(x - 1)
            where = "before" if before else "after"
        else:
            before = point.y() < rect.center().y()
            y = rect.top() if before else rect.bottom()
            rect.setHeight(3)
            rect.moveTop(y - 1)
            where = "before" if before else "after"
        self.guide.setGeometry(rect)
        self.guide.show()
        self.guide.raise_()
        return key, where

    def _placement_event(self, handle, event):
        key = handle.property("canvasKey")
        if (
            event.type() == QEvent.KeyPress
            and event.key() == Qt.Key_Escape
            and self._press
        ):
            self.cancel_move()
            return True
        if not key or key == "0" or key.startswith("@"):
            return False
        if (
            event.type() == QEvent.KeyPress
            and event.modifiers() == Qt.AltModifier
            and event.key() in (Qt.Key_Up, Qt.Key_Down)
        ):
            self.place.emit(key, key, "up" if event.key() == Qt.Key_Up else "down")
            return True
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._press = handle, event.position().toPoint()
        if not self._press or self._press[0] is not handle:
            return False
        if event.type() == QEvent.MouseMove:
            pos = event.position().toPoint()
            if (
                pos - self._press[1]
            ).manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
            if self._dragging:
                handle.setDown(False)
                self._destination(key, handle.mapTo(self.viewport(), pos))
                return True
        elif (
            event.type() == QEvent.MouseButtonRelease
            and event.button() == Qt.LeftButton
        ):
            if self._dragging:
                destination = self._destination(
                    key, handle.mapTo(self.viewport(), event.position().toPoint())
                )
                self.cancel_move()
                if destination:
                    self.place.emit(key, *destination)
                return True
            self._press = None
        return False

    def eventFilter(self, watched, event):
        if (
            self.movable
            and event.type()
            in (
                QEvent.MouseButtonPress,
                QEvent.MouseMove,
                QEvent.MouseButtonRelease,
                QEvent.KeyPress,
            )
            and self._placement_event(watched, event)
        ):
            return True
        if event.type() in (QEvent.Move, QEvent.Resize):
            if watched.property("hugKey"):
                self._place.start(0)
        elif event.type() == QEvent.KeyPress and not event.modifiers():
            key = watched.property("canvasKey")
            if key:
                keys = list(self._handles)
                index = keys.index(key)
                up = keys[max(0, index - 1)]
                down = keys[min(len(keys) - 1, index + 1)]
                page = keys[0] == "0"
                destination = {
                    Qt.Key_Up: up,
                    Qt.Key_Down: down,
                    Qt.Key_Left: key.rpartition(".")[0] or key if page else up,
                    Qt.Key_Right: (key + ".0" if key + ".0" in keys else key)
                    if page
                    else down,
                    Qt.Key_Home: keys[0],
                    Qt.Key_End: keys[-1],
                    Qt.Key_Return: key,
                    Qt.Key_Enter: key,
                }.get(event.key())
                if destination is not None and destination in self._handles:
                    self._choose(self._handles[destination][1])
                    return True
        return super().eventFilter(watched, event)
