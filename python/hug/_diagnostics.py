"""Optional local startup advice. Only the source checker supplies messages."""

import json
import subprocess
from pathlib import Path

from .docs import _executable

_RECORD_CODES = {
    "HUG-RECORD-001",
    "HUG-RECORD-002",
    "HUG-RECORD-003",
    "HUG-RECORD-004",
    "HUG-RECORD-005",
    "HUG-RECORD-006",
    "HUG-RECORD-007",
}


def _source(*args, expected=0):
    result = subprocess.run(
        [_executable(), *args, "--json"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
        timeout=3,
    )
    if result.returncode != expected:
        raise ValueError
    data = json.loads(result.stdout)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError
    return data


def _public(name):
    return type(name) is str and name.isidentifier() and not name.startswith("_")


def _local_file(target):
    if target == ".":
        # Respect the same single-module admission as Flutter. Never scan
        # unrelated files for the first error in a multi-module project.
        root = _source("library", "", "--root", ".", "--project")
        if root["kind"] != "project" or root["project_root"] != "single":
            return None
        (module,) = root["modules"]
        if module["kind"] != "source" or not _public(module["name"]):
            return None
        target = module["name"] + ".py"
    elif not target.endswith(".py"):
        filename, sep, name = target.partition(":")
        if sep:
            if not (
                filename.endswith(".py") and _public(filename[:-3]) and _public(name)
            ):
                return None
        else:
            if not _public(target):
                return None
            name = target
        item = _source("inspect", target)
        if (
            item["public"] is not True
            or item["evidence"] != "source"
            or item["name"] != name
        ):
            return None
        resolved, function = item["target"].split(":")
        if function != name or (sep and filename != resolved):
            return None
        target = resolved
    if not target.endswith(".py") or not _public(target[:-3]):
        return None
    path = Path(target)
    if path.is_symlink() or not path.is_file():
        return None
    return target


def record_hint(target: str) -> str | None:
    """On failed local startup only, locate the first known record issue.

    Never import a project to diagnose it. A missing binary, ambiguous
    selection or malformed response leaves the original error intact.
    """
    if type(target) is not str or len(target) > 512:
        return None
    try:
        filename = _local_file(target)
        if filename is None:
            return None
        report = _source("check", "--strict", filename, expected=1)
        if report["evidence"] != "source":
            return None
        for item in report["diagnostics"]:
            # These codes carry fixed guidance only. Other diagnostics
            # can contain user text that must stay out of startup messages.
            if (
                item["code"] in _RECORD_CODES
                and item["file"] == filename
                and item["evidence"] == "source"
                and item["severity"] == "unresolved"
                and type(item["line"]) is int
                and 0 < item["line"] < 2**31
                and all(
                    type(text) is str and 0 < len(text) <= 320 and text.isprintable()
                    for text in (item["reason"], item["correction"])
                )
            ):
                return (
                    f"{filename}:{item['line']} [{item['code']}] "
                    f"{item['reason']} {item['correction']}"
                )
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RecursionError,
    ):
        return None
    return None


def startup_hint(exc: BaseException) -> str | None:
    """Match only framework failure sites. Never format a project exception."""
    from . import _components, _pages, _records, store

    if (
        type(exc) not in (TypeError, ValueError)
        or len(exc.args) != 1
        or type(exc.args[0]) is not str
    ):
        return None
    tb = exc.__traceback__
    if tb is None:
        return None
    while tb.tb_next:
        tb = tb.tb_next
    code = tb.tb_frame.f_code
    reason = exc.args[0]
    if advice := store._schema_hint(exc):
        return advice
    if code is store._Collection.__init__.__code__ and (
        reason.startswith("Use str, int,") or reason == "Use string Literal choices."
    ):
        return "Check stored field types. Use scalars, string choices or aware timestamps. Store a reference ID for a related record."
    if code is _records.describe.__code__ and reason.endswith(
        ": default_factory requires a callable"
    ):
        return "Pass a callable to default_factory. Use datetime.now instead of datetime.now() for a local clock."
    if code is _components.Form.from_row.__code__:
        return "Check from_row on a non-destructive form. Map every public input once. Keep identity and revision separate from editable fields."
    if (
        code is _components.table.__code__
        and reason == "Include all correction columns in the displayed columns."
    ):
        return "Include the identity, revision and all columns used by from_row in the displayed table columns."
    if (
        any(code is child for child in _pages.describe.__code__.co_consts)
        and "row corrections" in reason
    ):
        return "For row corrections, use non-null text, numbers or string choices. Keep identity and revision free of choices."
    return None
