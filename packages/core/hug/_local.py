"""Call a function in Python with the checks every interface makes."""

from ._check import plain
from ._rules import _FUNCTION, names, raw

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TypeVar, overload

    _F = TypeVar("_F", bound=Callable[..., object])

    @overload
    def local(function: _F, /, *, text: bool = False) -> _F: ...
    @overload
    def local(
        function: None = None, /, *, text: bool = False
    ) -> Callable[[_F], _F]: ...


def local(function=None, /, *, text=False, **others):  # type: ignore[no-untyped-def]
    """Check inputs, rules and the result of an ordinary Python call.

    Use it as @hug.local or as hug.local(function). Bad input raises
    hug.InputError before the function runs. Values keep their type unless
    text=True, which reads text such as "10" the way a command does. The
    function without this decorator stays an ordinary function.
    """
    if others:
        raise TypeError(
            f"hug.local takes only text, not {', '.join(others)}. The call with "
            "Hug 2 settings is hug.managed, which hug-dev provides."
        )
    if function is None:
        return lambda function: local(function, text=text)
    if type(function) is not _FUNCTION:
        raise TypeError("Use an ordinary, synchronous Python function.")
    if raw(function) is not function:
        raise TypeError("Use hug.local once for each function.")
    plain(function)
    placed = names(function)[: function.__code__.co_argcount]
    source = "text" if text else "python"
    prepared = None

    def checked(*args, **kwargs):
        nonlocal prepared
        if len(checked.__dict__) != 2:  # A policy, or something harmless.
            plain(checked)
        if prepared is None:
            # On the first call, every decorator above this one has run too.
            from ._describe import prepare

            prepared = prepare(function)
        if args:
            if len(args) > len(placed):
                raise TypeError(f"Expected at most {len(placed)} values by position.")
            for name, value in zip(placed, args, strict=False):
                if name in kwargs:
                    raise TypeError(f"Give {name} only once.")
                kwargs[name] = value
        return prepared.call(kwargs, source, confirmed=True)  # A program calls.

    for name in ("__module__", "__name__", "__qualname__", "__doc__"):
        setattr(checked, name, getattr(function, name))
    checked.__wrapped__ = checked.__hug_local__ = function
    return checked
