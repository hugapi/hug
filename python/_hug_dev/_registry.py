"""Record authored interfaces in the declaring module, leaving functions alone."""

import inspect
import sys
from collections.abc import Awaitable, Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field, replace
from functools import partial
from types import MappingProxyType, ModuleType
from typing import (
    Annotated,
    Any,
    Literal,
    TypedDict,
    TypeVar,
    Unpack,
    get_args,
    get_origin,
)
from weakref import WeakSet, WeakValueDictionary, ref

from hug._group import Entry, Group, Inclusion

from ._argument import (
    Argument,
    Option,
    OptionPlan,
    _claimed_cli,
    _declared_cli,
    _grouped_cli,
    settled,
)
from ._unset import UNSET

_F = TypeVar("_F", bound=Callable)
_Output = Literal["json"] | Callable[[Any], str | Awaitable[str]] | None
_Defaults = Mapping[str, str | int | float | bool | None]
_Include = list[str] | tuple[str, ...]
_StreamFormat = Literal["ndjson", "sse", "binary"]
_HTTP = ("get", "post", "put", "patch", "delete", "head", "options")
_METHODS = {
    **{kind: (kind.upper(),) for kind in _HTTP},
    "page": ("GET", "POST"),
    **{kind: (kind.upper(),) for kind in ("cli", "desktop", "web", "tui", "mcp")},
    "stream": ("GET",),
    "stream_post": ("POST",),
    "ui": ("GET", "POST"),
}


class _StreamOptions(TypedDict, total=False):
    """Named options shared by the method decorators."""

    provide: Mapping[str, Callable] | None
    tags: tuple[str, ...] | list[str]
    operation_id: str | None
    summary: str
    description: str
    security: Mapping[str, Mapping[str, Any]]
    openapi_extra: Mapping[str, Any]
    callbacks: Mapping[str, Any]
    heartbeat: float | None
    max_body_size: int
    requires: Callable | tuple[Callable, ...]
    inputs: Mapping[
        str,
        Literal["body", "embedded", "form", "query", "header", "cookie"]
        | tuple[Literal["header", "cookie", "query"], str]
        | tuple[Literal["body"], Literal[""]],
    ]


class _Operation(_StreamOptions, total=False):
    args: Mapping[str, Any]
    output: Callable
    versions: int | str | range | tuple[int | str, ...] | list[int | str] | None
    examples: str
    deprecated: bool
    timeout_ms: int | None
    status: int
    responses: Mapping[int, Any]
    request_examples: Mapping[str, Any]
    response_examples: Mapping[str, Any]
    response_model: Any
    exclude_unset: bool
    auto_head: bool
    response_headers: Mapping[str, str]
    media_type: str | None


_Markup = Literal["rich", "markdown"]


def _validate_env_prefix(prefix):
    if prefix is not None and (
        not isinstance(prefix, str) or not prefix.isascii() or not prefix.isidentifier()
    ):
        raise ValueError("Use an environment prefix such as APP.")


def _validate_options_metavar(options_metavar):
    if (
        not isinstance(options_metavar, str)
        or not options_metavar.strip()
        or not options_metavar.isprintable()
    ):
        raise ValueError("Use a printable options_metavar.")


def _validate_help(description, epilog, markup):
    if any(
        value is not None and not isinstance(value, str)
        for value in (description, epilog)
    ):
        raise TypeError("Use text for command help and epilog.")
    if markup not in (None, "rich", "markdown"):
        raise ValueError("Choose markup='rich', 'markdown' or None.")


def _validate_presentation(hidden, deprecated, panel, short_help):
    if short_help is not None and (
        not isinstance(short_help, str) or not short_help.isprintable()
    ):
        raise ValueError("Use a single printable line for short_help.")
    if type(hidden) is not bool:
        raise TypeError("Use a boolean hidden setting.")
    if type(deprecated) is not bool:
        raise TypeError("Use a boolean deprecated setting.")
    if panel is not None and (
        type(panel) is not str or not panel.strip() or not panel.isprintable()
    ):
        raise ValueError("Use a printable, single-line command panel name.")


@dataclass(frozen=True, slots=True)
class _CommandSection:
    help: str = ""
    epilog: str | None = None
    markup: _Markup | None = None
    reflow: bool = False
    summary: str | None = None
    hidden: bool = False
    options_metavar: str = "[OPTIONS]"
    panel: str | None = None
    deprecated: bool = False


@dataclass(frozen=True, slots=True)
class Registration:
    kind: str
    name: str
    function: Callable = field(repr=False)
    include: tuple[str, ...] | None
    defaults: _Defaults = field(repr=False)
    output: _Output = field(repr=False)
    line: int
    template: str | None = None
    module_file: str | None = None
    provide: Mapping[str, Callable] = field(default_factory=dict, repr=False)
    timeout_ms: int | None = None
    title: str | None = None
    button: str | None = None

    declaring_namespace: dict = field(default_factory=dict, repr=False, compare=False)
    context_parents: tuple[str, ...] = field(default=(), repr=False, compare=False)
    static: bool | None = None
    generate: Callable | None = None
    grouped: bool = False
    aliases: tuple[str, ...] = ()
    callbacks: tuple[Callable, ...] = ()
    tags: tuple[str, ...] = ()
    operation_id: str | None = None
    summary: str | None = None
    description: str | None = None
    path_aliases: tuple[str, ...] = ()
    status: int = 200
    media_type: str | None = None
    response_headers: Mapping[str, str] = field(default_factory=dict)
    responses: Mapping = field(default_factory=dict)
    security: Mapping = field(default_factory=dict)
    group_checks: tuple[Callable, ...] = field(default=(), repr=False)
    response_model: Any = None
    exclude_unset: bool = False
    max_body_size: int = 65536
    heartbeat: float | None = None
    auto_head: bool | None = None
    openapi_extra: Mapping = field(default_factory=dict)
    openapi_callbacks: Mapping = field(default_factory=dict)
    request_examples: Mapping = field(default_factory=dict)
    response_examples: Mapping = field(default_factory=dict)
    validation_status: int = 400
    inherit_status: bool = True
    inherit_limit: bool = True
    inputs: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    stream_format: _StreamFormat = "ndjson"
    examples: str | None = None
    deprecated: bool = False
    version: int | None = None
    # Original decorator path, retained through nested mounts. A literal
    # /v2/ in the path is not the segment introduced by versions=.
    version_route: str = ""
    unversioned_only: bool = False

    args: Mapping[str, Any] = field(default_factory=dict, repr=False)
    command_options: Mapping = field(default_factory=dict, repr=False)
    command_result: str | None = None
    command_inherit_stdout: bool = False
    result_origin: str = "result='status'"
    command_version: str | None = None
    command_panel: str | None = None
    command_help: str | None = None
    command_help_option: bool = True
    command_short_help: str | None = None
    command_options_metavar: str | None = None
    command_epilog: str | None = None
    command_markup: _Markup | None = None
    command_reflow: bool = False
    command_env_prefix: str | None = None
    command_hidden: bool = False
    command_show_extra: bool | str = False
    command_sections: tuple[_CommandSection, ...] = ()
    # Negative indexes count from the selected command. Prefixing a path
    # therefore keeps each included group's hooks on the same context.
    callback_scopes: tuple[int, ...] = ()
    finishers: tuple[tuple[int, Callable], ...] = field(default=(), repr=False)
    command_response: tuple | Literal["ambiguous"] | None = field(
        default=None, repr=False
    )
    command_requires: frozenset[str] = field(default_factory=frozenset, repr=False)
    command_positional_collections: bool = False
    command_public_choices: tuple[str, ...] | None = None
    # Settings that only one of the two command runners has.
    command_rich: bool = False
    command_elsewhere: tuple[str, ...] = ()

    @property
    def version_prefix(self):
        return self.name.removesuffix(f"/v{self.version}{self.version_route}")

    @property
    def streaming(self):
        return self.kind in ("stream", "stream_post")

    @property
    def http_kind(self):
        return _METHODS[self.kind][0].lower() if self.streaming else self.kind

    @property
    def http(self):
        return self.kind in (*_HTTP, "page", "ui") or self.streaming

    @property
    def action(self):
        if self.http:
            return "dev"
        return "command" if self.kind == "cli" else "ui"

    @property
    def cli_output(self) -> str:
        if callable(self.output):
            return "custom"
        return "json" if self.output is not None else "auto"


class _RouteError(ValueError):
    """A route declaration could not bind its parameters."""


class _RegistrationConflict(ValueError):
    """Keep registration locations separate from the local exception message."""

    def __init__(self, message, previous, entry, method=None):
        filename = entry.module_file
        self.previous_file = previous.module_file
        first, second = previous.line, entry.line
        if filename and self.previous_file and filename != self.previous_file:
            message += f" See {self.previous_file}:{first} and {filename}:{second}."
        super().__init__(message)
        self.filename = filename
        self.first = first
        self.second = second
        self.method = method


def bindings(module: ModuleType | Group) -> tuple[Registration, ...]:
    """Return a snapshot without triggering module-level attribute hooks."""
    if isinstance(module, Group):
        entries = tuple(_operations(module))
    else:
        entries = tuple(vars(module).get("__hug_bindings__", ()))
    if not any(entry.kind == "cli" for entry in entries):
        return entries
    from ._response import command_bindings

    return command_bindings(entries)


