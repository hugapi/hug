"""Live objects for a trusted, local Python worker. Never a public dispatcher."""

import importlib
import keyword
import math
import os
import secrets
import threading
import types
from dataclasses import dataclass

from ._signatures import _sensitive


@dataclass(frozen=True)
class Ref:
    """An explicit dependency on a result in this process and session."""

    token: str


def _public(name):
    return (
        type(name) is str
        and name.isascii()
        and name.isidentifier()
        and not keyword.iskeyword(name)
        and not name.startswith("_")
        and not _sensitive(name)
    )


def _methods(value):
    # Avoid dir(), getattr(), isinstance(value, ...) and metaclass overrides.
    methods = {}
    for base in reversed(type.__dict__["__mro__"].__get__(type(value))):
        for name, member in type.__dict__["__dict__"].__get__(base).items():
            if not _public(name):
                continue
            if type(member) in (
                types.FunctionType,
                types.MethodDescriptorType,
                types.ClassMethodDescriptorType,
                types.BuiltinFunctionType,
                staticmethod,
                classmethod,
            ):
                methods[name] = member
            else:
                methods.pop(name, None)
    return methods


class ObjectSession:
    """Own result bindings until release or reset. Calls execute trusted code.

    Each result gets its own handle, even when two handles point to the
    same Python object. Release drops one binding, never closes shared data.
    Source keeps the operations needed to create released dependencies.
    """

    def __init__(self, *, limit=256):
        self._pid = os.getpid()
        self._lock = threading.Lock()
        self._limit = limit
        self._values = {}
        self._grants = {}
        self._imports = {}
        self._lines = []
        self._names = set()

    def _check(self):
        if os.getpid() != self._pid:
            raise RuntimeError(
                "Session belongs to another process. Start a new session."
            )

    def _binding(self, token):
        self._check()
        if type(token) is not str or token not in self._values:
            raise ValueError("Unknown or expired reference. Select a live result.")
        return self._values[token]

    def value(self, token):
        return self._binding(token)[0]

    def members(self, token):
        return sorted(_methods(self.value(token)))

    def release(self, token):
        self._check()
        with self._lock:
            self._binding(token)
            del self._values[token]
            for key in list(self._grants):
                if key[0] == token:
                    del self._grants[key]

    def revoke(self):
        self._check()
        with self._lock:
            self._grants.clear()

    def reset(self):
        self._check()
        with self._lock:
            self._values.clear()
            self._grants.clear()
            self._imports.clear()
            self._lines.clear()
            self._names.clear()

    def source(self):
        self._check()
        with self._lock:
            imports = [f"import {module}" for module in self._imports]
            return "\n".join(imports + [""] + self._lines) + "\n"

    def _argument(self, item, depth=0):
        if depth > 32:
            raise ValueError(
                "Inputs are cyclic or too deeply nested. Use Ref for live values."
            )
        if type(item) is Ref:
            return self._binding(item.token)
        if type(item) is dict:
            values, fields = {}, []
            for key, child in item.items():
                if type(key) is not str or _sensitive(key) or key.startswith("_"):
                    raise ValueError("Use public, non-sensitive string keys.")
                values[key], expr = self._argument(child, depth + 1)
                fields.append(f"{key!r}: {expr}")
            return values, "{" + ", ".join(fields) + "}"
        if type(item) in (list, tuple):
            pairs = [self._argument(child, depth + 1) for child in item]
            values = [value for value, _ in pairs]
            text = ", ".join(expr for _, expr in pairs)
            if type(item) is tuple:
                return tuple(values), "(" + text + (",)" if len(values) == 1 else ")")
            return values, "[" + text + "]"
        if (
            item is None
            or type(item) in (str, bytes, int, bool)
            or (type(item) is float and math.isfinite(item))
        ):
            return item, repr(item)
        raise TypeError("Pass finite Python literals or a Ref to a session result.")

    def call(self, module, name, args, kwargs, *, approval=None, label=None):
        if type(module) is not str or not all(map(_public, module.split("."))):
            raise ValueError("Select a public module.")
        return self._run(None, module, name, args, kwargs, approval, label)

    def invoke(self, token, name, args, kwargs, *, approval=None, label=None):
        if type(token) is not str:
            raise ValueError("Select a live result.")
        return self._run(token, None, name, args, kwargs, approval, label)

    def _run(self, token, module, name, args, kwargs, approval, label):
        self._check()
        with self._lock:
            if len(self._lines) >= self._limit:
                raise RuntimeError("Operation limit reached. Export source and reset.")
            if not _public(name):
                raise ValueError("Select a public, non-sensitive callable.")
            if (
                type(args) is not list
                or type(kwargs) is not dict
                or not all(map(_public, kwargs))
            ):
                raise ValueError(
                    "Use a list of arguments and public, non-sensitive keywords."
                )
            key = (token or module, name)
            if approval not in ("once", "session") and not (
                approval is None and key in self._grants
            ):
                raise PermissionError("Approve this callable once or for this session.")
            if module and module.split(".")[0] in self._names:
                raise ValueError("Module conflicts with an earlier result label.")
            if label is None:
                label = f"result_{len(self._lines) + 1}"
                while label in self._names or label in self._imports or label == module:
                    label += "_"
            if (
                not _public(label)
                or label in self._names
                or any(label == m.split(".")[0] for m in [*self._imports, module or ""])
            ):
                raise ValueError(
                    "Choose a unique public Python identifier as the result label."
                )
            positional = [self._argument(arg) for arg in args]
            named = {k: self._argument(v) for k, v in kwargs.items()}
            fields = [expr for _, expr in positional]
            fields.extend(f"{k}={expr}" for k, (_, expr) in named.items())
            if module:
                receiver = importlib.import_module(module)
                prefix = module
                target = getattr(receiver, name)
                revision = target
            else:
                receiver, prefix = self._binding(token)
                revision = _methods(receiver).get(name)
                if revision is None:
                    raise ValueError("Select a listed public method.")
                target = getattr(receiver, name)
            if approval is None and self._grants[key] is not revision:
                del self._grants[key]
                raise PermissionError("Callable changed. Review and approve again.")
            if not callable(target):
                raise TypeError("Select a callable function, class or method.")
            result = target(
                *(value for value, _ in positional),
                **{k: value for k, (value, _) in named.items()},
            )
            if approval == "session":
                self._grants[key] = revision
            if module:
                self._imports[module] = None
            self._lines.append(f"{label} = {prefix}.{name}({', '.join(fields)})")
            self._names.add(label)
            handle = secrets.token_urlsafe(24)
            self._values[handle] = (result, label)
            return handle
