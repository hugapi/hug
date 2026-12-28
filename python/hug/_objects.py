"""Live objects for a trusted, local Python worker. Never a public dispatcher."""

import importlib
import json
import keyword
import math
import os
import secrets
import sys
import threading
import types
from contextlib import contextmanager
from dataclasses import dataclass

from ._object_inputs import (
    SensitiveInput,
    check_literal,
    check_parameters,
    sensitive_name,
)


@dataclass(frozen=True)
class Ref:
    """An explicit dependency on a result in this process and session."""

    token: str


def _public(name):
    return (
        type(name) is str
        and len(name) <= 256
        and name.isascii()
        and name.isidentifier()
        and not keyword.iskeyword(name)
        and not name.startswith("_")
        and not sensitive_name(name)
    )


def _methods(value):
    # Avoid dir(), getattr(), isinstance(value, ...) and metaclass overrides.
    methods = {}
    for base in reversed(type.__dict__["__mro__"].__get__(type(value))):
        for name, member in type.__dict__["__dict__"].__get__(base).items():
            if not _public(name):
                continue
            if any(
                type(member) is kind
                for kind in (
                    types.FunctionType,
                    types.MethodDescriptorType,
                    types.ClassMethodDescriptorType,
                    types.BuiltinFunctionType,
                    staticmethod,
                    classmethod,
                )
            ):
                methods[name] = member
            else:
                methods.pop(name, None)
    return methods


