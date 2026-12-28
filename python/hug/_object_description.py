"""Private workspace forms. A description never imports or binds its target."""

import ast
import hashlib
import inspect
import json
import os
import sys
import types
from importlib.machinery import BuiltinImporter, FrozenImporter, PathFinder

from . import _eligibility, _explorer, _installed, _stdlib
from ._object_inputs import sensitive_name
from ._object_suggestions import python_method, reference_types
from ._objects import (
    StaleSource,
    _consequential,
    _methods,
    _origin,
    _public,
    _public_module,
)
from ._signatures import _hide_default


class SelectionError(ValueError):
    def __init__(self, *, overload=False):
        super().__init__(
            "Check the arguments for the selected overload."
            if overload
            else "Select a listed public callable or a method on a live object."
        )


class ArgumentShapeError(TypeError):
    def __init__(self):
        super().__init__(
            "Arguments do not fit the callable. Check required, positional and keyword inputs. "
            "The callable was not run."
        )


def check_shape(target, args, kwargs, *, reviewed):
    """After approval, check only the actual entry point, never a wrapped signature."""
    count = len(args)
    if type(target) is types.BuiltinFunctionType and reviewed:
        try:
            signature = inspect.signature(target)
        except (TypeError, ValueError):
            return  # Many native callables have no complete text signature.
        try:
            signature.bind(*args, **kwargs)
        except TypeError:
            raise ArgumentShapeError() from None
        return
    if type(target) is types.MethodType:
        target = target.__func__
        count += 1
    elif (
        type(target) is type
        and inspect.getattr_static(target, "__new__") is object.__new__
    ):
        target = inspect.getattr_static(target, "__init__")
        count += 1
    if type(target) is not types.FunctionType:
        return

    # Read names and counts only. inspect.signature on a Python function can
    # follow a decorator, honor an unrelated __signature__ or run annotations.
    code = target.__code__
    n = code.co_argcount
    positional = code.co_varnames[:n]
    keyword_only = code.co_varnames[n : n + code.co_kwonlyargcount]
    defaults = target.__defaults__
    required = n - (tuple.__len__(defaults) if defaults is not None else 0)
    optional = target.__kwdefaults__
    if optional is not None and type(optional) is not dict:
        return
    names = set(kwargs)
    if (
        (count > n and not code.co_flags & inspect.CO_VARARGS)
        or count < min(required, code.co_posonlyargcount)
        or names.intersection(positional[code.co_posonlyargcount : count])
        or not names.issuperset(positional[count:required])
        or any(
            k not in names and (optional is None or k not in optional)
            for k in keyword_only
        )
        or (
            not code.co_flags & inspect.CO_VARKEYWORDS
            and names.difference(positional[code.co_posonlyargcount :], keyword_only)
        )
    ):
        raise ArgumentShapeError()


def _catalog(module, name, snapshot):
    external = module.partition(".")[0] not in sys.stdlib_module_names
    try:
        data = (
            _installed.describe(module, _revision=snapshot)
            if external
            else _stdlib.describe(module)
        )
    except ValueError as exc:
        if str(exc).startswith("Unknown installed module:"):
            raise ModuleNotFoundError(
                "Module unavailable. Check the package and its dependencies."
            ) from None
        raise SelectionError() from None
    for symbol in data["symbols"]:
        if symbol["name"] == name and symbol["kind"] in (
            "function",
            "class",
            "unknown",
        ):
            return data, symbol
    raise SelectionError()


def check_import(module, origin):
    """After approval, check the import route without loading parent packages."""
    path = None
    prefix = ""
    for part in module.split("."):
        prefix = f"{prefix}.{part}" if prefix else part
        expected = origin
        if prefix != module:
            if module.partition(".")[0] in sys.stdlib_module_names:
                expected = _stdlib._catalog()[prefix]["origin"]
            else:
                expected = _installed._entries(prefix)[-1]["origin"]
        if expected in ("built-in", "frozen"):
            if prefix in sys.modules:
                loaded = sys.modules[prefix]
                if not issubclass(type(loaded), types.ModuleType):
                    raise StaleSource()
                namespace = types.ModuleType.__dict__["__dict__"].__get__(loaded)
                spec = namespace.get("__spec__")
                if getattr(spec, "origin", None) != expected:
                    raise StaleSource()
            finder = BuiltinImporter if expected == "built-in" else FrozenImporter
            spec = finder.find_spec(prefix)
            if spec is None:
                raise StaleSource()
            path = spec.submodule_search_locations
        elif prefix in sys.modules:
            loaded = sys.modules[prefix]
            info = _origin(loaded)
            if not info or os.path.realpath(info[0]) != os.path.realpath(expected):
                raise StaleSource()
            path = types.ModuleType.__dict__["__dict__"].__get__(loaded).get("__path__")
        else:
            spec = PathFinder.find_spec(prefix, path)
            if (
                spec is None
                or not spec.origin
                or os.path.realpath(spec.origin) != os.path.realpath(expected)
            ):
                raise StaleSource()
            path = spec.submodule_search_locations


