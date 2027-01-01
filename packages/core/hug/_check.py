"""Check inputs, call the function, check the result. Every interface uses this.

It works from a description, which is plain data. A live function and a plan
saved at build time therefore go through the same checks. Nothing here imports
typing, inspect or re, because a saved command starts through this module.
"""

from sys import modules

from ._errors import InputError, NotConfirmed
from ._rules import _DEFERRED, _FUNCTION, Dependency, names, raw

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import Any, Literal

    _Source = Literal["python", "json", "text"]

MAX_DIGITS = 4300  # CPython refuses to read a longer decimal integer by default.
_DIGITS = frozenset("0123456789")
# What Rust calls whitespace. str.strip() alone also drops four control codes.
_SPACE = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2028\u2029\u202f\u205f\u3000" + "".join(
    map(chr, range(0x2000, 0x200B))
)
_LOCAL = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.!#$%&'*+/=?^_`{|}~-"
)
_HOST = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")
_TRUE = ("true", "yes", "on", "1", "t", "y")
_FALSE = ("false", "no", "off", "0", "f", "n")
EXPECTED = {
    "bool": "true or false",
    "int": "a whole number",
    "float": "a number",
    "str": "text",
    "path": "a path",
    "date": "a date such as 2027-01-31",
    "time": "a time such as 09:30",
    "datetime": "a date and time such as 2027-01-31T09:30",
}
_INF = float("inf")
_KNOWN = frozenset(
    (
        "__hug_action__",
        "__hug_require__",
        "__hug_ensure__",
        "__hug_examples__",
        "__hug_formats__",
        "__hug_local__",
    )
)


class RuleError(RuntimeError):
    """A rule could not be evaluated. The function did not run."""


class GuaranteeError(RuntimeError):
    """The function ran and broke its promise about the result."""


def evaluate(rules, read, prefix=""):
    """Check every hug.require. Only False may show a rule's own message."""
    for rule, given, field, message in rules:
        try:
            accepted = rule(**{name: read(name) for name in given})
        except Exception:  # noqa: BLE001 - its details may be private
            raise RuleError("A rule could not be checked.") from None
        if type(accepted) is not bool:
            raise RuleError("A rule must return a bool.")
        if not accepted:
            raise InputError(prefix + field, message)


def guarantee(rules, result, read):
    """Check every hug.ensure. Each rule gets its own copy of the result."""
    for rule, given in rules:
        try:
            accepted = rule(
                result=_copy(result), **{name: read(name) for name in given}
            )
        except Exception:  # noqa: BLE001 - never mistake this for a refusal
            accepted = None
        if accepted is not True:
            reason = "failed" if accepted is False else "could not be checked"
            raise GuaranteeError(
                f"Output guarantee {reason} after the function returned. "
                "Result withheld. Check for saved changes before trying again."
            ) from None


def plain(function, *, stream=False):
    """Refuse what these checks cannot hold, instead of leaving it out."""
    given, function = function, raw(function)
    if (
        type(function) is not _FUNCTION
        or not stream
        and function.__code__.co_flags & _DEFERRED
        or "__wrapped__" in function.__dict__
        or "__signature__" in function.__dict__
    ):
        raise TypeError("Use an ordinary, synchronous Python function.")
    # A policy can stand on hug.local's wrapper as well as on the function.
    for key in (*function.__dict__, *given.__dict__):
        if key.startswith("__hug_") and key not in _KNOWN:
            raise TypeError(
                "This function declares a policy that the core cannot enforce. "
                "Run it with the interface that owns the policy."
            )
    return function


def _supplier(function):
    if (
        type(function) is not _FUNCTION
        or function.__code__.co_flags & (_DEFERRED | 0x0C)
        or "__signature__" in vars(function)
        or names(function)
        or "__wrapped__" in vars(function)
        or any(
            k.startswith("__hug_") and k != "__hug_provider__" for k in vars(function)
        )
        or getattr(function, "__hug_provider__", ("invocation", {}))
        != ("invocation", {})
    ):
        raise TypeError("Use a synchronous invocation provider without arguments.")
    return function


