"""A different app reusing the installed instrument."""

from hug_meter import meter

from hug import ui


class Lamp:
    brightness = 25

    def dim(self, *, level: int):
        if 0 <= level <= 100:
            self.brightness = level


@ui.page("/", state=Lamp)
def light(lamp):
    return ui.column(
        ui.display(
            f"Reading light   {lamp.brightness}%", style=ui.Style(color="#ffffff")
        ),
        meter(lamp.brightness, lamp.dim, key="lamp"),
        style=ui.Style(background="#271f36", width=360, padding=20),
    )
