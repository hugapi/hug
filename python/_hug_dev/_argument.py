"""Shared declarations for installed and grouped commands."""

import inspect
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import InitVar, dataclass, field, replace
from dataclasses import fields as dataclass_fields
from datetime import datetime
from typing import Annotated, Literal, Never, TypeVar, overload
from weakref import WeakValueDictionary

from ._unset import UNSET

_PYDANTIC_DATETIME = object()
PydanticDatetime = Annotated[datetime, _PYDANTIC_DATETIME]
_SLASH_FLAG = re.compile(r"/[A-Za-z][A-Za-z0-9-]*")


def parse_integer(text: str) -> int:
    """Read an optional sign and ASCII digits, exactly as the native parser does."""
    if not re.fullmatch("[+-]?[0-9]+", text):
        raise ValueError("Use whole digits for an integer.")
    return int(text)


# Detect declarations made outside the defining module without retaining
# applications or adding attributes to ordinary library functions. Only
# the declaring module owns the registration and its authority.
_declared_cli = WeakValueDictionary()
# Group settings belong to their registration. Keep these separate from
# module declarations so ordinary group inclusions can still resolve them.
_grouped_cli = WeakValueDictionary()


_Limits = tuple[int | float | None, int | float | None]

# Shared capability boundaries between standalone hug.Command and Group/hug.run.
SHARED_OPTION_FIELDS = frozenset(
    {"names", "short", "aliases", "negative", "positive", "help", "panel"}
)
STANDALONE_ONLY_OPTION_FIELDS = frozenset({"group", "exclusive", "implicit", "choices"})
STANDALONE_OPTION_FIELDS = SHARED_OPTION_FIELDS | STANDALONE_ONLY_OPTION_FIELDS
SHARED_ARGUMENT_FIELDS = frozenset({"help", "panel"})


def _check_standalone_fields(marker, key, supported):
    for setting in dataclass_fields(type(marker)):
        if (
            setting.name not in supported
            and getattr(marker, setting.name) != setting.default
        ):
            raise TypeError(
                f"{key}: {setting.name} requires hug.run or hug.CLI/hug.Group "
                "(not supported by standalone hug.Command)."
            )


def resolve_option_names(
    name: str,
    marker: "Option",
    *,
    is_bool: bool,
    required: bool,
    default_true: bool,
) -> "Option":
    """Validate and expand option spellings consistently for standalone commands."""
    names = marker.names or tuple(
        filter(None, (marker.short, "--" + name.replace("_", "-"), *marker.aliases))
    )
    if is_bool and (marker.choices or marker.implicit is not None):
        raise ValueError(f"{name}: boolean switches take no values.")
    if marker.negative is not None and (not is_bool or required):
        raise ValueError(f"{name}: negative requires an optional boolean.")
    if (
        is_bool
        and not required
        and marker.negative is None
        and (default_true or not marker.names)
    ):
        # Explicit names on a switch that starts off are its whole spelling.
        marker = replace(marker, negative="--no-" + name.replace("_", "-"))
    names = (
        (*names, *marker.negative_names) if marker.positive else marker.negative_names
    )
    if not marker.names or marker.negative_names:
        marker = replace(
            marker,
            names=names,
            positive=True,  # names now contains every accepted spelling
            short=None,
            aliases=(),
        )
    return marker


def _env_names(env):
    if env is None:
        return ()
    names = (env,) if isinstance(env, str) else env
    if not isinstance(names, tuple) or any(
        not isinstance(name, str) or not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", name)
        for name in names
    ):
        raise ValueError("Use an environment variable name or tuple of names.")
    return names


def _validate_limits(limits, name):
    if type(limits) is not tuple or len(limits) != 2:
        raise TypeError(f"Use {name}=(lower, upper).")
    for bound in limits:
        if bound is None:
            continue
        if type(bound) is int and -(1 << 63) <= bound < 1 << 63:
            continue
        if type(bound) is not float or not math.isfinite(bound):
            raise ValueError(f"Use finite numeric limits or None for {name}.")
    low, high = limits
    if low is high is None or low is not None and high is not None and low > high:
        raise ValueError(f"Specify at least one {name} limit in increasing order.")