def _method_hints(module, owner, path, member, symbol, receiver):
    """Reuse installed input evidence only for the actual declaring method."""
    cls = type.__dict__["__name__"].__get__(receiver)
    if not _public_module(module) or not _public(owner) or not _public(cls):
        return
    namespace = types.ModuleType.__dict__["__dict__"].__get__(sys.modules[module])
    if namespace.get(cls) is not receiver:
        return
    name = symbol["name"]
    code = member.__code__
    path = os.path.realpath(path)
    if (
        code.co_qualname != f"{owner}.{name}"
        or os.path.realpath(code.co_filename) != path
    ):
        return
    try:
        catalog = _installed.describe(module)
    except (OSError, ValueError, SyntaxError, RecursionError):
        return  # The source form is still available outside the installed catalog.
    if os.path.realpath(catalog["origin"]) != path:
        return
    for item in catalog["symbols"]:
        if item["name"] != f"{cls}.{name}":
            continue
        if (
            item["reason"]
            or item["overloads"]
            or item.get("method_owner", cls) != owner
            or item.get("defined_in")
            or _stdlib._shape(item) != _stdlib._shape(dict(symbol, kind="method"))
            or (item["source"] == "source" and item["line"] != symbol["line"])
        ):
            return
        # Keep the source signature and its redacted defaults. A stub can
        # fill a missing annotation, never replace an explicit inline one.
        for field, hint in zip(symbol["parameters"], item["parameters"]):
            if not field["annotation"] or field["annotation"] == hint["annotation"]:
                field.update(hint, default=field["default"])
        return


def _method(value, name):
    member = _methods(value).get(name)
    if member is None:
        raise SelectionError()
    for base in type.__dict__["__mro__"].__get__(type(value)):
        namespace = type.__dict__["__dict__"].__get__(base)
        if name in namespace:
            break
    module = type.__dict__["__module__"].__get__(base)
    if type(module) is not str:
        module = ""
    owner = type.__dict__["__name__"].__get__(base)
    origin = _origin(sys.modules.get(module))
    path = origin[0] if origin else module
    symbol = _stdlib._symbol(name, "function", "method")
    node, bound = python_method(member)
    if node is not None:
        # Never read live defaults, __annotations__, __signature__ or __wrapped__.
        args = node.args
        for fields, defaults in (
            (args.posonlyargs + args.args, args.defaults),
            (args.kwonlyargs, args.kw_defaults),
        ):
            for field, default in zip(reversed(fields), reversed(range(len(defaults)))):
                if defaults[default] is not None and (
                    _hide_default(field.arg) or sensitive_name(field.arg)
                ):
                    defaults[default] = ast.Constant(...)
        symbol.update(
            _stdlib._signature(node, bound, ""), doc=ast.get_docstring(node) or ""
        )
        if (
            type(member) is types.FunctionType
            and not node.decorator_list
            and symbol["parameters"]
            and module.partition(".")[0] not in sys.stdlib_module_names
            and origin
        ):
            _method_hints(module, owner, path, member, symbol, type(value))
    if module in sys.stdlib_module_names and type(owner) is str:
        # Native descriptors need a stub. For Python declarations keep the
        # runtime parameter names and kinds if the stub disagrees.
        def shape(entry):
            return [(p["name"], p["kind"]) for p in entry["parameters"]]

        key = f"{owner}.{name}"
        for item in _stdlib.describe(module)["symbols"]:
            if item["name"] == key and item["kind"] == "method":
                if node is None or shape(item) == shape(symbol):
                    symbol = dict(item, name=name, kind="function")
                break
    if not symbol["doc"] and (
        type(member) is types.MethodDescriptorType
        or type(member) is types.ClassMethodDescriptorType
    ):
        symbol["doc"] = member.__doc__ or ""
    symbol["doc"] = symbol["doc"][:4000]
    return path, symbol, member


