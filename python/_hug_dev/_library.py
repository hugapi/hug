"""Trusted library selection in a dedicated worker, never source discovery."""

import importlib
import importlib.util
import inspect
import stat
import sys
from dataclasses import dataclass
from importlib.machinery import (
    EXTENSION_SUFFIXES,
    ExtensionFileLoader,
    PathFinder,
    SourceFileLoader,
)
from pathlib import Path
from types import ModuleType

from ._registry import Registration
from ._registry import declarations as bindings
from ._signatures import _hide_default, shape

_TYPES = {"str": str, "int": int, "float": float, "bool": bool}
_MISMATCH = (
    "The library origin changed. Refresh the catalog in the selected environment."
)


def _public(name):
    return (
        type(name) is str
        and name.isascii()
        and name.isidentifier()
        and not name.startswith("_")
    )


def _selection(target):
    parts = target.split(".") if type(target) is str else ()
    if not (2 <= len(parts) <= 32 and len(target) <= 1024 and all(map(_public, parts))):
        raise ValueError("Select a public module and function such as calendar.isleap.")
    return target.rsplit(".", 1)


def _verify(module, path):
    if not isinstance(module, ModuleType) or "__file__" not in vars(module):
        raise ValueError(_MISMATCH)
    namespace = vars(module)
    if namespace.get("__file__") != str(path) or getattr(
        namespace.get("__spec__"), "origin", None
    ) != str(path):
        raise ValueError(_MISMATCH)
    if path.name == "__init__.py" and namespace.get("__path__") != [str(path.parent)]:
        raise ValueError(_MISMATCH)


