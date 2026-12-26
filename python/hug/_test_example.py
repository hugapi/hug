"""Trusted worker for one source-reviewed scalar assertion."""

import builtins
import inspect
import json
import os
import sys

from ._async import AsyncBridge
from ._fixtures import _equal, _scalar
from ._signatures import shape


def run(path, name, load, select):
    # Reserve the pipe before importing the application. The CLI connects
    # stderr to the null device. Redirect at the descriptor level so native
    # output and interpreter shutdown cannot become assertion receipts.
    with os.fdopen(os.dup(1), "wb") as receipt:
        os.dup2(2, 1)
        fields, inputs, expected = json.load(sys.stdin.buffer)
        module = load(path)
        # The standalone selector refuses registrations, including dynamic ones.
        function, _ = select(module, "serve", name)[0]
        if not inspect.isfunction(function) or function.__qualname__ != name:
            return 2
        signature = shape(function)
        current = [
            [p.name, p.kind.name.lower(), p.default is p.empty]
            for p in signature.parameters.values()
        ]
        if current != fields:
            return 2
        # A literal doctest can supply parameters before /. Restore only
        # the supplied prefix, in signature order. Leave defaults to Python.
        positional = []
        for param in signature.parameters.values():
            if param.kind != param.POSITIONAL_ONLY or param.name not in inputs:
                break
            positional.append(inputs.pop(param.name))
        signature.bind(*positional, **inputs)

        kind = expected["kind"]
        value = expected["value"]
        if kind == "raises":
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
            else:
                passed = kind == "returns" and _scalar(result) and _equal(result, value)
        receipt.write(b"PASS" if passed else b"FAIL")
    return 0
