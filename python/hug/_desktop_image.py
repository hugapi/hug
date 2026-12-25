"""Render one bounded raster from an already approved application mount."""

from functools import partial
from threading import BoundedSemaphore

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import QLabel

from ._desktop import run_task

_DECODERS = BoundedSemaphore(2)
_DISPLAY = QSize(480, 320)


def _load(images, path):
    with _DECODERS:
        data = images.read(path)
        if not data:
            return None
        buffer = QBuffer()
        buffer.setData(data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        # The Rust resolver accepts raster suffixes only. Never auto-detect a
        # different decoder from file content or hand Qt a filename.
        suffix = path.rsplit(".", 1)[1].lower()
        reader = QImageReader(
            buffer, b"jpeg" if suffix == "jpg" else suffix.encode("ascii")
        )
        reader.setAutoDetectImageFormat(False)
        if not reader.canRead():
            return None
        size = reader.size()
        if (
            size.isEmpty()
            or max(size.width(), size.height()) > 8192
            or size.width() * size.height() > 4_194_304
        ):
            return None
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            return None
        if image.width() > _DISPLAY.width() or image.height() > _DISPLAY.height():
            return image.scaled(
                _DISPLAY,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return image


class Image(QLabel):
    def __init__(self, images, path, alt):
        if images is None:
            raise ValueError(
                "hug.image: use a file under an explicit hug.assets mount."
            )
        images.check(path)
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(alt)
        self.setText(alt)
        if alt:
            self.setAccessibleDescription("Loading image.")
        self._load = partial(_load, images, path)

    def showEvent(self, event):
        super().showEvent(event)
        if self._load is not None:
            work, self._load = self._load, None
            run_task(self, work, self._display)

    def _display(self, image):
        if image is not None:
            self.setPixmap(QPixmap.fromImage(image))
            self.setAccessibleDescription("")
        elif self.accessibleName():
            self.setText("Image unavailable. " + self.accessibleName())
            self.setAccessibleDescription("Image unavailable.")