def _validate_hook(hook):
    if not callable(hook) or any(
        inspect.iscoroutinefunction(fn)
        or inspect.isasyncgenfunction(fn)
        or inspect.isgeneratorfunction(fn)
        for fn in (hook, type(hook).__call__)
    ):
        raise TypeError("Use synchronous factories and parsers.")


def _suggestion_inputs(callback):
    """Only explicit diagnostic requests may invoke this function."""
    if (
        not inspect.isfunction(callback)
        or inspect.iscoroutinefunction(callback)
        or inspect.isasyncgenfunction(callback)
        or inspect.isgeneratorfunction(callback)
    ):
        raise TypeError("Use a synchronous Python function for on_suggest.")
    parameters = inspect.signature(callback, follow_wrapped=False).parameters
    unknown = [
        key for key in parameters if key not in ("ctx", "param", "args", "incomplete")
    ]
    if unknown:
        raise TypeError("Unknown on_suggest parameters: " + ", ".join(unknown))
    if any(
        p.kind not in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        for p in parameters.values()
    ):
        raise TypeError("Use named parameters for on_suggest.")
    return parameters


def _numeric_limits(marker, minimum, maximum):
    # Canonicalize once so the planner only sees endpoints or a clamp pair.
    for key, limit, inclusive, exclusive in (
        ("minimum", minimum, "ge", "gt"),
        ("maximum", maximum, "le", "lt"),
    ):
        if limit is None:
            continue
        for other in (inclusive, exclusive):
            if getattr(marker, other) is not None:
                raise ValueError(f"Choose {key} or {other}, not both.")
        object.__setattr__(marker, inclusive, limit)
    if marker.clamp is False:
        object.__setattr__(marker, "clamp", None)
    elif marker.clamp is True:
        if marker.gt is not None or marker.lt is not None:
            exclusive = "gt" if marker.gt is not None else "lt"
            raise ValueError(
                f"Choose clamp or {exclusive}. Clamping needs inclusive limits."
            )
        if marker.ge is marker.le is None:
            raise ValueError("Supply a minimum or maximum with clamp=True.")
        object.__setattr__(marker, "clamp", (marker.ge, marker.le))
        object.__setattr__(marker, "ge", None)
        object.__setattr__(marker, "le", None)
    if marker._has_endpoints:
        if marker.bounds is not None or marker.clamp is not None:
            setting = "bounds" if marker.bounds is not None else "clamp"
            endpoint = next(
                key
                for key, value in (
                    ("minimum", minimum),
                    ("maximum", maximum),
                    ("ge", marker.ge),
                    ("gt", marker.gt),
                    ("le", marker.le),
                    ("lt", marker.lt),
                )
                if value is not None
            )
            raise ValueError(f"Choose {setting} or {endpoint}, not both.")
        if marker.ge is not None and marker.gt is not None:
            raise ValueError("Choose ge or gt for the lower bound.")
        if marker.le is not None and marker.lt is not None:
            raise ValueError("Choose le or lt for the upper bound.")
        low = marker.ge if marker.gt is None else marker.gt
        high = marker.le if marker.lt is None else marker.lt
        _validate_limits((low, high), "bounds")
        if low == high and (marker.gt is not None or marker.lt is not None):
            raise ValueError("No value satisfies these bounds.")
    if marker.bounds is not None:
        _validate_limits(marker.bounds, "bounds")
        if marker.clamp is not None:
            raise ValueError("Choose bounds to reject values or clamp to adjust them.")
    if marker.clamp is not None:
        _validate_limits(marker.clamp, "clamp")


