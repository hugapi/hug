"""One explicitly trusted installed-library call. Never used for discovery."""

import importlib
import importlib.util
import inspect
import json
import os
import sys
from pathlib import Path

from . import _installed
from ._explorer_call import _arguments, _present
from ._library import _MISMATCH, _member, _preflight, _registered, _verify
from ._registry import declarations as bindings
from ._signatures import _sensitive, shape


class _ReviewError(ValueError):
    """Static diagnostics safe to return to another process."""


def _check(data, origin, revision):
    if data["origin"] != origin or data["revision"] != revision:
        raise _ReviewError(_MISMATCH)


def _load(module, data, symbol):
    defining = symbol.get("defined_in", module)
    original = symbol.get("original", symbol["name"]).partition(".")[0]
    root = Path(data["root"])
    selected = _preflight(root, module)
    candidates = {
        name: _preflight(root, name)
        for name in symbol.get("conditional_origins", [defining])
    }
    for name, path in selected.items():
        if getattr(importlib.util.find_spec(name), "origin", None) != str(path):
            raise _ReviewError(_MISMATCH)
        _verify(importlib.import_module(name), path)
    package = sys.modules[module]
    name, _, member = symbol["name"].partition(".")
    obj = _member(package, name)
    if obj is None and symbol.get("lazy_export"):
        # This hook runs only inside the explicitly trusted call. Require
        # the package to cache the very same object at its declared origin.
        if "__all__" not in vars(package) or name in vars(package):
            raise _ReviewError(_MISMATCH)
        obj = getattr(package, name)
        if obj is not _member(package, name):
            raise _ReviewError(_MISMATCH)
    if symbol.get("conditional_origins"):
        implementation = inspect.unwrap(obj)
        defining = getattr(implementation, "__module__", None)
        if (
            defining not in candidates
            or getattr(implementation, "__name__", None) != original
        ):
            raise _ReviewError(_MISMATCH)
        if (
            inspect.isbuiltin(implementation)
            and defining not in symbol["conditional_extensions"]
        ):
            raise _ReviewError(_MISMATCH)
        if obj is not implementation:
            from functools import _lru_cache_wrapper

            if type(obj) is not _lru_cache_wrapper:
                raise _ReviewError(_MISMATCH)
    declared = candidates[defining]
    for mod, path in (selected | declared).items():
        _verify(sys.modules.get(mod), path)
    owner = sys.modules[defining]
    if obj is None or (
        obj is not vars(owner).get(original)
        and not (
            symbol.get("conditional_origins")
            and implementation is vars(owner).get(original)
        )
    ):
        raise _ReviewError(_MISMATCH)
    if symbol.get("class_alias"):
        if (
            not isinstance(obj, type)
            or obj.__qualname__ != original
            or obj.__module__ != defining
        ):
            raise _ReviewError(_MISMATCH)
        if holder := symbol.get("holder"):
            base, attr = holder
            cls = vars(owner).get(base)
            if (
                not isinstance(cls, type)
                or cls.__module__ != defining
                or cls.__qualname__ != base
                or vars(cls).get(attr) is not obj
                or _registered(cls)
            ):
                raise _ReviewError(_MISMATCH)
    # Packages may rewrite __module__ for a public API, and decorators
    # may replace a function with a cache or dispatcher. Require the same
    # binding in both modules and the actual function globals at the source.
    implementation = inspect.unwrap(obj)
    if inspect.ismethod(implementation):
        implementation = implementation.__func__
    if declared := symbol.get("instance_type"):
        cls = type(obj)
        if f"{cls.__module__}.{cls.__qualname__}" != declared or not callable(obj):
            raise _ReviewError(_MISMATCH)
        if declared == "numpy.ufunc":
            if (
                obj.nin != symbol["operands"]
                or obj.nout != 1
                or obj.__name__ != original
            ):
                raise _ReviewError(_MISMATCH)
        else:
            if cls.__module__ != defining or vars(owner).get(cls.__name__) is not cls:
                raise _ReviewError(_MISMATCH)
            implementation = vars(cls).get("__call__")
            if not inspect.isfunction(
                implementation
            ) or implementation.__globals__ is not vars(owner):
                raise _ReviewError(_MISMATCH)
    elif inspect.isfunction(implementation):
        if (
            implementation.__globals__ is not vars(owner)
            or implementation.__name__ != original
        ):
            raise _ReviewError(_MISMATCH)
    elif isinstance(obj, type):
        if obj.__name__ != original or obj.__module__ not in (defining, module):
            raise _ReviewError(_MISMATCH)
    elif not inspect.isbuiltin(obj) and not (
        symbol.get("conditional_origins") and inspect.isbuiltin(implementation)
    ):
        raise _ReviewError(
            "Choose a direct function or class with an inspectable signature."
        )
    checked = [obj, implementation, getattr(obj, "__func__", None)]
    if isinstance(obj, type):
        checked.extend([obj.__init__, obj.__new__])
        cls = next((s for s in data["symbols"] if s["name"] == name), {})
        parent = cls.get("constructor", "")
        if cls.get("declaration_module") == "builtins":
            numeric = {"builtins.int": int, "builtins.float": float}.get(parent)
            if (
                numeric is None
                or type(obj) is not type
                or len(obj.__bases__) != 1
                or obj.__bases__[0] is not numeric
                or obj.__init__ is not numeric.__init__
                or obj.__new__ is not numeric.__new__
            ):
                raise _ReviewError(_MISMATCH)
        elif "." in parent and cls.get("declaration_module"):
            module_name, _, base = parent.rpartition(".")
            for mod, path in _preflight(root, module_name).items():
                _verify(sys.modules.get(mod), path)
            namespace = sys.modules[module_name]
            ancestor = vars(namespace).get(base)
            if (
                not isinstance(ancestor, type)
                or not any(ancestor is c for c in obj.__mro__)
                or obj.__init__ is not vars(ancestor).get("__init__")
                or not inspect.isfunction(obj.__init__)
                or obj.__init__.__globals__ is not vars(namespace)
                or obj.__init__.__qualname__ != base + ".__init__"
                or bindings(namespace)
                or _registered(ancestor)
            ):
                raise _ReviewError(_MISMATCH)
    if member:
        if not isinstance(obj, type):
            raise _ReviewError(_MISMATCH)
        declaring = obj
        if base := symbol.get("method_owner"):
            declaring = next((c for c in obj.__mro__ if member in vars(c)), None)
            if (
                declaring is None
                or declaring is not vars(owner).get(base)
                or declaring.__module__ != defining
                or declaring.__qualname__ != base
                or _registered(declaring)
            ):
                raise _ReviewError(_MISMATCH)
        if member not in vars(declaring):
            raise _ReviewError(_MISMATCH)
        descriptor = vars(declaring)[member]
        checked.append(getattr(descriptor, "__func__", descriptor))
    if (
        bindings(package)
        or bindings(owner)
        or any(_registered(f) for f in checked if f is not None)
    ):
        raise _ReviewError("Use the application's own registered Hug interfaces.")
    return obj, member


