"""Compositions of ordinary UI nodes. No host or extension registration."""

from difflib import unified_diff

from ._ui import ui


def panel(title, *content, key=None):
    return ui.column(
        ui.display(title, style=ui.Style(bold=True, align="start")), *content, key=key
    )


def split(*panes, key=None):
    return ui.row(*panes, key=key)


def status(text):
    return ui.display(text, style=ui.Style(align="start", bold=True))


def lines(values, *, key=None):
    return ui.column(
        *(ui.display(str(value), style=ui.Style(align="start")) for value in values),
        key=key,
    )


def diff(before, after, *, key=None):
    return lines(
        unified_diff(
            before.splitlines(), after.splitlines(), "before", "after", lineterm=""
        ),
        key=key,
    )


def tree(paths, select, *, key):
    nodes = []
    previous = ()
    for path in sorted(paths):
        parts = path.split("/")
        for i, name in enumerate(parts[:-1]):
            if previous[: i + 1] != parts[: i + 1]:
                nodes.append(
                    ui.display(
                        "  " * i + "+ " + name, style=ui.Style(align="start", bold=True)
                    )
                )
        nodes.append(
            ui.button(
                parts[-1],
                select,
                path,
                key=key + "/" + path,
                style=ui.Style(align="start"),
            )
        )
        previous = parts
    return ui.column(*nodes, key=key)


def sparkline(values, *, ascii_only=False):
    levels = " .:-=+*#@" if ascii_only else "▁▂▃▄▅▆▇█"
    scale = max(values, default=0) or 1
    return "".join(levels[round(max(0, v) / scale * (len(levels) - 1))] for v in values)
