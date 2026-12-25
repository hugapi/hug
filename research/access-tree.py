"""Inspect only the private Firefox test session. Run with the distro Python."""

import os
import sys
from pathlib import Path


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def descendants(node):
    yield node
    for child in node:
        yield from descendants(child)


def listen(spi, glib, status, button):
    updates = []

    def changed(event):
        if event.type.startswith("object:state-changed:focused"):
            if event.detail1 and event.source == button:
                print("focused", flush=True)
        elif event.source == status:
            updates.append(event.any_data == "Saved.")
            if len(updates) == 1:
                glib.timeout_add(500, spi.Registry.stop)

    # The first request can populate an empty AT-SPI attribute cache.
    check(
        any(status.get_attributes().get("live") == "polite" for _ in range(2)),
        "Expected a polite status region",
    )
    spi.Registry.registerEventListener(
        changed, "object:text-changed:insert", "object:state-changed:focused"
    )
    glib.timeout_add_seconds(8, spi.Registry.stop)
    glib.idle_add(lambda: print("ready", flush=True))
    spi.Registry.start()
    check(updates == [True], "Expected exactly one polite Saved. insertion")


def main(case):
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    bus = f"unix:path={runtime}/hug-test-bus"
    check(
        runtime == Path.home() / "run"
        and runtime.parent.name.startswith("hug-at-")
        and os.environ.get("AT_SPI_BUS_ADDRESS")
        == os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        == bus
        and not os.environ.get("DISPLAY")
        and not os.environ.get("WAYLAND_DISPLAY"),
        "Only run in the temporary Hug test bus",
    )
    import pyatspi as spi
    from gi.repository import GLib

    docs = [
        n
        for n in descendants(spi.Registry.getDesktop(0))
        if n.getRole() == spi.ROLE_DOCUMENT_WEB
    ]
    check(len(docs) == 1, "Expected one test document")
    nodes = list(descendants(docs[0]))

    def one(role, name):
        found = [n for n in nodes if n.getRole() == role and n.name == name]
        check(len(found) == 1, f"Missing or duplicate {name}")
        return found[0]

    if case == "listen":
        return listen(
            spi,
            GLib,
            one(spi.ROLE_STATUS_BAR, ""),
            one(spi.ROLE_PUSH_BUTTON, "Create Post"),
        )
    if case == "start":
        focused = one(spi.ROLE_SPIN_BUTTON, "Weight")
        state = focused.getState()
        check(
            state.contains(spi.STATE_REQUIRED)
            and not state.contains(spi.STATE_INVALID_ENTRY),
            "Untouched weight state",
        )
    elif case == "error":
        weight = one(spi.ROLE_ENTRY, "Weight")
        check(weight.description == "Weight is required.", "Missing field correction")
        check(
            any(
                r.getRelationType() == spi.RELATION_DESCRIBED_BY
                and r.getTarget(0).queryText().getText(0, -1) == weight.description
                for r in weight.getRelationSet()
            ),
            "Missing description relation",
        )
        check(
            all(
                weight.getState().contains(s)
                for s in (spi.STATE_REQUIRED, spi.STATE_INVALID_ENTRY)
            ),
            "Missing invalid or required state",
        )
        focused = one(spi.ROLE_LANDMARK, "Check your submission")
    elif case == "denied":
        one(spi.ROLE_HEADING, "Access required")
        focused = one(spi.ROLE_LINK, "Open this page again")
        check(
            not any(n.getRole() in (spi.ROLE_ENTRY, spi.ROLE_TABLE) for n in nodes),
            "Denied page retained private controls",
        )
    elif case == "board":
        focused = one(spi.ROLE_ENTRY, "Text")
        state = focused.getState()
        check(
            state.contains(spi.STATE_MULTI_LINE)
            and state.contains(spi.STATE_REQUIRED)
            and not state.contains(spi.STATE_INVALID_ENTRY),
            "Incorrect textarea state after reset",
        )
        check(
            [n.name for n in nodes if n.getRole() == spi.ROLE_COLUMN_HEADER]
            == ["Created", "Text"],
            "Unexpected table headers",
        )
        one(spi.ROLE_TABLE_CELL, "Edited note")
    else:
        raise SystemExit("Unknown check")
    check(focused.getState().contains(spi.STATE_FOCUSED), "Missing focus")


if __name__ == "__main__":
    main(sys.argv[1])
