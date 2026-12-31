"""Use the optional SDK sample wheel and its reviewed Flutter client."""

from hug import flutter, ui


class Count:
    value = 0

    def tap(self):
        self.value += 1


@ui.page("/", state=Count)
def demo(counter):
    label = ui.display(f"Taps {counter.value}", style=ui.Style(size=24))
    child = flutter.Opacity(label, key="fade", opacity=0.85)
    return ui.column(
        flutter.GestureDetector(child, key="tap", onTap=counter.tap),
        ui.button("Increment", counter.tap, key="next"),
    )
