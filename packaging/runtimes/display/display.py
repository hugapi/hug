"""A terminal-only script. State belongs to one window."""

from hug_tui import run, ui


@ui.page("/", state=list)
def page(items):
    return ui.column(
        ui.display(f"Added {len(items)}" if items else "Empty"),
        ui.button("Add", items.append, 1, key="add"),
    )


def main():
    return run(page)