def declarations(module):
    """Include unmounted declarations only for discovery and exposure guards."""
    return bindings(module) + tuple(vars(module).get("__hug_group_entries__", ()))


def _tags(values):
    if isinstance(values, str):
        raise TypeError("Supply a sequence of tags.")
    result = tuple(values)
    if not all(isinstance(tag, str) and tag.strip() for tag in result):
        raise ValueError("Use a nonempty string for each tag.")
    return result


def _selection(include):
    if include is None:
        return None
    if not isinstance(include, (list, tuple)):
        raise TypeError("Use a list or tuple of public field names for include.")
    if any(type(key) is not str or not key or key.startswith("_") for key in include):
        raise ValueError("Only public field names are allowed in include.")
    if len(set(include)) != len(include):
        raise ValueError("Remove duplicate fields from include.")
    return tuple(include)


def _route_paths(paths):
    if (
        not paths
        or len(paths) > 64
        or any(
            type(path) is not str
            or not path.startswith("/")
            or any(c.isspace() for c in path)
            for path in paths
        )
        or len(set(paths)) != len(paths)
    ):
        raise ValueError("Use one to 64 distinct route paths starting with '/'.")
    return paths


def _version_number(value):
    if isinstance(value, int) and not isinstance(value, bool):
        number = int.__int__(value)
        if 0 <= number <= 999_999_999:
            return number
    if (
        type(value) is str
        and 1 <= len(value) <= 9
        and value.isascii()
        and value.isdecimal()
    ):
        return int(value)
    raise ValueError("Choose nonnegative integer versions of at most nine digits.")


def _versions(versions, *, route=False):
    if versions is not None:
        if isinstance(versions, (int, str)):
            versions = (versions,)
        if (
            not isinstance(versions, (list, tuple, range))
            or not 1 <= len(versions[:101]) <= 100
        ):
            raise ValueError("Choose 1 to 100 versions.")
        if route and any(v is None for v in versions):
            raise ValueError(
                "None in versions is a Hug 2 wildcard. List supported versions explicitly and use False for the bare route."
            )
        versions = tuple(
            None if route and v is False else _version_number(v) for v in versions
        )
        if route and len(set(versions)) != len(versions):
            raise ValueError("Choose distinct route versions.")

    return versions


def _public_metadata(value):
    """Take an independent JSON snapshot of explicitly published metadata."""
    if value is None:
        return {}
    import json

    if not isinstance(value, Mapping) or not all(
        isinstance(k, str) and k for k in value
    ):
        raise TypeError("Use an OpenAPI mapping with nonempty string keys.")
    return json.loads(json.dumps(dict(value), allow_nan=False))


def _extensions(value):
    extra = _public_metadata(value)
    if any(not key.startswith("x-") or key.startswith("x-hug-") for key in extra):
        raise ValueError("Use x- extensions outside the reserved x-hug- namespace.")
    return extra


def _schemas(values):
    import re

    result = {}
    for name, schema in (values or {}).items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", name):
            raise ValueError("Use an OpenAPI component name for each schema.")
        result[name] = schema if isinstance(schema, type) else _public_metadata(schema)
    return result


def with_automatic_heads(plans, *, other_heads=()):
    """Reuse the checked GET plan. Explicit HEAD always takes precedence."""
    plans = tuple(plans)
    explicit = {e.name for e, _ in plans if e.kind == "head"}
    explicit.update(other_heads)
    for entry, plan in plans:
        yield entry, plan
        if entry.kind == "get" and entry.auto_head and entry.name not in explicit:
            yield (
                replace(
                    entry,
                    kind="head",
                    operation_id=None,
                    examples=None,
                    openapi_callbacks={},
                    response_examples={},
                ),
                plan,
            )


def _remember_providers(function, providers):
    # Retain required names across module and group boundaries, never the
    # provider itself. Each CLI still needs its own explicit authority.
    target = getattr(function, "__func__", function)
    previous = getattr(target, "__hug_provider_inputs__", frozenset())
    target.__hug_provider_inputs__ = previous.union(providers)


def _declared_command(function, registration=None, *, rename=False, standalone=False):
    """Select the original CLI policy before applying any group defaults."""
    from ._surfaces import check_policy

    label = getattr(function, "__name__", type(function).__name__)
    module = sys.modules.get(getattr(function, "__module__", None))
    matches = (
        [
            item
            for item in bindings(module)
            if item.kind == "cli" and item.function is function
        ]
        if module
        else []
    )
    if not matches:
        # wraps normally copies the function dictionary, but updated=()
        # keeps only the link. Never transfer authority through either form.
        def declared(fn):
            required = getattr(fn, "__hug_cli_providers__", ())
            target = getattr(fn, "__func__", fn)
            return _declared_cli.get(id(target)) is target or bool(
                required
                and (
                    registration is None or not required.issubset(registration.provide)
                )
            )

        if declared(inspect.unwrap(function, stop=declared)):
            raise ValueError(
                f"{label}: cannot recover the declared CLI policy. "
                "Apply @hug.cli outside the wrapper in the defining module "
                "or include the declaring group."
            )
    if len(matches) > 1:
        raise ValueError(
            f"Ambiguous CLI declarations for {label}. Use distinct functions."
        )
    if not matches:
        if registration is None:
            raise ValueError(f"Declare {label} with @hug.cli before including it.")
        return registration
    original = matches[0]
    check_policy(module, function, original)
    if registration is None or standalone:
        return original
    if any(
        original.provide[key] is not registration.provide[key]
        for key in original.provide.keys() & registration.provide.keys()
    ):
        raise ValueError(f"{label}: cannot replace a declared CLI provider.")
    override = (
        registration.output is not None or registration.command_result is not None
    )
    return replace(
        original,
        name=registration.name if rename else original.name,
        defaults=MappingProxyType({**original.defaults, **registration.defaults}),
        command_options=MappingProxyType(
            {**original.command_options, **registration.command_options}
        ),
        provide=MappingProxyType({**original.provide, **registration.provide}),
        output=registration.output if override else original.output,
        command_result=registration.command_result
        if override
        else original.command_result,
        aliases=registration.aliases or original.aliases,
        command_env_prefix=registration.command_env_prefix
        or original.command_env_prefix,
        command_hidden=registration.command_hidden or original.command_hidden,
        command_help_option=original.command_help_option
        and registration.command_help_option,
        # Re-registering a function requires a fresh disclosure opt-in.
        command_show_extra=registration.command_show_extra,
        callbacks=registration.callbacks + original.callbacks,
    )


def _check_status(entry, hint, owner):
    if entry.command_result != "status":
        return
    # Registration must not evaluate postponed expressions. Resolve simple
    # aliases from the defining namespace and defer dynamic hints to planning.
    if isinstance(hint, str):
        import ast

        from ._signatures import _annotation

        try:
            expr = ast.parse(hint, mode="eval").body
            if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
                expr = ast.parse(expr.value, mode="eval").body
            hint = _annotation(expr, {}, getattr(entry.function, "__globals__", {}))
        except (SyntaxError, TypeError, ValueError, RecursionError):
            return
    if get_origin(hint) is Annotated:
        hint = get_args(hint)[0]
    if get_origin(hint) is Literal and all(type(v) is bool for v in get_args(hint)):
        return
    if (
        hint is None
        or get_origin(hint) is not None
        or (
            isinstance(hint, type)
            and hint is not bool
            and hint is not Any
            and hint is not inspect.Signature.empty
        )
    ):
        raise TypeError(
            f"Command {entry.name!r} requires bool for {owner}. Use result='data' to print its value."
        )