def _input_metadata(marker, minimum, maximum):
    if marker.lazy is not None and type(marker.lazy) is not bool:
        raise TypeError("Use a boolean lazy setting.")
    if type(marker.show_in_errors) is not bool:
        raise TypeError("Use a boolean show_in_errors setting.")
    if type(marker.atomic) is not bool:
        raise TypeError("Use a boolean atomic setting.")
    for hook in (marker.default_factory, marker.parser):
        if hook is not None:
            _validate_hook(hook)
    if marker.parser is not None and (marker.formats or not marker.case_sensitive):
        raise ValueError("Use one CLI converter per parameter.")
    _numeric_limits(marker, minimum, maximum)
    if any(
        type(value) is not bool
        for value in (
            marker.hidden,
            marker.show_env,
            marker.case_sensitive,
            marker.show_choices,
        )
    ):
        raise TypeError(
            "Use boolean hidden, show_env, show_choices and case_sensitive settings."
        )
    for label in (marker.metavar, marker.default_label, marker.panel):
        if label is not None and (
            type(label) is not str or not label.strip() or not label.isprintable()
        ):
            raise ValueError("Use printable, single-line labels for help.")
    if any(
        type(x) is not bool for x in (marker.readable, marker.writable, marker.resolve)
    ):
        raise TypeError("Use boolean path settings.")
    if marker.path == "readable_file":
        object.__setattr__(marker, "path", "file")
        object.__setattr__(marker, "exists", True)
        object.__setattr__(marker, "readable", True)
    if (marker.readable or marker.writable or marker.resolve) and not marker.path:
        object.__setattr__(marker, "path", True)
    if marker.check is not None and (
        not callable(marker.check) or inspect.iscoroutinefunction(marker.check)
    ):
        raise TypeError("Use a synchronous option check.")
    if not isinstance(marker.suggest, (tuple, list)):
        raise TypeError("Supply a list or tuple of public suggestions.")
    for item in marker.suggest:
        word = item
        if isinstance(item, tuple) and len(item) == 2:
            word, label = item
            if not isinstance(label, str) or not re.fullmatch(
                r"[A-Za-z0-9 .,!?_:/-]{0,240}", label
            ):
                raise ValueError("Supply a short plain public suggestion description.")
        if not isinstance(word, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]+(?:[/:][A-Za-z0-9_.-]+)*", word
        ):
            raise ValueError("Supply simple public suggestion words.")
    if marker.on_suggest is not None:
        _suggestion_inputs(marker.on_suggest)
        if not marker.suggest or getattr(marker, "trace_suggestions", False):
            raise ValueError(
                "Use on_suggest with public suggestions and without trace_suggestions."
            )
    object.__setattr__(marker, "suggest", tuple(marker.suggest))
    if type(marker.formats) is not tuple or any(
        type(fmt) is not str or not fmt for fmt in marker.formats
    ):
        raise ValueError("Use a tuple of nonempty date formats.")


@dataclass(frozen=True, slots=True, kw_only=True)
class _Endpoints:
    """Accept inclusive count limits and the endpoint names used by Range."""

    minimum: InitVar[int | float | None] = None
    maximum: InitVar[int | float | None] = None

    ge: int | float | None = None
    gt: int | float | None = None
    le: int | float | None = None
    lt: int | float | None = None

    @property
    def _has_endpoints(self):
        return not (self.ge is self.gt is self.le is self.lt is None)


