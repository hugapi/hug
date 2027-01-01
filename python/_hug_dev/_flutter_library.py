"""Static library browsing and separately reviewed transitions to Python."""

import ast
import hashlib
import secrets
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from . import _stubs
from ._flutter_project import _catalog, reviewed_library
from ._library import _TYPES, _public
from ._signatures import _hide_default

_CHANGED = "The selection changed. Refresh and review the function again."
_UNAVAILABLE = (
    "Choose a public function with plain scalar inputs or use a Python wrapper."
)


@dataclass(frozen=True)
class _Stub:
    path: Path
    digest: bytes
    display: str
    hints: dict[str, str]


def _scalar(expr, aliases):
    if isinstance(expr, ast.Name):
        expr = aliases.get(expr.id, expr)
    if isinstance(expr, ast.Name) and expr.id in _TYPES:
        return expr.id
    if (
        isinstance(expr, ast.Constant)
        and type(expr.value) is str
        and expr.value in _TYPES
    ):
        return expr.value
    return None


def _source(root, module):
    base = root.joinpath(*module.split("."))
    package = base / "__init__.py"
    return package if package.is_file() else base.with_suffix(".py")


def _shape(node):
    return [
        (name, kind, optional) for name, kind, optional, _ in _stubs.parameters(node)
    ]


def _stub_review(root, target, origin):
    """Keep the evidence in the server-side review. Never load the library."""
    module, name = origin.rsplit(".", 1)
    source = _source(root, module)
    if not source.is_file():
        return None
    # An exported name can have a public contract of its own.
    for selection in dict.fromkeys((target, origin)):
        public, member = selection.rsplit(".", 1)
        path = _stubs.find_stub(public, _source(root, public))
        if not path:
            continue
        if path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError
        digest = hashlib.sha256(path.read_bytes()).digest()
        tree = _stubs.parse_stub(path)
        declarations = _stubs.overloads(tree, member)
        if not declarations:
            continue
        label = _stubs.provenance(path)
        # The public catalog can omit private parameters and async status.
        # Compare the complete definitions before suggesting any field.
        (definition,) = _stubs.overloads(
            ast.parse(source.read_text(encoding="utf-8-sig")), name
        )
        shape = _shape(definition)
        if any(not _public(key) or _hide_default(key) for key, _, _ in shape):
            return None
        if any(
            type(node) is not type(definition) or _shape(node) != shape
            for node in declarations
        ):
            return _Stub(
                path, digest, f"{label} signature differs. Using source only.", {}
            )

        display = " or ".join(_stubs.alternatives(tree, member))
        hints = {}
        aliases = _stubs.aliases(tree)
        for group in zip(*map(_stubs.parameters, declarations)):
            kinds = {_scalar(expr, aliases) for _, _, _, expr in group}
            if len(kinds) == 1 and None not in kinds:
                hints[group[0][0]] = kinds.pop()
        return _Stub(path, digest, f"{label} {display}", hints)
    return None


def _details(entry, receipt, stub=None):
    inspected = receipt is not None
    result = {
        "origin": entry["origin"],
        "evidence": entry["evidence"],
        "signature": entry.get("signature"),
        "stub": stub.display if stub else entry.get("stub_signature"),
        "doc": entry["doc"],
        "suggestions": entry["suggestions"],
        "fields": [],
    }
    if entry.get("requires_own_interface") is not False:
        result["unavailable"] = "Use the application's own registered interfaces."
    elif not entry.get("review"):
        result["unavailable"] = _UNAVAILABLE
    elif inspected:
        result["inspected"] = True
    elif entry["evidence"] == "unverified":
        result["inspect"] = True

    fields = receipt["fields"] if inspected else entry["fields"]
    for field in fields:
        name = field["name"]
        if (
            not _public(name)
            or _hide_default(name)
            or field["binding"].startswith("var_")
            or (not inspected and field.get("default") == "None")
        ):
            result["unavailable"] = _UNAVAILABLE
            continue
        kind = field.get("annotation" if inspected else "type")
        if kind and kind not in _TYPES:
            result["unavailable"] = _UNAVAILABLE
        inferred = not inspected and (
            field.get("inferred_from_default") or entry["evidence"] == "stub"
        )
        suggested = kind if inferred else None
        if stub and (not kind or inferred):
            hint = stub.hints.get(name)
            if hint and (
                not kind or kind == hint or (kind == "int" and hint == "float")
            ):
                suggested = hint
        result["fields"].append(
            {
                "name": name,
                "binding": field["binding"],
                "required": field["required"],
                "type": None if inferred else kind,
                "suggested": suggested,
            }
        )
    return result


