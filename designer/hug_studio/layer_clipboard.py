"""Session-local placement references. No system clipboard or file writes."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence

from .page_actions import path


class LayerClipboard:
    def __init__(self, window):
        self.window = window
        self.source = None
        self.moving = False

        def action(caption, shortcut, callback):
            command = QAction(caption, window)
            command.setShortcut(shortcut)
            command.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            command.triggered.connect(callback)
            window.tree.addAction(command)
            window.canvas.addAction(command)
            return command

        keys = QKeySequence.StandardKey
        self.copy = action("Copy for paste", keys.Copy, lambda: self.take(False))
        self.cut = action("Cut layer", keys.Cut, lambda: self.take(True))
        self.paste = action("Paste layer", keys.Paste, self.place)
        self.cancel = action("Cancel placement", "Escape", self.clear)

    def update(self):
        w = self.window
        key = w.selection
        # Drop the reference as soon as its exact saved view is gone.
        if self.source and (
            self.source[0] is not w.draft or w.conflict or w.draft.dirty
        ):
            self.source = None
        can_place = w.can_manage() and not w.search.text()
        selected = w.nodes.get(key) if can_place else None
        usable = bool(selected and key != "0" and selected["kind"] != "opaque")
        self.copy.setEnabled(usable)
        self.cut.setEnabled(usable)
        self.cancel.setEnabled(bool(self.source and not w.saving))
        self.paste.setEnabled(False)
        if not selected or not self.source:
            return
        _, origin = self.source
        inside = selected["kind"] in ("column", "row")
        if self.moving and (origin == key or key.startswith(origin + ".")):
            return
        if not inside and key == "0":
            return
        self.paste.setText("Paste into group" if inside else "Paste after layer")
        self.paste.setEnabled(True)

    def take(self, moving):
        w = self.window
        self.update()
        if not self.copy.isEnabled():
            return
        self.source = (w.draft, w.selection)
        self.moving = moving
        self.update()
        operation = "Move" if moving else "Copy"
        w.message(
            f"{operation} layer {w.selection} · Select a destination and paste. Escape cancels. Nothing has been saved."
        )

    def clear(self):
        self.window.canvas.cancel_move()
        self.source = None
        self.update()
        self.window.message("Placement canceled.")

    def place(self):
        self.update()
        if not self.paste.isEnabled():
            return
        w = self.window
        _, origin = self.source
        target = path(w.selection)
        node = w.nodes[w.selection]
        if node["kind"] in ("row", "column"):
            parent, index = target, len(node["children"])
        else:
            parent, index = target[:-1], target[-1] + 1
        w.manage(
            {
                "kind": "move_component" if self.moving else "copy_component",
                "path": path(origin),
                "parent": parent,
                "index": index,
            }
        )
