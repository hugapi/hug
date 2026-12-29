"""Compile named lookups once per adapter. Live values belong to one call."""

import inspect
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, TypeVar

from ._invariants import evaluate, requirements
from ._local import raw
from ._signatures import resolve

_F = TypeVar("_F", bound=Callable)
P = inspect.Parameter


@dataclass(frozen=True)
class Binding:
    loader: Callable
    prefix: str
    aliases: Mapping[str, str]


def bind(loader: Callable, *, prefix: str = "", aliases: Mapping[str, str] | None = None) -> Binding:
    """Give a loader an independent prefix and internal-to-public leaf names."""
    if not inspect.isfunction(loader) or raw(loader) is not loader:
        raise TypeError("Bind a plain loader function without @hug.local().")
    if prefix and (not prefix.isidentifier() or prefix.startswith("_")):
        raise ValueError("Choose a public identifier prefix.")
    return Binding(loader, prefix, MappingProxyType(dict(aliases or {})))


def inject(**loaders: Callable | Binding) -> Callable[[_F], _F]:
    """Describe managed lookups without changing ordinary Python calls."""
    links = {name: fn if isinstance(fn, Binding) else bind(fn) for name, fn in loaders.items()}

    def declare(function: _F) -> _F:
        target = raw(function)
        previous = getattr(target, "__hug_inject__", {})
        params = inspect.signature(target).parameters
        for name in links:
            if name.startswith("_") or name not in params or name in previous:
                raise ValueError(f"{target.__name__}.{name}: bind a declared public parameter once.")
        if not links:
            raise ValueError("Name at least one parameter to inject.")
        target.__hug_inject__ = MappingProxyType({**previous, **links})
        return function

    return declare


@dataclass
class Step:
    function: Callable
    path: str
    inputs: dict[str, str]
    children: dict[str, str]
    result: type

    def arguments(self, values, results):
        named = {k: values[v] for k, v in self.inputs.items() if v in values}
        named.update({k: results[v] for k, v in self.children.items()})
        return named

    def accept(self, value):
        if self.result is not Any and not isinstance(value, self.result):
            raise TypeError(f"{self.path}: loader returned an incompatible value.")
        return value