@dataclass(frozen=True, slots=True)
class Option(_Endpoints):
    """Make a parameter a named option. Set names to replace the generated spelling."""

    short: str | None = None
    help: str = ""
    env: str | tuple[str, ...] | None = None
    prompt: str | None = None
    hide_input: bool = False
    confirmation: bool = False
    path: bool | Literal["file", "directory", "readable_file"] = False
    exists: bool = False
    aliases: Sequence[str] = ()
    negative: str | tuple[str, str] | Literal[False] | None = None
    format: Literal["json"] | None = None
    default: str | int | float | bool | None = UNSET
    count: bool = False
    readable: bool = False
    writable: bool = False
    resolve: bool = False
    check: Callable[..., bool | None] | None = None
    suggest: Sequence[str | tuple[str, str]] = ()
    formats: tuple[str, ...] = ()
    hidden: bool = False
    show_env: bool = True
    metavar: str | None = None
    default_label: str | None = None
    case_sensitive: bool = True
    clamp: _Limits | bool | None = None
    default_factory: Callable[[], object] | None = None
    parser: Callable[[str], object] | None = None
    panel: str | None = None

    names: Sequence[str] = ()
    group: str = ""
    exclusive: str = ""
    implicit: str | int | None = None
    choices: Sequence[str | int] = ()
    atomic: bool = False
    show_choices: bool = True
    positive: bool = True
    suggest_once: bool = False
    ignore_empty_env: bool = False
    show_in_errors: bool = False
    lazy: bool | None = None
    check_before_version: bool = False
    trace_suggestions: bool = False
    suggest_stem: str | None = None
    bounds: _Limits | None = None
    on_suggest: Callable[..., None] | None = None

    @property
    def negative_names(self):
        if isinstance(self.negative, tuple):
            return self.negative
        if self.negative is None or self.negative is False:
            return ()
        return (self.negative,)

    def check_group(self, key):
        for setting in STANDALONE_ONLY_OPTION_FIELDS:
            value = getattr(self, setting)
            if (setting == "implicit" and value is not None) or (
                setting != "implicit" and value
            ):
                raise ValueError(
                    f"{key}: standalone option settings cannot be used in a group. Use short, aliases or Literal."
                )

    def check_standalone(self, key):
        _check_standalone_fields(self, key, STANDALONE_OPTION_FIELDS)

    def __post_init__(self, minimum, maximum):
        if type(self.check_before_version) is not bool:
            raise TypeError("Use a boolean check_before_version setting.")
        if self.check_before_version and self.check is None:
            raise ValueError("Supply a check with check_before_version.")
        if self.suggest_stem is not None:
            if (
                type(self.suggest_stem) is not str
                or not self.suggest_stem.isidentifier()
            ):
                raise ValueError("Use a parameter name for suggest_stem.")
            if self.suggest:
                raise ValueError("Use either suggest or suggest_stem.")
        if type(self.trace_suggestions) is not bool:
            raise TypeError("Use a boolean trace_suggestions setting.")
        if self.trace_suggestions and not self.suggest:
            raise ValueError("Use trace_suggestions with public suggestions.")
        if type(self.suggest_once) is not bool:
            raise TypeError("Use a boolean suggest_once setting.")
        if self.suggest_once and not self.suggest:
            raise ValueError("Use suggest_once with public suggestions.")
        if isinstance(self.names, str) or isinstance(self.choices, str):
            raise TypeError("Supply sequences for names and choices.")
        object.__setattr__(self, "names", tuple(self.names))
        object.__setattr__(self, "choices", tuple(self.choices))
        if self.names and (self.short or self.aliases):
            raise ValueError("Use exact names or short and aliases.")
        if any(
            not re.fullmatch(r"-[A-Za-z]|--[A-Za-z][A-Za-z0-9-]*", name)
            and not _SLASH_FLAG.fullmatch(name)
            for name in self.names
        ):
            raise ValueError("Use flags such as -n, --number or /number.")
        if (
            self.default is not UNSET
            and self.default is not None
            and type(self.default) not in (str, int, float, bool)
        ):
            raise TypeError("Use a scalar or None for an option default.")
        if len(set(self.names)) != len(self.names):
            raise ValueError("Use distinct option names.")
        _input_metadata(self, minimum, maximum)
        if type(self.count) is not bool:
            raise TypeError("Use count=True for a repeatable switch.")
        if self.count and (
            self.prompt
            or self.negative is not None
            or self.format
            or self.path
            or self.exists
        ):
            raise ValueError("A counting switch takes no value.")
        if isinstance(self.aliases, str):
            raise TypeError("Supply a sequence of option aliases.")
        object.__setattr__(self, "aliases", tuple(self.aliases))
        if type(self.positive) is not bool:
            raise TypeError("Use a boolean positive setting.")
        if not self.positive and (
            not self.negative_names or self.names or self.aliases or self.short
        ):
            raise ValueError("Use positive=False with only explicit negative flags.")
        names = self.aliases + self.negative_names
        if isinstance(self.negative, tuple) and (
            len(self.negative) != 2
            or sum(
                isinstance(name, str) and name.startswith("--")
                for name in self.negative
            )
            != 1
        ):
            raise ValueError("Supply one long and one short negative spelling.")
        if any(
            not isinstance(name, str)
            or name == "-h"
            or not re.fullmatch("-[a-zA-Z]|--[a-zA-Z][a-zA-Z0-9-]*", name)
            for name in names
        ):
            raise ValueError("Use option names such as --output-dir or -o.")
        if self.path not in (True, False, "file", "directory") or self.format not in (
            None,
            "json",
        ):
            raise ValueError("Use path='file', path='directory' or format='json'.")
        if self.short is not None and (
            not re.fullmatch("-[a-zA-Z]", self.short) or self.short == "-h"
        ):
            raise ValueError("Use a short option such as -s. Help reserves -h.")
        if type(self.ignore_empty_env) is not bool:
            raise TypeError("Use a boolean ignore_empty_env setting.")
        if not _env_names(self.env) and self.ignore_empty_env:
            raise ValueError("Supply environment names with ignore_empty_env.")
        if (self.hide_input or self.confirmation) and not self.prompt:
            raise ValueError("Set prompt to enable masking or confirmation.")


