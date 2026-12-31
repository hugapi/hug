"""Synthetic workshop files. The monitor reads only local aggregate load."""

import os
from collections import deque
from dataclasses import dataclass

from field_meter import Meter, meter

from hug import tui, ui
from hug.surface.extensions import Extension
from hug.terminal_tools import diff, lines, panel, sparkline, split, status, tree

base = tui.Options(title="FIELD NOTES", compact=True, vim=True)
files = {
    "notes/day.txt": "Clouds over the lake.\nPack a raincoat.",
    "src/map.py": "scale = 2\nunits = 'km'",
    "src/route.py": "start = 'Pier'\nend = 'Pines'",
}


@dataclass
class Browser:
    selected: str = "notes/day.txt"

    def select(self, path):
        self.selected = path


@tui.configure(base.with_changes(title="FIELD NOTES   /   Files"))
@ui.page("/files", state=Browser)
def browse(model):
    return ui.column(
        split(
            panel("PROJECT", tree(files, model.select, key="files")),
            panel(model.selected, lines(files[model.selected].splitlines())),
            key="panes",
        ),
        status("Enter open   j/k move   F1 jump"),
    )


@dataclass
class Review:
    decision: str = "Pending"

    def decide(self, value):
        self.decision = value


@tui.configure(
    base.with_changes(title="PATCH   /   01", keys={"a": "accept", "r": "reject"})
)
@ui.page("/review", state=Review)
def review(model):
    return ui.column(
        panel("src/map.py", diff(files["src/map.py"], "scale = 4\nunits = 'km'")),
        ui.row(
            ui.button("Accept [a]", model.decide, "Accepted", key="accept"),
            ui.button("Reject [r]", model.decide, "Rejected", key="reject"),
        ),
        status("Local decision   /   " + model.decision),
    )


@dataclass
class Channel:
    level: int = 64

    def adjust(self, level):
        if 0 <= level <= 100:
            self.level = level


@tui.configure(
    base.with_changes(title="STUDIO   /   MIX", widgets={"field.meter": Meter})
)
@ui.page("/mix", state=Channel)
def mix(model):
    return panel(
        "Channel 1",
        meter(model.level, model.adjust, key="master"),
        ui.row(
            ui.button("Mute", model.adjust, 0, key="mute", shortcuts=("m",)),
            ui.button("Reset", model.adjust, 64, key="reset"),
        ),
        status(f"Signal   {model.level}%"),
    )


load = Extension("lab.load", ("tui",), {"filter": "str"}, "Local telemetry unavailable")


class Load:
    interval = 1

    def __init__(self):
        self.samples = deque(maxlen=60)
        self.last = None

    def measure(self, width, props):
        return 10

    def paint(self, canvas, props, focused, now):
        if self.last != int(now):
            self.last = int(now)
            self.samples.append(os.getloadavg()[0])
        values = list(self.samples)
        canvas.write(
            0, 0, f"1 min load   {values[-1]:.2f}   /   {os.cpu_count()} CPUs", "strong"
        )
        canvas.write(
            0,
            1,
            sparkline(values[-canvas.width :], ascii_only=canvas.ascii_only),
            "accent",
        )
        canvas.write(0, 3, "SAMPLE LOG    /    " + props["filter"], "strong")
        rows = [
            f"-{i:02}   load {value:.2f}"
            for i, value in enumerate(reversed(values))
            if props["filter"] == "all" or value >= os.cpu_count()
        ]
        for row, line in enumerate(rows[:6] or ["No high samples"]):
            canvas.write(0, row + 4, line)

    def key(self, key, props):
        return None

    def close(self):
        self.samples.clear()


@dataclass
class Monitor:
    mode: str = "all"

    def toggle(self):
        self.mode = "high" if self.mode == "all" else "all"


@tui.configure(
    base.with_changes(title="OBSERVE   /   Local", widgets={"lab.load": Load})
)
@ui.page("/", state=Monitor)
def monitor(model):
    return ui.column(
        ui.custom(load, {"filter": model.mode}, key="load"),
        ui.button(
            "Filter high / all   [f]", model.toggle, key="filter", shortcuts=("f",)
        ),
    )
