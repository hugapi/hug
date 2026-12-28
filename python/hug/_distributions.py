"""Read wheel metadata in the same roots as the static installed reader."""

import csv
import re
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path

from . import _installed


def _lines(info, name):
    path = info / name
    if not path.is_symlink() and path.is_file():
        with path.open(encoding="utf-8", newline="") as stream:
            yield from stream


def _name(info):
    for line in _lines(info, "METADATA"):
        if not line.strip():
            break
        if line.lower().startswith("name:"):
            return line[5:].strip()
    return info.stem.partition("-")[0]


def _candidates(info):
    declared = {line.strip() for line in _lines(info, "top_level.txt")}
    if any(declared):
        return declared
    names = set()
    for row in csv.reader(_lines(info, "RECORD")):
        if not row:
            continue
        path = row[0]
        for suffix in (".py", *EXTENSION_SUFFIXES):
            if path.endswith(suffix):
                names.add(path.removesuffix(suffix).partition("/")[0])
                break
    return names


def _visible(directory, name):
    if not _installed._public(name):
        return False
    try:
        entry = _installed._entries(name)[0]
    except (OSError, ValueError):
        return False
    return directory in Path(entry["origin"]).parents


def discover(query):
    """List hints only. Selecting a name still requires normal origin checks."""

    def normalize(name):
        return re.sub(r"[-_.]+", "-", name.casefold())

    needle = normalize(query)
    results = []
    for directory in _installed._roots():
        for info in directory.glob("*.dist-info"):
            if info.is_symlink() or not info.is_dir():
                continue
            try:
                name = _name(info)
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
                    continue
                roots = sorted(n for n in _candidates(info) if _visible(directory, n))
            except (OSError, UnicodeError, csv.Error):
                continue
            if any(needle in normalize(value) for value in (name, *roots)):
                results.append({"name": name, "roots": roots})
    return sorted(results, key=lambda item: item["name"].casefold())
