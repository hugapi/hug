"""Compile named lookups once per adapter. Live values belong to one call."""

import inspect
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, TypeVar

from hug._check import evaluate
from hug._errors import InputError

from ._effects import _eager, original
from ._invariants import requirements
from ._local_calls import raw
from ._signatures import _hide_default, resolve

_F = TypeVar("_F", bound=Callable)
P = inspect.Parameter


@dataclass(frozen=True)
class Binding:
    loader: Callable
    prefix: str
    aliases: Mapping[str, str]


def bind(
    loader: Callable, *, prefix: str = "", aliases: Mapping[str, str] | None = None
) -> Binding:
    """Give a loader an independent prefix and internal-to-public leaf names."""
    if not inspect.isfunction(loader) or raw(loader) is not loader:
        raise TypeError("Bind a plain loader function without @hug.managed().")
    if prefix and (not prefix.isidentifier() or prefix.startswith("_")):
        raise ValueError("Choose a public identifier prefix.")
    return Binding(loader, prefix, MappingProxyType(dict(aliases or {})))


class _InjectionError(ValueError):
    """Keep the original correction separate from mutable exception arguments."""

    def __init__(self, correction):
        super().__init__(correction)
        self.correction = correction


def _reject_injection(target, name):
    from pathlib import Path

    location = "Function"
    if inspect.isfunction(target):
        # Follow the same public declaration as inspect.signature.
        original = inspect.unwrap(target, stop=lambda f: hasattr(f, "__signature__"))
        code = original.__code__ if inspect.isfunction(original) else target.__code__
        path = Path(code.co_filename)
        root = Path.cwd()
        file = path.relative_to(root) if path.is_relative_to(root) else path.name
        label = code.co_name if not code.co_name.startswith("_") else "private function"
        location = f"{file}:{code.co_firstlineno}: {label}"
    if name.startswith("_"):
        raise _InjectionError(
            f"{location}: private input. Bind a declared public parameter instead."
        )
    field = f".{name}" if name.isidentifier() and not _hide_default(name) else ""
    raise _InjectionError(f"{location}{field}: bind a declared public parameter once.")


def inject(**loaders: Callable | Binding) -> Callable[[_F], _F]:
    """Describe managed lookups without changing ordinary Python calls."""
    links = {
        name: fn if isinstance(fn, Binding) else bind(fn)
        for name, fn in loaders.items()
    }

    def declare(function: _F) -> _F:
        target = raw(function)
        previous = getattr(target, "__hug_inject__", {})
        params = inspect.signature(target).parameters
        for name in links:
            if name.startswith("_") or name not in params or name in previous:
                _reject_injection(target, name)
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
    defaults: dict = field(default_factory=dict)

    def arguments(self, values, results):
        named = self.defaults.copy()
        named.update({k: values[v] for k, v in self.inputs.items() if v in values})
        named.update({k: results[v] for k, v in self.children.items()})
        return named

    def correction(self, error):
        root, dot, path = error.field.partition(".")
        name = self.inputs.get(root)
        if not name or name.startswith("_"):
            raise ValueError("Loader correction must address a public input.") from None
        raise InputError(name + dot + path, error.message) from None

    def accept(self, value):
        _eager(value)
        if self.result is not Any and not isinstance(value, self.result):
            raise TypeError(f"{self.path}: loader returned an incompatible value.")
        return value


class ManagedSignature(inspect.Signature):
    """Carry the validated tree through adapter-specific annotation changes."""

    def replace(self, **changes):
        updated = super().replace(**changes)
        updated.plan = self.plan
        return updated


