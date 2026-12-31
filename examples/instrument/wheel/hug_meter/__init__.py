"""A reusable level control with a public scalar projection."""

import tomllib
from importlib.resources import files

from hug import ui
from hug.surface.extensions import Extension

_info = tomllib.loads(files(__package__).joinpath("hug-widget.toml").read_text())
_meter = Extension(
    _info["name"],
    tuple(_info["targets"]),
    _info["props"],
    _info["fallback"],
    version=_info["contract"],
    change=_info["change"],
)


def meter(level, change, *, key):
    return ui.custom(_meter, {"level": level}, key=key, on_change=change)