def permit(checks):
    """Raise PermissionError unless each check returns True."""
    for check in checks:
        problem = ""
        try:
            allowed = check()
        except PermissionError:
            allowed = False
        except Exception:  # noqa: BLE001 - its details may be private
            allowed, problem = False, " A check failed."
        if type(allowed) is not bool:
            allowed, problem = False, " A check did not return True or False."
        if not allowed:
            raise PermissionError(f"Permission denied.{problem}") from None


def _integer(text):
    digits = text[1:] if text[:1] in ("+", "-") else text
    if not digits or len(digits) > MAX_DIGITS or not _DIGITS.issuperset(digits):
        raise ValueError("Use whole digits for an integer.")
    return int(text)


def _number(text):
    # float() also reads 1_0, other alphabets and surrounding space.
    if not text.isascii() or "_" in text or text != text.strip():
        raise ValueError("Use an ordinary decimal number.")
    value = float(text)
    # Infinity has a name. A number that is too large for a float is not infinity.
    named = text.lstrip("+-").lower() in ("inf", "infinity")
    if value - value != 0 and not named:
        raise ValueError("Use a number that a float can hold.")
    return value


def _digits(text, *widths):
    return len(text) in widths and _DIGITS.issuperset(text)


def _clock(text, decimals=3):
    """HH:MM, with optional seconds and a few decimals."""
    hour, _, rest = text.partition(":")
    minute, seconds, rest = rest.partition(":")
    second, dot, part = rest.partition(".")
    return (
        _digits(hour, 2)
        and hour < "24"  # Python 3.14 reads 24:00 as the start of a day.
        and _digits(minute, 2)
        and (not seconds or _digits(second, 2))
        and (not dot or _digits(part, *range(1, decimals + 1)))
    )


def _calendar(text):
    return (
        len(text) == 10
        and [len(p) for p in text.split("-")] == [4, 2, 2]
        and (_DIGITS.issuperset(text.replace("-", "")))
    )


def _offset(clock):
    """Split a time from Z or a +HH:MM offset, which only JSON may carry."""
    if clock.endswith("Z"):
        return clock[:-1], "+00:00"
    at = len(clock) - 6
    if at > 0 and clock[at] in "+-" and _clock(clock[at + 1 :]) and clock[-2:] < "60":
        return clock[:at], clock[at:]
    return clock, ""


def read_text(kind, text, *, wire=False):
    """Read one typed word. Raise ValueError when it does not spell the kind.

    wire is for text inside JSON, where a program wrote the datetime.
    """
    if kind == "str":
        return text
    if kind == "int":
        return _integer(text)
    if kind == "bool":
        word = text.strip(_SPACE).lower()
        if word in _TRUE or word in _FALSE:
            return word in _TRUE
    elif kind == "float":
        return _number(text)
    elif kind == "path":
        from pathlib import Path

        return Path(text)
    else:
        import datetime

        # Python versions accept different ISO spellings. Hug accepts these.
        day, _, clock = text.partition("T")
        if kind == "date" and _calendar(text):
            return datetime.date.fromisoformat(text)
        if kind == "time" and _clock(text):
            return datetime.time.fromisoformat(_padded(text))
        clock, zone = _offset(clock) if wire else (clock, "")
        if kind == "datetime" and _calendar(day) and _clock(clock, 6 if wire else 3):
            return datetime.datetime.fromisoformat(f"{day}T{_padded(clock)}{zone}")
    raise ValueError(f"Expected {EXPECTED[kind]}.")


def _padded(clock):
    """Python 3.11 and later read any decimals. Keep the value explicit."""
    whole, dot, part = clock.partition(".")
    return f"{whole}.{part:0<6}" if dot else whole


def _typed(kind):
    """Return a reader for Python values. It never turns text into anything."""
    if kind in ("int", "str", "bool"):
        exact = {"int": int, "str": str, "bool": bool}[kind]

        def read(value):
            if type(value) is not exact:
                raise ValueError
            return value

    elif kind == "float":

        def read(value):
            if type(value) is int:
                return float(value)
            if type(value) is not float or value != value:  # noqa: PLR0124 - NaN
                raise ValueError
            return value

    elif kind == "path":

        def read(value):
            from pathlib import Path

            if not isinstance(value, Path):
                raise ValueError  # noqa: TRY004 - one answer for any wrong value
            return value

    else:

        def read(value):
            import datetime

            # A datetime is a date in Python, but it does not mean the same.
            if type(value) is not getattr(datetime, kind):
                raise ValueError
            return value

    return read