class Plan:
    def __init__(self, function, sig=None):
        self.function = function
        self.raw = sig or resolve(function)[0]
        self.steps = []
        self.fields = {}
        self.origins = {}
        self.groups = {}
        self.async_call = False
        self._visit(function, self.raw, function.__name__, "", {}, ())
        self.signature = self.raw.replace(parameters=self.fields.values())

    def _visit(self, fn, sig, path, prefix, aliases, ancestors):
        if fn in ancestors:
            raise ValueError(f"{path}: composition cycle through {fn.__name__}")
        if len(ancestors) >= 32 or len(self.steps) >= 512:
            raise ValueError(f"{path}: simplify the dependency tree")
        if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
            raise TypeError(f"{path}: use providers for resources and eager loaders")
        if ancestors and any(hasattr(fn, name) for name in (
            "__hug_checks__", "__hug_provider_inputs__", "__hug_provider__",
            "__hug_effect__", "__hug_effects__", "__hug_ensure__", "__wrapped__",
            "__hug_protected__",
        )):
            raise ValueError(f"{path}: move policy and result checks to the consuming operation")
        self.async_call |= inspect.iscoroutinefunction(fn)
        links = getattr(fn, "__hug_inject__", {})
        inputs, children = {}, {}
        for name, p in sig.parameters.items():
            origin = f"{path}.{name}"
            if p.kind not in (P.POSITIONAL_OR_KEYWORD, P.KEYWORD_ONLY) or getattr(p.annotation, "directive", False):
                raise TypeError(f"{origin}: use ordinary named parameters")
            if name in links:
                link = links[name]
                loader = link.loader
                nested = resolve(loader)[0]
                hint = nested.return_annotation
                if hint is P.empty or not isinstance(hint, type) or (
                    p.annotation not in (Any, P.empty) and
                    (hint is Any or not isinstance(p.annotation, type) or not issubclass(hint, p.annotation))
                ):
                    raise TypeError(f"{origin} <- {loader.__name__}: declare a compatible concrete return type")
                child = f"{origin} <- {loader.__name__}"
                children[name] = child
                self._visit(loader, nested, child, prefix + link.prefix, link.aliases, (*ancestors, fn))
                continue
            private = name.startswith("_")
            public = name if private else prefix + aliases.get(name, name)
            if not private and (not public.isidentifier() or public.startswith("_") or public in getattr(self.function, "__hug_inject__", {})):
                raise ValueError(f"{origin}: choose a distinct public name for {public}")
            field = p.replace(name=public, kind=P.KEYWORD_ONLY)
            if public in self.fields:
                if not private or self.fields[public] != field:
                    raise ValueError(f"{public}: collision between {self.origins[public]} and {origin}. Use hug.bind with a prefix.")
            else:
                self.fields[public] = field
                self.origins[public] = origin
                if ancestors and not private:
                    self.groups[public] = path.split(".", 1)[1].split(" <-")[0]
            inputs[name] = public
        if any(k not in inputs or k.startswith("_") for k in aliases):
            raise ValueError(f"{path}: alias only public loader leaves")
        for _, names, field, _ in requirements(fn):
            if not inputs.keys() >= set(names):
                raise ValueError(f"{path}.{field}: require public leaves before loading")
        self.steps.append(Step(fn, path, inputs, children, sig.return_annotation))

    def local_inputs(self, args, kwargs):
        if any(k.startswith("_") for k in kwargs) or any(k.startswith("_") for k in self.fields):
            raise PermissionError("Use a registered adapter for private providers.")
        if len(args) > len(self.raw.parameters):
            raise TypeError("Pass expanded inputs by keyword.")
        named = dict(kwargs)
        for p, value in zip(self.raw.parameters.values(), args):
            if p.kind == P.KEYWORD_ONLY or p.name in named:
                raise TypeError(f"Invalid positional argument for {p.name}")
            named[p.name] = value
        supplied = {}
        for name in self.steps[-1].children:
            if name in named:
                value = named.pop(name)
                hint = self.raw.parameters[name].annotation
                if hint in (Any, P.empty):
                    raise TypeError(f"{name}: annotate the object before supplying a shortcut")
                if not isinstance(value, hint):
                    raise TypeError(f"{name}: supply an existing {hint.__name__}")
                if any(self.groups.get(k) == name for k in named):
                    raise TypeError(f"{name}: choose the object or its loader inputs")
                supplied[name] = value
        sig = self.signature.replace(parameters=[p for k,p in self.fields.items() if self.groups.get(k) not in supplied])
        return sig, named, supplied

    def invoke(self, values, supplied=None):
        supplied = supplied or {}
        root = self.steps[-1]
        skipped = tuple(root.children[k] for k in supplied)
        steps = [s for s in self.steps[:-1] if not s.path.startswith(skipped)]
        for step in steps:
            rules = requirements(step.function)
            if rules:
                def read(key, inputs=step.inputs):
                    name = inputs[key]
                    return values.get(name, self.fields[name].default)
                evaluate(rules, read)
        results = {root.children[k]: v for k,v in supplied.items()}
        scope = getattr(self.function, "__hug_effect_scope__", nullcontext)
        fn = self.function.__wrapped__ if scope is not nullcontext else self.function

        async def run():
            with scope():
                for step in steps:
                    value = step.function(**step.arguments(values, results))
                    if inspect.isawaitable(value):
                        value = await value
                    results[step.path] = step.accept(value)
                value = fn(**root.arguments(values, results))
                return await value if inspect.isawaitable(value) else value

        if self.async_call:
            return run()
        with scope():
            for step in steps:
                results[step.path] = step.accept(step.function(**step.arguments(values, results)))
            return fn(**root.arguments(values, results))