@dataclass(frozen=True, slots=True)
class Argument(_Endpoints):
    """Describe a positional parameter and optional environment fallbacks."""

    help: str = ""
    env: str | tuple[str, ...] | None = None
    check: Callable[..., bool | None] | None = None
    suggest: Sequence[str | tuple[str, str]] = ()
    path: bool | Literal["file", "directory", "readable_file"] = False
    exists: bool = False
    readable: bool = False
    writable: bool = False
    resolve: bool = False
    formats: tuple[str, ...] = ()
    hidden: bool = False
    show_env: bool = True
    metavar: str | None = None
    default_label: str | None = None
    case_sensitive: bool = True
    clamp: _Limits | bool | None = None
    default_factory: Callable[[], object] | None = None
    parser: Callable[[str], object] | None = None
    panel: str | None = None
    atomic: bool = False
    passthrough: bool = False
    show_choices: bool = True
    empty_is_false: bool = False
    show_in_errors: bool = False
    lazy: bool | None = None
    bounds: _Limits | None = None
    suggest_files: bool = False
    on_suggest: Callable[..., None] | None = None
    # Diagnose this mistake once the parameter name is available. Neither
    # Annotated's cache nor a public error should retain the supplied value.
    default: InitVar[Never] = field(default=UNSET, kw_only=True)
    _has_default: bool = field(default=False, init=False, repr=False)

    def check_standalone(self, key):
        if self._has_default:
            raise TypeError(f"{key}: Argument cannot declare a default.")
        _check_standalone_fields(self, key, SHARED_ARGUMENT_FIELDS)

    def __post_init__(self, minimum, maximum, default):
        object.__setattr__(self, "_has_default", default is not UNSET)
        _input_metadata(self, minimum, maximum)
        if type(self.suggest_files) is not bool:
            raise TypeError("Use a boolean suggest_files setting.")
        if self.suggest_files and (self.path or self.exists or self.suggest):
            raise ValueError(
                "Choose suggest_files, path checks or explicit suggestions."
            )
        if type(self.empty_is_false) is not bool:
            raise TypeError("Use a boolean empty_is_false setting.")
        if self.empty_is_false and self.parser is not None:
            raise ValueError("Choose empty_is_false or a parser.")
        if type(self.passthrough) is not bool:
            raise TypeError("Use a boolean passthrough setting.")
        if self.passthrough and self.env is not None:
            raise ValueError("Passthrough arguments come only from the command line.")
        if self.env is not None and not _env_names(self.env):
            raise ValueError("Use an environment variable name or tuple of names.")


