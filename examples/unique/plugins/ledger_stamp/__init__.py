"""Install independently, then explicitly bind the reviewed implementation."""

from importlib.resources import files

from hug.surface.extensions import Extension

stamp = Extension(
    "ledger-stamp", ("web", "cli", "tui"), {"currency": "str"}, "Currency in USD"
)


def badge(currency):
    return f"Journal • {currency}"


def module():
    return files(__package__).joinpath("stamp.js").read_bytes()
