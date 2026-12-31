from dataclasses import dataclass

from hug_meter import meter

from hug import ui


@dataclass
class Channel:
    level: int = 64

    def adjust_mute(self):
        self.adjust(level=0)

    def adjust(self, *, level: int):
        if 0 <= level <= 100:
            self.level = level


@ui.page("/", state=Channel, fallback="Open the custom Flutter client for mixing.")
def mix(channel):
    return ui.column(
        ui.display("STUDIO    /    MASTER", style=ui.Style(color="#85efc2", bold=True)),
        ui.display(f"{channel.level}%", style=ui.Style(size=48, color="#ffffff")),
        meter(channel.level, channel.adjust, key="master"),
        ui.button("Mute", channel.adjust_mute, key="mute", shortcuts=("m",)),
        style=ui.Style(width=416, background="#112429", gap=18, padding=26, radius=24),
    )
