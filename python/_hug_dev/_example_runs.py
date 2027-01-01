"""Examples attached to ordinary functions. Only hug test runs assertions."""

import math
from datetime import date
from decimal import Decimal

from hug._errors import public_correction
from hug._examples import Example

from ._enums import Choices
from ._signatures import shape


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


def examples(function) -> tuple[Example, ...]:
    """Return authored cases in source order."""
    return vars(function).get("__hug_examples__", ())


def run_examples(function) -> tuple[tuple[str, bool], ...]:
    """Execute trusted assertions in the test worker. Report no case data."""
    import os
    from contextlib import redirect_stderr, redirect_stdout

    from ._async import AsyncBridge
    from ._fixtures import _equal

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
                passed = case.kind == "raises" and isinstance(error, case.error)
                if passed and (case.field is not None or case.message is not None):
                    passed = matches_correction(
                        error,
                        {"field": case.field, "message": case.message},
                        shape(function).parameters,
                    )
            else:
                passed = case.kind == "returns" and _equal(value, case.expected)
                if passed and type(case.expected) is Decimal:
                    passed = str(value) == str(case.expected)
            reports.append((case.name or f"Example {index}", passed))
    return tuple(reports)