def email(address):
    """A pragmatic syntax check, the same as in the native binder."""
    user, at, host = address.partition("@")
    labels = host.split(".")
    return bool(
        at
        and len(address.encode("utf-8", "surrogatepass")) <= 254
        and user
        and len(user) <= 64
        and user[0] != "."
        and user[-1] != "."
        and ".." not in user
        and _LOCAL.issuperset(user)
        and len(labels) > 1
        and all(
            label
            and len(label) <= 63
            and label[0] != "-"
            and label[-1] != "-"
            and _HOST.issuperset(label)
            for label in labels
        )
    )


def requirement(item):
    """Say what the rule on one value asks for, in the words of every interface."""
    if item.get("format") == "email":
        return "Must be an email address such as name@example.org."
    if item.get("format") == "nonempty":
        return "Must be more than whitespace."
    limits = item.get("limits")
    if not limits:
        return ""
    words = {"ge": "at least", "min": "at least", "gt": "greater than"}
    words |= {"le": "at most", "max": "at most", "lt": "less than"}
    parts = [f"{text} {limits[key]}" for key, text in words.items() if key in limits]
    unit = " characters long" if item["kind"] == "str" else ""
    return f"Must be {' and '.join(parts)}{unit}."


def _rule(item):
    """Return a test for the rule on one value, or None."""
    if item.get("format") == "email":
        return email
    if item.get("format") == "nonempty":
        return lambda value: bool(value.strip(_SPACE))
    limits = item.get("limits")
    if not limits:
        return None
    low, high = limits.get("ge", limits.get("min")), limits.get("le", limits.get("max"))
    above, below = limits.get("gt"), limits.get("lt")
    size = item["kind"] == "str"

    def test(value):
        if size:
            value = len(value)
        return (
            (low is None or value >= low)
            and (high is None or value <= high)
            and (above is None or value > above)
            and (below is None or value < below)
        )

    return test


def _reader(item, source):
    """Compile the checks for one input or result."""
    kind, many = item["kind"], item.get("many")
    if kind == "file":
        limit = item["max_bytes"]

        def file(value):
            if source == "python" and type(value) is bytes and len(value) <= limit:
                return value, None
            return None, f"Use a file of at most {limit} bytes."

        return file
    typed, rule = _typed(kind), _rule(item)
    nullable, choices = item.get("nullable"), item.get("choices")
    wanted = f"Must be {EXPECTED[kind]}."
    if many:
        wanted = f"Must be a list. Each item must be {EXPECTED[kind]}."
    listed = f"Must be one of {', '.join(map(str, choices))}." if choices else ""
    asked = requirement(item)
    # JSON has no spelling of its own for these, so they arrive as text.
    spelled = source == "json" and kind in ("path", "date", "time", "datetime")
    spelled = spelled or source == "text" and kind != "str"
    # JSON has no infinity. A decoder makes one of a number that is too large.
    wire = source == "json" and not item.get("local")
    finite = kind == "float" and source in ("json", "result")

    def one(value):
        if finite and value in (_INF, -_INF):
            raise ValueError
        if spelled and type(value) is str:
            return read_text(kind, value, wire=wire)
        return typed(value)

    def read(value):
        """Return the value and no message, or a message that says what to fix."""
        if value is None and nullable:
            return None, None
        try:
            if many:
                if type(value) is not list:
                    return None, wanted
                value = [one(part) for part in value]
            else:
                value = one(value)
        except (ValueError, OverflowError):
            return None, wanted
        if choices:
            for part in value if many else (value,):
                if part not in choices:
                    return None, listed
        if rule is not None and not rule(value):
            return None, asked
        return value, None

    return read