def _register(
    kind,
    name,
    *,
    component=None,
    defaults=None,
    output=None,
    include=None,
    template=None,
    static=None,
    generate=None,
    provide=None,
    timeout_ms=None,
    title=None,
    button=None,
    group=None,
    aliases=(),
    callback=None,
    tags=(),
    operation_id=None,
    summary=None,
    description=None,
    status=200,
    media_type=None,
    response_headers=None,
    responses=None,
    security=None,
    response_model=None,
    exclude_unset=False,
    request_examples=None,
    response_examples=None,
    max_body_size=UNSET,
    auto_head=None,
    heartbeat=None,
    openapi_extra=None,
    callbacks=None,
    inputs=None,
    stream_format="ndjson",
    requires=None,
    versions=None,
    command_options=None,
    command_result=None,
    command_batch=None,
    command_version=None,
    command_panel=None,
    command_env_prefix=None,
    command_hidden=False,
    command_show_extra=False,
    command_help=None,
    command_help_option=True,
    command_short_help=None,
    command_options_metavar=None,
    command_epilog=None,
    command_markup=None,
    args=None,
    examples=None,
    deprecated=False,
    command_shared=None,
    command_rich=False,
    command_elsewhere=(),
):
    if kind == "cli":
        if type(command_help_option) is not bool:
            raise TypeError("Use a boolean help_option setting.")
        if type(command_show_extra) is not bool:
            import re

            if type(command_show_extra) is not str or not re.fullmatch(
                r"--[a-zA-Z][a-zA-Z0-9]*(?:-[a-zA-Z0-9]+)*", command_show_extra
            ):
                raise TypeError(
                    "Use a boolean or one public long option for show_extra."
                )
        if command_options_metavar is not None:
            _validate_options_metavar(command_options_metavar)
        _validate_help(command_help, command_epilog, command_markup)
        _validate_env_prefix(command_env_prefix)
        _validate_presentation(
            command_hidden, deprecated, command_panel, command_short_help
        )
    inherit_limit = max_body_size is UNSET
    if inherit_limit:
        max_body_size = (
            group.max_body_size
            if group is not None and kind in ("post", "put", "patch", "stream_post")
            else 65536
        )
    if kind not in ("post", "put", "patch", "stream_post") and max_body_size != 65536:
        raise ValueError("Use max_body_size on POST, PUT or PATCH routes.")
    if type(max_body_size) is not int or not 1 <= max_body_size <= 64 * 1024**2:
        raise ValueError("Use a max_body_size from 1 byte to 64 MiB.")
    if auto_head is not None and (kind != "get" or type(auto_head) is not bool):
        raise ValueError("Use auto_head=True or False on GET routes.")
    if heartbeat is not None and (
        kind not in ("stream", "stream_post") or stream_format != "sse"
    ):
        raise ValueError("Use heartbeat only on SSE streams.")
    if heartbeat is not None and (
        type(heartbeat) not in (int, float) or not 0.001 <= heartbeat <= 86400
    ):
        raise ValueError("Use a heartbeat from 0.001 to 86400 seconds.")
    extra = _extensions(openapi_extra)
    outbound = _public_metadata(callbacks)
    if type(stream_format) is not str or stream_format not in (
        "ndjson",
        "sse",
        "binary",
    ):
        raise ValueError("Use format='ndjson', format='sse' or format='binary'.")
    if type(status) is not int or not 200 <= status <= 599:
        raise ValueError("Use a final HTTP status code from 200 to 599.")
    if media_type is not None or response_headers:
        from ._response import validate_declarations

        validate_declarations(status, media_type, response_headers)
    if callback is not None and not callable(callback):
        raise TypeError("Use a callable command callback.")
    if isinstance(aliases, str) or isinstance(tags, str):
        raise TypeError("Use a sequence for aliases and tags.")
    if operation_id is not None:
        _word(operation_id)
    for text in (summary, description):
        if text is not None and (not isinstance(text, str) or not text.strip()):
            raise ValueError("Use nonempty text for summary and description.")
    sources = {}
    for key, source in (inputs or {}).items():
        if isinstance(key, str) and isinstance(source, str):
            if source in ("form", "embedded"):
                if kind not in (
                    "post",
                    "put",
                    "patch",
                    "stream_post",
                ) or key.startswith("_"):
                    raise ValueError(
                        "Declare form or embedded inputs only on public body fields."
                    )
                sources[key] = (source, "")
                continue
            if source == "body":
                source = ("body", "")
            elif source in ("query", "cookie", "header"):
                source = (source, key.replace("_", "-") if source == "header" else key)
        if (
            isinstance(key, str)
            and not key.startswith("_")
            and isinstance(source, tuple)
            and len(source) == 2
        ):
            if source in (("body", ""), ("query", ""), ("cookie", ""), ("header", "")):
                sources[key] = source
                continue
            if source[0] in ("header", "cookie", "query"):
                sources[key] = (source[0], _word(source[1]))
                continue
        raise ValueError(
            "Map public inputs to ('header', name), ('cookie', name), "
            "('query', name) or ('body', '')."
        )

    if timeout_ms is not None and (
        type(timeout_ms) is not int or not 1 <= timeout_ms <= 2_147_483_647
    ):
        raise ValueError("Use an integer from 1 to 2147483647 or None for timeout_ms.")
    providers = dict(provide or {})
    if any(
        not isinstance(key, str) or not key.startswith("_") or not callable(fn)
        for key, fn in providers.items()
    ):
        raise ValueError("Bind providers to private parameters such as _actor.")
    selection = _selection(include)
    paths = None
    if kind in _HTTP and type(name) is tuple:
        paths = _route_paths(name)
        if len(paths) > 1 and operation_id:
            raise ValueError("Omit operation_id for multiple paths.")
        name = paths[0]
    if (
        kind in (*_HTTP, "page", "ui", "stream", "stream_post")
        and not (kind in _HTTP and name is None)
        and (not isinstance(name, str) or not name.startswith("/"))
    ):
        raise ValueError("A route path must start with '/'.")
    if kind in _HTTP and output is not None and not callable(output):
        raise TypeError("Use an HTTP output formatter.")
    if output is str:
        pass  # str accepts one argument but has no inspectable signature.
    elif callable(output):
        try:
            inspect.signature(output).bind(object())
        except (TypeError, ValueError):
            raise ValueError(
                "Use a CLI formatter that accepts one public result."
            ) from None
    elif output is not None and (type(output) is not str or output != "json"):
        raise ValueError("Use output='json', pass a formatter or omit output.")
    if defaults is not None and not isinstance(defaults, Mapping):
        raise ValueError("Use a mapping for CLI defaults.")
    values = {} if defaults is None else dict(defaults)
    for key, value in values.items():
        if type(key) is not str or (
            value is not None and type(value) not in (str, int, float, bool)
        ):
            raise ValueError("Use parameter names and scalar values for CLI defaults.")
    overrides = MappingProxyType(values)
    if command_result not in (None, "status", "silent", "stdout", "data") or (
        command_result is not None and output is not None
    ):
        raise ValueError(
            "Choose one result policy ('status', 'silent', 'stdout', 'data') or an output formatter."
        )
    if command_options is not None and (
        not isinstance(command_options, Mapping)
        or any(
            not isinstance(key, str) or not isinstance(option, (Argument, Option))
            for key, option in command_options.items()
        )
    ):
        raise TypeError("Map CLI parameter names to Option or Argument.")
    command_options = MappingProxyType(
        {key: settled(option) for key, option in (command_options or {}).items()}
    )

    from ._local_calls import hooks, raw

    if args is not None and (
        not isinstance(args, Mapping)
        or len(args) > 513
        or any(
            type(key) is not str or not key.isidentifier() or key.startswith("_")
            for key in args
        )
    ):
        raise ValueError("Use args= with public parameter names or 'return'.")
    annotations = MappingProxyType(dict(args) if args is not None else {})
    checks = hooks(requires)
    if not all(callable(check) for check in checks):
        raise TypeError("Use callable requirements.")
    versions = _versions(versions, route=kind in _HTTP)
    if versions and len(versions) > 1 and operation_id:
        raise ValueError(
            "Choose distinct operation IDs or omit operation_id for multiple versions."
        )
    if examples is not None and (kind not in _HTTP or not isinstance(examples, str)):
        raise ValueError(
            "Use a URL-encoded string for HTTP examples= or @hug.example for typed cases."
        )

    def attach(function: _F) -> _F:
        if isinstance(function, partial):
            raise TypeError(
                "Register the original function so all inputs and policies are visible. Use functools.partial with hug.call."
            )
        original = function
        if component is not None:
            from ._ui import fallback_page

            function = fallback_page(function, *component)
        function = raw(function)
        if getattr(function, "__hug_effect__", False):
            raise TypeError("Register a business function, not a managed operation.")
        if not callable(function):
            raise TypeError("Register a callable.")
        target = getattr(function, "__func__", function)
        if (
            kind == "cli"
            and (providers or checks)
            and not inspect.isfunction(target)
            and (
                not hasattr(target, "__dict__")
                or type(target).__setattr__ is not object.__setattr__
            )
        ):
            raise TypeError(
                "Use a Python function or method for CLI provide= or requires=."
            )
        if annotations:
            # Non-HTTP interfaces can be mounted without the route. Keep
            # at most one requirement per field, even across app factories.
            if not inspect.isfunction(target):
                raise TypeError("Use args= on a Python function or method.")
            shared = dict(getattr(target, "__hug_http_args__", {}))
            for key, hint in annotations.items():
                if shared.setdefault(key, hint) is not hint:
                    # No single annotation can satisfy conflicting routes.
                    shared[key] = object()
            if len(shared) > 513:
                raise ValueError("Use up to 512 HTTP inputs and one return type.")
        if (
            command_version is not None
            and "version" in inspect.signature(function).parameters
        ):
            raise ValueError(
                "Rename the version parameter or omit @hug.cli(version=...)."
            )
        label = getattr(function, "__name__", None) if name is None else name
        if kind in _HTTP and name is None:
            label = "/" + label
        if not isinstance(label, str) or not label or any(c.isspace() for c in label):
            raise ValueError("Provide a nonempty command name or path without spaces.")

        # Imported functions belong to the app that binds them. Do not retain frames.
        if command_batch is None:
            caller = sys._getframe(1)
            if caller.f_code is group_command.__code__:
                caller = _caller()  # Who called Group.add.
            namespace, line = caller.f_globals, caller.f_lineno
        else:
            batch, namespace, line = command_batch
        formatter = output
        if kind in _HTTP and formatter is None and media_type is None:
            formatter = namespace.get("__hug_output__")
        declared = media_type
        if (
            kind in _HTTP
            and callable(formatter)
            and isinstance(getattr(formatter, "content_type", None), str)
        ):
            if declared and declared != formatter.content_type:
                raise ValueError("Conflicting output media types.")
            declared = formatter.content_type
        entry = Registration(
            kind,
            label,
            function,
            selection,
            overrides,
            formatter,
            line,
            template,
            namespace.get("__file__"),
            MappingProxyType(providers),
            command_options=command_options,
            command_result=command_result,
            declaring_namespace=namespace,
            static=static,
            generate=generate,
            timeout_ms=timeout_ms,
            title=title,
            button=button,
            aliases=tuple(_word(a) for a in aliases),
            callbacks=(callback,) if callback is not None else (),
            tags=_tags(tags),
            operation_id=operation_id,
            summary=summary,
            description=description,
            status=status,
            media_type=declared,
            response_headers=MappingProxyType(dict(response_headers or {})),
            responses=MappingProxyType(dict(responses or {})),
            security=MappingProxyType(
                {
                    name: deepcopy(dict(scheme))
                    for name, scheme in (security or {}).items()
                }
            ),
            response_model=response_model,
            exclude_unset=exclude_unset,
            request_examples=_public_metadata(request_examples),
            response_examples=_public_metadata(response_examples),
            max_body_size=max_body_size,
            validation_status=group.validation_status if group else 400,
            inherit_limit=inherit_limit,
            auto_head=auto_head,
            heartbeat=heartbeat,
            openapi_extra=extra,
            openapi_callbacks=outbound,
            inputs=MappingProxyType(sources),
            stream_format=stream_format,
            args=annotations,
            command_version=command_version,
            command_panel=command_panel,
            command_help=command_help,
            command_help_option=command_help_option,
            command_short_help=command_short_help,
            command_env_prefix=command_env_prefix,
            command_hidden=command_hidden,
            command_show_extra=command_show_extra,
            command_options_metavar=command_options_metavar,
            command_epilog=command_epilog,
            command_markup=command_markup,
            examples=examples,
            deprecated=deprecated,
        )
        if kind == "cli" and (group is not None or command_batch is not None):
            entry = _declared_command(function, entry, rename=name is not None)
            entry = replace(
                entry,
                group_checks=(*checks, *entry.group_checks),
                command_rich=command_rich,
                command_elsewhere=command_elsewhere,
            )
        elif group is not None and checks:
            # Any reader of the group's entries sees the check of a route too.
            entry = replace(entry, group_checks=(*entry.group_checks, *checks))
        entries = (
            [entry]
            if paths is None
            else [replace(entry, name=path, path_aliases=paths) for path in paths]
        )
        if versions is not None:
            entries = [
                replace(item, unversioned_only=True)
                if v is None
                else replace(
                    item, name=f"/v{v}{item.name}", version=v, version_route=item.name
                )
                for v in versions
                for item in entries
            ]
        if command_batch is not None:
            batch.extend(entries)
            return original
        if group is None:
            if entry.command_result == "status":
                from ._signatures import shape

                _check_status(
                    entry, shape(function).return_annotation, entry.result_origin
                )
            remember = kind == "cli" and (
                overrides
                or providers
                or checks
                or command_result
                or callback is not None
                or formatter is not None
                or command_version
                or command_panel
                or command_env_prefix
                or command_hidden
                or command_show_extra
                or command_help is not None
                or not command_help_option
                or command_short_help is not None
                or command_options_metavar
                or command_epilog
                or command_markup
                or deprecated
                or aliases
            )
            if remember:
                try:
                    ref(target)
                except TypeError:
                    raise TypeError(
                        "Use a Python function for a CLI policy on a callable without weak reference support."
                    ) from None
            _extend(namespace, entries)
            if remember:
                _declared_cli[id(target)] = target
        else:
            namespace.setdefault("__hug_group_entries__", []).extend(
                _record(group, entries, command_shared)
            )
        if (
            providers
            or security
            or response_model is not None
            or include is not None
            or inputs
            or callable(formatter)
            or callback is not None
        ) and inspect.isfunction(function):
            function.__hug_protected__ = True
        if annotations:
            target.__hug_http_args__ = MappingProxyType(shared)
        if checks:
            from ._local_calls import add_checks

            # A command in a group has its check on the group's entry, where
            # hug-cli reads it. The other interfaces here ask it as well.
            command = kind == "cli" and group is not None
            add_checks(function, checks, entry=command)
            if command:
                _protect(function, guard=True)
        if group is None and providers:
            _remember_providers(function, providers)
        return original

    return attach


