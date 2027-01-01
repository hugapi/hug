"""Examples attached to ordinary functions. Only hug test runs assertions."""

import inspect
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import Literal, TypeVar

from hug._errors import InputError, _safe_message, public_correction

from ._enums import Choices
from ._signatures import _hide_default, shape

_F = TypeVar("_F", bound=Callable)
_Scalar = str | int | float | bool | None | Decimal | date | Enum


def typed_inputs(function, inputs, kinds):
    """Restore only statically reviewed members and standard library literals."""
    if not kinds:
        return
    from typing import get_args

    from ._signatures import signature

    parameters = signature(function).parameters
    for key, kind in kinds.items():
        hint = parameters[key].annotation
        args = get_args(hint)
        if len(args) == 2 and type(None) in args:
            hint = next(arg for arg in args if arg is not type(None))
        if kind == "enum":
            inputs[key] = Choices(hint, key).decode(inputs[key])
        elif kind == "decimal" and hint is Decimal:
            inputs[key] = Decimal(inputs[key])
        elif kind == "date" and hint is date:
            inputs[key] = date.fromisoformat(inputs[key])
        else:
            raise ValueError("The reviewed example type changed.")


def matches_result(function, value, expected, kind):
    from ._fixtures import _equal, _scalar

    if kind == "enum":
        from ._signatures import signature

        return value is Choices(signature(function).return_annotation, "result").decode(
            expected
        )
    if kind == "decimal":
        return (
            type(value) is Decimal
            and value.is_finite()
            and str(value) == str(Decimal(expected))
        )
    if kind == "date":
        return type(value) is date and value.isoformat() == expected
    return _scalar(value) and _equal(value, expected)


def matches_correction(error, detail, fields):
    public = public_correction(error)
    if not public:
        return False
    field, message = public
    return (
        field in fields
        and detail.get("field") in (None, field)
        and detail.get("message") in (None, message)
    )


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

    error_field: str | None = None
    error_message: str | None = field(default=None, repr=False)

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
        wire_value(value)
        return replace(self, kind="returns", expected=value)

    def raises(
        self,
        error: type[Exception],
        *,
        field: str | None = None,
        message: str | None = None,
    ) -> "Example":
        """Expect an exception of this type or a subclass during hug test."""
        if self.kind != "input":
            raise ValueError("Choose one expectation per example.")
        if not isinstance(error, type) or not issubclass(error, Exception):
            raise TypeError("Give raises an exception class such as ValueError.")
        if field is not None or message is not None:
            if error is not InputError or (
                message is not None and not _safe_message(message)
            ):
                raise ValueError(
                    "Use a public field and printable message for hug.InputError."
                )
            if field is not None and (
                type(field) is not str
                or not field.isidentifier()
                or field.startswith("_")
                or _hide_default(field)
            ):
                raise ValueError("Choose a public field.")
        return replace(
            self,
            kind="raises",
            expected=error,
            error_field=field,
            error_message=message,
        )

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
        if (
            self.error_field is not None
            and self.error_field not in signature.parameters
        ):
            raise ValueError("Choose a declared error field.")
        previous = examples(function)
        for other in previous:
            if self.name and other.name == self.name:
                raise ValueError("Give each example a distinct name.")
            if self.inputs.keys() == other.inputs.keys() and all(
                type(v) is type(other.inputs[k])
                and wire_value(v) == wire_value(other.inputs[k])
                for k, v in self.inputs.items()
            ):
                raise ValueError("Declare each set of example inputs only once.")
        # Python applies the bottom decorator first.
        vars(function)["__hug_examples__"] = (self, *previous)
        return function


def wire_value(value):
    if isinstance(value, Enum):
        value = Choices(type(value), "example").encode(value)
    elif type(value) is Decimal and value.is_finite():
        value = str(value)
    elif type(value) is date:
        value = value.isoformat()
    _literal(value)
    return value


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
        wire_value(value)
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
                passed = (
                    case.kind == "raises"
                    and isinstance(case.expected, type)
                    and isinstance(error, case.expected)
                )
                if passed and (
                    case.error_field is not None or case.error_message is not None
                ):
                    passed = matches_correction(
                        error,
                        {"field": case.error_field, "message": case.error_message},
                        shape(function).parameters,
                    )
            else:
                passed = (
                    case.kind == "returns"
                    and (
                        _scalar(value)
                        or type(value) in (Decimal, date)
                        or isinstance(value, Enum)
                    )
                    and _equal(value, case.expected)
                )
                if passed and type(case.expected) is Decimal:
                    passed = str(value) == str(case.expected)
            reports.append((case.name or f"Example {index}", passed))
    return tuple(reports)
