"""Map validated site settings to platform preferences without global styles."""

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QWidget


def _platform_contrast():
    hints = QApplication.styleHints()
    # Qt versions before accessibility hints leave contrast to the platform.
    return (
        not hasattr(hints, "accessibility")
        or hints.accessibility().contrastPreference().name != "NoPreference"
    )


def apply_theme(root, site):
    """Accept only the site tuple checked by prepare_site at application launch."""
    if not site:
        return
    _, accent, face, spacing = site
    if accent and not _platform_contrast():
        palette = root.palette()
        # Supply a hint to styles that honor it. Leave system text, focus,
        # selection colors and disabled state palettes alone.
        palette.setColor(
            QPalette.ColorGroup.Active, QPalette.ColorRole.Accent, QColor(accent)
        )
        root.setPalette(palette)

    def font(widget):
        current = widget.font()
        if face == "mono":
            fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
            current.setFamilies(fixed.families())
            current.setStyleHint(QFont.StyleHint.Monospace)
        else:
            current.setFamily("serif")
            current.setStyleHint(QFont.StyleHint.Serif)
        widget.setFont(current)

    if face in ("serif", "mono"):
        font(root)
    if face in ("serif", "serif-headings", "mono"):
        for widget in [root, *root.findChildren(QLabel)]:
            if widget.property("hugLevel"):
                font(widget)
    if spacing:
        distance = {"compact": 0.5, "comfortable": 1, "spacious": 1.5}[spacing]
        for widget in [root, *root.findChildren(QWidget)]:
            if widget.property("hugLayout"):
                widget.layout().setSpacing(
                    round(widget.fontMetrics().height() * distance)
                )