def cli(
    name: str | None = None,
    defaults: _Defaults | None = None,
    output: _Output = None,
    *,
    provide: Mapping[str, Callable] | None = None,
    requires: Callable | tuple[Callable, ...] | None = None,
    panel: str | None = None,
    help: str | None = None,
    help_option: bool = True,
    short_help: str | None = None,
    options_metavar: str | None = None,
    epilog: str | None = None,
    markup: _Markup | None = None,
    deprecated: bool = False,
    env_prefix: str | None = None,
    hidden: bool = False,
    show_extra: bool | str = False,
    version: str | None = None,
    result: Literal["status", "silent", "stdout", "data"] | None = None,
) -> Callable[[_F], _F]:
    """Register a command. By default its name is the Python function name."""
    if version is not None and (
        not isinstance(version, str) or not version.strip() or not version.isprintable()
    ):
        raise ValueError("Use a nonempty printable version.")
    return _register(
        "cli",
        name,
        command_result=result,
        command_version=version,
        command_panel=panel,
        command_help=help,
        command_help_option=help_option,
        command_short_help=short_help,
        command_env_prefix=env_prefix,
        command_hidden=hidden,
        command_show_extra=show_extra,
        command_options_metavar=options_metavar,
        command_epilog=epilog,
        command_markup=markup,
        deprecated=deprecated,
        defaults=defaults,
        output=output,
        provide=provide,
        requires=requires,
    )


