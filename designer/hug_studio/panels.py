"""Read only the public documentation declared for each Studio panel."""

import json


def catalog():
    try:
        from hug.extensions import Kind, documentation, inventory
    except ImportError:
        return [], True
    try:
        hooks, issues = inventory()
    except (RecursionError, ValueError, OSError):
        return [], True
    panels = sorted(
        (h for h in hooks if h.kind == Kind.PANEL),
        key=lambda h: (h.distribution, h.name),
    )
    result = []
    pages = {}
    for panel in panels:
        title = f"{panel.distribution} · {panel.name}"
        try:
            title.encode("utf-8")
        except UnicodeError:
            result.append(
                ("Unavailable panel", "Panel unavailable. Run hug extensions check.")
            )
            continue
        related = [
            h
            for h in hooks
            if h.distribution == panel.distribution and h.target == panel.target
        ]
        try:
            (page,) = [h for h in related if h.kind == Kind.DOCS]
            if panel.distribution not in pages:
                pages[panel.distribution] = documentation(panel.distribution)
            lines = [panel.description, pages[panel.distribution][page.name]]
            lines.extend(
                f"{h.kind.value} · {h.name}"
                for h in related
                if h.kind not in (Kind.PANEL, Kind.DOCS)
            )
            text = "\n\n".join(line for line in lines if line)
            text.encode("utf-8")
        except (
            KeyError,
            OSError,
            SyntaxError,
            ValueError,
            RecursionError,
            MemoryError,
        ):
            text = "Panel unavailable. Run hug extensions check."
        result.append((title, text))
    return result, bool(issues)


def snapshot():
    panels, warning = catalog()
    data = json.dumps({"panels": panels, "warning": warning}).encode("ascii")
    if len(data) > 256 * 1024:
        return b'{"panels": [], "warning": true}'
    return data
