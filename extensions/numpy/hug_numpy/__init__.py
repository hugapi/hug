"""Explicit NumPy output formats for one Hug group or handler."""

import json
import math

import hug

_Scalar = bool | int | float | str
_Array = _Scalar | list[_Scalar] | list[list[_Scalar]] | list[list[list[_Scalar]]]
_MAX_BYTES = 1 << 20


def _integer(value) -> int:
    number = int(value)
    if abs(number) >= 2**53:
        raise ValueError("Use decimal text for integers outside the safe JSON range.")
    return number


def _real(value) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Expected a finite measurement.")
    return number


def _boolean(value) -> bool:
    return bool(value)


def _string(value) -> str:
    if value.nbytes > _MAX_BYTES:
        raise ValueError("Expected at most 1 MiB of text.")
    text = str(value)
    text.encode("utf-8")
    return text


def _array(value) -> _Array:
    dtype = value.dtype
    # A structured dtype can report its numeric base kind.
    if dtype.fields is not None:
        raise TypeError("Select public fields before returning structured arrays.")
    if dtype.kind not in "biufU" or (dtype.kind == "f" and dtype.itemsize > 8):
        raise TypeError("Use booleans, integers, floats up to 64 bits or Unicode.")
    if value.ndim > 3 or value.nbytes > _MAX_BYTES:
        raise ValueError("Expected at most three dimensions and 1 MiB.")
    # size alone misses shapes such as (a million, 0).
    width = 1
    for length in value.shape:
        width *= length
        if width > 10_000:
            raise ValueError("Expected at most 10,000 entries per level.")
    # Validate and publish the same snapshot even for shared, mutable arrays.
    value = value.copy()
    check = {"i": _integer, "u": _integer, "f": _real, "U": _string}.get(dtype.kind)
    if check:
        for item in value.flat:
            check(item)
    return value.tolist()


def _label(value) -> str:
    data = _array(value)
    shape = "×".join(map(str, value.shape)) or "scalar"
    return f"{shape} {value.dtype} {json.dumps(data)}"


def _register(register):
    try:
        import numpy as np
    except ModuleNotFoundError as error:
        if error.name != "numpy":
            raise
        raise ImportError("Install hug-numpy with its NumPy dependency.") from error

    integers = dict.fromkeys(
        (
            np.int8,
            np.int16,
            np.int32,
            np.int64,
            np.longlong,
            np.uint8,
            np.uint16,
            np.uint32,
            np.uint64,
            np.ulonglong,
        )
    )
    register(np.ndarray, to="structured", opaque=True)(_array)
    register(np.ndarray, to="text", opaque=True)(_label)
    register(*integers, to="structured", opaque=True)(_integer)
    register(np.float16, np.float32, np.float64, to="structured", opaque=True)(_real)
    register(np.bool_, to="structured", opaque=True)(_boolean)
    register(np.str_, to="structured", opaque=True)(_string)


def install(group: hug.Group) -> None:
    """Install before mounting routes or commands."""
    _register(group.format)


def numpy_output():
    """Apply to one handler, including standalone MCP tools and forms."""

    def decorate(function):
        def register(*types, **options):
            return hug.override(function, *types, **options)

        _register(register)
        return function

    return decorate
