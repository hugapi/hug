"""Shared JSON boundary. Always decode integers with Python precision."""

import json

from . import Busy, InputError
from ._errors import public_correction

LIMIT = 1024 * 1024


def _unique(items):
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("Duplicate field")
    return fields


def _invalid(value):
    raise ValueError("Invalid constant")


def decode(data):
    return json.loads(
        data.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid
    )


def encoder(fast=False):
    def portable(value):
        return json.dumps(value, allow_nan=False, separators=(",", ":")).encode()

    if not fast:
        return portable
    try:
        import orjson
    except ImportError:
        return portable
    version = tuple(map(int, orjson.__version__.split(".")[:2]))
    if (
        not (3, 10) <= version < (4, 0)
        or orjson.dumps([True, 2**53 + 1]) != b"[true,9007199254740993]"
    ):
        raise RuntimeError(
            "Incompatible JSON accelerator. Install orjson>=3.10,<4 or disable fast."
        )

    def accelerated(value):
        try:
            return orjson.dumps(value)
        except TypeError:
            # Outside the native integer range, encode the same result without replay.
            return portable(value)

    return accelerated


def execute(binding, values, authorize):
    try:
        if authorize() is not True:
            return 403, "Access denied."
    except Exception:  # noqa: BLE001 - never expose private handler details
        return 403, "Access denied."
    try:
        return 200, binding.call(values)
    except InputError as exc:
        correction = public_correction(exc)
        if correction and correction[0] in binding.types:
            return 422, ": ".join(correction)
        return 422, "Invalid input."
    except Busy:
        return 503, "Busy."
    except Exception:  # noqa: BLE001 - never expose private handler details
        return 500, "Outcome unknown. Check before retrying."