def _sound(item, value):
    """Refuse a default that the declaration itself rules out.

    Nobody reads a default again when an input is left out. A default of another
    type, such as a marker, is the function's own business.
    """
    if item["kind"] == "float":
        for part in value if type(value) in (list, tuple) else (value,):
            if type(part) is float and part != part:  # noqa: PLR0124 - NaN
                raise ValueError(f"{item['name']}: NaN cannot be a default.")
            if type(part) is int:
                try:
                    float(part)
                except OverflowError:
                    raise ValueError(
                        f"{item['name']}: The default is too large for a float."
                    ) from None
    if "." not in item["name"]:
        if not (item.get("choices") or requirement(item)):
            return
        kept = {k: item[k] for k in ("kind", "many", "nullable") if k in item}
        if _reader(kept, "python")(value)[1] is not None:
            return
    problem = _reader(item, "python")(value)[1]
    if problem:
        raise ValueError(f"{item['name']}: Invalid default. {problem}")


def _required(function):
    """Parameters without a default, in order."""
    code, count = function.__code__, len(function.__defaults__ or ())
    given = names(function)
    placed, named = given[: code.co_argcount], given[code.co_argcount :]
    kept = function.__kwdefaults__ or {}
    return (*placed[: len(placed) - count], *(n for n in named if n not in kept))


def _defaults(function):
    """The live default values by name."""
    found = dict(function.__kwdefaults__ or {})
    if function.__defaults__:
        placed = names(function)[: function.__code__.co_argcount]
        count = len(function.__defaults__)
        found |= zip(placed[-count:], function.__defaults__, strict=True)
    return found


def _marks(hint, names):
    """Say everything an annotation means for checks, without importing typing.

    The answer has to be the same on every Python version, because a plan saved
    on one starts on another. It keeps the structure, and anything unknown leaves
    a word too, so two annotations that mean different things never look alike.
    """
    if hasattr(hint, "__forward_arg__"):
        owner = getattr(hint, "__forward_module__", None)
        names = vars(modules.get(owner, owner)) if owner else names
        hint = hint.__forward_arg__
    if isinstance(hint, str):
        # As typing.get_type_hints does, so that no alias hides a change.
        return _marks(eval(hint, names), names)
    if hint is None:
        return "builtins.NoneType"
    if type(hint).__name__ == "TypeAliasType":
        return _marks(hint.__value__, vars(modules[hint.__module__]))
    if hasattr(hint, "__required_keys__"):
        names = vars(modules[hint.__module__])
        fields = hint.__annotations__.items()
        return [
            "TypedDict",
            sorted(hint.__required_keys__),
            [[name, _marks(part, names)] for name, part in fields],
        ]
    if hasattr(hint, "__metadata__"):
        # Text here is help. Only how often it is given matters.
        rules = [repr(mark) for mark in hint.__metadata__ if not isinstance(mark, str)]
        helps = len(hint.__metadata__) - len(rules)
        return ["Annotated", _marks(hint.__origin__, names), helps, rules]
    origin, parts = getattr(hint, "__origin__", None), getattr(hint, "__args__", ())
    if type(hint).__name__ == "_LiteralGenericAlias":
        return ["Literal", list(parts)]
    if type(hint).__name__ in ("UnionType", "_UnionGenericAlias", "Union"):
        kind = "Union"
    elif origin is not None:
        kind = getattr(origin, "__qualname__", None) or repr(origin)
    elif isinstance(hint, type):
        # Python moves classes between the files of one package.
        return f"{hint.__module__.partition('.')[0]}.{hint.__qualname__}"
    else:
        return repr(hint)
    return [kind, *(_marks(part, names) for part in parts)]


def fingerprint(function):
    """Everything the checks depend on, cheap enough for every start.

    A saved plan whose fingerprint differs from the live function is not used.
    """
    function = raw(function)
    code = function.__code__
    marks = [
        [name, _marks(hint, function.__globals__)]
        for name, hint in function.__annotations__.items()
    ]
    shape = [
        code.co_posonlyargcount,
        code.co_argcount,
        code.co_kwonlyargcount,
        code.co_flags & 0x0C,  # *args and **kwargs
    ]
    # A switch that starts on is turned off by another word.
    on = [name for name, value in _defaults(function).items() if value is True]
    return [
        list(names(function)),
        shape,
        list(_required(function)),
        on,
        marks,
        _rules(function),
    ]


