"""Read the fields of a record without running any code of it."""

import inspect
import math
from types import MemberDescriptorType

from ._check import GuaranteeError


class ProjectionError(GuaranteeError, ValueError):
    """Safe result diagnostic containing a location but no response data."""


class _NonFinite(ProjectionError):
    """A numeric result cannot cross a JSON boundary."""


def _scalar(value, kind, path):
    if kind is int and not -(2**63) <= value < 2**63:
        raise ProjectionError(f"{path}: expected a signed 64-bit integer")
    if kind is float and not math.isfinite(value):
        raise _NonFinite(f"{path}: expected a finite number")
    if kind is str and not value.isascii():
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ProjectionError(f"{path}: expected valid Unicode text") from None
    return value


def _check_field(cls, name, value, path):
    """Reject Python accessors and slots remapped from another field."""
    if type(value) is MemberDescriptorType:
        if value.__name__ != name or not any(
            value.__objclass__ is base for base in cls.__mro__
        ):
            raise ProjectionError(f"{path}: aliased slot")
        return
    # Identity checks avoid running a custom metaclass equality operator.
    kind = type(value)
    if kind is str or kind is int or kind is bool or kind is float or value is None:
        return
    for base in kind.__mro__:
        namespace = vars(base)
        if (
            "__get__" in namespace
            or "__set__" in namespace
            or "__delete__" in namespace
        ):
            raise ProjectionError(
                f"{path}: use a plain dataclass field instead of a descriptor"
            )


def _plain_fields(cls, names):
    """Check before binding and before restoring snapshots through a class."""
    namespaces = [vars(base) for base in cls.__mro__]
    for name in names:
        for namespace in namespaces:
            if name in namespace:
                _check_field(
                    cls,
                    name,
                    namespace[name],
                    "record" if name.startswith("_") else f"record.{name}",
                )
                break


def _read(record, name, path):
    # Never run a getter, including one introduced by a subclass. A real
    # __slots__ field has a native member descriptor instead of a dict entry.
    try:
        raw = inspect.getattr_static(record, name)
        _check_field(type(record), name, raw, path)
        if type(raw) is MemberDescriptorType:
            return raw.__get__(record)
        return raw
    except AttributeError:
        raise ProjectionError(f"{path}: missing declared field") from None