def _ordinary(path, check):
    info = path.lstat()
    if not check(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError(_MISMATCH)


def _check_path(path):
    _ordinary(path, stat.S_ISREG)
    if path.name == "__init__.py":
        _ordinary(path.parent, stat.S_ISDIR)


def _preflight(root, module):
    # importlib.util.find_spec("a.b") imports a before resolving b. Walk
    # concrete parent directories instead, checking every level first.
    paths = {}
    search = None
    directory = None
    prefix = []
    for part in module.split("."):
        prefix.append(part)
        name = ".".join(prefix)
        spec = PathFinder.find_spec(name, search)
        if not spec or not isinstance(
            spec.loader, (SourceFileLoader, ExtensionFileLoader)
        ):
            raise ValueError(_MISMATCH)
        path = Path(spec.origin)
        package = spec.submodule_search_locations is not None
        # Rust canonicalization may add a Windows verbatim prefix while
        # Python retains the ordinary path. Compare the root by identity
        # only. Every package and file below it must be an ordinary entry.
        if directory is None:
            directory = path.parent.parent if package else path.parent
            if not directory.samefile(root):
                raise ValueError(_MISMATCH)
        expected = directory.joinpath(*prefix)
        if package:
            expected = expected / "__init__.py"
        else:
            if path.name not in {
                part + suffix for suffix in (".py", *EXTENSION_SUFFIXES)
            }:
                raise ValueError(_MISMATCH)
            expected = expected.with_name(path.name)
        if path != expected:
            raise ValueError(_MISMATCH)
        _check_path(path)
        if name in sys.modules:
            _verify(sys.modules[name], path)
        paths[name] = path
        search = [str(path.parent)] if package else []
    return paths


def _member(module, name):
    namespace = vars(module)
    if "__all__" in namespace:
        exports = namespace["__all__"]
        if type(exports) not in (list, tuple) or name not in exports:
            raise ValueError("Choose an exported library function.")
    return namespace.get(name)


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class _Bound:
    _function: object
    _name: str
    __signature__: inspect.Signature

    @property
    def __name__(self):
        return self._name

    @property
    def __doc__(self):
        return self._function.__doc__

    def __call__(self, /, *args, **kwargs):
        # The app can add a registration *after* creating a form adapter.
        if _registered(self._function):
            raise PermissionError
        return self._function(*args, **kwargs)


def _registered(function):
    # A package can import a sibling that registers the selected function.
    # Check already loaded, ordinary modules only. Never load a lazy module
    # or consult dynamic module attributes in search of registrations.
    for module in tuple(sys.modules.values()):
        if type(module) is not ModuleType:
            continue
        for key in ("__hug_bindings__", "__hug_group_entries__"):
            entries = vars(module).get(key)
            if type(entries) is not list:
                continue
            for entry in entries:
                if type(entry) is Registration:
                    target = entry.function
                    if type(target) is _Bound:
                        target = target._function
                    if target is function:
                        return True
    return False


class _BindingMismatch(ValueError):
    """The live signature cannot support the requested library form."""


def _shape(function):
    if inspect.isfunction(function) and (
        "__signature__" in vars(function) or "__wrapped__" in vars(function)
    ):
        raise _BindingMismatch("Choose a direct function with its own signature.")
    try:
        signature = shape(function)
    except (TypeError, ValueError):
        raise _BindingMismatch(
            "Use a Python wrapper with an inspectable signature."
        ) from None
    for key, parameter in signature.parameters.items():
        if not _public(key) or _hide_default(key):
            raise _BindingMismatch(
                "Choose a function without private or sensitive inputs."
            )
        if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
            raise _BindingMismatch(
                "Give variadic functions an explicit Python wrapper."
            )
    return signature


def _typed(function, name, types, *, exact=False):
    signature = _shape(function)
    if types.keys() - signature.parameters.keys() or (
        exact and types.keys() != signature.parameters.keys()
    ):
        raise _BindingMismatch(
            "The parameter names changed. Review the live signature."
        )
    fields = []
    for key, parameter in signature.parameters.items():
        annotation = parameter.annotation
        if annotation is parameter.empty:
            annotation = types.get(key, type(parameter.default))
        elif type(annotation) is str:
            annotation = _TYPES.get(annotation)
        if not any(annotation is t for t in _TYPES.values()):
            raise _BindingMismatch(
                f"Confirm a scalar type for {key} or write a typed Python wrapper."
            )
        if key in types and annotation is not types[key]:
            raise _BindingMismatch(f"Use the declared type for {key}.")
        default = parameter.default
        if (
            default is not parameter.empty
            and type(default) is not annotation
            and not (annotation is float and type(default) is int)
        ):
            raise _BindingMismatch(f"Use a type compatible with the default for {key}.")
        fields.append(parameter.replace(annotation=annotation))

    result = signature.return_annotation
    if type(result) is str:
        result = _TYPES.get(result, result)
    return _Bound(
        function,
        name,
        signature.replace(parameters=fields, return_annotation=result),
    )


def bind(function, /, **types):
    if not (inspect.isfunction(function) or inspect.isbuiltin(function)):
        raise ValueError("Choose a public module-level function.")
    name = function.__name__
    if type(function.__module__) is not str:
        raise ValueError("Choose a public module-level function.")
    _selection(f"{function.__module__}.{name}")
    source = sys.modules.get(function.__module__)
    if (
        type(source) is not ModuleType
        or function.__qualname__ != name
        or _member(source, name) is not function
        or (inspect.isfunction(function) and function.__globals__ is not vars(source))
    ):
        raise ValueError("Choose a public module-level function.")
    if bindings(source) or _registered(function):
        raise ValueError("Use the application's own registered Hug interfaces.")
    return _typed(function, name, types, exact=True)


def resolve(
    root: Path, target: str, *, types: dict[str, str], origin: str | None = None
):
    """Import an explicitly trusted catalog selection, without calling it.

    The caller owns the interpreter and its search path. Origin records the
    defining function of a reviewed alias or re-export.
    """
    confirmed = _confirmed(types)
    function, name = _load(root, target, origin)
    return _typed(function, name, confirmed)


def _confirmed(types):
    if type(types) is not dict or any(
        not _public(key)
        or _hide_default(key)
        or type(value) is not str
        or value not in _TYPES
        for key, value in types.items()
    ):
        raise ValueError("Confirm public parameter types with str, int, float or bool.")
    return {k: _TYPES[v] for k, v in types.items()}


def _load(root, target, origin):
    selected, name = _selection(target)
    defining, original = _selection(target if origin is None else origin)
    try:
        base = root.resolve(strict=True)
        paths = _preflight(base, selected)
        declared = paths if selected == defining else _preflight(base, defining)
    except (ImportError, OSError, KeyError):
        raise ValueError(_MISMATCH) from None

    # Import only the selected module. A re-export must already be bound,
    # not a request to import a second unrelated module or run __getattr__.
    for module, path in paths.items():
        try:
            # Its parent has already passed origin checks. Reject a competing
            # meta path finder before it executes a different file.
            if getattr(importlib.util.find_spec(module), "origin", None) != str(path):
                raise ValueError(_MISMATCH)
            _check_path(path)
            loaded = importlib.import_module(module)
        except KeyboardInterrupt:
            raise
        except BaseException:  # noqa: BLE001 - keep private import failures out of diagnostics
            raise ValueError("The selected library could not be imported.") from None
        _verify(loaded, path)
    reviewed = paths | declared
    for module, path in reviewed.items():
        _verify(sys.modules.get(module), path)
    source = sys.modules[defining]
    function = _member(loaded, name)
    # A local alias can be the sole export. Check the original binding for
    # identity, and require its own export when crossing a module boundary.
    definition = (
        vars(source).get(original)
        if selected == defining
        else _member(source, original)
    )
    if (
        not (inspect.isfunction(function) or inspect.isbuiltin(function))
        or function is not definition
        or function.__module__ != defining
        or function.__name__ != original
        or (inspect.isfunction(function) and function.__globals__ is not vars(source))
    ):
        raise ValueError(_MISMATCH)
    if bindings(loaded) or bindings(source) or _registered(function):
        raise ValueError("Use the application's own registered Hug interfaces.")
    return function, name