def route(
    method: str,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register an HTTP method. GET can also opt into HEAD."""
    return _operation(None, method, path, include, options)


def _operation(group, method, path, include, options):
    """Register one HTTP operation. Automatic HEAD requires opt-in."""
    kind = method.lower()
    if kind not in _HTTP:
        raise ValueError("Choose GET, POST, PUT, PATCH, DELETE, HEAD or OPTIONS.")
    for key in options:
        if key not in _Operation.__annotations__:
            raise TypeError(f"Unknown HTTP operation option {key!r}.")
    unset = options.get("exclude_unset", False)
    if type(unset) is not bool:
        raise TypeError("Use exclude_unset=True or False.")
    if unset:
        from typing import get_args, get_origin

        from ._models import is_model

        model = options.get("response_model")
        if get_origin(model) is list and get_args(model):
            model = get_args(model)[0]
        if not is_model(model) or not hasattr(model, "model_fields"):
            raise ValueError("Use a Pydantic response_model with exclude_unset.")
    return _register(kind, path, include=include, group=group, **options)


def get(
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register a GET operation."""
    return route("get", path, include, **options)


def post(
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register a POST operation."""
    return route("post", path, include, **options)


def put(
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register a PUT operation."""
    return route("put", path, include, **options)


def patch(
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register a PATCH operation."""
    return route("patch", path, include, **options)


def delete(
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register a DELETE operation."""
    return route("delete", path, include, **options)


def head(
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register a HEAD operation."""
    return route("head", path, include, **options)


def options(
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    """Register an OPTIONS operation."""
    return route("options", path, include, **options)


def stream(
    path: str,
    include: _Include | None = None,
    *,
    format: _StreamFormat = "ndjson",
    method: Literal["GET", "POST"] = "GET",
    **options: Unpack[_StreamOptions],
) -> Callable[[_F], _F]:
    """Stream projected JSON as NDJSON or SSE, or yield binary chunks."""
    return _stream(None, path, include, format, method, options)


def _stream(group, path, include, stream_format, method, options):
    if not isinstance(method, str) or method.upper() not in ("GET", "POST"):
        raise ValueError("Choose GET or POST for a stream.")
    for key in options:
        if key not in _StreamOptions.__annotations__:
            raise TypeError(f"Unknown stream option {key!r}.")
    return _register(
        "stream_post" if method.upper() == "POST" else "stream",
        path,
        include=include,
        group=group,
        stream_format=stream_format,
        **options,
    )


def web(name: str | None = None) -> Callable[[_F], _F]:
    """Select a browser tool."""
    return _register("web", name)


def tui(name: str | None = None) -> Callable[[_F], _F]:
    """Select a terminal tool."""
    return _register("tui", name)


def mcp(name: str | None = None) -> Callable[[_F], _F]:
    """Select a local MCP tool."""
    return _register("mcp", name)


def ui(
    label: str | None = None,
    /,
    *,
    name: str | None = None,
    path: str | None = None,
    title: str | None = None,
    button: str | None = None,
    provide: Mapping[str, Callable] | None = None,
) -> Callable[[_F], _F]:
    """Register a form. The heading and submit label apply only to this route."""
    if sum(x is not None for x in (label, name, path)) > 1:
        raise ValueError("Choose a desktop name or one HTTP form path.")
    if isinstance(label, str) and label.startswith("/"):
        path = label
    if path is None:
        if any(value is not None for value in (title, button, provide)):
            raise ValueError("Use a /path for a registered HTTP form with options.")
        return _register("desktop", label if label is not None else name)
    for option, value in (("title", title), ("button", button)):
        if value is not None and (
            type(value) is not str or not value.strip() or not value.isprintable()
        ):
            raise ValueError(f"Use nonempty single-line text for {option}.")
    if provide is not None and (
        not isinstance(provide, Mapping) or (provide and set(provide) != {"_actor"})
    ):
        raise ValueError("Use a single _actor provider for a registered form.")
    return _register("ui", path, title=title, button=button, provide=provide)


def page(
    path: str,
    *,
    template: str | None = None,
    static: bool | None = None,
    generate: Callable | None = None,
    title: str | None = None,
    provide: Mapping[str, Callable] | None = None,
) -> Callable[[_F], _F]:
    """Register a page at a local path. Run the module with hug dev app.py.

    The factory can run again on submission. Keep writes in form actions.
    To share a section, call the same ordinary helper from multiple pages.

        def dispatch_note():
            return hug.text("Weekend orders ship Monday.")

        @hug.page("/")
        def quote():
            return hug.column(hug.form(calculate_shipping), dispatch_note())

    Use hug.site for navigation. Set provide on each page that needs a
    request provider. A shared section does not grant or enforce access.
    """
    if template is not None and (type(template) is not str or not template):
        raise ValueError("Expected a template name relative to templates/")
    if title is not None:
        if template is not None:
            raise ValueError("Set the title in the template itself.")
        if type(title) is not str or not title.strip() or not title.isprintable():
            raise ValueError("Use nonempty single-line text for title.")
    if static is not None and type(static) is not bool:
        raise TypeError("static must be True, False or None")
    if generate is not None and (
        not callable(generate) or static is False or "{" not in path
    ):
        raise ValueError("generate needs a callable and a parameterized public page")
    return _register(
        "page",
        path,
        template=template,
        title=title,
        provide=provide,
        static=static,
        generate=generate,
    )


def assets(prefix: str, *, directory: str) -> None:
    """Expose an explicit local asset directory relative to the declaring file."""
    from pathlib import Path

    namespace = sys._getframe(1).f_globals
    if not directory or any(
        not part or part.startswith(".") or ":" in part or "\\" in part
        for part in directory.split("/")
    ):
        raise ValueError("Assets need a directory relative to the application")
    root = Path(namespace["__file__"]).resolve().parent
    for part in directory.split("/"):
        root = root / part
        if root.is_symlink() or not root.is_dir():
            raise ValueError(f"Expected a local asset directory: {directory}")
    for entry in namespace.get("__hug_bindings__", ()):
        if entry.http and "{" in entry.name:
            from . import _native

            if _native.route_conflict(entry.name, entry.kind, prefix, "assets"):
                raise ValueError("A route overlaps an asset mount.")
    namespace.setdefault("__hug_assets__", []).append((prefix, str(root)))


def pwa(
    name: str,
    *,
    short_name: str | None = None,
    theme_color: str = "#225e98",
    offline: bool = False,
) -> None:
    """Offer home-screen installation for composed HTML pages on a dedicated origin.

    The public manifest always opens /. Use a stable HTTPS address. Set
    offline=True to show a connection notice on offline launches. This
    registers a root service worker and never stores pages or queues writes.
    """
    namespace = sys._getframe(1).f_globals
    if "__hug_pwa__" in namespace:
        raise ValueError("Declare hug.pwa only once in the application module.")
    if short_name is None:
        short_name = name
    for label in (name, short_name):
        if type(label) is not str or not label.strip() or not label.isprintable():
            raise ValueError("Use nonempty single-line names for hug.pwa.")
    if (
        type(theme_color) is not str
        or len(theme_color) != 7
        or not theme_color.startswith("#")
        or any(c not in "0123456789abcdefABCDEF" for c in theme_color[1:])
    ):
        raise ValueError("Use a six-digit hex theme_color such as #225e98.")
    if type(offline) is not bool:
        raise ValueError("Use True or False for the offline notice.")
    namespace["__hug_pwa__"] = (name, short_name, theme_color, offline)


def site(
    *,
    navigation: list[tuple[str, str]] | tuple[tuple[str, str], ...] = (),
    accent: str | None = None,
    font: str | None = None,
    spacing: str | None = None,
) -> None:
    """Choose navigation and styling once in the application module.

        hug.site(
            navigation=[("Quote", "/"), ("Delivery", "/delivery")],
            accent="#225e98",
            font="system",
            spacing="comfortable",
        )

    Use the exact paths of composed hug.page routes. Every visitor sees
    the menu labels and paths. Enforce access on the destination even if
    you omit its link. Omit navigation for styling alone.

    Choose a high-contrast six-digit hex accent. Fonts are system, serif,
    serif-headings and mono. Spacing is compact, comfortable or spacious.
    For composed HTML pages, the sibling .hug.toml file can add a scoped
    [_html] table with version = 1 and css = "h1 { font-family: serif }".
    """
    namespace = sys._getframe(1).f_globals
    if "__hug_site__" in namespace:
        raise ValueError("Declare hug.site only once in the application module.")
    if type(navigation) not in (list, tuple) or any(
        type(pair) not in (list, tuple)
        or len(pair) != 2
        or any(type(item) is not str for item in pair)
        for pair in navigation
    ):
        raise ValueError("Use navigation=[('Home', '/')] with text labels and paths.")
    if any(
        value is not None and type(value) is not str
        for value in (accent, font, spacing)
    ):
        raise ValueError("Use text for site accent, font and spacing.")
    namespace["__hug_site__"] = (tuple(map(tuple, navigation)), accent, font, spacing)


def prepare_site(module: ModuleType):
    """Resolve navigation against the whole entry module, even for focused inspection."""
    if "__hug_site__" not in vars(module):
        return None
    from . import _native

    pages = [b.name for b in bindings(module) if b.kind == "page" and not b.template]
    return _native.prepare_site(
        pages, *module.__hug_site__, vars(module).get("__file__")
    )


def _word(name):
    if (
        not isinstance(name, str)
        or not name
        or not name.isprintable()
        or any(c.isspace() for c in name)
    ):
        raise ValueError("Use a nonempty name without whitespace.")
    return name


# Registrations can live outside the handler's module. Standalone bindings must
# refuse to detach a function from its route or tool, even after late registration.
_registered_network = WeakValueDictionary()


def _extend(namespace, additions):
    """Check the whole inclusion before publishing any entry."""
    entries = list(namespace.get("__hug_bindings__", ()))
    for entry in additions:
        label, kind, line = entry.name, entry.kind, entry.line
        if entry.http and "{" in label:
            from . import _native

            for prefix, _ in namespace.get("__hug_assets__", ()):
                if _native.route_conflict(label, kind, prefix, "assets"):
                    raise ValueError("A route overlaps an asset mount.")
        names = (label, *entry.aliases)
        if len(set(names)) != len(names):
            raise ValueError(f"Duplicate alias for {label}")
        for previous in entries:
            if entry.operation_id and previous.operation_id == entry.operation_id:
                raise ValueError(f"Duplicate operation ID {entry.operation_id}")
            if previous.name != label:
                if kind == previous.kind == "cli":
                    previous_names = (previous.name, *previous.aliases)
                    if any(
                        a.startswith(b + " ") or b.startswith(a + " ")
                        for a in names
                        for b in previous_names
                    ):
                        raise ValueError(
                            f"A command hides a nested command: {label} and {previous.name}."
                        )
                    if set(names).isdisjoint(previous_names):
                        continue
                elif (
                    entry.http
                    and previous.http
                    and ("{" in label or "{" in previous.name)
                ):
                    from . import _native

                    if _native.route_conflict(
                        label, kind, previous.name, previous.kind
                    ):
                        raise _RegistrationConflict(
                            f"Overlapping routes at lines {previous.line} and {line}. Use distinct paths or matching parameter names for different methods.",
                            previous,
                            entry,
                        )
                    continue
                else:
                    continue
            for method in _METHODS[kind]:
                if method in _METHODS[previous.kind]:
                    raise _RegistrationConflict(
                        f"Duplicate {method} {label} at lines {previous.line} and {line}. "
                        "Give each registration a distinct name or path.",
                        previous,
                        entry,
                        method,
                    )
        entries.append(entry)
    namespace.setdefault("__hug_bindings__", []).extend(additions)
    for entry in additions:
        if (entry.http or entry.kind == "mcp") and inspect.isfunction(entry.function):
            _registered_network[id(entry.function)] = entry.function


def group_settle(group, settings):
    """Check the settings of hug-dev and keep them on the group."""
    _settle(group, **settings)


def _settle(
    group,
    *,
    prefix="",
    provide=None,
    callback=None,
    title="Hug",
    cli_help="",
    require_command=False,
    suggest_commands=True,
    completion=True,
    reflow=False,
    epilog=None,
    markup=None,
    cli_stdout="stderr",
    cli_result=None,
    finish=None,
    docs=True,
    openapi_url="/openapi.json",
    validation_status=UNSET,
    max_body_size=UNSET,
    docs_url="/docs",
    redoc_url="/redoc",
    root="swagger",
    not_found="swagger",
    auto_head=False,
    schemas=None,
    webhooks=None,
    openapi_extra=None,
):
    if cli_stdout not in ("stderr", "inherit") or not isinstance(cli_help, str):
        raise ValueError(
            "Use text for cli_help and 'inherit' or 'stderr' for cli_stdout."
        )
    _validate_help(cli_help, epilog, markup)
    group.epilog = epilog
    group.markup = markup
    if type(reflow) is not bool:
        raise TypeError("Use a boolean for reflow.")
    group.reflow = reflow
    if type(require_command) is not bool and require_command != "stderr":
        raise TypeError("Use True, False or 'stderr' for require_command.")
    if type(suggest_commands) is not bool or type(completion) is not bool:
        raise TypeError("Use booleans for suggest_commands and completion.")
    group.require_command = require_command
    group.suggest_commands = suggest_commands
    group.completion = completion
    group.cli_help = cli_help
    group.cli_stdout = cli_stdout
    if cli_result not in (None, "data", "status", "silent", "stdout"):
        raise ValueError("Use cli_result='data', 'status', 'silent' or 'stdout'.")
    group.cli_result = cli_result
    if finish is not None:
        try:
            inspect.signature(finish).bind(None)
        except (TypeError, ValueError):
            raise TypeError(
                "Use finish= with a callable accepting one result."
            ) from None
    group.finish = finish
    group.prefix = _prefix(prefix)
    group.provide = dict(provide or {})
    if any(not k.startswith("_") or not callable(v) for k, v in group.provide.items()):
        raise ValueError("Bind providers to private parameters such as _actor.")
    if callback is not None and not callable(callback):
        raise TypeError("Use a callable group callback.")
    group.callbacks = (callback,) if callback is not None else ()
    if type(auto_head) is not bool:
        raise TypeError("Use auto_head=True or False.")
    group._inherit_status = validation_status is UNSET
    group._inherit_limit = max_body_size is UNSET
    if group._inherit_status:
        validation_status = 400
    if group._inherit_limit:
        max_body_size = 65536
    if type(validation_status) is not int or validation_status not in (400, 422):
        raise ValueError("Use validation_status=400 or 422.")
    group.validation_status = validation_status
    if type(max_body_size) is not int or not 1 <= max_body_size <= 64 * 1024**2:
        raise ValueError("Use a max_body_size from 1 byte to 64 MiB.")
    group.max_body_size = max_body_size
    group.auto_head = auto_head
    group.title = title
    group.__hug_openapi__ = {
        "schemas": _schemas(schemas),
        "webhooks": _public_metadata(webhooks),
        "extra": _extensions(openapi_extra),
    }
    group.__hug_docs__ = (
        {
            "title": title,
            "version": group.version or "1.0",
            "openapi_url": openapi_url,
            "docs_url": docs_url,
            "redoc_url": redoc_url,
            "root": root,
            "not_found": not_found,
            **group.__hug_openapi__,
        }
        if docs
        else None
    )
    group._flat = []
    group._flat_size = 0


def _section(group):
    """How help presents a group."""
    if isinstance(group, CLI):
        return _CommandSection(
            help=group.cli_help or group.description,
            epilog=group.epilog,
            markup=group.markup,
            reflow=group.reflow,
            summary=group.short_help,
            hidden=group.hidden,
            options_metavar=group.options_metavar,
            panel=group.panel,
            deprecated=group.deprecated,
        )
    return _CommandSection(
        group.cli_help or group.description,
        epilog=group.epilog,
        markup=group.markup,
        reflow=group.reflow,
    )


def _joined(label, name):
    return f"{label} {name}" if label else name


def _at(group, entry, label="", prefix="", inside=False):
    """What a group adds to an operation inside it, seen from around the group."""
    if entry.kind != "cli":
        path = prefix + group.prefix
        return replace(
            entry,
            grouped=True,
            name=path if path and entry.name == "/" else path + entry.name,
            validation_status=group.validation_status
            if entry.inherit_status
            else entry.validation_status,
            inherit_status=entry.inherit_status and group._inherit_status,
            max_body_size=group.max_body_size
            if entry.inherit_limit and entry.http_kind in ("post", "put", "patch")
            else entry.max_body_size,
            inherit_limit=entry.inherit_limit and group._inherit_limit,
            auto_head=True
            if entry.kind == "get" and group.auto_head and entry.auto_head is None
            else entry.auto_head,
            provide=MappingProxyType({**group.provide, **entry.provide}),
        )
    from ._signatures import forward_signature, shape

    section = _section(group)
    for key, option in entry.command_options.items():
        if isinstance(option, OptionPlan):
            option.check_group(key)
    # Built-ins may not expose a Python signature. Resolved
    # annotations are checked again when the group builds its plan.
    if inspect.isfunction(entry.function):
        for param in forward_signature(entry.function).parameters.values():
            if get_origin(param.annotation) is Annotated:
                for marker in map(settled, get_args(param.annotation)[1:]):
                    if isinstance(marker, OptionPlan):
                        marker.check_group(param.name)
    if entry.command_result is None and entry.output is None and group.cli_result:
        entry = replace(
            entry,
            command_result=group.cli_result,
            result_origin=f"group {group.name or group.title!r} cli_result={group.cli_result!r}",
        )
    if entry.command_result == "status":
        _check_status(
            entry,
            shape(entry.function).return_annotation,
            entry.result_origin,
        )
    # A request provider cannot establish a command's identity.
    # A private default must never stand in for that decision.
    unbound = group.provide.keys() - entry.provide.keys()
    if unbound:
        parameters = inspect.signature(entry.function).parameters
        missing = sorted(unbound.intersection(parameters))
        if missing:
            raise ValueError(
                f"Command {entry.name!r} needs explicit CLI provide= "
                f"for {', '.join(missing)}. Group providers are HTTP-only."
            )

    prefix_env = entry.command_env_prefix
    if prefix_env is None and isinstance(group, CLI) and group.env_prefix:
        suffix = _joined(label, entry.name).replace(" ", "_").replace("-", "_").upper()
        prefix_env = f"{group.env_prefix}_{suffix}"
        _validate_env_prefix(prefix_env)
    scope = -1 - len(entry.name.split())
    return replace(
        entry,
        grouped=True,
        command_env_prefix=prefix_env,
        # Loaders may be declared above this registration. Recheck
        # group requirements on the final expanded command plan.
        command_requires=entry.command_requires.union(unbound),
        name=_joined(label, entry.name),
        command_sections=((section,) if label else ()) + entry.command_sections,
        command_hidden=entry.command_hidden
        or (inside and not label and section.hidden),
        command_markup=entry.command_markup or group.markup,
        command_options_metavar=entry.command_options_metavar
        or (group.options_metavar if isinstance(group, CLI) else None),
        command_reflow=entry.command_reflow or group.reflow,
        aliases=tuple(_joined(label, alias) for alias in entry.aliases),
        callbacks=group.callbacks + entry.callbacks,
        callback_scopes=(scope,) * len(group.callbacks) + entry.callback_scopes,
        finishers=entry.finishers
        + (((scope, group.finish),) if group.finish is not None else ()),
    )


def _operation_in(group, entry, label=""):
    """The complete operation of one core entry, as this group offers it."""
    found = entry.record or _recorded(entry)
    around = [(group, label, ""), *((i.group, i.name, i.prefix) for i in entry.within)]
    for at, (owner, name, prefix) in reversed(list(enumerate(around))):
        found = _at(owner, found, name, prefix, inside=at > 0)
        if at and "http" in entry.within[at - 1].hidden and found.kind == "cli":
            # Its routes stay behind, and what they withhold from a result does not.
            from ._response import command_bindings

            routes = [e for e in _operations(owner) if e.function is found.function]
            found = command_bindings([found, *(e for e in routes if e.http)])[0]
    return replace(found, group_checks=entry.requires, tags=entry.tags)


def _recorded(entry):
    """A command that came from group.add and not from a method of hug-dev."""
    line = getattr(getattr(entry.function, "__code__", None), "co_firstlineno", 0)
    return Registration("cli", entry.name, entry.function, None, {}, None, line)


def _operations(group):
    """Every operation in a group and the groups inside, in order of declaration.

    The core keeps the one record of what a group holds. This list follows it.
    """
    if group._flat_size != (size := group._size()):
        _one_group_each(group.entries("cli"))
        found = [
            _operation_in(group, entry)
            for entry in group.entries()
            if entry.record or entry.interface == "cli"
        ]
        checked = {}
        _extend(checked, found)
        _mark(found)
        group._flat, group._flat_size = checked.get("__hug_bindings__", []), size
    return group._flat


def _one_group_each(entries):
    """Two groups under one name would hide what the other one says and checks."""
    known = {}
    for entry in entries:
        for depth, inner in enumerate(entry.groups, 1):
            path = entry.path[:depth]
            if known.setdefault(path, inner) is not inner:
                raise ValueError(f"{' '.join(path)}: two of these have the same name.")


def _append(group, entries, place):
    """Check new operations against the others, and only then record them."""
    found = _operations(group)
    additions = [_operation_in(group, entry) for entry in entries]
    checked = {"__hug_bindings__": found}
    _extend(checked, additions)
    try:
        place()
    except BaseException:
        del found[len(found) - len(additions) :]
        raise
    group._flat_size = group._size()
    _mark(additions)
    _protect_all(additions, _outward(group))
    return additions


def _outward(group):
    """The groups around this one, at any distance."""
    seen, todo = {}, list(group._around)
    while todo:
        outer = todo.pop()
        if id(outer) not in seen:
            seen[id(outer)] = outer
            todo.extend(outer._around)
    return seen.values()


def _protect_all(entries, groups):
    """A group further out adds its policy before anything asks it for operations."""
    setup = any(group.callbacks or group.finish is not None for group in groups)
    guard = any(group.requires for group in groups)
    for entry in entries:
        if setup:
            _protect(entry.function)
        if guard:
            _protect(entry.function, guard=True)


def group_command(group, name, function, settings, checks, tags):
    """group.add("cli", ...) means what group.cli does."""
    if type(name) is not str:
        raise TypeError("Use text for the name of a command.")
    group.cli(name, requires=checks or None, **settings)(function)
    if tags:
        group._items[-1].tags = tags
        group._flat_size = -1  # Read the operations again, with the tags.


def group_added(group, function, checks):
    """Mark what an interface recorded without hug-dev's own methods."""
    from ._local_calls import add_checks

    groups = [group, *_outward(group)]
    if checks:
        add_checks(function, checks, entry=True)
    if checks or any(outer.requires for outer in groups):
        _protect(function, guard=True)
    if any(outer.callbacks or outer.finish is not None for outer in groups):
        _protect(function)


def _protect(function, *, guard=False):
    """Mark a function that only its group may offer.

    The core refuses the first mark. A check alone belongs to the group's entry,
    so the core lets the function be used elsewhere, as it does without hug-dev.
    """
    from ._local_calls import remember

    remember(function, "_hug_guarded" if guard else "__hug_protected__", True)


def protected(function):
    """Whether only its group may offer this, also through a wrapper of it."""
    seen = set()
    while function is not None and id(function) not in seen:
        if getattr(function, "__hug_protected__", False) or getattr(
            function, "_hug_guarded", False
        ):
            return True
        seen.add(id(function))
        function = getattr(function, "__wrapped__", None)
    return False


def _mark(additions):
    """Other ways to offer a function refuse one whose policy they would lose."""
    for registered in additions:
        target = getattr(registered.function, "__func__", registered.function)
        if (
            registered.kind == "cli"
            and inspect.isfunction(target)
            and (
                registered.defaults
                or registered.output is not None
                or registered.command_result
                or registered.command_options
                or registered.command_requires
                or registered.command_version
                or registered.command_panel
                or registered.command_env_prefix
                or registered.command_hidden
                or registered.command_show_extra
                or registered.command_help is not None
                or not registered.command_help_option
                or registered.command_short_help is not None
                or registered.command_epilog
                or registered.command_markup
                or registered.command_reflow
                or registered.deprecated
                or registered.aliases
                or registered.provide
                or registered.callbacks
                or registered.finishers
                or registered.group_checks
            )
        ):
            _grouped_cli[id(target)] = target
            if (
                registered.command_rich
                or registered.command_requires
                or registered.command_env_prefix
                or registered.provide
                or registered.callbacks
                or registered.finishers
            ):
                _claimed_cli[id(target)] = target
        if registered.callbacks or registered.finishers:
            _protect(target)
        if registered.group_checks:
            _protect(target, guard=True)
        if registered.provide:
            _remember_providers(target, registered.provide)
            if registered.kind == "cli":
                previous = getattr(target, "__hug_cli_providers__", frozenset())
                target.__hug_cli_providers__ = previous.union(registered.provide)


def _record(group, entries, settings=None):
    """Add complete operations to the core's record of this group."""
    group._open()
    added = []
    for entry in entries:
        interface = "http" if entry.http else entry.kind
        # A path can have several methods.
        name = f"{entry.kind} {entry.name}" if entry.http else entry.name
        added.append(
            Entry(
                interface,
                name,
                entry.function,
                settings or {},
                entry.group_checks,
                entry.tags,
                replace(entry, group_checks=(), tags=()),
            )
        )

    def place():
        for item in added:
            group.add(
                item.interface,
                item.name,
                item.function,
                item.settings,
                requires=item.requires,
                tags=item.tags,
                record=item.record,
            )

    return _append(group, [group._own(entry) for entry in added], place)


def group_include(group, inclusion):
    """Check everything in a group before it joins another one."""
    _prefix(inclusion.prefix)
    _operations(inclusion.group)
    found = [e for e in group._included(inclusion) if e.record or e.interface == "cli"]
    _one_group_each(group.entries("cli") + [e for e in found if e.interface == "cli"])
    checked = {"__hug_bindings__": list(_operations(group))}
    additions = [_operation_in(group, entry) for entry in found]
    _extend(checked, additions)
    _mark(additions)
    # Also what another interface added, which has no operation here.
    _protect_all(group._included(inclusion), [group, *_outward(group)])


# Groups made here for functions that were included under one name.
_collected = WeakSet()


def group_functions(group, functions, name=None):
    """Include functions that @hug.cli declared, under a name or without."""
    entries = []
    for function in functions:
        if not inspect.isfunction(function):
            raise TypeError("Include one group or @hug.cli functions.")
        entries.append(_declared_command(function))
    if name is None:
        _record(group, entries)
        return
    inner = Group(name)
    _record(inner, entries)
    for item in group._items:
        if getattr(item, "group", None) in _collected and item.name == name:
            group_include(group, Inclusion(inner, name, (), ""))
            _record(item.group, entries)
            return
    group.include(inner)
    _collected.add(inner)


def group_openapi(group) -> dict:
    """Return a fresh document, including unpublished groups."""
    from ._openapi import openapi

    return openapi(group)


def group_lifespan(group, function: _F) -> _F:
    """Run this resource around HTTP sessions of the group and its parents."""
    from ._lifespan import register

    group._open()
    return register(function, vars(group))


def group_route(
    group,
    method: str,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, method, path, include, options)


def group_get(
    group,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, "get", path, include, options)


def group_post(
    group,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, "post", path, include, options)


def group_put(
    group,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, "put", path, include, options)


def group_patch(
    group,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, "patch", path, include, options)


def group_delete(
    group,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, "delete", path, include, options)


def group_head(
    group,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, "head", path, include, options)


def group_options(
    group,
    path: str | tuple[str, ...] | None = None,
    include: _Include | None = None,
    **options: Unpack[_Operation],
) -> Callable[[_F], _F]:
    return _operation(group, "options", path, include, options)


def group_stream(
    group,
    path: str,
    include: _Include | None = None,
    *,
    format: _StreamFormat = "ndjson",
    method: Literal["GET", "POST"] = "GET",
    **options: Unpack[_StreamOptions],
) -> Callable[[_F], _F]:
    return _stream(group, path, include, format, method, options)


def _caller():
    """The frame outside Hug that declares something."""
    frame = sys._getframe(1)
    while frame.f_globals.get("__name__", "").startswith(("hug.", "_hug_cli")):
        frame = frame.f_back
    return frame


def _register_functions(group, functions, caller, *, named_only=False, publish=False):
    batch = []
    namespace = caller.f_globals
    collect = _register("cli", None, command_batch=(batch, namespace, caller.f_lineno))
    for function in functions:
        if inspect.ismethod(function) or not inspect.isfunction(
            inspect.unwrap(function)
        ):
            raise TypeError(
                "Pass Python functions to app.cli. Adapt bound methods with a function."
            )
        if named_only and function.__name__ in ("", "<lambda>"):
            continue
        collect(function)
    if batch:
        if publish:
            # Check module conflicts before _add remembers command policies.
            _extend(
                {"__hug_bindings__": list(namespace.get("__hug_bindings__", ()))},
                batch,
            )
        namespace.setdefault("__hug_group_entries__", []).extend(_record(group, batch))


# What group.cli takes here and not with hug-cli alone.
_COMMAND = {
    "defaults": "defaults",
    "panel": "command_panel",
    "help_option": "command_help_option",
    "short_help": "command_short_help",
    "options_metavar": "command_options_metavar",
    "epilog": "command_epilog",
    "markup": "command_markup",
    "deprecated": "deprecated",
    "env_prefix": "command_env_prefix",
    "hidden": "command_hidden",
    "show_extra": "command_show_extra",
    "output": "output",
    "aliases": "aliases",
    "callback": "callback",
    "provide": "provide",
}


def group_cli(group, name=None, functions=(), *, requires=None, settings):
    """Record commands for both runners. hug-cli has checked the settings it has."""
    if functions or callable(name):
        if requires is not None or settings:
            raise TypeError("Use app.cli(...)(function) for command-specific options.")
        _register_functions(group, (name, *functions), _caller())
        return name if not functions else None
    here = {key: value for key, value in settings.items() if key in _COMMAND}
    options = settings.get("options")
    extended = isinstance(options, Mapping) and any(
        getattr(option, "more", None) for option in options.values()
    )
    shared = {key: value for key, value in settings.items() if key not in _COMMAND}
    given = {_COMMAND[key]: value for key, value in here.items()}
    other = dict(shared)
    text = other.pop("description", None)
    if isinstance(other.get("help"), str):
        text = other.pop("help")
    result = other.pop("result", None)
    if result in ("data", "stdout"):
        here["result"] = shared.pop("result")
    return _register(
        "cli",
        name,
        group=group,
        requires=requires,
        command_help=text,
        command_result=None if result == "print" else result,
        command_options=other.pop("options", None),
        command_version=other.pop("version", None),
        command_shared=shared,
        command_rich=bool(here) or extended,
        command_elsewhere=tuple(other),
        **given,
    )


def group_rich(group):
    """Whether this needs the runner of hug-dev, or hug-cli has everything."""
    from ._rules import raw

    _operations(group)  # A name taken twice is a mistake for both runners.
    groups, rich = [group], False
    for entry in group.entries("cli"):
        groups += (item.group for item in entry.within)
        function = raw(entry.function)
        rich |= entry.record is not None and entry.record.command_rich
        rich |= any(
            known.get(id(function)) is function
            for known in (_declared_cli, _registered_network)
        )
    return rich or any(isinstance(item, CLI) or item._settings for item in groups)


def _prefix(value):
    if value:
        from . import _native

        _native.check_route(value, "get", None)
        if value.endswith("/"):
            raise ValueError("Omit the trailing slash from a prefix.")
    return value


class CLI(Group):
    """A script group. Print text normally and call the group to exit with its status."""

    def __init__(
        self,
        name=None,
        *,
        commands: list[Callable] | tuple[Callable, ...] | None = None,
        callback=None,
        default=None,
        cli_help="",
        short_help: str | None = None,
        env_prefix: str | None = None,
        hidden: bool = False,
        panel: str | None = None,
        deprecated: bool = False,
        options_metavar: str = "[OPTIONS]",
        require_command: bool | Literal["stderr"] = False,
        case_sensitive: bool = True,
        suggest_commands: bool = True,
        completion: bool = True,
        reflow: bool = False,
        epilog: str | None = None,
        markup: _Markup | None = None,
        version="1.0",
        requires=None,
        cli_result=None,
        finish: Callable | None = None,
    ):
        if type(case_sensitive) is not bool:
            raise TypeError("Use a boolean for case_sensitive.")
        self.case_sensitive = case_sensitive
        if default is not None:
            if require_command:
                raise ValueError("Choose default= or require_command.")
            if not inspect.isfunction(default) or inspect.signature(default).parameters:
                raise TypeError("Use a function without parameters for default=.")
        _validate_presentation(hidden, deprecated, panel, short_help)
        _validate_options_metavar(options_metavar)
        _validate_env_prefix(env_prefix)
        self.env_prefix = env_prefix
        self.hidden = hidden
        self.panel = panel
        self.deprecated = deprecated
        self.short_help = short_help
        self.options_metavar = options_metavar
        self.default = default
        super().__init__(
            "" if name is None else name,
            callback=callback,
            cli_help=cli_help,
            require_command=require_command,
            suggest_commands=suggest_commands,
            completion=completion,
            reflow=reflow,
            epilog=epilog,
            markup=markup,
            version=version,
            requires=requires,
            cli_result=cli_result,
            finish=finish,
            cli_stdout="inherit",
        )

        if commands is not None:
            self._initial_commands(commands, sys._getframe(1))

    @classmethod
    def publish(cls, first: Callable, /, *others: Callable) -> "CLI":
        """Mount named functions as a text CLI in their defining module."""
        caller = sys._getframe(1)
        namespace = caller.f_globals
        functions = (first, *others)
        if caller.f_locals is not namespace or any(
            not inspect.isfunction(fn)
            or fn.__globals__ is not namespace
            or namespace.get(fn.__name__) is not fn
            for fn in functions
        ):
            raise ValueError(
                "Publish named functions at module level in their defining file."
            )
        declared = (
            *namespace.get("__hug_group_entries__", ()),
            *namespace.get("__hug_bindings__", ()),
        )
        if any(
            _grouped_cli.get(id(fn)) is fn
            or protected(fn)
            or hasattr(fn, "__wrapped__")
            or any(item.function is fn for item in declared)
            for fn in functions
        ):
            raise ValueError(
                "Publish plain functions only. Mount the original group to preserve its policy."
            )
        app = cls()
        _register_functions(app, functions, caller, publish=True)
        # Preserve ordinary prints for this file launcher just as CLI.main
        # does. A stdout-only result policy would drop return values.
        _extend(
            namespace,
            [replace(entry, command_inherit_stdout=True) for entry in bindings(app)],
        )
        app._close()
        return app

    def _initial_commands(self, functions, caller):
        if not isinstance(functions, (list, tuple)):
            raise TypeError("Use a list or tuple of Python functions for commands.")
        if any(protected(function) for function in functions):
            raise ValueError(
                "Mount the original group to preserve the policy of its functions."
            )
        _register_functions(self, functions, caller, named_only=True)

    def callback(self, function: _F) -> _F:
        """Declare setup before registering commands. Direct calls stay ordinary."""
        if not callable(function):
            raise TypeError("Use a callable group callback.")
        if self.callbacks:
            raise ValueError("Declare the group callback only once.")
        self._open()
        if self.commands:
            raise ValueError("Declare the callback before registering commands.")
        self.callbacks = (function,)
        return function

    @property
    def commands(self) -> Mapping[str, Callable]:
        """Snapshot of canonical names relative to this group, including nested paths."""
        return MappingProxyType(
            {e.name: e.function for e in _operations(self) if e.kind == "cli"}
        )

    def resolve_command(self, words):
        """Inspect a registered command path without parsing options or dispatching."""
        from ._commands import _command_paths, _command_words

        if isinstance(words, (str, bytes)):
            raise TypeError("Pass a sequence of command words.")
        paths, folded = _command_paths(
            bindings(self), case_sensitive=self.case_sensitive
        )
        args = _command_words(list(words), folded)
        for path, entry in paths.items():
            if tuple(args[: len(path)]) == path:
                return entry.name, entry.function, args[len(path) :]
        raise LookupError("No such command.")

    def __call__(self):
        """Run the selected command using sys.argv, just like hug.run(app)."""
        raise SystemExit(self.main())


def commands(
    name: str | None = None,
    *,
    callback=None,
    default=None,
    **settings,
) -> CLI:
    """Group commands with optional setup and a default action.

    The optional positional argument is the group name, matching hug.CLI(name)
    and hug.Group(name). Pass callback= for setup or commands=[...] to register
    functions up front. A command is required unless a default action is
    supplied. Explicit help succeeds without setup. Setup runs after
    validation, before the selected command. A function used for both setup
    and the default runs only once.
    """
    if name is not None and not isinstance(name, str):
        if callable(name):
            raise TypeError(
                "Pass callback= for group setup or commands=[...] to register commands. "
                "The optional positional argument to hug.commands() is the group name."
            )
        raise TypeError("Use a string for the group name in hug.commands().")
    if "require_command" in settings:
        raise TypeError("Use CLI() to set require_command explicitly.")
    functions = settings.pop("commands", None)
    app = CLI(
        name,
        callback=callback,
        default=default,
        require_command=default is None,
        **settings,
    )
    if functions is not None:
        app._initial_commands(functions, sys._getframe(1))
    return app


def mount(group, *, http=True, cli=True):
    """Publish the selected group in this entry module."""
    namespace = sys._getframe(1).f_globals
    if not isinstance(group, Group):
        raise TypeError("Mount an explicit hug.Group.")
    hidden = tuple(n for n, on in (("cli", cli), ("http", http)) if not on)
    if type(http) is not bool or type(cli) is not bool:
        raise TypeError("Select interfaces with http=True or cli=True.")
    # The module is the group around this one, so its name counts here.
    around = Group()
    around.include(group)
    around._items[0].hidden = hidden
    group._around.remove(around)
    selected = list(bindings(around))
    http = any(entry.http for entry in selected)
    settings = group.__hug_docs__
    if http and settings and (previous := namespace.get("__hug_docs__")):
        previous = {k: v for k, v in previous.items() if k != "bindings"}
        if previous != settings:
            raise ValueError("Configure documentation on one root group.")
    if http and any(group.__hug_openapi__.values()):
        previous = namespace.get("__hug_openapi__")
        if previous and previous != group.__hug_openapi__:
            raise ValueError("Configure OpenAPI metadata on one root group.")
    _extend(namespace, selected)
    if http and any(group.__hug_openapi__.values()):
        namespace["__hug_openapi__"] = group.__hug_openapi__
    if http:
        from ._lifespan import include

        include(namespace, group)
        if settings is not None:
            existing = namespace.get("__hug_docs__", {}).get("bindings", ())
            settings = {**settings, "bindings": (*existing, *selected)}
            namespace["__hug_docs__"] = settings
    group._close()
