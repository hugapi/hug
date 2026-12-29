"""A keyboard-only focus queue."""

import curses
import json
from pathlib import Path

from hug.surface.extensions import Extension

meter = Extension(
    "orbit.meter",
    ("tui", "cli"),
    {"done": "int", "count": "int"},
    "Progress unavailable",
)


def gauge(done, count):
    return "[" + "#" * done + "." * (count - done) + f"]  {done}/{count} complete"


def workspace(screen):
    path = Path("missions.json")
    rows = json.loads(path.read_text())
    selected = 0
    while True:
        screen.erase()
        h, w = screen.getmaxyx()

        def line(y, text, style=0, h=h, w=w):
            if 0 <= y < h and w > 3:
                screen.addnstr(y, 1, text, w - 3, style)

        line(0, " O R B I T     /     TODAY ", curses.A_REVERSE)
        key = ("orbit.meter", "tui")
        line(
            2,
            meter.render(
                "tui",
                {"done": sum(r["done"] for r in rows), "count": len(rows)},
                bindings={key: gauge},
                allowed={key},
            ),
        )
        start = max(0, selected - max(1, h - 7))
        for i, row in enumerate(rows[start:], start):
            line(
                4 + i - start,
                ("[x] " if row["done"] else "[ ] ") + row["title"],
                curses.A_REVERSE if i == selected else 0,
            )
        line(h - 1, "j/k move   space toggle   q quit", curses.A_BOLD)
        screen.refresh()
        action = screen.getch()
        if action == ord("q"):
            return
        if action in (ord("j"), curses.KEY_DOWN):
            selected = (selected + 1) % len(rows)
        if action in (ord("k"), curses.KEY_UP):
            selected = (selected - 1) % len(rows)
        if action == 32:
            rows[selected]["done"] = not rows[selected]["done"]
            with path.with_suffix(".new").open("x") as out:
                json.dump(rows, out, indent=2)
            path.with_suffix(".new").replace(path)


if __name__ == "__main__":
    curses.wrapper(workspace)