def _revision(*items):
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def validate_revision(selected, revision, args, kwargs):
    """Raw input reviews the whole callable. An explicit overload also pins its shape."""
    if revision is None or revision == selected["revision"]:
        return
    for index, variant in enumerate(selected["variants"]):
        if revision != _revision(selected["revision"], index):
            continue
        # Construct a signature from static metadata. No live introspection,
        # type evaluation or conversion of values (including references).
        try:
            parameters = []
            for field in variant["parameters"]:
                kind = field["kind"]
                required = field["required"] or kind.startswith("VAR_")
                parameters.append(
                    inspect.Parameter(
                        field["name"],
                        getattr(inspect.Parameter, kind),
                        default=inspect.Parameter.empty if required else None,
                    )
                )
            inspect.Signature(parameters).bind(*args, **kwargs)
        except (TypeError, ValueError):
            raise SelectionError(overload=True) from None
        return
    raise StaleSource()


def _form(module, symbol, revision):
    # Object calls have their own explicit approval. Keep Explorer input controls
    # but omit the one-shot constructor prefix when the receiver already exists.
    form = _explorer._form(
        module,
        symbol,
        {},
        external=module.partition(".")[0] not in sys.stdlib_module_names,
    )
    # Advice belongs to the private form, never to invocation or grant identity.
    for choice in (form, *form.get("variants", ())):
        for field in choice["parameters"]:
            if hints := reference_types(field.get("annotation")):
                field["reference_types"] = hints
    result = {k: form[k] for k in ("signature", "doc", "parameters")}
    if not form["signature"] or (not form["parameters"] and symbol["parameters"]):
        result["reason"] = (
            "No complete form. Review the callable and enter raw arguments."
        )
    if form.get("variants"):
        result["variants"] = [
            dict(variant, revision=_revision(revision, index))
            for index, variant in enumerate(form["variants"])
        ]
        result["variant"] = form["variant"]
    return result


def _current(grant, revision, module, name):
    if grant.revision != revision:
        return False
    if module:
        namespace = types.ModuleType.__dict__["__dict__"].__get__(grant.owner)
        if namespace.get(name) is not grant.declaration:
            return False
    return grant.code is None or grant.implementation.__code__ is grant.code


def _reviewed(module, name, value):
    # Use the reviewed stdlib inventory for display only. It grants no
    # authority here. A subclass may override a reviewed implementation.
    if module is not None:
        return _eligibility.permitted(module, name)
    cls = type(value)
    owner = type.__dict__["__module__"].__get__(cls)
    if type(owner) is not str:
        return False
    namespace = sys.modules.get(owner)
    if not issubclass(type(namespace), types.ModuleType):
        return False
    kind = type.__dict__["__name__"].__get__(cls)
    return types.ModuleType.__dict__["__dict__"].__get__(namespace).get(
        kind
    ) is cls and _eligibility.permitted(owner, f"{kind}.{name}")


def selection(session, key, *, running=False):
    token, module, name = key
    value = None
    dynamic = False
    snapshot = _installed._Revision() if running and module else None
    if module is not None:
        data, symbol = _catalog(module, name, snapshot)
        origin = data["origin"]
        dynamic = symbol["kind"] == "unknown"
        path = data.get("file", origin)
        stamp = None if path in ("built-in", "frozen") else os.stat(path).st_mtime_ns
        revision = _revision(module, name, origin, stamp, data.get("revision"), symbol)
    else:
        value = session._binding(token)[0]
        origin, symbol, member = _method(value, name)
        function = (
            member.__func__
            if type(member) is classmethod or type(member) is staticmethod
            else member
        )
        code = function.__code__ if type(function) is types.FunctionType else None
        revision = _revision(token, name, origin, id(member), id(code), symbol)
    once = dynamic or _consequential(module, name, value)
    grant = session._grants.get(key)
    if grant and not _current(grant, revision, module, name):
        del session._grants[key]
        grant = None
    return dict(
        **(
            {"snapshot": snapshot, "variants": symbol.get("variants", ())}
            if running
            else _form(module or "", symbol, revision)
        ),
        origin=origin,
        revision=revision,
        requires_once=once,
        replay="consequential"
        if once
        else "review"
        if _reviewed(module, name, value)
        else "unknown",
        has_grant=grant is not None and not once,
    )


def describe(session, message):
    module, token, name = (message.get(k) for k in ("module", "token", "name"))
    if not _public(name) or (module is None) == (token is None):
        raise SelectionError()
    if module is not None and not _public_module(module):
        raise SelectionError()
    with session._operation():
        session._check_sources()
        return selection(session, (token, module, name))
