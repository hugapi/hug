"""One trusted import and signature receipt in a disposable interpreter."""

import importlib.util
import inspect
import json
import os
import sys
from importlib.machinery import BuiltinImporter
from types import ModuleType

from . import _library


def _builtin(target, origin):
    # Builtins have no reviewable .so or .pyd. Require the selected interpreter
    # itself to supply this member. Never fall through to a path-based import.
    module_name, name = _library._selection(target)
    if (
        module_name != "math"
        or origin != target
        or "math" not in sys.builtin_module_names
    ):
        raise ValueError(_library._MISMATCH)
    spec = importlib.util.find_spec("math")
    if spec is None or spec.loader is not BuiltinImporter or spec.origin != "built-in":
        raise ValueError(_library._MISMATCH)
    module = importlib.import_module("math")
    if (
        type(module) is not ModuleType
        or "__file__" in vars(module)
        or module.__spec__.origin != "built-in"
        or module.__spec__.loader is not BuiltinImporter
    ):
        raise ValueError(_library._MISMATCH)
    function = _library._member(module, name)
    if (
        not inspect.isbuiltin(function)
        or function.__self__ is not module
        or function.__name__ != name
        or function.__module__ != "math"
        or _library.bindings(module)
        or _library._registered(function)
    ):
        raise ValueError(_library._MISMATCH)
    return function


def resolve_builtin(target, *, types, origin):
    confirmed = _library._confirmed(types)
    function = _builtin(target, origin)
    return _library._typed(function, function.__name__, confirmed)


def _inspect(root, target, selection):
    kind, origin = selection["kind"], selection["origin"]
    if kind == "builtin":
        function = _builtin(target, origin)
    else:
        if kind == "project":
            from ._worker import _use_live_source

            _use_live_source(root)
            sys.path.insert(0, str(root))
        elif kind not in ("stdlib", "installed"):
            raise ValueError(_library._MISMATCH)
        function, _ = _library._load(root, target, origin)
    params = _library._shape(function).parameters.values()
    if len(params) > 32:
        raise ValueError("Select a function with at most 32 inputs.")
    fields = []
    for p in params:
        # No repr, stringification or evaluation of an annotation or default.
        annotation = p.annotation
        if type(annotation) is str:
            annotation = _library._TYPES.get(annotation)
        fields.append(
            {
                "name": p.name,
                "binding": p.kind.name.lower(),
                "required": p.default is p.empty,
                "annotation": next(
                    (k for k, v in _library._TYPES.items() if annotation is v), None
                ),
            }
        )
    return {
        "version": 1,
        "status": "inspected",
        "target": target,
        "origin": origin,
        "kind": kind,
        "fields": fields,
    }


def run(root, target, selection):
    # Leave the descriptors redirected through interpreter shutdown. A trusted
    # import may write through a C extension or register a shutdown callback.
    with os.fdopen(os.dup(1), "wb") as receipt:
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
        try:
            data = _inspect(root, target, selection)
        except BaseException:  # noqa: BLE001 - private import failures stay in this worker
            data = {"version": 1, "status": "unavailable"}
        receipt.write(json.dumps(data).encode("ascii") + b"\n")
    return 0 if data["status"] == "inspected" else 2
