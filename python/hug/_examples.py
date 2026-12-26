"""Examples attached to ordinary functions. Only hug test runs assertions."""

import inspect
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Literal, TypeVar

from ._signatures import _hide_default, shape

_F = TypeVar("_F", bound=Callable)
_Scalar = str | int | float | bool | None


def _literal(value):
    if value is None or type(value) is bool:
        return
    if type(value) is int and -(1 << 63) <= value < (1 << 63):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is str:
        try:
            if len(value.encode("utf-8")) <= 4096:
                return
        except UnicodeEncodeError:
            pass
    raise ValueError(
        "Use UTF-8 text up to 4096 bytes, signed 64-bit integers, finite floats, "
        "booleans or None in hug.example."
    )


@dataclass(frozen=True, slots=True)
class Example:
    inputs: Mapping[str, _Scalar] = field(repr=False)
    name: str | None = None
    kind: Literal["input", "returns", "raises"] = "input"
    expected: _Scalar | type[Exception] = field(default=None, repr=False)

    def named(self, name: str) -> "Example":
        """Give this case a short public label for test reports."""
        if self.name is not None:
            raise ValueError("Give each example only one name.")
        if (
            type(name) is not str
            or not name.isprintable()
            or not 1 <= len(name.strip()) <= 80
        ):
            raise ValueError("Give the example a printable name of 1 to 80 characters.")
        return replace(self, name=name.strip())

    def returns(self, value: _Scalar) -> "Example":
        """Run the example during hug test and compare its scalar result."""
        if self.kind != "input":
            raise ValueError("Choose one expectation per example.")
        _literal(value)
        return replace(self, kind="returns", expected=value)

    def raises(self, error: type[Exception]) -> "Example":
        """Expect an exception of this type or a subclass during hug test."""
        if self.kind != "input":
            raise ValueError("Choose one expectation per example.")
        if not isinstance(error, type) or not issubclass(error, Exception):
            raise TypeError("Give raises an exception class such as ValueError.")
        return replace(self, kind="raises", expected=error)

    def __call__(self, function: _F) -> _F:
        if not inspect.isfunction(function):
            raise TypeError("Apply hug.example to a Python function.")
        signature = shape(function)
        if any(
            key.startswith("_") or _hide_default(key) for key in signature.parameters
        ):
            raise ValueError(
                "Use hug.example on functions with only public, nonsensitive inputs."
            )
        if any(
            key not in signature.parameters
            or signature.parameters[key].kind == inspect.Parameter.VAR_KEYWORD
            for key in self.inputs
        ):
            raise ValueError("Use declared parameter names in hug.example.")
        try:
            signature.bind(**self.inputs)
        except TypeError:
            raise ValueError(
                "Provide every required argument by name in hug.example."
            ) from None
        previous = examples(function)
        for other in previous:
            if self.name and other.name == self.name:
                raise ValueError("Give each example a distinct name.")
            if self.inputs == other.inputs and all(
                type(v) is type(other.inputs[k]) for k, v in self.inputs.items()
            ):
                raise ValueError("Declare each set of example inputs only once.")
        # Python applies the bottom decorator first.
        function.__hug_examples__ = (self, *previous)
        return function


def example(**inputs: _Scalar) -> Example:
    """Describe public sample inputs without calling or wrapping the function.

    Add .named("International") for a public label. Only .returns(value)
    and .raises(ValueError) authorize a call during hug test.
    """
    for key, value in inputs.items():
        if (
            type(key) is not str
            or not key.isidentifier()
            or key.startswith("_")
            or _hide_default(key)
        ):
            raise ValueError("Use public, nonsensitive parameter names in hug.example.")
        _literal(value)
    return Example(MappingProxyType(inputs))


def examples(function) -> tuple[Example, ...]:
    """Return authored cases in source order."""
    return vars(function).get("__hug_examples__", ())


def run_examples(function) -> tuple[tuple[str, bool], ...]:
    """Execute trusted assertions in the test worker. Report no case data."""
    import os
    from contextlib import redirect_stderr, redirect_stdout

    from ._async import AsyncBridge
    from ._fixtures import _equal, _scalar

    reports = []
    with (
        open(os.devnull, "w", encoding="utf-8") as sink,
        redirect_stdout(sink),
        redirect_stderr(sink),
        AsyncBridge() as await_result,
    ):
        for index, case in enumerate(examples(function), 1):
            if case.kind == "input":
                continue
            try:
                value = await_result(function(**case.inputs))
            except KeyboardInterrupt:
                raise
            except BaseException as error:  # noqa: BLE001 - hide failures including SystemExit in the test worker
                passed = case.kind == "raises" and isinstance(error, case.expected)
            else:
                passed = (
                    case.kind == "returns"
                    and _scalar(value)
                    and _equal(value, case.expected)
                )
            reports.append((case.name or f"Example {index}", passed))
    return tuple(reports)