_Function = TypeVar("_Function", bound=Callable)


def _input_decorator(markers):
    for name in markers:
        if name is not None and (
            not isinstance(name, str) or not name.isidentifier() or name.startswith("_")
        ):
            raise ValueError("Use a public Python parameter name.")

    def decorate(function):
        if not inspect.isfunction(function):
            raise TypeError("Apply the input decorator to a Python function.")
        previous = getattr(function, "__hug_cli_inputs__", ())
        function.__hug_cli_inputs__ = (*previous, *markers.items())
        return function

    return decorate


@overload
def option(name: _Function, /) -> _Function: ...


@overload
def option(
    name: str | None = None, *flags: str, **settings
) -> Callable[[_Function], _Function]: ...


def option(
    name: str | _Function | None = None, *flags: str, **settings
) -> _Function | Callable[[_Function], _Function]:
    """Declare exact flags. Omit the parameter name for a single input.

    Use "--force" for a single spelling, "--accept/--reject" for a
    boolean pair or "/--demo" to expose only the negative switch.
    An exact slash option such as "/last-name" names the last_name input.
    For named inputs, option("in_prod", "--demo", positive=False) also
    declares a negative-only switch.
    """
    if inspect.isfunction(name) and not flags and not settings:
        return option()(name)
    inferred = isinstance(name, str) and name.startswith(("-", "/"))
    if inferred:
        flags = (name, *flags)
        name = name[1:].replace("-", "_") if _SLASH_FLAG.fullmatch(name) else None
    if not all(isinstance(flag, str) for flag in flags):
        raise TypeError("Supply each flag as a string.")
    paired = any("/" in flag and not _SLASH_FLAG.fullmatch(flag) for flag in flags)
    if inferred or paired:
        if settings.keys() & {"names", "short", "aliases", "positive", "negative"}:
            raise TypeError("Use only the positional flags to declare these spellings.")
        if paired:
            if any(flag.count("/") != 1 or flag.endswith("/") for flag in flags):
                raise ValueError(
                    "Use one positive/negative pair per flag, or /negative."
                )
            positive, negative = zip(*(flag.split("/") for flag in flags), strict=True)
            if any(positive) and not all(positive):
                raise ValueError("Use either pairs or only negative flags throughout.")
            flags = positive if all(positive) else ()
            settings["positive"] = bool(flags)
            settings["negative"] = negative[0] if len(negative) == 1 else negative
        else:
            negative = ()
        names = set(flags + negative)
        if len(names) != len(flags) + len(negative):
            raise ValueError("Use distinct option names.")
        if names & {
            "-h",
            "--help",
            "--version",
            "--completion",
            "--install-completion",
            "--traceback",
            "--no-input",
        }:
            raise ValueError("Choose flags that are not reserved by the CLI.")
        settings["names"] = flags
    elif flags:
        if "names" in settings:
            raise TypeError("Use positional flags or names, not both.")
        if settings.get("positive") is False:
            if "negative" in settings:
                raise TypeError("Declare negative flags only once.")
            settings["negative"] = flags[0] if len(flags) == 1 else flags
        else:
            settings["names"] = flags
    return _input_decorator({name: Option(**settings)})


@overload
def prompts(**labels: str) -> Callable[[_Function], _Function]: ...


@overload
def prompts(
    name: str, label: str, /, *, hide_input: bool = False, confirmation: bool = False
) -> Callable[[_Function], _Function]: ...


