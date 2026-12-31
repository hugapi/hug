"""Third-party control. Importing this module does not register a painter."""

from hug import ui
from hug.surface.extensions import Extension

instrument = Extension(
    "field.meter",
    ("tui",),
    {"level": "int"},
    "Use the level buttons",
    change={"level": "int"},
)


def meter(level, change, *, key):
    return ui.custom(instrument, {"level": level}, key=key, on_change=change)


class Meter:
    interval = None

    def measure(self, width, props):
        return 3

    def paint(self, canvas, props, focused, now):
        w = canvas.width
        value = props["level"]
        canvas.write(
            0,
            0,
            ("> " if focused else "  ") + f"MASTER   {value}%",
            "focus" if focused else "normal",
        )
        n = value * w // 100
        canvas.write(
            0, 1, ("#" if canvas.ascii_only else "▰") * n + "." * (w - n), "accent"
        )
        canvas.write(0, 2, "- lower   + raise   0 mute")
        for x in range(w):
            canvas.target(x, 1, 1, f"set:{round(100 * x / max(1, w - 1))}")

    def key(self, key, props):
        if key.startswith("set:"):
            value = int(key[4:])
        elif key in ("+", "-", "0"):
            value = 0 if key == "0" else props["level"] + (5 if key == "+" else -5)
        else:
            return None
        return {"level": min(100, max(0, value))}

    def close(self):
        pass