class Library:
    """One catalog root and one live callable. The client never selects paths."""

    def __init__(self, root, target, activate):
        self.root = Path(root).resolve(strict=True)
        self.target = target
        self.package = target.partition(".")[0]
        self.activate = activate
        self.lock = threading.Lock()
        self.session = self.review = None

    def _load(self, target):
        if (
            type(target) is not str
            or not all(map(_public, target.split(".")))
            or target.partition(".")[0] != self.package
        ):
            raise ValueError
        data = _catalog(target, root=self.root)
        if data["target"] != target:
            raise ValueError
        if data["function"] and data["selected"]["kind"] != "compiled":
            (entry,) = (c for c in data["callables"] if c["name"] == data["function"])
            if entry.get("review") and entry.get("requires_own_interface") is False:
                try:
                    data["stub_review"] = _stub_review(
                        self.root, target, entry["origin"]
                    )
                except (
                    OSError,
                    SyntaxError,
                    ValueError,
                    TypeError,
                    RecursionError,
                    OverflowError,
                ):
                    data["warnings"].append(
                        "Cannot read stub evidence. Check the declaration."
                    )
        return data

    def _browse(self, data, receipt=None):
        target = data["target"]
        view = {
            "library": data["kind"],
            "module": target,
            "warnings": data["warnings"],
            "compiled": data["selected"]["kind"] == "compiled",
            "modules": data["modules"],
        }
        if not data["function"]:
            view["callables"] = [
                {
                    key: entry.get(key)
                    for key in ("name", "signature", "doc", "origin", "evidence")
                }
                for entry in data["callables"]
            ]
            return {"project": view}

        (entry,) = (c for c in data["callables"] if c["name"] == data["function"])
        detail = _details(entry, receipt, data.get("stub_review"))
        view["function"] = detail
        if not detail.get("unavailable"):
            ticket = secrets.token_hex(16)
            detail["ticket"] = ticket
            self.review = (ticket, data, entry["review"], detail)
        return {"project": view}

    def respond(self, message):
        with self.lock:
            if self.session is not None:
                return self.session.respond(message)
            if self.activate is None:
                return {
                    "error": "Close the app and reopen it to review the function again."
                }
            review, self.review = self.review, None
            try:
                if message == {"action": "open"}:
                    return self._browse(self._load(self.target))
                if type(message) is not dict:
                    raise ValueError
                if (
                    set(message) == {"action", "module"}
                    and message["action"] == "browse"
                ):
                    return self._browse(self._load(message["module"]))
                if (
                    not review
                    or message.get("review") != review[0]
                    or message.get("trusted") is not True
                ):
                    return {"error": "Review and trust one selected function first."}
                _, previous, revision, detail = review
                target = previous["target"]
                if self._load(target) != previous:
                    return {"error": _CHANGED}
                if detail.get("inspect"):
                    if message["action"] != "inspect" or set(message) != {
                        "action",
                        "review",
                        "trusted",
                    }:
                        raise ValueError
                    receipt = _catalog(
                        target,
                        "--inspect",
                        "--trust-library",
                        "--library-review",
                        revision,
                        root=self.root,
                    )
                    if (
                        receipt["status"] != "inspected"
                        or receipt["target"] != target
                        or receipt["origin"] != detail["origin"]
                        or receipt["kind"] != previous["kind"]
                        or self._load(target) != previous
                    ):
                        return {"error": _CHANGED}
                    return self._browse(previous, receipt)
                if message["action"] != "activate" or set(message) != {
                    "action",
                    "review",
                    "trusted",
                    "types",
                }:
                    raise ValueError
                types = message["types"]
                needed = {f["name"] for f in detail["fields"] if f["type"] is None}
                if (
                    type(types) is not dict
                    or types.keys() != needed
                    or any(
                        type(v) is not str or v not in _TYPES for v in types.values()
                    )
                ):
                    return {
                        "error": "Refresh and choose a scalar type for each unresolved input."
                    }
                activate, self.activate = self.activate, None
                try:
                    function = reviewed_library(self.root, target, revision, types)
                    self.session = activate(function)
                    return self.session.respond({"action": "open"})
                except Exception:  # noqa: BLE001 - no private import details
                    return {
                        "error": "Could not bind this function. Reopen and check its signature, types and access rules."
                    }
            except (
                KeyError,
                TypeError,
                OSError,
                ValueError,
                subprocess.SubprocessError,
            ):
                return {
                    "error": "Cannot read this selection. Check the public name or refresh to review again."
                }
