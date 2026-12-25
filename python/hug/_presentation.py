"""Read opt-in, display-only settings for one temporary UI."""

import stat
from pathlib import Path

_LIMIT = 64 * 1024


def _read(path):
    try:
        try:
            info = path.lstat()
        except FileNotFoundError:
            return {}
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"{path.name}: use a regular file beside the Python file.")
        with path.open("rb") as stream:
            raw = stream.read(_LIMIT + 1)
    except OSError:
        raise ValueError(f"{path.name}: cannot read presentation settings.") from None
    if len(raw) > _LIMIT:
        raise ValueError(f"{path.name}: limit presentation settings to 64 KiB.")

    import tomllib

    try:
        return tomllib.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        # A TOML diagnostic may include parts of a value.
        raise ValueError(
            f"{path.name}: check UTF-8, TOML syntax and duplicate keys."
        ) from None


def _table(value, location, allowed=None):
    if isinstance(value, dict):
        if allowed is not None:
            for key in value:
                if key not in allowed:
                    raise ValueError(f"{location}: unsupported setting {key!a}.")
        return
    raise ValueError(f"{location}: expected a table.")


def _text(value, location):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"{location}: use nonempty, single-line display text.")


def load(source: Path, name: str, fields: list[str]) -> dict:
    """Return only saved differences. Never modify or reorder the binding plan."""
    path = source.with_suffix(".hug.toml")
    data = _read(path)
    for target, table in data.items():
        if (
            not target.isidentifier()
            or target.startswith("_")
            or not isinstance(table, dict)
        ):
            raise ValueError(f"{path.name}: use one table per public function.")
    where = f"{path.name} [{name}]"
    settings = data.get(name, {})
    _table(settings, where, {"button", "order", "fields"})
    if "button" in settings:
        _text(settings["button"], f"{where} button")
    public = {field for field in fields if not field.startswith("_")}
    overrides = settings.get("fields", {})
    _table(overrides, f"{where} fields")
    for key, options in overrides.items():
        location = f"{path.name} [{name}.fields.{ascii(key)[1:-1]}]"
        if key not in public:
            raise ValueError(
                f"{location}: unknown public field. Rename or remove this table."
            )
        _table(options, location, {"label", "hint"})
        for prop, value in options.items():
            _text(value, f"{location} {prop}")
    if "order" in settings:
        order = settings["order"]
        if not isinstance(order, list) or not all(
            isinstance(item, str) for item in order
        ):
            raise ValueError(f"{where} order: expected a list of field names.")
        for item in order:
            if item not in public:
                raise ValueError(
                    f"{where} order: rename or remove unknown field {item!a}."
                )
        if len(order) != len(public) or set(order) != public:
            raise ValueError(f"{where} order: list each public field exactly once.")
    return settings