def _prepare(fields, values, prefix=""):
    try:
        args, kwargs = _arguments(fields, values, prefix)
    except ValueError as exc:
        # Only the data converters can produce this diagnostic. Never
        # forward ValueError messages from package imports or calls.
        raise _ReviewError(str(exc)) from None
    if any(not _installed._public(key) or _sensitive(key) for key in kwargs):
        raise _ReviewError(
            "Private or sensitive keyword inputs need a reviewed wrapper."
        )
    return args, kwargs


def _bind(fn, fields, prepared, prefix="", *, declaration=None):
    args, kwargs = prepared
    if declaration and declaration.get("declaration_module") == "builtins":
        if type(fn) is not type:
            raise _ReviewError(_MISMATCH)
        # int has no inspectable signature. _load checked the actual slots,
        # so require the exact bundled constructor shape for this overload.
        reviewed = [
            (p["name"].removeprefix(prefix), p["kind"], p["required"])
            for p in fields
            if p["name"].startswith("new.") == bool(prefix)
        ]
        if not any(
            reviewed == [(p["name"], p["kind"], p["required"]) for p in v["parameters"]]
            for v in declaration.get("variants", [declaration])
        ):
            raise _ReviewError(_MISMATCH)
        return prepared
    try:
        signature = shape(fn)
        bound = signature.bind(*args, **kwargs)
    except (ValueError, TypeError):
        raise _ReviewError(
            "The live signature cannot accept this call. Review its inputs or adapt it."
        ) from None
    # A stale overload can name an existing parameter while shifting its
    # positional value into an earlier, undisclosed implementation input.
    if any(name.startswith("_") or _sensitive(name) for name in bound.arguments):
        raise _ReviewError("Private or sensitive inputs need a reviewed wrapper.")
    # Compare the destination of each supplied positional argument, including
    # the first unpacked variadic element. A matching set of names is not
    # enough when an implementation has inserted or reordered parameters.
    positional = (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    )
    live = [p.name for p in signature.parameters.values() if p.kind in positional]
    reviewed = []
    for field in fields:
        key = field["name"]
        if key.startswith("new.") != bool(prefix):
            continue
        name = key.removeprefix(prefix)
        param = signature.parameters.get(name)
        if not param or param.kind.name != field["kind"]:
            raise _ReviewError(
                "The live signature differs from the reviewed declaration. Review the source or adapt it."
            )
        if param.kind in positional:
            reviewed.append(name)
    if live[: len(args)] != reviewed[: len(args)]:
        raise _ReviewError(
            "Positional arguments differ from the reviewed order. Review the source or adapt it."
        )
    return args, kwargs