def _origin(module):
    """Record the loaded module's origin without importing it again."""
    path = vars(module).get("__file__") if module is not None else None
    if type(path) is not str:
        return None
    try:
        info = os.stat(path)
    except OSError:
        return path, None
    return (
        path,
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


@dataclass(eq=False)
class _Grant:
    owner: object
    declaration: object
    implementation: object
    code: object
    origin: tuple | None

    def matches(self, other):
        return (
            self.owner is other.owner
            and self.declaration is other.declaration
            and self.implementation is other.implementation
            and self.code is other.code
            and self.origin == other.origin
        )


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
        self._source_size = 0
        self._uncertain = False

    @contextmanager
    def _operation(self):
        self._check()
        if not self._lock.acquire(blocking=False):
            raise RuntimeError(
                "Session busy. Wait for the current operation to finish."
            )
        try:
            yield
        finally:
            self._lock.release()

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
        with self._operation():
            return self._binding(token)[0]

    def members(self, token):
        return sorted(_methods(self.value(token)))

    def release(self, token):
        with self._operation():
            self._binding(token)
            del self._values[token]
            for key in list(self._grants):
                if key[0] == token:
                    del self._grants[key]

    def revoke(self):
        with self._operation():
            self._grants.clear()

    def reset(self):
        with self._operation():
            self._values.clear()
            self._grants.clear()
            self._imports.clear()
            self._lines.clear()
            self._names.clear()
            self._source_size = 0
            self._uncertain = False

    def source(self):
        with self._operation():
            if self._uncertain:
                raise RuntimeError(
                    "A failed operation may have changed live objects. Reset before exporting."
                )
            imports = [f"import {module}" for module in self._imports]
            if not self._lines:
                return ""
            return "\n".join(
                [
                    "# Review inputs and effects before running. Calls may change external state.",
                    *imports,
                    "",
                    *self._lines,
                    "",
                ]
            )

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
                if type(key) is str:
                    check_literal(key)
                    if sensitive_name(key):
                        raise SensitiveInput()
                if type(key) is not str or key.startswith("_"):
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
            check_literal(item)
            return item, repr(item)
        raise TypeError("Pass finite Python literals or a Ref to a session result.")

    def call(self, module, name, args, kwargs, *, approval=None, label=None):
        if (
            type(module) is not str
            or len(module) > 512
            or not all(map(_public, module.split(".")))
        ):
            raise ValueError("Select a public module.")
        return self._run(None, module, name, args, kwargs, approval, label)

    def invoke(self, token, name, args, kwargs, *, approval=None, label=None):
        if type(token) is not str:
            raise ValueError("Select a live result.")
        return self._run(token, None, name, args, kwargs, approval, label)

    def _run(self, token, module, name, args, kwargs, approval, label):
        with self._operation():
            if len(self._lines) >= self._limit:
                raise RuntimeError("Operation limit reached. Export source and reset.")
            if not _public(name):
                raise ValueError("Select a public, non-sensitive callable.")
            if type(kwargs) is dict and any(
                type(k) is str and sensitive_name(k) for k in kwargs
            ):
                raise SensitiveInput()
            if (
                type(args) is not list
                or type(kwargs) is not dict
                or not all(map(_public, kwargs))
            ):
                raise ValueError(
                    "Use a list of arguments and public, non-sensitive keywords."
                )
            key = (token, module, name)
            if not (type(approval) is str and approval in ("once", "session")) and not (
                approval is None and key in self._grants
            ):
                raise PermissionError("Approve this callable once or for this session.")
            if module and module.split(".")[0] in self._names:
                raise ValueError("Module conflicts with an earlier result label.")
            roots = {m.split(".")[0] for m in [*self._imports, module or ""]}
            if label is None:
                label = f"result_{len(self._lines) + 1}"
                while label in self._names or label in roots:
                    label += "_"
            if not _public(label) or label in self._names or label in roots:
                raise ValueError(
                    "Choose a unique public Python identifier as the result label."
                )
            if module == "builtins" and name in (
                "getattr",
                "hasattr",
                "setattr",
                "delattr",
            ):
                if len(args) < 2 or not _public(args[1]):
                    raise ValueError("Choose a public, non-sensitive attribute.")
                if approval != "once":
                    raise PermissionError(
                        "Approve attribute access once per evaluation."
                    )
            positional = [self._argument(arg) for arg in args]
            named = {k: self._argument(v) for k, v in kwargs.items()}
            fields = [expr for _, expr in positional]
            fields.extend(f"{k}={expr}" for k, (_, expr) in named.items())
            prefix = module or self._binding(token)[1]
            line = f"{label} = {prefix}.{name}({', '.join(fields)})"
            # Budget for the encoded reply, including non-ASCII escapes.
            size = len(json.dumps(line)) + len(module or "") + 10
            if self._source_size + size > 2 * 1024**2:
                raise ValueError("Session source is too large. Export and reset first.")
            target, grant = self._resolve(key, approval, len(args))
            try:
                result = target(
                    *(value for value, _ in positional),
                    **{k: value for k, (value, _) in named.items()},
                )
            except Exception as error:  # noqa: BLE001 - arbitrary library errors may expose inputs
                self._uncertain |= token is not None or any(
                    type(v) not in (str, bytes, int, float, bool, type(None))
                    for v, _ in [*positional, *named.values()]
                )
                message = f"{prefix}.{name} raised {type(error).__name__}. Check argument types and values."
                if self._uncertain:
                    message += (
                        " Live objects may have changed. Inspect before continuing."
                    )
                raise RuntimeError(message) from None
            if approval == "session":
                self._grants[key] = grant
            if module:
                self._imports[module] = None
            self._lines.append(line)
            self._source_size += size
            self._names.add(label)
            handle = secrets.token_urlsafe(24)
            self._values[handle] = (result, label)
            return handle

    def _resolve(self, key, approval, arity):
        token, module, name = key
        if module:
            if (
                approval is None
                and sys.modules.get(module) is not self._grants[key].owner
            ):
                del self._grants[key]
                raise PermissionError("Module changed. Review and approve again.")
            try:
                receiver = importlib.import_module(module)
            except ModuleNotFoundError:
                raise ModuleNotFoundError(
                    f"Cannot import {module}. Check the package and its dependencies."
                ) from None
            prefix = module
            revision = vars(receiver).get(name)
            origin = receiver
        else:
            receiver, prefix = self._binding(token)
            revision = _methods(receiver).get(name)
            if revision is None:
                raise ValueError("Select a listed public method.")
            origin = sys.modules.get(type(receiver).__module__)
        if approval is None and revision is not self._grants[key].declaration:
            del self._grants[key]
            raise PermissionError("Callable changed. Review and approve again.")
        try:
            target = getattr(receiver, name)
        except AttributeError:
            raise ValueError(
                f"Cannot find {prefix}.{name}. Check the selected name."
            ) from None
        if not callable(target):
            raise TypeError("Select a callable function, class or method.")
        implementation = target
        if type(target) is types.MethodType:
            implementation = target.__func__
        elif type(target) is type:
            implementation = target.__init__
        elif (
            token
            and type(target) is types.BuiltinFunctionType
            and target.__self__ is receiver
        ):
            implementation = revision
        code = (
            implementation.__code__
            if type(implementation) is types.FunctionType
            else None
        )
        check_parameters(target, arity)
        grant = None
        if approval != "once":
            if revision is None:
                raise PermissionError("Dynamic callables need one-time approval.")
            grant = _Grant(receiver, revision, implementation, code, _origin(origin))
            if approval is None and not self._grants[key].matches(grant):
                del self._grants[key]
                raise PermissionError("Callable changed. Review and approve again.")
        return target, grant
