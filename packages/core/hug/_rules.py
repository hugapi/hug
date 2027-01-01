"""What an input or a result has to satisfy, written beside the function.

An application imports this when it starts, so it uses no typing, inspect, re
or dataclasses. Those cost more time than a small command takes to run.
"""

from ._sensitive import _hide_default

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Literal, TypeVar

    _F = TypeVar("_F", bound=Callable[..., object])

_FUNCTION = type(_hide_default)
# Coroutines, generators and asynchronous generators, as inspect defines them.
_DEFERRED = 0x80 | 0x100 | 0x20 | 0x200


class Mark:
    """An inert marker for Annotated. Equal marks say the same thing."""

    __slots__ = ()

    def __repr__(self):
        given = ((name, getattr(self, name)) for name in self.__slots__)
        text = ", ".join(
            f"{name}={value!r}" for name, value in given if value is not None
        )
        return f"hug.{type(self).__name__}({text})"

    def __eq__(self, other):
        return type(self) is type(other) and repr(self) == repr(other)

    def __hash__(self):
        return hash(repr(self))


class Range(Mark):
    """Bounds on a number. Use ge/le for inclusive and gt/lt for exclusive."""

    __slots__ = ("ge", "gt", "le", "lt")

    def __init__(
        self,
        *,
        ge: "int | float | None" = None,
        gt: "int | float | None" = None,
        le: "int | float | None" = None,
        lt: "int | float | None" = None,
    ) -> None:
        self.ge, self.gt, self.le, self.lt = ge, gt, le, lt


class Length(Mark):
    """Inclusive bounds in Unicode code points. Spaces count."""

    __slots__ = ("max", "min")

    def __init__(self, *, min: "int | None" = None, max: "int | None" = None) -> None:
        self.min, self.max = min, max


class Duration(Mark):
    """Nonnegative count in the stated unit, passed to Python unchanged."""

    __slots__ = ("unit",)

    def __init__(self, unit: str) -> None:
        if type(unit) is not str or unit not in ("seconds", "minutes"):
            raise ValueError("Choose seconds or minutes for a duration.")
        self.unit = unit


class Email(Mark):
    """Check email syntax. No mailbox or DNS lookup."""

    __slots__ = ()


class NonEmpty(Mark):
    """Reject blank text without trimming valid input."""

    __slots__ = ()


def raw(function):
    """The function itself, where hug.local has wrapped it."""
    inner = getattr(function, "__hug_local__", None)
    if inner is None:
        return function
    if getattr(function, "__wrapped__", None) is not inner:
        # functools.wraps copied the name. Going on would skip that decorator.
        raise TypeError(
            "Hug calls the function that hug.local holds and would skip the "
            "decorator above it. Remove that decorator, or use hug.require."
        )
    return inner


def names(function):
    """Every named parameter, without the cost of inspect.signature."""
    code = function.__code__
    return code.co_varnames[: code.co_argcount + code.co_kwonlyargcount]


def _predicate(predicate, where):
    code = getattr(predicate, "__code__", None)
    if type(predicate) is not _FUNCTION or code.co_flags & _DEFERRED:
        raise TypeError(f"Use a synchronous Python function for {where}.")
    given = names(predicate)
    if (
        code.co_posonlyargcount
        or code.co_flags & 0x0C  # *args or **kwargs
        or any(name.startswith("_") or _hide_default(name) for name in given)
    ):
        raise ValueError(f"Use named, public, nonsensitive inputs in {where}.")
    return given


def _correction(message):
    if (
        type(message) is not str
        or not message.strip()
        or not message.isprintable()
        or len(message) > 512
    ):
        raise ValueError("Use a short, printable correction that is safe to show.")


def _declare(kind, rule):
    def decorate(function):
        target = raw(function)
        if kind != "ensure" and isinstance(target, type):
            _record(target, rule[1])
        elif type(target) is not _FUNCTION:
            above = "" if kind == "ensure" else " or above @dataclass"
            raise TypeError(f"Apply hug.{kind} to a Python function{above}.")
        key = "__hug_ensure__" if kind == "ensure" else "__hug_require__"
        # Python applies the bottom decorator first. Keep the order on the page.
        setattr(target, key, (rule, *target.__dict__.get(key, ())))
        return function

    return decorate


def _record(target, given):
    """A rule on a record compares the fields its constructor takes."""
    from dataclasses import fields, is_dataclass

    if not is_dataclass(target):
        raise TypeError("Put the rule above @dataclass.")
    if not {field.name for field in fields(target) if field.init}.issuperset(given):
        raise ValueError("Use public constructor fields in a rule on a record.")


