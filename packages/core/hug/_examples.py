"""Examples attached to an ordinary function. They never call it."""

from ._check import MAX_DIGITS, _required
from ._errors import InputError, _safe_message
from ._rules import _FUNCTION, names, raw
from ._sensitive import _hide_default

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TypeVar

    _F = TypeVar("_F", bound=Callable[..., object])


def _public(name):
    return (
        type(name) is str
        and name.isidentifier()
        and not name.startswith("_")
        and not _hide_default(name)
    )


def wire(value):
    """An example is shown in public, so keep it small and representable."""
    if value is None or type(value) is bool:
        return value
    if type(value) is int and abs(value) < 10**MAX_DIGITS:  # JSON cannot hold more.
        return value
    if type(value) is float and value - value == 0:
        return value
    if type(value) is str and len(value.encode()) <= 4096:
        return value
    if type(value) in (list, tuple) and len(value) <= 64:
        return [wire(part) for part in value]
    if hasattr(value, "_value_"):  # A member of an Enum.
        return wire(value._value_)
    if hasattr(value, "as_tuple") and value.is_finite():  # A Decimal.
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "__fspath__"):
        return str(value)
    raise ValueError("Use short text, numbers, choices, dates, paths or None.")


_ReadOnly = type(type.__dict__)  # types.MappingProxyType, without the import.


class Example:
    """One case. Decorate the function with it."""

    __slots__ = ("error", "expected", "field", "inputs", "kind", "message", "name")

    def __init__(self, inputs: "dict[str, object]") -> None:
        for name, value in inputs.items():
            if not _public(name):
                raise ValueError("Use public, nonsensitive inputs in hug.example.")
            wire(value)
        self.inputs = _ReadOnly(inputs)
        self.name = self.expected = self.error = self.field = self.message = None
        self.kind = "input"

    def _with(self, **changes):
        copy = Example(dict(self.inputs))
        for key in self.__slots__:
            setattr(copy, key, changes.get(key, getattr(self, key)))
        return copy

    def named(self, name: str) -> "Example":
        """Give this case a short public label."""
        if self.name is not None:
            raise ValueError("Give each example only one name.")
        if (
            type(name) is not str
            or not name.isprintable()
            or not 1 <= len(name.strip()) <= 80
        ):
            raise ValueError("Use a printable name of 1 to 80 characters.")
        return self._with(name=name.strip())

    def returns(self, value: object) -> "Example":
        """State the result this case should give."""
        if self.kind != "input":
            raise ValueError("Choose one expectation per example.")
        wire(value)
        return self._with(kind="returns", expected=value)

    def raises(
        self,
        error: "type[Exception]",
        *,
        field: "str | None" = None,
        message: "str | None" = None,
    ) -> "Example":
        """State the error this case should give."""
        if self.kind != "input":
            raise ValueError("Choose one expectation per example.")
        if not isinstance(error, type) or not issubclass(error, Exception):
            raise TypeError("Use an exception class such as ValueError.")
        if (field is not None or message is not None) and (
            error is not InputError
            or field is not None
            and not _public(field)
            or message is not None
            and not _safe_message(message)
        ):
            raise ValueError("Use a public field and message with hug.InputError.")
        return self._with(kind="raises", error=error, field=field, message=message)

    def __call__(self, function: "_F") -> "_F":
        target = raw(function)
        if type(target) is not _FUNCTION:
            raise TypeError("Apply hug.example to a Python function.")
        # The interface that runs the function decides whether it can.
        known = names(target)[target.__code__.co_posonlyargcount :]
        open_ended = target.__code__.co_flags & 0x08  # **options: Unpack[...]
        if not open_ended and (
            any(name not in known for name in self.inputs)
            or self.field is not None
            and self.field not in known
        ):
            raise ValueError("Use the function's own parameter names in hug.example.")
        if any(name not in self.inputs for name in _required(target)):
            raise ValueError("Give every required input by name in hug.example.")
        previous = target.__dict__.get("__hug_examples__", ())
        for other in previous:
            if self.name and other.name == self.name:
                raise ValueError("Give each example its own name.")
            if repr(other.describe()["inputs"]) == repr(self.describe()["inputs"]):
                raise ValueError("Declare each set of example inputs only once.")
        # Python applies the bottom decorator first. Keep the order on the page.
        target.__hug_examples__ = (self, *previous)
        return function

    def describe(self) -> "dict[str, object]":
        found: dict[str, object] = {
            "inputs": {n: wire(v) for n, v in sorted(self.inputs.items())}
        }
        if self.name:
            found["name"] = self.name
        if self.kind == "returns":
            found["returns"] = wire(self.expected)
        elif self.kind == "raises":
            found["raises"] = self.error.__name__
            if self.field:
                found["field"] = self.field
            if self.message:
                found["message"] = self.message
        return found


def example(**inputs: object) -> Example:
    """Show public sample inputs, and with .returns() or .raises() the outcome.

    Every interface shows them. Nothing runs them while the program is in use.
    """
    return Example(inputs)