def _rules(function):
    """Every rule on the function in a form that a saved plan can hold."""
    own = function.__dict__
    return [
        *(
            [
                rule.text() if isinstance(rule, Dependency) else "",
                list(given),
                field,
                message,
            ]
            for rule, given, field, message in own.get("__hug_require__", ())
        ),
        *([list(given)] for _, given in own.get("__hug_ensure__", ())),
        *([list(own["__hug_action__"])] if "__hug_action__" in own else ()),
    ]


class Prepared:
    """A function with its checks, prepared once and called many times.

    description is plain data for showing the function. markers holds what
    Annotated said that the core does not understand, for an interface to read.
    defaults holds the live default values, including any the description hides.
    """

    def __init__(
        self,
        function: "Callable[..., Any]",
        description: "dict[str, Any]",
        markers: "dict[str, tuple[Any, ...]] | None" = None,
        records: "Sequence[Any]" = (),
        fields: "dict[str, Any] | None" = None,
        *,
        provide: "dict[str, Callable[[], Any]] | None" = None,
    ) -> None:
        self._provide = dict(provide or {})
        self._given = function
        self.function = function = plain(function)
        self.description = description
        self.markers = markers or {}
        # An interface may change the description it shows, and never the checks.
        self._items = [_own(item) for item in description["inputs"]]
        self._needed = [item["name"] for item in self._items if item["required"]]
        self._readers: dict[str, dict[str, Any]] = {}
        self._require = function.__dict__.get("__hug_require__", ())
        self._action = function.__dict__.get("__hug_action__")
        self._ensure = function.__dict__.get("__hug_ensure__", ())
        self._records = records
        if not records and any("." in item["name"] for item in self._items):
            raise TypeError("Prepare a function with a record input again.")
        self.defaults = _defaults(function) | (fields or {})
        self._defaults = self.defaults.copy()
        # A saved command comes here too, and its defaults are the live ones.
        for item in self._items:
            if item["name"] in self.defaults:
                _sound(item, self.defaults[item["name"]])
        result = description["result"]
        self._result = _reader(_own(result), "result") if result else None
        self._whole = bool(result) and result["kind"] == "float"

    def read(
        self, values: "dict[str, Any]", source: "_Source" = "python"
    ) -> "dict[str, Any]":
        """Return checked inputs, or raise InputError. Never call the function.

        source says what the values are. Use python for values that already have
        their type, json for decoded JSON and text for typed words.
        """
        readers = self._compiled(source)
        checked = {}
        if self._records and source == "python":
            checked, values = self._taken(values)
        for name, value in values.items():
            reader = readers.get(name)
            if reader is None:
                known = ", ".join(readers) or "none"
                raise InputError("", f"Unknown input. The inputs are: {known}.")
            value, problem = reader(value)
            if problem is not None:
                raise InputError(name, problem)
            checked[name] = value
        self._complete(checked)
        return checked

    def _complete(self, checked):
        for name in self._needed:
            if name not in checked:
                raise InputError(name, "Required.")
        if self._require:
            evaluate(self._require, self._effective(checked))
        for record in self._records:
            if record.rules:
                given = record.defaults | {
                    name: checked[path]
                    for name, path in record.members
                    if path in checked
                }
                evaluate(record.rules, given.__getitem__, record.name + ".")

    def _taken(self, values):
        """Split the records that a Python caller has already, to check each field."""
        from ._record import _read

        whole, values = {}, dict(values)
        for record in reversed(self._records):  # The outer ones come first.
            if record.name in values:
                value = values.pop(record.name)
                if not isinstance(value, record.kind):
                    kind = record.kind.__name__
                    raise InputError(record.name, f"Must be a {kind} record.")
                whole[record.name] = value
                for name, path in record.members:
                    if path in values:
                        raise InputError(path, "Given twice.")
                    values[path] = _read(value, name, path)
        return whole, values

    def _built(self, checked):
        """The arguments of the function. Records come from their checked fields."""
        values = dict(checked)
        for record in self._records:
            given = {
                name: values.pop(path)
                for name, path in record.members
                if path in values
            }
            if record.name not in values:
                values[record.name] = record.kind(**given)
        return values

    def flatten(self, values: "dict[str, Any]") -> "dict[str, Any]":
        """Bind nested JSON objects to field names without accepting dotted aliases."""
        from ._wire import flatten

        names = {item["name"] for item in self._items}
        given, errors = flatten(names, values, strict=True)
        if errors or given.keys() - names:
            raise InputError("", "Expected declared inputs and record objects.")
        return given

    def examine(
        self, values: "dict[str, Any]", source: "_Source"
    ) -> "tuple[dict[str, Any], dict[str, str]]":
        """Return the inputs that are right, and what is wrong with each other one.

        For an interface that reports every mistake at once, or whose inputs come
        from several places. It names unknown and missing inputs itself, and then
        gives what is right to run().
        """
        checked, problems = {}, {}
        for name, reader in self._compiled(source).items():
            if name in values:
                value, problem = reader(values[name])
                if problem is None:
                    checked[name] = value
                else:
                    problems[name] = problem
        return checked, problems

    def _compiled(self, source):
        readers = self._readers.get(source)
        if readers is None:
            if source not in ("python", "json", "text"):
                raise ValueError("Use python, json or text as the source.")
            readers = {item["name"]: _reader(item, source) for item in self._items}
            self._readers[source] = readers
        return readers

    def _effective(self, checked):
        defaults = self._defaults
        return lambda name: checked[name] if name in checked else defaults[name]

    @property
    def confirm(self) -> str:
        """What a person has to agree to before a call, or nothing."""
        return self.function.__dict__.get("__hug_action__", ("", ""))[1]

    def call(
        self,
        values: "dict[str, Any]",
        source: "_Source" = "python",
        *,
        confirmed: bool = False,
        publish: "Callable[[Any], Any] | None" = None,
    ) -> "Any":
        """Check the inputs, call the function and check its result.

        Raise NotConfirmed when the function asks for agreement. Pass confirmed
        only after a person gave it, or when a program calls on its own account.
        """
        self._current()
        return self._finish(self.read(values, source), confirmed, publish)

    def run(
        self,
        checked: "dict[str, Any]",
        *,
        confirmed: bool = False,
        publish: "Callable[[Any], Any] | None" = None,
    ) -> "Any":
        """The same for inputs from examine() or read(). The rules are asked again."""
        self._current()
        self._complete(checked)
        return self._finish(checked, confirmed, publish)

    def correct(self, error: InputError) -> InputError:
        """Name the input that an error of hug.store means, for an interface.

        The store knows only the field of its record, and not where that came from.
        """
        address = getattr(error, "correction", None)
        if address is None:
            return error
        try:
            found: InputError = address([(r.name, r.kind) for r in self._records])
        except ValueError:  # Several inputs have this field.
            return error
        return found

    def _current(self):
        function = self.function
        own = function.__dict__
        if self._given is not function or not _KNOWN.issuperset(own):
            plain(self._given)
        if (
            own.get("__hug_require__", ()) != self._require
            or own.get("__hug_ensure__", ()) != self._ensure
            or own.get("__hug_action__") != self._action
        ):
            raise RuleError("The rules changed after the function was prepared.")
        for record in self._records:
            if record.changed():
                raise RuleError("The rules changed after the function was prepared.")

    def _finish(self, checked, confirmed, publish=None):
        if confirmed is not True and (text := self.confirm):
            raise NotConfirmed(text)
        arguments = self._built(checked) if self._records else checked
        if self._provide:
            if self._provide.keys() & arguments.keys():
                raise InputError("", "A supplied value is private.")
            arguments = arguments | {
                key: _supplier(get)() for key, get in self._provide.items()
            }
        result = self.function(**arguments)
        if self._result is not None:
            value, problem = self._result(result)
            if problem is not None:
                raise GuaranteeError(
                    "Output guarantee failed: the result does not fit its declared "
                    "type. Result withheld. Check for saved changes before trying "
                    "again."
                )
            if self._whole:
                result = value  # A whole number becomes the float it stands for.
        if publish is not None:
            result = publish(result)
        if self._ensure:
            public = result
            if publish is None and self._result is None:
                from ._meaning import plain

                public = plain(result)
            guarantee(self._ensure, public, self._effective(checked))
        return result


def _own(item):
    return {
        key: value.copy() if type(value) in (dict, list) else value
        for key, value in item.items()
    }


def _copy(value):
    if value is None or type(value) in (bool, int, float, str):
        return value
    from copy import deepcopy

    return deepcopy(value)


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