def _invoke(module, origin, call, values):
    snapshot = _installed._Revision()
    # Only this single-use interpreter can defer cyclic collection while
    # constructing the large, short-lived syntax graph. Restore the caller's
    # settings before any package code runs, even on a failed review.
    import gc

    defer = __name__ == "__main__" and gc.isenabled()
    if defer:
        gc.disable()
    try:
        data = _installed.describe(module, _revision=snapshot)
    finally:
        if defer:
            gc.enable()
    _check(data, origin, call["revision"])
    symbol = next((s for s in data["symbols"] if s["name"] == call["name"]), None)
    if not symbol or symbol["kind"] != call["kind"]:
        raise _ReviewError(_MISMATCH)
    if (
        symbol.get("requires_own_interface")
        or symbol["kind"] == "class"
        and symbol["reason"]
    ):
        raise _ReviewError(symbol["reason"])
    fields = call["parameters"]
    prepared = _prepare(fields, values)
    if call["kind"] == "method":
        constructor = _prepare(fields, values, "new.")
    obj, member = _load(module, data, symbol)
    # Re-read every reviewed source and stub after import. Rebuilding
    # the complete type graph twice can exhaust the call's CPU budget.
    if _installed._entries(module)[-1]["origin"] != origin or not snapshot.unchanged():
        raise _ReviewError(_MISMATCH)
    if member:
        if call["kind"] == "method":
            receiver = next(
                s
                for s in data["symbols"]
                if s["name"] == symbol["name"].partition(".")[0]
            )
            args, kwargs = _bind(obj, fields, constructor, "new.", declaration=receiver)
            obj = obj(*args, **kwargs)
        obj = getattr(obj, member)
    if symbol.get("instance_type") == "numpy.ufunc":
        args, kwargs = prepared
        if kwargs or len(args) != obj.nin:
            raise _ReviewError("Supply only the reviewed input operands.")
    elif symbol.get("conditional_origins") and inspect.isbuiltin(inspect.unwrap(obj)):
        try:
            shape(obj)
        except (TypeError, ValueError):
            # Without a live signature, pass only declared keyword names.
            # Never risk a positional value landing in a different input.
            if [(p["name"], p["kind"]) for p in fields] != [
                (p["name"], p["kind"]) for p in symbol["parameters"]
            ]:
                raise _ReviewError(_MISMATCH) from None
            args, kwargs = _prepare(
                [dict(p, kind="KEYWORD_ONLY") for p in fields], values
            )
        else:
            args, kwargs = _bind(obj, fields, prepared)
    else:
        args, kwargs = _bind(obj, fields, prepared, declaration=symbol)
    result = obj(*args, **kwargs)
    if inspect.iscoroutine(result):
        import asyncio

        return asyncio.run(result)
    return result


def main():
    # Reserve the protocol channel before importing the selected package.
    # Python and native output from the package cannot become a result.
    channel = os.dup(1)
    os.dup2(2, 1)
    if sys.platform.startswith("linux"):
        import resource

        for key, limit in ((resource.RLIMIT_AS, 2 << 30), (resource.RLIMIT_CPU, 4)):
            _, hard = resource.getrlimit(key)
            resource.setrlimit(key, (limit if hard == -1 else min(limit, hard), hard))
    try:
        value = _invoke(*json.load(sys.stdin))
        if sys.argv[1:] == ["--local-results"]:
            from ._local_result import local_result

            response = local_result(value)
        else:
            response = _present(value)
        encoded = json.dumps(response, allow_nan=False)
    except _ReviewError as exc:
        encoded = json.dumps({"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - never echo application inputs or exception messages
        encoded = json.dumps(
            {
                "error": f"{type(exc).__name__} during library import or call. Check the signature and inputs or use a wrapper."
            }
        )
    with os.fdopen(channel, "w") as output:
        output.write(encoded)


if __name__ == "__main__":
    main()