def prompts(*args, **labels) -> Callable[[_Function], _Function]:
    """Label public options, or give one name and label with explicit prompt settings."""
    from hug._sensitive import _hide_default

    settings = {}
    if args:
        if len(args) != 2 or not isinstance(args[0], str):
            raise ValueError("Supply a parameter name and prompt label.")
        if labels.keys() - {"hide_input", "confirmation"} or any(
            type(value) is not bool for value in labels.values()
        ):
            raise ValueError("Use booleans for hide_input and confirmation only.")
        settings, labels = labels, {args[0]: args[1]}
    if not labels:
        raise ValueError("Supply at least one prompt label.")
    for name, label in labels.items():
        if _hide_default(name) and not settings.get("hide_input"):
            raise ValueError(f"{name}: use hide_input=True for sensitive input.")
        if type(label) is not str or not label.strip() or not label.isprintable():
            raise ValueError(f"{name}: use a printable, single-line prompt label.")
    return _input_decorator(
        {name: Option(prompt=label, **settings) for name, label in labels.items()}
    )


@overload
def argument(name: _Function, /) -> _Function: ...


@overload
def argument(
    name: str | None = None, **settings
) -> Callable[[_Function], _Function]: ...


def argument(
    name: str | _Function | None = None, **settings
) -> _Function | Callable[[_Function], _Function]:
    """Describe a positional CLI input without changing the Python signature."""
    if inspect.isfunction(name) and not settings:
        return argument()(name)
    return _input_decorator({name: Argument(**settings)})


@dataclass(frozen=True, slots=True)
class _Count:
    option: Option
    minimum: int
    maximum: int | None


def count(
    name: str | None = None,
    short: str | None = None,
    *,
    minimum: int = 0,
    maximum: int | None = None,
    help: str = "",
    env: str | tuple[str, ...] | None = None,
) -> Callable[[_Function], _Function]:
    """Count occurrences of a named switch within inclusive integer limits.

    @hug.count("verbose", "-v") accepts -vv and --verbose. For one parameter
    use @hug.count("-v"). Omit the Python default to require the switch.
    """
    if isinstance(name, str) and name.startswith("-"):
        if short is not None:
            raise TypeError("Supply the short flag only once.")
        name, short = None, name
    if (
        type(minimum) is not int
        or minimum < 0
        or (maximum is not None and type(maximum) is not int)
    ):
        raise ValueError("Use nonnegative integer limits for count.")
    _validate_limits((minimum, maximum), "count")
    marker = Option(short, count=True, help=help, env=env)
    return _input_decorator({name: _Count(marker, minimum, maximum)})


def bounds(**limits: _Limits) -> Callable[[_Function], _Function]:
    """Constrain int and float CLI inputs to inclusive (lower, upper) pairs.

    Use None for an open end, e.g. @hug.bounds(age=(18, None)). The command
    rejects values outside the range. Direct Python calls are unchanged.
    """
    from ._invariants import Range

    if not limits:
        raise ValueError("Specify at least one parameter for bounds.")
    markers = {}
    for name, pair in limits.items():
        _validate_limits(pair, name)
        markers[name] = Range(ge=pair[0], le=pair[1])
    return _input_decorator(markers)


@dataclass(frozen=True, slots=True)
class _Parser:
    parser: Callable[[str], object]


def parse(
    parser: Callable[[str], object], /, *names: str
) -> Callable[[_Function], _Function]:
    """Parse named CLI inputs with one synchronous converter, preserving their types.

    For example, @hug.parse(parse_color, "foreground", "background") leaves
    the Python function and its positional and named inputs unchanged.
    """
    if not names or any(not isinstance(name, str) for name in names):
        raise TypeError("Specify one or more parameter names for parse.")
    if len(set(names)) != len(names):
        raise ValueError("Use distinct parameter names for parse.")
    _validate_hook(parser)
    return _input_decorator(dict.fromkeys(names, _Parser(parser)))