class Plan:
    substitutions = None

    def __init__(self, function, sig=None):
        self.function = function
        self.raw = sig or resolve(function)[0]
        self.steps = []
        self.fields = {}
        self.origins = {}
        self.groups = {}
        self.async_call = False
        self._visit(function, self.raw, function.__name__, "", {}, ())
        self.signature = ManagedSignature(
            self.fields.values(), return_annotation=self.raw.return_annotation
        )
        self.signature.plan = self

    def with_overrides(self, overrides, unused=None):
        """Keep the public contract and its checks, swap only the lookup calls."""
        from copy import copy

        replacements = {id(key): value for key, value in overrides.items()}
        selected = {}
        needed = set(self.steps[-1].children.values())
        for step in reversed(self.steps[:-1]):
            if step.path not in needed:
                continue
            if unused is not None:
                unused.discard(id(step.function))
            fn = replacements.get(id(step.function), step.function)
            if fn is not step.function:
                if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
                    raise TypeError(f"{step.path}: use an eager loader override.")
                sig = inspect.signature(fn)
                names = step.inputs.keys() | step.children.keys()
                if not any(p.kind == P.VAR_KEYWORD for p in sig.parameters.values()):
                    names.intersection_update(sig.parameters)
                try:
                    sig.bind(**dict.fromkeys(names))
                except TypeError as exc:
                    raise TypeError(
                        f"{step.path}: incompatible loader override: {exc}"
                    ) from exc
                step = replace(
                    step,
                    function=fn,
                    inputs={k: v for k, v in step.inputs.items() if k in names},
                    children={k: v for k, v in step.children.items() if k in names},
                    defaults={
                        k: self.fields[v].default
                        for k, v in step.inputs.items()
                        if k in names and self.fields[v].default is not P.empty
                    },
                )
            needed.update(step.children.values())
            selected[step.path] = step
        plan = copy(self)
        plan.substitutions = selected
        plan.async_call = self.async_call or any(
            inspect.iscoroutinefunction(step.function) for step in selected.values()
        )
        return plan

    def _visit(self, fn, sig, path, prefix, aliases, ancestors):
        if fn in ancestors:
            raise ValueError(f"{path}: composition cycle through {fn.__name__}")
        if len(ancestors) >= 32 or len(self.steps) >= 512:
            raise ValueError(f"{path}: simplify the dependency tree")
        if hasattr(fn, "__signature__"):
            raise TypeError(f"{path}: use the declared Python signature")
        if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
            raise TypeError(f"{path}: use providers for resources and eager loaders")
        if not ancestors and hasattr(fn, "__wrapped__") and original(fn) is fn:
            raise TypeError(
                f"{path}: compose a plain function or a declared effects operation"
            )
        if ancestors and any(
            hasattr(fn, name)
            for name in (
                "__hug_checks__",
                "_hug_checks",
                "__hug_provider_inputs__",
                "__hug_provider__",
                "__hug_effect__",
                "__hug_effects__",
                "__hug_ensure__",
                "__wrapped__",
                "__hug_protected__",
                "_hug_guarded",
                "__hug_http_args__",
            )
        ):
            raise ValueError(
                f"{path}: move policy and result checks to the consuming operation"
            )
        self.async_call |= inspect.iscoroutinefunction(fn)
        links = getattr(fn, "__hug_inject__", {})
        inputs, children = {}, {}
        for name, p in sig.parameters.items():
            origin = f"{path}.{name}"
            if p.kind not in (P.POSITIONAL_OR_KEYWORD, P.KEYWORD_ONLY) or getattr(
                p.annotation, "directive", False
            ):
                raise TypeError(f"{origin}: use ordinary named parameters")
            if name in links:
                link = links[name]
                loader = link.loader
                nested = resolve(loader)[0]
                hint = nested.return_annotation
                if (
                    hint in (P.empty, Any)
                    or not isinstance(hint, type)
                    or (
                        p.annotation not in (Any, P.empty)
                        and (
                            not isinstance(p.annotation, type)
                            or not issubclass(hint, p.annotation)
                        )
                    )
                ):
                    raise TypeError(
                        f"{origin} <- {loader.__name__}: declare a compatible concrete return type"
                    )
                child = f"{origin} <- {loader.__name__}"
                children[name] = child
                self._visit(
                    loader,
                    nested,
                    child,
                    prefix + link.prefix,
                    link.aliases,
                    (*ancestors, fn),
                )
                continue
            private = name.startswith("_")
            public = name if private else prefix + aliases.get(name, name)
            if (
                not private
                and public != name
                and (_hide_default(name) or _hide_default(public))
            ):
                raise ValueError(f"{origin}: cannot rename sensitive inputs")
            if not private and (
                not public.isidentifier()
                or public.startswith("_")
                or public in getattr(self.function, "__hug_inject__", {})
            ):
                raise ValueError(
                    f"{origin}: choose a distinct public name for {public}"
                )
            field = p.replace(name=public, kind=P.KEYWORD_ONLY)
            if public in self.fields:
                if not private or self.fields[public] != field:
                    raise ValueError(
                        f"{public}: collision between {self.origins[public]} and {origin}. Use hug.bind with a prefix."
                    )
            else:
                self.fields[public] = field
                self.origins[public] = origin
                if ancestors and not private:
                    self.groups[public] = path.split(".", 1)[1].split(" <-")[0]
            inputs[name] = public
        if len(self.fields) > 512:
            raise ValueError(f"{path}: use at most 512 inputs")
        if any(k not in inputs or k.startswith("_") for k in aliases):
            raise ValueError(f"{path}: alias only public loader leaves")
        for _, names, field, _ in requirements(fn):
            if not inputs.keys() >= set(names):
                raise ValueError(
                    f"{path}.{field}: require public leaves before loading"
                )
        self.steps.append(Step(fn, path, inputs, children, sig.return_annotation))

    def local_inputs(self, args, kwargs, *, check_values=True):
        if any(k.startswith("_") for k in kwargs) or any(
            k.startswith("_") for k in self.fields
        ):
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
                child = self.steps[-1].children[name]
                if any(
                    requirements(step.function)
                    for step in self.steps
                    if step.path.startswith(child)
                ):
                    raise PermissionError(
                        "Move checks to the consumer before skipping a checked loader."
                    )
                value = named.pop(name)
                hint = self.raw.parameters[name].annotation
                if hint in (Any, P.empty):
                    raise TypeError(
                        f"{name}: annotate the object before supplying a shortcut"
                    )
                if check_values and not isinstance(value, hint):
                    raise TypeError(f"{name}: supply an existing {hint.__name__}")
                if any(self.groups.get(k) == name for k in named):
                    raise TypeError(f"{name}: choose the object or its loader inputs")
                supplied[name] = value
        if supplied:
            from ._postconditions import guarantees

            if any(
                self.groups.get(key) in supplied
                for _, names in guarantees(self.function)
                for key in names
            ):
                raise ValueError(
                    "The result check needs loader inputs. Supply them instead of the existing object."
                )
        sig = self.signature.replace(
            parameters=[
                p for k, p in self.fields.items() if self.groups.get(k) not in supplied
            ]
        )
        return sig, named, supplied

    def invoke(self, values, supplied=None, *, bridge=None):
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

                try:
                    evaluate(rules, read)
                except InputError as error:
                    step.correction(error)
        if self.substitutions is not None:
            steps = [
                self.substitutions[s.path]
                for s in steps
                if s.path in self.substitutions
            ]
        results = {root.children[k]: v for k, v in supplied.items()}
        scope = getattr(self.function, "__hug_effect_scope__", nullcontext)
        fn = original(self.function)

        def finish(value):
            return _eager(value) if scope is not nullcontext else value

        async def run():
            with scope():
                for step in steps:
                    try:
                        value = await _call_async(
                            step.function, step.arguments(values, results)
                        )
                    except InputError as error:
                        step.correction(error)
                    results[step.path] = step.accept(value)
                return finish(await _call_async(fn, root.arguments(values, results)))

        if self.async_call and bridge is None:
            return run()

        def call(function, arguments):
            if bridge is not None:
                from . import _native

                if _native.cancelled():
                    from concurrent.futures import CancelledError

                    raise CancelledError
            value = _checked_call(function, arguments)
            if inspect.iscoroutinefunction(function):
                return bridge(value)
            return value

        with scope():
            for step in steps:
                try:
                    results[step.path] = step.accept(
                        call(step.function, step.arguments(values, results))
                    )
                except InputError as error:
                    step.correction(error)
            return finish(call(fn, root.arguments(values, results)))


def _checked_call(function, arguments):
    # An earlier loader may have finished normally after its caller stopped.
    # Check at dispatch, including inside a queued executor thread.
    from .extensions import check_cancelled

    check_cancelled()
    return function(**arguments)


async def _call_async(function, arguments):
    """Keep blocking steps off the event loop without abandoning leased resources."""
    import asyncio

    task = asyncio.current_task()
    if task.cancelling():
        raise asyncio.CancelledError
    if inspect.iscoroutinefunction(function):
        return await _checked_call(function, arguments)
    from contextvars import copy_context

    from ._async import run_blocking

    # Keep managed effect restrictions across the callback thread boundary.
    return await run_blocking(copy_context().run, _checked_call, function, arguments)