def require(
    predicate: "Callable[..., bool]", *, field: str, message: str
) -> "Callable[[_F], _F]":
    """Check public inputs before the function runs.

    The predicate takes the inputs it needs by name and returns a bool. False
    rejects the named field with the message. Keep effects out of it. Calling
    the function directly in Python stays unchanged. Above @dataclass, the rule
    applies wherever an interface or hug.store reads that record.
    """
    given = _predicate(predicate, "hug.require")
    if field not in given:
        raise ValueError("Choose a field that the predicate takes.")
    _correction(message)
    return _declare("require", (predicate, given, field, message))


def ensure(predicate: "Callable[..., bool]") -> "Callable[[_F], _F]":
    """Check the result, and any inputs by name, before anyone sees it.

    The predicate takes result and returns a bool. It gets a copy. Failure
    withholds the result but cannot undo what the function already did.
    """
    given = _predicate(predicate, "hug.ensure")
    if "result" not in given:
        raise ValueError("Name result and any public inputs in hug.ensure.")
    return _declare("ensure", (predicate, tuple(n for n in given if n != "result")))


def action(
    kind: "Literal['read', 'change', 'delete']", *, confirm: str = ""
) -> "Callable[[_F], _F]":
    """Say once what a call does: it only reads, or it changes or deletes something.

    Every interface tells its callers, and none of them guesses it. With confirm a
    person has to agree to that text before the function runs. Calling the function
    in Python asks nobody.
    """
    if kind not in ("read", "change", "delete"):
        raise ValueError("Use 'read', 'change' or 'delete'.")
    if confirm != "":
        _correction(confirm)
        if kind == "read":
            raise ValueError("Reading needs no confirmation.")

    def decorate(function):
        target = raw(function)
        if type(target) is not _FUNCTION:
            raise TypeError("Apply hug.action to a Python function.")
        if "__hug_action__" in target.__dict__:
            raise ValueError("Say once what the function does.")
        target.__hug_action__ = kind, confirm
        return function

    return decorate


class Dependency:
    """A ready-made rule between two inputs, which a description can explain."""

    __slots__ = ("equals", "kind", "source", "target")

    def __init__(self, kind, source, target, equals=None):
        self.kind, self.source, self.target = kind, source, target
        self.equals = equals

    def text(self):
        """Say it in full, so a caller can follow it before breaking it."""
        if self.kind == "requires_positive":
            return f"{self.target} needs {self.source} above 0."
        if self.kind == "not_before":
            return f"{self.target} must not be before {self.source}."
        state = "true" if self.equals is None else repr(self.equals)
        return f"{self.target} is required when {self.source} is {state}."

    def __call__(self, **inputs):
        source, value = inputs[self.source], inputs[self.target]
        if self.kind == "requires_positive":
            if type(value) is not bool or type(source) is not int:
                raise TypeError("Expected a switch and an integer.")
            return not value or source > 0
        if self.kind == "not_before":
            if value is None:
                return True
            if hasattr(source, "utcoffset"):
                if (source.utcoffset() is None) != (value.utcoffset() is None):
                    return False
                if hasattr(source, "date") and source.utcoffset() is not None:
                    from datetime import UTC

                    # Python ignores fold when both use the same time zone, so
                    # a pair around a repeated hour needs one fixed zone.
                    source = source.astimezone(UTC)
                    value = value.astimezone(UTC)
            return value >= source
        # A choice may be a member of an Enum, which an application can change.
        source = getattr(source, "_value_", source)
        active = source is True if self.equals is None else source == self.equals
        if not active or type(value) is not str:
            return not active or value is not None
        from ._check import _SPACE  # Blank means the same as for NonEmpty.

        return bool(value.strip(_SPACE))


def _dependency(kind, source, field, message, equals=None):
    if source == field or any(
        type(name) is not str
        or not name.isidentifier()
        or name.startswith("_")
        or _hide_default(name)
        for name in (source, field)
    ):
        raise ValueError("Choose two different public inputs.")
    _correction(message)
    rule = Dependency(kind, source, field, equals)
    return _declare(kind, (rule, (source, field), field, message))


def required_if(
    source: str, *, field: str, message: str, equals: "str | None" = None
) -> "Callable[[_F], _F]":
    """Require a value when a switch is on, or when a choice matches equals.

    A missing value or blank text fails. Zero and False are valid values.
    """
    if equals is not None and (
        type(equals) is not str
        or not equals
        or not equals.isprintable()
        or len(equals) > 128
    ):
        raise ValueError("Use a short, printable choice for equals.")
    return _dependency("required_if", source, field, message, equals)


def not_before(source: str, *, field: str, message: str) -> "Callable[[_F], _F]":
    """Reject an earlier end date, time or datetime. A nullable end may be open."""
    return _dependency("not_before", source, field, message)


def requires_positive(source: str, *, field: str, message: str) -> "Callable[[_F], _F]":
    """Allow a switch to be on only with a positive number in another input."""
    return _dependency("requires_positive", source, field, message)
