"""Public prose is presentation data. Never stringify arbitrary metadata."""

from types import NoneType, UnionType
from typing import Annotated, Union, get_args, get_origin


def help_text(hint, name="result"):
    texts = []
    for _ in range(16):
        origin = get_origin(hint)
        if origin is Annotated:
            hint, *marks = get_args(hint)
            texts.extend(mark for mark in marks if type(mark) is str)
        elif (
            origin in (Union, UnionType)
            and NoneType in get_args(hint)
            and len(get_args(hint)) == 2
        ):
            hint = next(t for t in get_args(hint) if t is not NoneType)
        elif type(hint).__name__ == "TypeAliasType":
            hint = hint.__value__
        else:
            break
    else:
        return None
    if len(texts) > 1:
        raise TypeError(f"{name}: declare help only once.")
    if texts:
        return clean(texts[0])


def clean(text):
    text = " ".join(text.split())
    return text if text and text.isprintable() and len(text.encode()) <= 4096 else None


def sections(doc):
    """One line per name in Args and one result line, before examples."""
    found, section = {}, None
    for line in doc.partition("\f")[0].partition(">>>")[0].splitlines():
        line = line.strip()
        if line in ("Args:", "Returns:"):
            section = line
        elif not line or line.endswith(":"):
            section = None
        elif section == "Args:":
            key, _, value = line.partition(": ")
            if key == "return":
                continue
            if text := clean(value):
                found.setdefault(key, text)
        elif section == "Returns:":
            if text := clean(line):
                found.setdefault("return", text)
            section = None
    return found


def without_help(hint):
    """Preserve all non-prose metadata for the existing type readers."""
    if get_origin(hint) is Annotated:
        base, *marks = get_args(hint)
        rest = [m for m in marks if type(m) is not str]
        if len(rest) != len(marks):
            return Annotated[base, *rest] if rest else base
    return hint


def is_text_list(hint):
    """Only prose may decorate the list or its string items."""
    bare = without_help(hint)
    if get_origin(bare) is not list or len(get_args(bare)) != 1:
        return False
    return without_help(get_args(bare)[0]) is str


def cli_summary(doc, names=None):
    """Omit simple trailing sections whose values appear on the help lines."""
    lines = doc.splitlines()
    end = len(lines)
    if (
        lines.count("Returns:") == 1
        and lines.index("Returns:") == end - 2
        and clean(lines[-1])
        and not lines[-1].strip().endswith(":")
    ):
        end -= 2
    if names is not None and lines.count("Args:") == 1 and lines.index("Args:") < end:
        names = set(names)
        start = lines.index("Args:")
        args = "\n".join(lines[start + 1 : end]).rstrip().splitlines()
        for line in args:
            key, _, value = line.strip().partition(": ")
            if key not in names or not clean(value):
                return doc
            names.remove(key)
        if args:
            end = start
    return "\n".join(lines[:end]).rstrip()
