"""Install independently, then explicitly bind the reviewed implementation."""

from importlib.resources import files

from hug.surface.extensions import Extension

stamp = Extension(
    "ledger-stamp",
    ("web", "cli", "tui", "flutter", "android", "ios", "asgi", "mcp"),
    {"currency": "str"},
    "Currency in USD",
)


def badge(currency):
    return f"Journal • {currency}"


def module():
    return files(__package__).joinpath("stamp.js").read_bytes()


def flutter_widget():
    return files(__package__).joinpath("stamp.dart").read_bytes()


def android_binding():
    return files(__package__).joinpath("stamp.kt").read_bytes()


def ios_binding():
    return files(__package__).joinpath("stamp.swift").read_bytes()
