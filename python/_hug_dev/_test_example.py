"""Trusted worker for one source-reviewed scalar assertion."""

import builtins
import inspect
import json
import math
import os
import sys
import typing

from ._async import AsyncBridge
from ._example_runs import matches_correction, matches_result, typed_inputs
from ._fixtures import _assertion_args
from ._signatures import shape


def run(path, name, load, select):
    # Reserve the pipe before importing the application. The CLI connects
    # stderr to the null device. Redirect at the descriptor level so native
    # output and interpreter shutdown cannot become assertion receipts.
    with os.fdopen(os.dup(1), "wb") as receipt:
        os.dup2(2, 1)
        fields, inputs, expected, *options = json.load(sys.stdin.buffer)
        metadata = options.pop(0) if options and isinstance(options[0], dict) else {}
        disclose = options == ["show-result"]
        observed = {"kind": "withheld"}
        module = load(path)
        # The standalone selector refuses registrations, including dynamic ones.
        function, _ = select(module, "serve", name)[0]
        if not inspect.isfunction(function) or function.__qualname__ != name:
            return 2
        if isinstance(fields, dict):
            from ._worker import selected_signature

            choices = fields["choices"]
            review = fields["line"], [f[0] for f in fields["fields"]], choices
            signature = selected_signature(function, path, name, review)
            for key, values in choices.items():
                annotation = signature.parameters[key].annotation
                if (
                    typing.get_origin(annotation) is not typing.Literal
                    or list(typing.get_args(annotation)) != values
                    or inputs[key] not in values
                ):
                    return 2
            fields = fields["fields"]
        else:
            signature = shape(function)
        typed_inputs(function, inputs, metadata.get("typed"))
        positional = _assertion_args(signature, fields, inputs)

        kind = expected["kind"]
        value = expected["value"]
        detail = metadata.get("correction")
        if detail is not None:
            from hug._errors import InputError as error_type
        elif kind == "raises":
            error_type = vars(module).get(value, vars(builtins).get(value))
            if not isinstance(error_type, type) or not issubclass(
                error_type, Exception
            ):
                return 2
        elif kind != "returns":
            return 2

        with AsyncBridge() as await_result:
            try:
                result = await_result(function(*positional, **inputs))
            except Exception as exc:  # noqa: BLE001 - compare declared exception classes only
                passed = kind == "raises" and isinstance(exc, error_type)
                if detail is not None:
                    passed = matches_correction(exc, detail, signature.parameters)
                if disclose:
                    for cls in (
                        ValueError,
                        TypeError,
                        KeyError,
                        IndexError,
                        ZeroDivisionError,
                        OverflowError,
                        RuntimeError,
                        AssertionError,
                        LookupError,
                        ArithmeticError,
                        NotImplementedError,
                    ):
                        if type(exc) is cls:
                            observed = {"kind": "raises", "value": cls.__name__}
                            break
            else:
                passed = kind == "returns" and matches_result(
                    function, result, value, metadata.get("typed_return")
                )
                if disclose and (
                    result is None
                    or type(result) is bool
                    or (type(result) is int and -(1 << 63) <= result < 1 << 63)
                    or (type(result) is float and math.isfinite(result))
                    or (type(result) is str and passed)
                ):
                    observed = {"kind": "returns", "value": result}
        if disclose:
            receipt.write(
                json.dumps(
                    [passed, observed], ensure_ascii=False, allow_nan=False
                ).encode("utf-8")
            )
        else:
            receipt.write(b"PASS" if passed else b"FAIL")
    return 0
