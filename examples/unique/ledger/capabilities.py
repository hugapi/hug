"""An explicitly registered, read-only journal badge. No transaction access."""

from ledger_stamp import badge, stamp

import hug

routes = hug.Group()


def _render(target, currency):
    key = (stamp.name, target)
    return stamp.render(
        target,
        {"currency": currency},
        bindings={key: badge},
        allowed={key},
    )


@routes.post("/api/badge")
def preview(currency: str) -> str:
    return _render("asgi", currency)


@hug.mcp()
def journal_badge(currency: str) -> str:
    """Describe the journal currency without reading any entries."""
    return _render("mcp", currency)


@hug.cli()
def print_badge(currency: str) -> str:
    return _render("cli", currency)
