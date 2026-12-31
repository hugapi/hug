"""A quiet shared-space timer. Elapsed time is local to this window."""

from dataclasses import dataclass
from time import monotonic

from hug import ui

PINE = "#113d38"
MINT = "#c2f6ce"
CREAM = "#fff8e8"


@dataclass
class Activity:
    name: str = ""
    started: float = 0.0
    run: int = 0

    def begin(self, name):
        self.run += 1
        self.name = name
        self.started = monotonic()


@ui.page(
    "/", state=Activity, fallback="Open this clock in hug ui or hug web for live time."
)
def home(activity):
    def task(name):
        return ui.button(
            name,
            activity.begin,
            name,
            key=name,
            style=ui.Style(background=CREAM, color=PINE, radius=24, size=16),
        )

    active = activity.name
    return ui.column(
        ui.display(
            "H O U S E H O L D    /    01", style=ui.Style(color=MINT, bold=True)
        ),
        ui.clock(style=ui.Style(size=46, color=CREAM, bold=True)),
        ui.column(
            ui.display(
                active or "A little time for home", style=ui.Style(size=21, color=PINE)
            ),
            ui.clock(
                elapsed=int(monotonic() - activity.started),
                key=f"timer-{activity.run}",
                style=ui.Style(size=38, color=PINE),
            )
            if active
            else ui.display("Choose a ritual to start", style=ui.Style(color=PINE)),
            ui.button(
                "Finish",
                activity.begin,
                "",
                key="end",
                disabled=not active,
                style=ui.Style(
                    background=PINE, color=CREAM, radius=22, disabled="#9fcab0"
                ),
            ),
            style=ui.Style(background=MINT, radius=28, padding=24, gap=10),
        ),
        ui.row(task("Water plants"), task("Tidy up"), style=ui.Style(gap=10)),
        ui.row(task("Read"), task("Stretch"), style=ui.Style(gap=10)),
        style=ui.Style(width=480, background=PINE, radius=32, padding=24, gap=16),
    )
