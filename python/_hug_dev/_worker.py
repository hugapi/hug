"""Load one explicitly selected, trusted callable in its own interpreter."""

import importlib
import importlib.machinery
import importlib.util
import inspect
import os
import sys
from datetime import date, datetime, time
from enum import EnumType
from math import isinf, isnan
from pathlib import Path
from types import NoneType, UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from hug._check import GuaranteeError, RuleError
from hug._errors import Busy, InputError, _Corrections, _safe_message
from hug._rules import Duration, Email, NonEmpty

from ._invariants import control, control_rules, preconditions, requirements
from ._lifespan import registered, resources
from ._models import flat_form, model_kind, request_model, root_model
from ._postconditions import guarantees, postconditions
from ._projection import ProjectionError, compile_result, planning
from ._record_rules import bounds, result_bounds
from ._references import InputFields, Reference
from ._registry import UNSET, prepare_site
from ._signatures import _hide_default, _sensitive, shape
from ._signatures import signature as resolved_signature
from ._unique import Duplicate

try:
    from . import _native
except ImportError:
    _native = None

# This adapter has its own identity. Deriving it from the extension would
# silently accept a stale Python file after a partial upgrade.
_VERSION = "3.0.0-alpha.3"
_PROTOCOL = "28"


def _handshake(tag):
    version, _, protocol = tag.partition("+protocol.")
    native_version = _native.version() if hasattr(_native, "version") else "unavailable"
    native_protocol = getattr(_native, "PROTOCOL", "missing")
    if (
        version == _VERSION == native_version
        and protocol == _PROTOCOL == native_protocol
    ):
        return
    sys.exit(
        f"Expected Hug {version} protocol {protocol or 'missing'} from the CLI. "
        f"Found Python adapter {_VERSION} protocol {_PROTOCOL}, "
        f"extension {native_version} protocol {native_protocol} in {sys.executable}. "
        "Set HUG_PYTHON to the matching interpreter or reinstall its matching wheel with "
        f'"{sys.executable}" -m pip install --no-index --force-reinstall PATH_TO_WHEEL.whl'
    )


class _LocalSource(importlib.machinery.SourceFileLoader):
    # -B suppresses writes, but the normal loader can still read stale
    # timestamp-based bytecode after a same-size edit in the same second.
    def get_code(self, fullname):
        return self.source_to_code(self.get_data(self.path), self.path)


def _use_live_source(root):
    from importlib import machinery

    finder = machinery.FileFinder.path_hook(
        (machinery.ExtensionFileLoader, machinery.EXTENSION_SUFFIXES),
        (_LocalSource, machinery.SOURCE_SUFFIXES),
        (machinery.SourcelessFileLoader, machinery.BYTECODE_SUFFIXES),
    )
    # Keep the interpreter's standard library and installed packages on
    # their normal import path, including a .venv under the project.
    installed = tuple(
        Path(p)
        for p in sys.path
        if p and Path(p).is_relative_to(root) and Path(p) != root
    )

    def local(directory):
        path = Path(directory)
        if not path.is_relative_to(root) or any(
            path.is_relative_to(base) for base in installed
        ):
            raise ImportError
        return finder(directory)

    sys.path_hooks.insert(0, local)
    sys.path_importer_cache.pop(str(root), None)


def _load(path: Path):
    parent = path.parent
    parts = [] if path.name == "__init__.py" else [path.stem]
    while (parent / "__init__.py").is_file():
        parts.insert(0, parent.name)
        parent = parent.parent
    _use_live_source(parent)
    sys.path.insert(0, str(parent))
    if parent != path.parent:
        module = importlib.import_module(".".join(parts))
    else:
        spec = importlib.util.spec_from_file_location(
            "_hug_target", path, loader=_LocalSource("_hug_target", str(path))
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    if Path(module.__file__).resolve() != path:
        raise ValueError(f"Expected {path}, imported {module.__file__}")
    return module


def selected_signature(function, path, name, review):
    """Bind only explicitly selected bare inputs as text, without editing Python."""
    line, fields, names = review
    if (
        not inspect.isfunction(function)
        or function.__name__ != name
        or function.__qualname__ != name
        or function.__code__.co_firstlineno != line
        or Path(function.__code__.co_filename).resolve() != Path(path).resolve()
        or hasattr(function, "__signature__")
        or hasattr(function, "__wrapped__")
    ):
        raise ValueError(
            "The selected function changed. Check its definition and reopen."
        )
    # Review the implementation before enriching missing annotations from stubs.
    signature = shape(function)
    bare = {
        p.name
        for p in signature.parameters.values()
        if p.annotation is p.empty and p.default is p.empty
    }
    if (
        list(signature.parameters) != fields
        or bare != set(names)
        or any(name.startswith("_") or _hide_default(name) for name in names)
    ):
        raise ValueError(
            "The selected text inputs changed. Check the function and reopen."
        )
    signature = resolved_signature(function)
    return signature.replace(
        parameters=[
            p.replace(annotation=str)
            if p.name in bare and p.annotation is p.empty
            else p
            for p in signature.parameters.values()
        ]
    )


def _fields(
    signature,
    overrides,
    converters=None,
    records=None,
    *,
    patch=False,
    cli=False,
    object_defaults=None,
    codec_context=None,
    field_path=None,
    descriptions=None,
    item_descriptions=None,
    http=False,
):
    from functools import partial

    from .types import MarshmallowInputSchema, Multiple

    empty = inspect.Parameter.empty
    for name, param in signature.parameters.items():
        if param.kind not in (
            param.POSITIONAL_ONLY,
            param.POSITIONAL_OR_KEYWORD,
            param.KEYWORD_ONLY,
        ):
            prefix = "" if name.startswith("_") else f"{name}: "
            raise ValueError(
                f"{prefix}Unsupported parameter kind {param.kind}. "
                "Use functools.wraps on a forwarding decorator or declare a typed wrapper."
            )
        if name.startswith("_"):
            if param.default is empty:
                raise ValueError("Private input: supply a default or provider")
            continue
        if name in overrides:
            param = param.replace(default=overrides[name])
        from hug._prose import help_text, without_help

        key = field_path or name
        text = help_text(param.annotation, key)
        if text and descriptions is not None and not _hide_default(key):
            descriptions[key] = text
        annotation = without_help(param.annotation)
        if annotation is empty and param.default is not empty:
            annotation = type(param.default)
            if cli and annotation is list:
                raise ValueError(
                    f"{name}: cannot infer an option type from a mutable list default. "
                    f"For repeated words use {name}: list[str] | None = None. "
                    "Choose the item type explicitly."
                )
        if (
            records is not None
            and isinstance(annotation, type)
            and hasattr(annotation, "__dataclass_fields__")
        ):
            from ._records import describe

            if param.default is not empty:
                raise ValueError(f"{name}: make the record required")

            yield from describe(
                annotation,
                name,
                partial(
                    _fields,
                    codec_context=codec_context,
                    descriptions=descriptions,
                    item_descriptions=item_descriptions,
                ),
                converters,
                records,
                descriptions=descriptions,
                item_descriptions=item_descriptions,
            )
            continue
        if records is not None and get_origin(annotation) is list:
            from ._records import Rows, row_type

            if item := row_type(annotation, key, item_descriptions):
                if param.default is not empty:
                    raise ValueError(f"{name}: make the list of records required")

                rows = converters[name] = Rows(
                    item,
                    name,
                    partial(
                        _fields,
                        codec_context=codec_context,
                        descriptions=descriptions,
                        item_descriptions=item_descriptions,
                    ),
                )
                yield (
                    name,
                    "records",
                    rows.fields,
                    None,
                    param.kind == param.KEYWORD_ONLY,
                    False,
                    True,
                )
                continue
        required = param.default is empty
        if param.default is UNSET:
            if not patch:
                raise ValueError(f"{name}: use hug.UNSET only with PATCH")
            # The binder skips absent inputs. Keep the sentinel exclusively
            # in Python's default, outside the public plan and JSON schema.
            param = param.replace(default=empty)
        nullable = False
        from ._record_rules import normalize_optional

        annotation = normalize_optional(annotation)
        if get_origin(annotation) in (UnionType, Union):
            members = get_args(annotation)
            if len(members) == 2 and NoneType in members:
                annotation = without_help(next(t for t in members if t is not NoneType))
                nullable = True
                if param.default is None:
                    param = param.replace(default=empty)
        if get_origin(annotation) is list and len(get_args(annotation)) == 1:
            (item,) = get_args(annotation)
            bare = without_help(item)
            if bare is not item:
                text = help_text(item, key)
                if item_descriptions is not None and text and not _hide_default(key):
                    item_descriptions[key] = text
                annotation = list[bare]
        wrapped = isinstance(annotation, MarshmallowInputSchema)
        if wrapped and records is not None:
            annotation = annotation.schema
        model = model_kind(annotation) if records is not None else None
        if http and not wrapped:
            from datetime import timedelta

            origin = get_origin(annotation)
            args = get_args(annotation)
            if (
                root_model(annotation)
                or origin in (dict, set, Union, UnionType)
                or annotation is timedelta
                or (
                    origin is list
                    and args
                    and args[0] not in (int, str, float, bool)
                    and not model
                )
                or (origin is Literal and all(type(a) is int for a in args))
                or (
                    origin is Annotated
                    and get_origin(args[0]) in (list, set, UnionType, Union)
                )
            ):
                model = "json_value"
        if records is not None and model:
            if param.default is not empty:
                raise ValueError(
                    f"{name}: use a required model or a nullable model with default None"
                )
            if wrapped:
                from ._marshmallow import request

                schema, converters[name] = request(
                    annotation,
                    name,
                    codec_context=codec_context(name) if codec_context else None,
                )
            else:
                schema, converters[name] = request_model(
                    annotation, name, model, codec_context=codec_context
                )
            yield (
                name,
                model,
                schema,
                None,
                param.kind == param.KEYWORD_ONLY,
                nullable,
                required,
            )
            continue
        choices = []
        kind = None
        if get_origin(annotation) is Annotated:
            from ._components import TextArea
            from ._meaning import File

            annotation, *metadata = get_args(annotation)
            if any(isinstance(entry, Reference) for entry in metadata):
                if (
                    annotation is not int
                    or len(metadata) != 1
                    or param.default is not empty
                ):
                    raise ValueError(
                        f"{name}: use Annotated[int, hug.Reference(...)] with no default, "
                        "or a nullable reference with default None"
                    )
                if converters is not None:
                    converters[name] = metadata[0]
            patterns = [] if http and converters is not None else None
            rule = bounds(annotation, metadata, name, patterns=patterns)
            if patterns:
                from ._models import text_pattern

                converters[name] = text_pattern(name, patterns[0])
            if rule:
                _, kind, choices = rule
                if isinstance(metadata[0], Duration) and converters is not None:
                    converters[name] = metadata[0]
            files = [hint for hint in metadata if isinstance(hint, File)]
            if files:
                if (
                    annotation is not bytes
                    or not required
                    or nullable
                    or len(metadata) != 1
                ):
                    raise ValueError(
                        f"{name}: use a required Annotated[bytes, hug.File(max_bytes=24_000)]"
                    )
                upload = files[0]
                choices = [str(upload.max_bytes), upload.accept or ""]
                yield (
                    name,
                    "file",
                    choices,
                    None,
                    param.kind == param.KEYWORD_ONLY,
                    False,
                    True,
                )
                continue
            checks = [hint for hint in metadata if isinstance(hint, (Email, NonEmpty))]
            controls = [hint for hint in metadata if isinstance(hint, TextArea)]
            if (checks or controls) and (
                annotation is not str or len(checks) > 1 or len(controls) > 1
            ):
                raise ValueError(
                    f"{name}: choose one text rule and one control for str"
                )
            if checks:
                kind = "email" if isinstance(checks[0], Email) else "nonempty"
            if controls:
                if kind == "email":
                    raise ValueError(f"{name}: email addresses require a single line")
                choices = [str(controls[0].rows)]
                kind = "nonempty_textarea" if kind else "textarea"
        from .types import Codec, Mapping, OneOf, convert, number, wire_codec

        if isinstance(annotation, type) and issubclass(annotation, Codec):
            raise TypeError(
                f"{name}: instantiate the converter, for example hug.types.DelimitedList[int]()."
            )

        if isinstance(annotation, Multiple) and annotation.items in (
            int,
            float,
            str,
            bool,
            None,
        ):
            annotation = list[annotation.items or str]

        if (
            converters is not None
            and wire_codec(annotation)
            and not (cli and annotation is Path)
        ):
            from decimal import Decimal
            from uuid import UUID

            from .types import schema_for, uses_context

            variable = (
                codec_context(name)
                if codec_context and uses_context(annotation)
                else None
            )

            def parse(value, hint=annotation, key=field_path or name, context=variable):
                try:
                    return convert(
                        hint,
                        value,
                        context.get() if context is not None else None,
                    )
                except Exception as error:  # noqa: BLE001 - never stringify converter failures
                    from .types import _conversion_message

                    message = _conversion_message(error)
                    if not _safe_message(message):
                        message = getattr(hint, "__hug_error_text__", None)
                    if not _safe_message(message):
                        if cli and hint is UUID:
                            message = f"Invalid value for '{key}': input should be a valid UUID."
                        elif cli and hint is Decimal:
                            message = f"Invalid value for '{key}': expected a finite decimal number."
                        else:
                            message = "Invalid value."
                    raise InputError(key, message) from None

            parse.__hug_schema__ = schema_for(annotation)
            converters[name] = parse
            if isinstance(annotation, OneOf) and not isinstance(annotation, Mapping):
                choices = list(annotation.values)
            if param.default is None:
                nullable = True
                param = param.replace(default=empty)
            if annotation in (Decimal, UUID) and param.default is not empty:
                # Only the schema needs text. Omission must leave a native
                # Python value for the handler or dataclass constructor.
                if type(param.default) is annotation:
                    if annotation is Decimal and not param.default.is_finite():
                        raise ValueError(f"{name}: expected a finite Decimal default")
                    param = param.replace(default=str(param.default))
                elif name not in overrides:
                    raise ValueError(
                        f"{name}: expected a {annotation.__name__} default"
                    )
            if annotation is number and type(param.default) is int:
                param = param.replace(default=str(param.default))
            if param.default is not empty and type(param.default) is not str:
                raise ValueError(f"{name}: use a text default or omit it")
            annotation = list[str] if isinstance(annotation, Multiple) else str
        if cli and annotation is Path:
            # Transport paths as text. Only the command decides whether to
            # expand, resolve, authorize or open a path.
            converters[name] = Path
            if param.default is not empty:
                if not isinstance(param.default, Path):
                    raise ValueError(f"{name}: expected a Path default")
                param = param.replace(default=str(param.default))
            annotation = str
        # A homogeneous tuple has the same wire representation as a list.
        # The binder validates each item before we restore the Python container.
        if converters is not None and get_origin(annotation) is tuple:
            items = get_args(annotation)
            if (
                len(items) != 2
                or items[1] is not Ellipsis
                or items[0] not in (int, float, bool, str)
            ):
                raise ValueError(
                    f"{name}: use tuple[T, ...] with int, float, bool or str items"
                )
            if param.default is not empty:
                raise ValueError(
                    f"{name}: omit the tuple default or use a nullable tuple with default None"
                )
            converters[name] = tuple
            annotation = list[items[0]]
        if get_origin(annotation) is list and get_args(annotation) in (
            (int,),
            (float,),
            (bool,),
            (str,),
        ):
            if param.default is not empty:
                if cli:
                    item = get_args(annotation)[0].__name__
                    # Only the command planner restores tuple defaults. Shared
                    # projections also validate CLI fields here.
                    immutable = (
                        f" Use {name}: tuple[{item}, ...] = () for an empty sequence "
                        "or supply a tuple of defaults."
                        if object_defaults is not None and type(param.default) is list
                        else ""
                    )
                    raise ValueError(
                        f"{name}: omit the default for list[{item}] or use "
                        f"{name}: list[{item}] | None = None for an optional flag.{immutable}"
                    )
                raise ValueError(f"{name}: omit the default for list[str]")
            kind = {int: "integers", float: "floats", bool: "booleans", str: "strings"}[
                get_args(annotation)[0]
            ]
            annotation = str
        if converters is not None and isinstance(annotation, EnumType):
            from ._enums import Choices

            enum = Choices(annotation, name)
            members = enum.members
            choices = list(members)
            if name not in overrides and param.default is not inspect.Parameter.empty:
                if type(param.default) is not annotation:
                    raise ValueError(
                        f"{name}: use a member of {annotation.__name__} as the default"
                    )
                param = param.replace(default=enum.encode(param.default))
            converters[name] = members.__getitem__
            annotation = str
        if converters is not None and annotation in (date, time, datetime):
            if name in overrides:
                raise ValueError(f"{name}: declare temporal defaults in Python")
            kind = annotation.__name__
            converters[name] = annotation.fromisoformat
            if http and annotation is datetime:
                from ._models import parse_datetime

                converters[name] = parse_datetime(name)
                kind = "http_datetime"
            if param.default is not empty:
                value = param.default
                if type(value) is not annotation:
                    raise ValueError(f"{name}: expected a {kind} default")
                from .types import local_iso

                param = param.replace(
                    default=value.isoformat()
                    if http and annotation is datetime
                    else local_iso(value, name)
                )
            annotation = str
        if get_origin(annotation) is Literal:
            choices = list(get_args(annotation))
            if not choices or not all(type(option) is str for option in choices):
                raise ValueError(f"{name}: use string Literal choices")
            annotation = str
        if annotation is bytes:
            raise ValueError(
                f"{name}: bytes need an explicit hug.File(max_bytes=...) in a standalone hug ui or hug web form"
            )
        if annotation not in (str, int, float, bool):
            # Only a CLI plan can restore an existing application object and
            # reject a supplied word before setup. Never send it to Rust.
            if (
                object_defaults is not None
                and name not in overrides
                and type(annotation) is type
                and annotation.__module__ != "builtins"
                and type(param.default) is annotation
                and (param.annotation is empty or param.annotation is annotation)
                and not callable(param.default)
            ):
                object_defaults[name] = param.default
                annotation = str
                param = param.replace(default=empty)
                nullable = True
            else:
                raise ValueError(
                    f"{name}: choose a supported Python type such as {name}: str"
                )
        if param.default is not empty:
            value = param.default
            if annotation is float and type(value) is int:
                # Omission keeps Python's int. An explicit form submission
                # converts to float and must preserve the same numeric value.
                if not (-(1 << 63) <= value < (1 << 63) and float(value) == value):
                    raise ValueError(
                        f"{name}: use a signed 64-bit integer default exactly representable as a float"
                    )
            elif annotation is float and type(value) is float and isnan(value):
                raise ValueError(f"{name}: NaN cannot be a default.")
            elif annotation is float and type(value) is float and isinf(value):
                # JSON and a schema cannot show it. Omission leaves it to Python.
                if nullable:
                    raise ValueError(
                        f"{name}: use None or a finite default for an optional number"
                    )
                if kind == "range_float" and not _native.ScalarRule(
                    "float", choices[0]
                ).accepts(value):
                    raise ValueError(f"{name}: default is outside its limits.")
                param = param.replace(default=empty)
            elif type(value) is not annotation or (
                kind is None and choices and value not in choices
            ):
                raise ValueError(f"{name}: default does not match the declared type")
            elif annotation is int and not -(1 << 63) <= value < (1 << 63):
                raise ValueError(f"{name}: use a signed 64-bit integer default")
        yield (
            name,
            kind or annotation.__name__,
            choices,
            None if param.default is empty else param.default,
            param.kind == param.KEYWORD_ONLY,
            nullable,
            required,
        )


def _examples(target, function, name):
    # Only explicit examples are permission to execute tests. A finder that
    # walks the module would also execute unrelated docstrings.
    import doctest

    from ._example_runs import examples, run_examples

    runner = doctest.DocTestRunner()
    try:
        test = doctest.DocTestParser().get_doctest(
            inspect.getdoc(function) or "",
            vars(target),
            name,
            target.__file__,
            None,
        )
    except ValueError as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 2
    results = runner.run(test, out=sys.stderr.write)
    attempted, failed = results.attempted, results.failed
    if not os.environ.get("HUG_INTERNAL_DOCTESTS_ONLY") and examples(function):
        for label, passed in run_examples(function):
            print(f"{label}: {'passed' if passed else 'failed'}")
            attempted += 1
            failed += not passed
    if not attempted:
        print(
            f"{name}: no runnable examples in Python. Add a >>> doctest or "
            "an @hug.example assertion.",
            file=sys.stderr,
        )
        return 2
    print(f"{name}: {attempted} examples, {failed} failed")
    return int(bool(failed))


def _proxy(origin, filename):
    """Accept a canonical HTTPS authority, never a URL with user info or a path."""
    import re

    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    match = re.fullmatch(
        rf"https://({label}(?:[.]{label})*)(?::([1-9][0-9]{{0,4}}))?", origin
    )
    if (
        not match
        or len(match[1]) > 253
        or (match[2] and (int(match[2]) > 65535 or match[2] == "443"))
    ):
        raise ValueError(
            "Use an HTTPS origin such as https://localhost:8443 with no path. Omit port 443."
        )
    path = Path(filename)
    if (
        not path.is_absolute()
        or not path.name
        or ".." in path.parts
        or str(path) != filename
        or not filename.isprintable()
    ):
        raise ValueError("Choose an absolute path to a new Unix socket.")
    return origin.removeprefix("https://"), path


def main():
    tag, action, filename, name, *args = sys.argv[1:]
    _handshake(tag)
    if action == "dev":
        _native.prepare_dev(int(os.environ["HUG_INTERNAL_PORT"]))
    proxy = None
    if action == "start":
        try:
            proxy = _native.reserve(*_proxy(*args))
        except OSError as exc:
            print(
                f"Cannot reserve --socket: {exc} Check its directory.", file=sys.stderr
            )
            return 2
        except (TypeError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        action = "dev"
    profile = None
    if action == "profile":
        try:
            profile = _native.profiler(Path(args[0]) if args else None)
        except OSError as exc:
            print(
                f"Cannot create profile export: {exc}. Choose a new local file.",
                file=sys.stderr,
            )
            return 2
        from time import time_ns

        action = "dev"
        stamp = os.environ.pop("HUG_INTERNAL_STARTED", None)
        if stamp:
            elapsed = time_ns() - int(stamp)
            if elapsed >= 0:
                print(
                    f"hug profile startup interpreter_and_worker={elapsed // 1000}us",
                    file=sys.stderr,
                )

    drafts = os.environ.pop("HUG_INTERNAL_EXAMPLES", None)
    source = os.environ.pop("HUG_INTERNAL_SIGNATURE", None)
    script = os.environ.pop("HUG_INTERNAL_SCRIPT", None)
    if script:
        import json

        from ._requirements import verify

        metadata = json.loads(script)
        try:
            verify(metadata["requires_python"], metadata["dependencies"])
        except ValueError as exc:
            print(f"{filename}:{metadata['line']}: {exc}", file=sys.stderr)
            return 2
        print(f"Script requirements verified with {sys.executable}", file=sys.stderr)
    if action.startswith("effects-"):
        from ._effect_cli import run

        return run(action, Path(filename), name, args, _application)
    if action == "library-inspect":
        import json

        from ._library_inspect import run

        return run(
            Path(filename), name, json.loads(os.environ.pop("HUG_INTERNAL_LIBRARY"))
        )
    if action == "example":
        from ._test_example import run

        return run(Path(filename), name, _load, _select)
    if action == "interfaces":
        from ._fixtures import run

        return run(Path(filename), name, Path(os.environ.pop("HUG_INTERNAL_CLI")))
    if action == "openapi":
        from ._snapshot import openapi

        return openapi(Path(filename), name, _load, _select, _handler)
    if action == "data":
        from ._data import inspect_data

        return inspect_data(
            filename, name, args == ["--json"], _load, _handler, selected_signature
        )
    if action == "snapshot":
        from ._snapshot import export

        return export(Path(filename), name, _load, _select, _handler, _hide_default)
    if action == "check":
        from ._checks import report

        return report(Path(filename), args, _load, _handler)
    if proxy is not None:
        try:
            return _application(filename, name, action, args, profile, proxy)
        except KeyboardInterrupt:
            # Ctrl+C before the server takes over is an operator interruption.
            return 130
        except BaseException:  # noqa: BLE001 - also hide CancelledError and SystemExit at this process boundary
            print(
                "Private worker failed. Check imports, registrations and lifespan hooks locally with hug dev.",
                file=sys.stderr,
            )
            return 1
    return _application(filename, name, action, args, profile, proxy, source, drafts)


def _application(
    filename,
    name,
    action,
    args,
    profile,
    proxy,
    source=None,
    drafts=None,
    *,
    project=None,
):
    listen_port = int(args[0]) if action.endswith("-serve") and args else 0
    if action in ("run", "command") and args == ["-h"]:
        args = ["--help"]
    if action in (
        "desktop",
        "implicit-desktop",
        "library-desktop",
        "adaptive-desktop",
        "project-browser",
        "library-browser",
    ):
        print(
            "This desktop worker has retired. Use hug ui with the matching hug-flutter wheel.",
            file=sys.stderr,
        )
        return 2
    raw_text = os.environ.pop("HUG_INTERNAL_SELECTED_TEXT", "")
    text_review = None
    if raw_text and action == "ui" and name:
        import json

        text_review = json.loads(raw_text)
    implicit = action == "implicit-web"
    if implicit:
        action = "ui"
    marker = None
    if action in ("ui", "adaptive-web", "web-pages") and args[-2:] == [
        "--no-open",
        "--library-ready",
    ]:
        args.pop()
        marker = os.environ.pop("HUG_INTERNAL_LIBRARY_READY")
        if action == "ui":
            args.extend(["--library-ready", marker])
    pages_only = action == "web-pages"
    if pages_only:
        action = "dev"
    library = action == "library-web"
    adaptive = action == "adaptive-web"
    if library:
        import json

        selection = json.loads(os.environ.pop("HUG_INTERNAL_LIBRARY"))
        if action == "library-web" and args == ["--no-open", "--library-ready"]:
            # Keep launch framing separate from ordinary module output.
            args.append(os.environ.pop("HUG_INTERNAL_LIBRARY_READY"))
        action = "ui"
    if profile:
        from time import perf_counter_ns
    signatures = {}
    try:
        if profile:
            before_import = perf_counter_ns()
        file_plan = None
        if library:
            from ._library import resolve

            root = Path(filename)
            if selection["kind"] == "project":
                _use_live_source(root)
                sys.path.insert(0, str(root))
            if selection["kind"] == "builtin":
                from ._library_inspect import resolve_builtin

                function = resolve_builtin(
                    name, types=selection["types"], origin=selection["origin"]
                )
            else:
                function = resolve(
                    root, name, types=selection["types"], origin=selection["origin"]
                )
            selected = [(function, None)]
            target = None
        else:
            from ._scripts import file_plan as review_file
            from ._surfaces import resolve as resolve_surface

            if action in (
                "command",
                "explicit-command",
                "script-command",
                "script-serve",
                "script-read-serve",
                "read-serve",
                "file-serve",
                "explicit-serve",
            ):
                surface = "run" if action.endswith("command") else "serve"
                file_plan = review_file(
                    filename,
                    surface,
                    action.startswith("explicit-"),
                    forced=action.startswith("script-"),
                    read_only="read-" in action,
                )
                # File-level help is discovery. An empty, fully reviewed file
                # has no command to load and no executable to validate.
                if (
                    action == "command"
                    and name in ("-h", "--help")
                    and not args
                    and not file_plan.entries
                    and not file_plan.composed
                    and not file_plan.incomplete
                ):
                    print("No public commands found.")
                    print("Define a public function or register one with @hug.cli().")
                    print(
                        "Use 'hug inspect FILE.py' to check which functions are visible."
                    )
                    return 0
                file_plan.require_entries()
                if file_plan.script and surface == "run":
                    return file_plan.script.cli(name, args)
                filename = str(Path(filename).resolve())
                action = "command" if surface == "run" else "dev"
            if project is not None and action == "dev":
                target, selected = project.bind("serve")
                vars(target).setdefault(
                    "__hug_docs__", {"openapi_url": "/openapi.json"}
                )
            elif project is not None:
                target, file_plan = project
            else:
                target = (
                    file_plan.script.module()
                    if file_plan and file_plan.script
                    else _load(Path(filename))
                )
            if adaptive:
                from . import _adaptive

                return _adaptive.launch(Path(filename), target, args, name, marker)
        if profile:
            elapsed = perf_counter_ns() - before_import
            print(f"hug profile startup import={elapsed // 1000}us", file=sys.stderr)
        if project is not None and action == "dev":
            pass
        elif pages_only:
            from ._registry import bindings

            selected = [
                (entry.function, entry)
                for entry in bindings(target)
                if entry.kind == "page"
            ]
            if not any(entry.name == (name or "/") for _, entry in selected):
                flags = " --no-open" if "--no-open" in args else ""
                if name:
                    raise ValueError(f"No fixed @hug.page registered at {name!r}.")
                hint = f"Choose a fixed page with hug web{flags} --page /PATH FILE.py. "
                raise ValueError(
                    hint + 'Add a root @hug.page("/") or choose a single function with '
                    f"hug web{flags} FILE.py:FUNCTION."
                )
        elif implicit:
            from . import _adaptive

            selected = [(_adaptive.select(target, [name])[0], None)]
        elif file_plan is not None:
            selected = resolve_surface(
                target,
                file_plan,
                defer_command_policy=bool(name and name not in ("--help", "-h")),
            )
            if action == "dev":
                vars(target).setdefault(
                    "__hug_docs__", {"openapi_url": "/openapi.json"}
                )
            else:
                switches = []
                if name == "--traceback":
                    if not args:
                        raise ValueError("Choose a command after --traceback.")
                    switches.append(name)
                    name, *args = args

                if name == "--group":
                    # Select a public branch of the mounted command tree. Never
                    # dispatch a module attribute outside its parent policies.
                    group = args[0] if args else ""
                    if (
                        not group
                        or group.startswith(("-", "_"))
                        or not any(
                            entry
                            and entry.grouped
                            and entry.command_sections
                            and not entry.command_hidden
                            and not any(
                                section.hidden for section in entry.command_sections
                            )
                            and entry.name.partition(" ")[0] == group
                            for _, entry in selected
                        )
                    ):
                        raise ValueError(
                            "No matching group. Choose a public command group."
                        )
                    name, *args = args

                if not name or name in ("--help", "-h"):
                    from ._commands import _command_summary
                    from .console import _diagnostic

                    print("Commands:")
                    for fn, entry in selected:
                        if entry and (
                            entry.command_hidden
                            or any(section.hidden for section in entry.command_sections)
                        ):
                            continue
                        label = entry.name if entry else fn.__name__
                        if name and entry and (summary := _command_summary(entry)):
                            label += "  " + _diagnostic(summary)
                        print("  " + label)
                    return 0
                # Both installed console scripts and hug run must acquire the
                # same resources and run the same callbacks after validation.
                if any(
                    entry
                    and entry.grouped
                    and any(
                        path == name or path.startswith(name + " ")
                        for path in (entry.name, *entry.aliases)
                    )
                    for _, entry in selected
                ):
                    from ._commands import main as run_group

                    return run_group(target, [*switches, *name.split(" "), *args])
                choices = [e.name if e else fn.__name__ for fn, e in selected]
                selected = [
                    (fn, e)
                    for fn, e in selected
                    if (e.name if e else fn.__name__) == name
                ]
                if not selected:
                    command = f"hug run {Path(filename).name}"
                    hint = (
                        f" Put the command before its arguments, e.g. {command} {choices[0]} ..."
                        if len(choices) == 1
                        else ""
                    )
                    raise ValueError(
                        f"No matching registration for {name}. List commands with {command}.{hint}"
                    )
            if action == "command":
                from ._commands import _prints_only, _run, has_command_metadata
                from ._surfaces import check_policy

                check_policy(target, *selected[0])
                # Resolve postponed annotations once, only for the selected
                # command. Reuse the signature whichever parser handles it.
                function = selected[0][0]
                sig = signatures[id(function)] = resolved_signature(
                    function, selected[0][1]
                )
                registration = selected[0][1]
                if has_command_metadata(sig, function) or (
                    registration
                    and (
                        registration.command_result
                        or registration.command_show_extra
                        or _prints_only(sig, registration)
                        or not registration.command_help_option
                    )
                ):
                    from ._registry import Registration

                    inferred = None
                    if selected[0][1] is None:
                        inferred = Registration(
                            "cli",
                            name,
                            function,
                            None,
                            {},
                            None,
                            function.__code__.co_firstlineno,
                        )
                    return _run(
                        target,
                        [*switches, name, *args],
                        {},
                        False,
                        sig,
                        inferred=inferred,
                    )[0]
        elif not library:
            selected = _select(target, action, name)
        site = prepare_site(target) if action in ("runtime", "dev") else None
        if action == "test":
            return _examples(target, selected[0][0], name)
        if action == "runtime":
            print(f"Worker lifespans: {len(registered(target))}")
            return _inspect(selected, Path(filename))
    except ImportError:
        if proxy is not None:
            raise
        print(
            "HUG-IMPORT-001: Check installed dependencies and the selected Python "
            "environment (HUG_PYTHON). Use hug check FILE.py --runtime for import diagnostics.",
            file=sys.stderr,
        )
        return 2
    except (ValueError, TypeError, AttributeError, NameError) as exc:
        if proxy is not None:
            raise
        print(f"{filename}: {exc}", file=sys.stderr)
        return 2

    def execute(await_result=None):
        settings = None
        try:
            if profile:
                before_plans = perf_counter_ns()
            with planning():
                plans = []
                destinations = tuple(
                    entry for _, entry in selected if entry and entry.kind == "page"
                )
                for function, registration in selected:
                    if id(function) not in signatures:
                        signatures[id(function)] = (
                            selected_signature(function, filename, name, text_review)
                            if text_review and registration is None
                            else resolved_signature(
                                function,
                                registration
                                if registration and registration.kind == "cli"
                                else None,
                            )
                        )
                    from ._signatures import operation_signature

                    effective = operation_signature(
                        signatures[id(function)], registration
                    )
                    plan = _handler(
                        function,
                        effective,
                        action,
                        registration,
                        await_result,
                        destinations=destinations,
                        telemetry=vars(target).get("__hug_telemetry__")
                        if action == "dev"
                        else None,
                    )
                    if source:
                        import json

                        from ._checks import explain_inputs

                        explain_inputs(json.loads(source), effective, plan[3])
                    plans.append((registration, plan))
                    if (
                        action == "serve"
                        and effective.return_annotation is not inspect.Signature.empty
                    ):
                        import json

                        from ._snapshot import _shape

                        output = effective.return_annotation
                        settings = json.dumps(_shape(output, None, for_openapi=True)[2])
        except (TypeError, ValueError, NameError) as exc:
            if proxy is not None:
                raise
            label = name if source else function.__name__
            if not library:
                location = Path(filename).name
                if (
                    project is not None
                    and action == "dev"
                    and inspect.isfunction(function)
                ):
                    path = Path(function.__code__.co_filename)
                    location = (
                        path.relative_to(filename)
                        if path.is_relative_to(filename)
                        else path.name
                    )
                label = f"{location}:{label}"
            print(f"{label}: {exc}", file=sys.stderr)
            if action == "ui":
                print(
                    "Try hug web --help for a typed wrapper example.",
                    file=sys.stderr,
                )
            return 2
        if action == "dev":
            if profile:
                elapsed = perf_counter_ns() - before_plans
                print(
                    f"hug profile startup python_planning={elapsed // 1000}us",
                    file=sys.stderr,
                )
            with resources(registered(target), await_result):
                _native.dev(
                    _http_routes(
                        target,
                        plans,
                        await_result,
                        local_docs=proxy is None and not pages_only,
                    ),
                    vars(target).get("__hug_assets__", []),
                    profile,
                    proxy,
                    site,
                    (
                        pages_only and "--no-open" not in args,
                        name if pages_only and name else "/",
                    ),
                    marker,
                    vars(target).get("__hug_pwa__"),
                    **({"port": listen_port} if listen_port else {}),
                )
            return 0
        binding, plan = plans[0]
        if action == "ui":
            try:
                settings = (
                    "{}"
                    if library
                    else _native.presentation(
                        Path(filename), name, [field[0] for field in plan[3]]
                    )
                )
                cases = ()
                if drafts:
                    import json

                    cases = json.loads(drafts)
                if cases:
                    settings = json.dumps(dict(json.loads(settings), examples=cases))
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
        if action == "command" and binding and args != ["--help"]:
            code, text = _native.run_command(plan, args, binding.cli_output == "json")
            return _print_command(await_result, code, text)
        native_action = {"command": "run", "run": "run-file"}.get(action, action)
        if action == "command" and binding is None:
            native_action = "run-module"
        if args == ["--help"]:
            from hug._prose import cli_summary, sections

            handler, label, doc, fields = plan
            summary = cli_summary(doc, (field[0] for field in fields))
            fallback = sections(doc[len(summary) :])
            shared = getattr(fields, "descriptions", {})
            lines = [
                f"{key}: {text}"
                for key, *_ in fields
                if not _hide_default(key)
                and (text := shared.get(key) or fallback.get(key))
            ]
            if text := getattr(fields, "result_help", None):
                lines.append(f"Returns: {text}")
            plan = handler, label, "\n".join([summary, *lines]), fields
        return _native.execute(
            native_action,
            plan,
            [drafts] if action == "serve" and drafts else args,
            bool(binding and binding.cli_output == "json"),
            settings,
            [field[0] for field in plan[3] if not _hide_default(field[0])]
            if args == ["--help"]
            else [],
        )

    try:
        if action == "command" and args != ["--help"]:

            def scoped(bridge):
                with resources(registered(target, http=False), bridge):
                    return execute(bridge)

            return _async_worker(scoped)
        return _async_worker(execute)
    except ModuleNotFoundError as exc:
        if action != "run" or proxy is not None:
            raise
        line = _missing_import_line(selected[0][0], exc)
        if line is None:
            raise
        print(
            f"HUG-IMPORT-001: {name} at line {line} could not import {exc.name!a}.\n"
            "Check the spelling and the app's Python environment. "
            "For a shared app, ask the sender for a complete copy rebuilt with "
            "--include for a local file or --wheel for the trusted distribution "
            "that provides the module. Distribution and import names can differ.\n"
            "Check for partial changes before retrying.",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 0 if action in ("dev", "ui", "serve") else 130
    except _native.PlanError as exc:
        if proxy is not None:
            raise
        print(f"{filename}: {exc}", file=sys.stderr)
        return 2
    except (GuaranteeError, RuleError) as exc:
        if proxy is not None:
            raise
        print(f"{name}: {exc}", file=sys.stderr)
        return 1


def _print_command(bridge, code, text, silent=False):
    if not code and getattr(bridge, "command_status", 200) >= 400:
        from .console import _diagnostic

        code, text = 1, _diagnostic(text)
    if code:
        # The native renderer already escaped each field before joining.
        print(text, file=sys.stderr)
    else:
        try:
            if not silent:
                print(text)
            if sys.stdout is not None:
                sys.stdout.flush()
        except BrokenPipeError:
            if sys.stdout is not sys.__stdout__:
                raise
            # The reader stopped early. Keep shutdown from flushing the
            # same buffered bytes to the broken pipe a second time.
            with open(os.devnull, "wb") as sink:
                os.dup2(sink.fileno(), sys.stdout.fileno())
    return code


def _missing_import_line(function, error):
    """Only diagnose a missing root at the selected function's own import."""
    import dis

    if type(error) is not ModuleNotFoundError or type(error.name) is not str:
        return None
    if error.__context__ is not None or error.__cause__ is not None:
        return None
    frame = error.__traceback__
    while frame.tb_next:
        frame = frame.tb_next
    if (
        not inspect.isfunction(function)
        or frame.tb_frame.f_code is not function.__code__
    ):
        return None
    # A raise, dynamic lookup or failure inside an imported package is an
    # application error. Keep its traceback and never retry the import.
    for instruction in dis.get_instructions(function):
        if instruction.offset == frame.tb_lasti:
            if (
                instruction.opname == "IMPORT_NAME"
                and instruction.argval.partition(".")[0] == error.name
            ):
                return frame.tb_lineno
            break
    return None


def _select(target, action, name):
    from ._registry import bindings, declarations

    entries = bindings(target)
    if action in ("dev", "serve"):
        _check_transport(target, entries)
    if action in ("runtime", "dev", "command"):
        if action == "command":
            entries = [
                item for item in entries if item.kind == "cli" and item.name == name
            ]
        elif action == "dev":
            entries = [item for item in entries if item.http]
        elif name:
            entries = [item for item in entries if item.function.__name__ == name]
        if not entries:
            raise ValueError(
                f"No matching registration for {name or action}. Try hug --help."
            )
        from ._local_calls import raw
        from ._surfaces import reconcile, scan

        source = None
        for item in entries:
            operation = raw(item.function)
            if getattr(operation, "__hug_inject__", None):
                if source is None:
                    source = scan(Path(target.__file__))
                reconcile(target, operation, source.reviews.get(operation.__name__))
        return [(item.function, item) for item in entries]

    from ._local_calls import raw
    from ._surfaces import reconcile, reserved, scan

    function = raw(vars(target).get(name))
    if action != "test" and (reserved(target, function) or name.startswith("_")):
        raise ValueError(
            f"{name}: choose a public function, not a provider or callback."
        )
    if getattr(inspect.unwrap(function), "__module__", None) != target.__name__:
        raise ValueError(f"{name} no longer matches its declaration")
    if action in ("ui", "serve", "test") and name not in getattr(
        target, "__all__", [name]
    ):
        raise ValueError(f"{name} is not exported")
    if action != "test" and any(
        item.function is function for item in declarations(target)
    ):
        raise ValueError(
            f"{name} has authored bindings. Use hug inspect --runtime {Path(target.__file__).name} to select one."
        )
    if action != "test":
        source = scan(Path(target.__file__))
        reconcile(target, function, source.reviews.get(name))
        if source.blocked.get(name) in ("provider or callback", "injection loader"):
            raise ValueError(f"{name}: choose a public operation, not a callback.")
    return [(function, None)]


def _record_checks(records):
    # Report public dependencies only. Predicates and messages stay private.
    return tuple(
        tuple(f"{path}.{name}" for name in names)
        for path, _, _, rules, _ in records
        for _, names, _, _ in rules
    )


@planning()
def _inspect(selected, app_path):
    from ._checks import local_source
    from ._snapshot import output_shape

    methods = {
        "page": "PAGE",
        "ui": "GET POST",
        "cli": "CLI",
        "get": "GET",
        "post": "POST",
        **{k: k.upper() for k in ("put", "patch", "delete", "head", "options")},
        "stream": "GET",
        "stream_post": "POST",
    }
    groups = {}
    for function, entry in selected:
        groups.setdefault(id(function), (function, []))[1].append(entry)
    for function, entries in groups.values():
        print(function.__name__)
        if doc := inspect.getdoc(function):
            print("  " + doc.splitlines()[0])
        from ._signatures import operation_signature

        original = resolved_signature(
            function, next((e for e in entries if e.command_version is not None), None)
        )
        for entry in entries:
            signature = operation_signature(original, entry)
            method = methods.get(entry.kind, entry.kind.upper())
            if entry.streaming:
                method += f" ({entry.stream_format.upper()})"
            source = local_source(app_path, entry.module_file) or "<external>"
            print(f"  {method} {entry.name} ({source}:{entry.line})")
            for p in signature.parameters.values():
                if p.name.startswith("_"):
                    continue
                records = []
                converters = {}
                try:
                    fields = list(
                        _fields(
                            inspect.Signature([p]),
                            entry.defaults,
                            converters,
                            records,
                            cli=entry.kind == "cli",
                            patch=entry.kind == "patch",
                        )
                    )
                except (ValueError, TypeError):
                    print(f"    {p.name}   unresolved")
                    continue
                for name, kind, choices, default, _, nullable, required in fields:
                    kind, choices, hint = control(kind, choices)
                    label = "choices" if kind == "str" and choices else kind
                    if converters.get(name) is Path:
                        label = "Path"
                    if hint:
                        label += f" ({hint})"
                    if nullable:
                        label = f"optional[{label}]"
                    state = "required" if required else "default (hidden)"
                    if type(default) in (int, float, bool) and not _hide_default(name):
                        state = f"default {default}"
                    if p.default is UNSET:
                        state = "omitted unless supplied"
                    if name in entry.defaults:
                        state += " (CLI override)"
                    print(f"    {name}   {label}   {state}")
                for names in _record_checks(records):
                    print(
                        f"    Precondition on {', '.join(names)} (opaque Python predicate)"
                    )
            if entry.kind == "cli":
                print(f"    CLI output: {entry.cli_output}")
                if entry.callbacks:
                    print(f"    Command callbacks: {len(entry.callbacks)}")
                if entry.aliases:
                    print(f"    Aliases: {', '.join(entry.aliases)}")
            if entry.title is not None:
                print(f"    Title: {entry.title}")
            if entry.button is not None:
                print(f"    Button: {entry.button}")
            if entry.timeout_ms is not None:
                print(
                    f"    Callback deadline: {entry.timeout_ms} ms. No automatic retries."
                )
            if entry.provide:
                print(f"    Request providers: {len(entry.provide)} (private)")
            from ._response import command_contract

            entry = command_contract(signature.return_annotation, entry)
            if entry.include is not None:
                print(f"    Public selection: {', '.join(entry.include) or '(empty)'}")
            for _, names, _, _ in requirements(function):
                print(
                    f"    Precondition on {', '.join(names)} (opaque Python predicate)"
                )
            for _, names in guarantees(function):
                print(
                    f"    Postcondition on {', '.join(('result', *names))} (opaque Python predicate)"
                )
            if entry.kind != "page":
                kind, fields, _ = output_shape(signature, entry)
                label = "Stream item" if entry.streaming else "Returns"
                print(f"    {label}: {kind or 'unknown'}")
                if rule := result_bounds(signature.return_annotation):
                    print(f"      Guarantee: {rule[2][1]}")
                for path, field_type in sorted((fields or {}).items()):
                    print(f"      {path}   {field_type}")
    print("Effects and access rules unknown. No handlers invoked.")
    return 0


def _report_store_issue(error):
    """Local operator advice before a client gets the usual opaque failure."""
    store = sys.modules.get("hug.store")
    if store is not None and (advice := store._schema_hint(error)):
        print(advice, file=sys.stderr)


def _command_doc(function):
    # cleandoc strips leading form feeds, so remove private text first.
    doc = getattr(function, "__doc__", None)
    if isinstance(doc, str) and "\f" in doc:
        return inspect.cleandoc(doc.partition("\f")[0])
    return inspect.getdoc(function) or ""


def _handler(
    function,
    signature,
    action,
    binding,
    await_result,
    *,
    destinations=(),
    local_form=False,
    interface=None,
    telemetry=None,
    command_files=None,
    object_defaults=None,
):
    from ._local_calls import function_checks, guard, raw
    from ._providers import bind
    from ._providers import plan as provider_plan
    from ._registry import _HTTP
    from ._signatures import require_shared_args

    function = raw(function)
    if not binding or binding.http_kind not in _HTTP:
        telemetry = None
    if getattr(function, "__hug_inject__", None):
        composition = getattr(signature, "plan", None)
        if composition is None or composition.function is not function:
            raise ValueError(
                "Resolve the composed signature before binding the operation."
            )
        if binding and (binding.kind == "page" or binding.streaming):
            raise ValueError("Compose eager operations only.")
        removed = composition.fields.keys() - signature.parameters.keys()
        if (
            signature.parameters.keys() - composition.fields.keys()
            or removed
            and (action != "form" or any(not k.startswith("_") for k in removed))
        ):
            raise ValueError(
                "Composition inputs changed. Review the loader declarations."
            )

        if overrides := getattr(await_result, "provider_overrides", None):
            composition = composition.with_overrides(
                overrides, getattr(await_result, "unused_overrides", None)
            )

        def composed(**kwargs):
            # A scoped async provider already owns the current task. Otherwise
            # keep sync steps on the callback thread beside sync resources.
            return composition.invoke(
                kwargs, bridge=None if asynchronous else await_result
            )
    else:
        composed = function
    if not binding or binding.kind not in _HTTP:
        require_shared_args(function, signature)
    if binding and binding.kind in _HTTP:
        from .directives import Timer, api_version, request

        def implicit(p):
            if (
                p.annotation is not p.empty
                or p.name in binding.provide
                or p.name in binding.inputs
                or "{" + p.name + "}" in binding.name.split("/")
            ):
                return p
            if p.name == "hug_timer":
                return p.replace(annotation=Timer)
            if p.name == "hug_api_version":
                return p.replace(annotation=api_version)
            if p.name == "request" and p.default is p.empty:
                return p.replace(annotation=request)
            return p

        signature = signature.replace(
            parameters=[implicit(p) for p in signature.parameters.values()]
        )
    injections = [
        p
        for p in signature.parameters.values()
        if getattr(p.annotation, "directive", False)
    ]
    if injections:
        from .directives import cors

        if any(p.annotation is cors for p in injections):
            if (
                not getattr(await_result, "in_process", False)
                or not binding
                or binding.kind != "get"
                or "{" in binding.name
                or len(injections) != 1
                or injections[0].default != "*"
                or binding.provide
                or binding.inputs
                or binding.security
                or binding.group_checks
                or function_checks(function)
                or getattr(function, "__globals__", {}).get("__hug_context_factory__")
                or not await_result.public_cors_allowed
            ):
                raise ValueError(
                    "Use CORSMiddleware with an explicit origin allowlist."
                )
            await_result.public_cors.add(binding.name)
        signature = signature.replace(
            parameters=[p for p in signature.parameters.values() if p not in injections]
        )
    providers = binding.provide if binding else {}
    if binding and binding.kind == "cli":
        missing = binding.command_requires.difference(providers).intersection(
            signature.parameters
        )
        if missing:
            raise ValueError(
                f"Declare CLI provide= for {', '.join(sorted(missing))}. "
                "Providers for other interfaces cannot supply a command."
            )
    roots, blocking, asynchronous = provider_plan(
        providers,
        await_result,
        telemetry=telemetry,
        identity=bool(
            binding
            and (
                binding.kind == "ui"
                or (binding.kind == "page" and not binding.template)
            )
        ),
        async_route=bool(
            binding
            and (
                binding.kind
                in ("get", "post", "put", "patch", "delete", "head", "options")
                or (binding.streaming and inspect.isasyncgenfunction(function))
            )
        ),
    )
    if providers:
        for key in providers:
            param = signature.parameters.get(key)
            if param is None or param.kind not in (
                param.POSITIONAL_OR_KEYWORD,
                param.KEYWORD_ONLY,
            ):
                raise ValueError(
                    f"{key}: expected an explicit private keyword parameter"
                )
        signature = signature.replace(
            parameters=[
                p for p in signature.parameters.values() if p.name not in providers
            ]
        )
    from contextvars import ContextVar

    # Allocate once when a leaf needs context, including dataclass members.
    codec_context = None

    def request_context(field, *, schema=False):

        nonlocal codec_context
        if schema:
            from ._local_calls import http_context_owner

            # A plain Marshmallow input without hooks retains its own
            # configured context, including on context-free interfaces.
            if not http_context_owner(
                function, binding, getattr(await_result, "context_owner", None)
            ):
                return None
        if binding and (binding.streaming or binding.kind in ("page", "ui")):
            raise ValueError(
                f"{field}: streams, pages and HTTP forms cannot supply request context to converters. "
                "Use a plain input or a converter that does not require context. "
                "Move identity checks to a provider."
            )
        if codec_context is None:
            codec_context = ContextVar("hug_codec_context", default=None)
        return codec_context

    body_route = binding and binding.http_kind in ("post", "put", "patch")
    if body_route:
        from . import input_format

        signature, body_fields = input_format._plan(signature, binding)
        if binding.streaming and body_fields:
            raise ValueError("Use a JSON request body for a POST stream.")
    handler, name, doc, fields = _adapter(
        function,
        signature,
        action,
        binding,
        await_result,
        execute=composed,
        object_defaults=object_defaults,
        binary_body=bool(body_route and body_fields),
        codec_context=request_context,
        scoped=bool(asynchronous),
        telemetry=telemetry,
        local_form=local_form,
        interface=interface,
        destinations=destinations,
    )
    if command_files:
        from ._command_files import bind_files

        handler = bind_files(handler, command_files)
    if composed is not function:
        if not isinstance(fields, InputFields):
            fields = InputFields(fields, {})
        fields.groups = composition.groups
    if binding and binding.http:
        from ._registry import _RouteError

        try:
            # Only a parameterized path needs the field plan during inspection.
            plan = (handler, name, doc, fields) if "{" in binding.name else None
            _native.check_route(binding.name, binding.http_kind, plan)
        except _native.PlanError as exc:
            raise _RouteError(str(exc)) from None
    if (
        binding
        and (binding.streaming or binding.kind in ("ui", "page"))
        and (
            injections
            or not binding.streaming
            and (function_checks(function) or binding.group_checks)
        )
    ):
        raise ValueError("Use provide= for page, stream and form identity.")
    if providers and binding.kind == "ui":
        from ._local_calls import NO_QUESTION, http_context_owner, stated
        from ._providers import protected_form

        if stated(function)[1]:
            raise ValueError(NO_QUESTION)
        http_context_owner(
            function, binding, getattr(await_result, "context_owner", None)
        )
        return protected_form(handler), name, doc, fields
    page = binding and binding.kind == "page" and not binding.template
    from ._compat import error_boundary

    propagate, respond = error_boundary(function, binding)
    if body_route:
        handler, upload_scope = input_format._bind(
            handler, body_fields, fields, scoped=bool(asynchronous)
        )
    bound = bind(
        handler,
        roots,
        blocking,
        asynchronous,
        await_result,
        page=page,
        propagate=propagate,
        telemetry=telemetry,
    )
    bound = guard(
        bound,
        function,
        binding,
        injections,
        owner=getattr(await_result, "context_owner", None),
        codec_context=codec_context,
    )
    if respond:
        bound = respond(bound)
    if binding and (binding.streaming or binding.kind in ("get", "head", "page")):
        from ._effects import reading

        # Include requirements, request providers, cleanup and stream consumption.
        bound = reading()(bound)
    if body_route:
        if upload_scope:
            bound = upload_scope(bound)
        bound.__hug_body__ = body_fields
        bound.__hug_max_body_size__ = binding.max_body_size
    if telemetry is not None:
        bound.__hug_telemetry__ = telemetry
    if binding and binding.version is not None:
        bound.__hug_version__ = str(binding.version)
    locations = getattr(fields, "locations", binding.inputs if binding else {})
    if binding and binding.http:
        bound.__hug_redirect_prefix__ = getattr(await_result, "docs_prefix", "")
        if binding.validation_status == 422:
            bound.__hug_validation_detail__ = True
        if host := getattr(await_result, "external_host", None):
            bound.__hug_external_host__ = host
        if strict := getattr(fields, "strict_sources", None):
            bound.__hug_strict_sources__ = strict
    if body_route:
        bound.__hug_flexible__ = {
            key
            for key, kind, *_ in fields
            if key not in locations
            and key not in binding.inputs
            and key not in body_fields
            and not key.startswith("_")
            and "." not in key
            and "{" + key + "}" not in binding.name
            and kind not in ("model", "models", "records", "json_value")
        }
        bound.__hug_json_fields__ = {
            key for key, (source, _) in binding.inputs.items() if source == "embedded"
        }
    if body_route and not body_fields:
        body_args = [
            f
            for f in fields
            if "{" + f[0] + "}" not in binding.name
            and locations.get(f[0], ("body", ""))[0] == "body"
        ]
        if getattr(fields, "form_only", False):
            bound.__hug_form_only__ = True
        if not body_args:
            bound.__hug_bodyless__ = True
        elif (
            len(body_args) == 1
            and body_args[0][1] == "model"
            and (
                body_args[0][0] not in binding.inputs
                or getattr(fields, "form_only", False)
            )
            and flat_form(body_args[0][2])
            and getattr(
                signature.parameters[body_args[0][0]].annotation, "model_fields", None
            )
        ):
            bound.__hug_form_model__ = body_args[0][0]
    if locations:
        unknown = set(locations) - {field[0].partition(".")[0] for field in fields}
        if unknown:
            raise ValueError(f"Unknown HTTP input {min(unknown)}")
        bound.__hug_http_inputs__ = dict(locations)
        _native.check_route(binding.name, binding.http_kind, (bound, name, doc, fields))
    return bound, name, doc, fields


@planning()
def _adapter(
    function,
    signature,
    action,
    binding,
    await_result,
    *,
    execute=None,
    object_defaults=None,
    binary_body=False,
    scoped=False,
    telemetry=None,
    codec_context=None,
    destinations=(),
    local_form=False,
    interface=None,
):
    from ._registry import _HTTP

    execute = execute or function
    if binding and binding.kind in _HTTP:
        for p in signature.parameters.values():
            if p.annotation is p.empty and (
                p.name.startswith("hug_") or p.name == "api_version"
            ):
                raise ValueError(
                    f"{p.name}: use an explicit directive or provider, or annotate a public input."
                )
    # Apply the wire fallback after checking shared converters, providers and
    # directives. Leave the callable and its reported Python types untouched.
    http = binding and binding.kind in _HTTP
    if http or action in ("run", "command", "mcp", "ui", "serve"):
        from ._signatures import UnresolvedInput

        params = []
        for p in signature.parameters.values():
            if (
                p.annotation is p.empty
                and p.default is p.empty
                and not p.name.startswith(("_", "hug_"))
                and p.name not in ("request", "response", "api_version")
                and (not binding or p.name not in binding.provide)
                and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
            ):
                if not http and _hide_default(p.name):
                    raise ValueError(
                        f"{p.name}: secret values require a custom interface"
                    )
                if isinstance(p, UnresolvedInput):
                    raise ValueError(
                        f"{p.name}: unresolved stub input. Correct the stub or use a typed wrapper."
                    )
                p = p.replace(annotation=str)
            params.append(p)
        signature = signature.replace(parameters=params)
    overrides = binding.defaults if binding else {}
    include = binding.include if binding else None
    unknown = set(overrides) - {
        k for k in signature.parameters if not k.startswith("_")
    }
    if unknown:
        raise ValueError(f"Unknown default for {min(unknown)}")
    converters = {}
    records = []
    fields = []
    filters, filter_formats = [], {}
    strict_sources = set()
    locations = dict(binding.inputs) if binding else {}
    if binding and binding.kind == "patch":
        for name, param in signature.parameters.items():
            if param.default is UNSET and (
                (
                    name in binding.inputs
                    and binding.inputs[name][0] not in ("embedded", "form", "body")
                )
                or "{" + name + "}" in binding.name
            ):
                raise ValueError(f"{name}: use hug.UNSET only for a PATCH body field")
    from hug._prose import help_text, sections

    fallback = sections(_command_doc(function))
    descriptions = {}
    item_descriptions = {}
    result_help = help_text(signature.return_annotation) or fallback.get("return")
    for field in _fields(
        signature,
        overrides,
        converters,
        records,
        descriptions=descriptions,
        item_descriptions=item_descriptions,
        patch=bool(binding and binding.kind == "patch"),
        cli=action == "command",
        object_defaults=object_defaults,
        http=action == "mcp"
        or bool(binding and binding.http and binding.kind not in ("page", "ui")),
        codec_context=codec_context,
    ):
        if len(fields) >= 512:
            raise ValueError(f"{field[0]}: at most 512 expanded input fields")
        location = binding.inputs.get(field[0]) if binding else None
        if (
            field[1] == "model"
            and binding
            and (
                location
                in (
                    ("query", ""),
                    ("query", field[0]),
                    ("header", field[0].replace("_", "-")),
                    ("header", ""),
                    ("cookie", ""),
                    ("header", field[0]),
                    ("cookie", field[0]),
                )
                or location is None
                and binding.kind in ("get", "head", "delete", "options")
            )
        ):
            from ._models import query_model

            name = field[0]
            if not field[6] or field[5] or "{" + name + "}" in binding.name:
                raise ValueError(f"{name}: use a required query model outside the path")
            locations.pop(name, None)
            if (
                location
                and location[0] in ("cookie", "header")
                and getattr(
                    signature.parameters[name].annotation, "model_config", {}
                ).get("extra")
                == "forbid"
            ):
                strict_sources.add(location[0])
            expanded, construct_filter = query_model(
                signature.parameters[name].annotation,
                name,
                field[2],
                converters.pop(name),
                locations,
                filter_formats,
                signature.parameters,
                location[0] if location else "query",
            )
            if len(fields) + len(expanded) > 512:
                raise ValueError(f"{name}: at most 512 expanded input fields")
            fields.extend(expanded)
            filters.append(construct_filter)
            continue
        if location == ("body", "") and field[1] not in (
            "model",
            "models",
            "json_value",
            "records",
            "strings",
            "integers",
            "floats",
            "booleans",
        ):
            raise ValueError(
                f"{field[0]}: use a record or list for the whole JSON body"
            )
        if (
            action != "mcp"
            and field[1] in ("model", "models", "json_value")
            and (
                not binding
                or binding.http_kind not in ("post", "put", "patch")
                or "{" + field[0] + "}" in binding.name
                or location not in (None, ("body", ""), ("form", ""), ("embedded", ""))
            )
        ):
            raise ValueError(
                f"{field[0]}: use a model in a POST, PUT or PATCH JSON body"
            )
        fields.append(field)
    if binding and not binary_body and binding.http_kind in ("post", "put", "patch"):
        from .input_format import infer_locations

        infer_locations(fields, locations, binding.name)
    explicit_body = {
        name: kind
        for name, (kind, _) in locations.items()
        if kind in ("form", "embedded")
    }
    form_only = "form" in explicit_body.values()
    if explicit_body:
        body = {
            key
            for key, *_ in fields
            if "{" + key + "}" not in binding.name
            and (key not in locations or key in explicit_body)
        }
        if (
            binary_body
            or not explicit_body.keys() <= body
            or ("body", "") in locations.values()
        ):
            raise ValueError(
                "Declare existing body fields outside the path and whole body."
            )
        if form_only:
            if "embedded" in explicit_body.values():
                raise ValueError("Choose one body encoding per request.")
            if any(
                key in body
                and not (kind == "model" and len(body) == 1 and flat_form(schema))
                and kind in ("model", "models", "json_value", "records")
                for key, kind, schema, *_ in fields
            ):
                raise ValueError("Use scalar form fields or one flat form model.")
        for key in explicit_body:
            del locations[key]
    repeated = [converters.pop(name) for name, kind, *_ in fields if kind == "records"]
    if repeated:
        if (
            binding
            and binding.http
            and binding.http_kind not in ("post", "put", "patch", "ui")
        ):
            raise ValueError(
                "Use a record list on an app form, CLI command or HTTP JSON POST."
            )
        if len(repeated) > 16:
            raise ValueError("Use at most 16 lists of records per operation.")
    uploads = sum(field[1] == "file" for field in fields)
    if uploads:
        if action != "ui" or binding is not None:
            raise ValueError(
                "Use hug.File only on an unregistered function with hug ui or hug web."
            )
        if (
            uploads != 1
            or records
            or repeated
            or any(
                field[1] in ("strings", "integers", "floats", "booleans")
                for field in fields
            )
        ):
            raise ValueError(
                "Use one hug.File with scalar fields. Remove records and lists from this form."
            )
    for field, _, choices, *_ in fields:
        if (_sensitive(field) and (action not in ("run", "command") or choices)) or (
            choices and "key" in field.lower().replace(".", "_").split("_")
        ):
            raise ValueError(f"{field}: secret values require a custom interface")
    references = {
        name: hint for name, hint in converters.items() if isinstance(hint, Reference)
    }
    checks = _record_checks(records)
    durations = {
        name: hint.unit
        for name, hint in converters.items()
        if isinstance(hint, Duration)
    }
    for name in durations:
        del converters[name]
    switches, conditions = control_rules(function, records, fields)
    formats = {
        prefix + name: schema
        for prefix, group in [
            ("", converters),
            *((row.path + ".", row.converters) for row in repeated),
        ]
        for name, converter in group.items()
        if (schema := getattr(converter, "__hug_schema__", None))
    }
    formats.update(filter_formats)
    for row in repeated:
        for name, *_ in row.fields:
            path = f"{row.path}.{name}"
            if path in descriptions:
                formats.setdefault(path, {}).setdefault(
                    "description", descriptions[path]
                )
    # Commands parse Args in _argument_help, including explicit {default} opt-ins.
    argument_docs = {} if action == "command" else fallback
    descriptions = {
        key: text
        for key, *_ in fields
        if not _hide_default(key)
        and (text := descriptions.get(key) or argument_docs.get(key))
    }
    if (
        descriptions
        or item_descriptions
        or result_help
        or references
        or checks
        or durations
        or switches
        or conditions
        or formats
        or locations
        or explicit_body
    ):
        fields = InputFields(fields, references, checks)
        fields.descriptions = descriptions
        fields.item_descriptions = item_descriptions
        fields.result_help = result_help
        fields.form_only = form_only
        fields.strict_sources = sorted(strict_sources)
        fields.locations = locations
        fields.formats = formats
        fields.durations = durations
        fields.available = switches
        fields.requirements = conditions
    check = preconditions(function, signature, fields, binding)
    ensure = postconditions(function, signature, fields, binding, converters)
    positional = tuple(
        (p.name, p.default)
        for p in signature.parameters.values()
        if p.kind == p.POSITIONAL_ONLY
    )

    # Collect only independent wire conversions. Reference checks, providers,
    # and custom model loaders still short circuit.
    collect = (
        len(converters) > 1
        and not getattr(binding, "provide", None)
        and all(
            (
                hasattr(converter, "__hug_schema__")
                or hasattr(converter, "__hug_model__")
            )
            for converter in converters.values()
        )
    )

    def arguments(kwargs):
        if overrides:
            kwargs = {**overrides, **kwargs}
        corrections = []
        for field, convert in converters.items():
            if kwargs.get(field) is not None:
                if isinstance(convert, Reference):
                    convert.validate(field, kwargs[field], kwargs.get("_actor"))
                else:
                    try:
                        kwargs[field] = convert(kwargs[field])
                    except InputError as error:
                        if not collect:
                            raise
                        corrections.append(error)
                    if collect and _native.cancelled():
                        from concurrent.futures import CancelledError

                        raise CancelledError
        if corrections:
            if len(corrections) == 1:
                raise corrections[0]
            from hug._errors import _ModelCorrections, native_corrections

            if any(type(e) is _ModelCorrections for e in corrections):
                issues = []
                for error in corrections:
                    batch = native_corrections(error)
                    if not batch:
                        raise error
                    issues.extend(batch)
                    if len(issues) >= 64:
                        break
                raise _ModelCorrections(issues[:64])
            raise _Corrections(*corrections)
        if check:
            check(kwargs)
        for construct_filter in filters:
            construct_filter(kwargs)
        if records or repeated:
            from ._records import construct

            construct(records, kwargs, repeated)
        if positional:
            return [kwargs.pop(key, default) for key, default in positional], kwargs
        return (), kwargs

    def call(**kwargs):
        args, named = arguments(kwargs)
        return execute(*args, **named)

    if binding and binding.kind == "page":
        if result_bounds(signature.return_annotation):
            raise ValueError(
                "Declare a scalar result guarantee on a form action or operation."
            )
        if binding.template:
            from ._templates import renderer

            render = renderer(
                binding.module_file,
                binding.template,
                call,
                signature.return_annotation,
                await_result,
            )
        else:
            from ._pages import describe

            if any(field.startswith(("cursor.", "filter.")) for field, *_ in fields):
                raise ValueError(
                    "Rename the record. Pages reserve cursor.* and filter.* for tables."
                )
            render = describe(call, await_result, _handler, destinations=destinations)
        return render, function.__name__, inspect.getdoc(function) or "", fields

    if binding and binding.streaming:
        from ._streams import streaming

        produce = streaming(
            function,
            signature.return_annotation,
            binding,
            call,
            await_result,
            scoped,
            telemetry,
        )
        return produce, function.__name__, inspect.getdoc(function) or "", fields

    if action in ("serve", "mcp") or (
        binding
        and binding.kind
        in ("get", "post", "put", "patch", "delete", "head", "options", "cli")
    ):
        # On Python 3.11/3.12 the first threading import identifies the main
        # thread. Do it here, before a native callback starts the lazy loop.
        import threading  # noqa: F401

        from ._response import compile_response

        finish = compile_response(
            signature.return_annotation,
            include,
            ensure,
            binding,
            await_result,
            telemetry,
            mcp=action == "mcp",
            function=function,
        )
    else:
        from ._output_plan import selected

        host = interface or (
            "desktop" if local_form else "web" if action in ("form", "ui") else "cli"
        )
        project = selected(
            function,
            signature.return_annotation,
            binding,
            "text" if host == "cli" else "ui",
            host,
            include,
        ) or compile_result(
            signature.return_annotation, include=include, local_datetime=local_form
        )

        fallback = (
            action in ("run", "command")
            and include is None
            and (
                signature.return_annotation is inspect.Signature.empty
                or signature.return_annotation is Any
            )
        )

        def finish(value, args, named):
            if fallback:
                from ._meaning import plain

                value = plain(value)
            public = project(value)
            return ensure(public, args, named) if ensure else public

    # Classify only an explicit refusal from the operation. A provider,
    # converter, result projection or cleanup may fail after a write.
    def refuse(error):
        if type(error) is Busy and not error.args:
            raise _native._BusyRefusal() from None
        raise error

    from contextlib import nullcontext

    untraced = nullcontext()
    if scoped:
        from ._async import run_blocking

        async def invoke(**kwargs):
            args, named = arguments(kwargs)
            try:
                with telemetry.stage("hug.handler") if telemetry else untraced:
                    if inspect.iscoroutinefunction(execute):
                        value = await execute(*args, **named)
                    else:
                        value = await run_blocking(execute, *args, **named)
                        if inspect.isawaitable(value):
                            value = await value
            except Duplicate as error:
                raise error.correction(records) from None
            except Busy as error:
                refuse(error)
            return finish(value, args, named)
    else:

        def invoke(**kwargs):
            args, named = arguments(kwargs)
            try:
                with telemetry.stage("hug.handler") if telemetry else untraced:
                    value = await_result(execute(*args, **named))
            except Duplicate as error:
                raise error.correction(records) from None
            except ValueError as error:
                if local_form:
                    _report_store_issue(error)
                raise
            except NameError as error:
                if local_form:
                    frame = error.__traceback__
                    while frame:
                        if frame.tb_frame.f_code is function.__code__:
                            print(
                                f"{function.__name__} at line {frame.tb_lineno}: "
                                "check for a misspelled or undefined name. "
                                "Check the outcome before trying again.",
                                file=sys.stderr,
                            )
                            break
                        frame = frame.tb_next
                raise
            except Busy as error:
                refuse(error)
            return finish(value, args, named)

    if binding and binding.kind == "cli" and callable(binding.output):
        # A formatter can fail after a write. Never report this as a refusal.
        def formatted(**kwargs):
            public = invoke(**kwargs)
            try:
                text = await_result(binding.output(public))
                if type(text) is not str:
                    raise TypeError
                text.encode("utf-8")
            except KeyboardInterrupt:
                raise
            except BaseException:  # noqa: BLE001 - a write may already have succeeded
                raise ProjectionError(
                    "CLI formatter failed. Return Unicode text. Check the outcome before running again."
                ) from None
            return text

        return formatted, binding.name, _command_doc(function), fields

    name = binding.name if binding and binding.kind == "cli" else function.__name__
    doc = (
        _command_doc(function)
        if action == "command"
        else inspect.getdoc(function) or ""
    )
    if action in ("ui", "serve", "mcp"):
        # Keep the example transcript out of forms and OpenAPI descriptions.
        doc = doc.partition(">>>")[0].rstrip()
    return invoke, name, doc, fields


def _fixture_plan(function, action, exercise):
    def execute(await_result):
        plan = _handler(
            function, resolved_signature(function), action, None, await_result
        )
        return exercise(plan)

    return _async_worker(execute)


def _fixture_settings(source, plan):
    if source is None:
        return "{}"
    return _native.presentation(source, plan[1], [field[0] for field in plan[3]])


def fixture_ui(function, exercise, source=None):
    import json

    def check(plan):
        settings = _fixture_settings(source, plan)
        booleans = {key for key, kind, *_ in plan[3] if kind == "bool"}
        expected = json.loads(settings)
        for key, kind, choices, *_ in plan[3]:
            requirement = control(kind, choices)[2]
            if requirement:
                field = expected.setdefault("fields", {}).setdefault(key, {})
                field["requirement"] = requirement
        return exercise(_native.fixture_ui(plan, settings), expected, booleans)

    return _fixture_plan(function, "fixture", check)


def fixture_http(function, body: str) -> tuple[int, str, str]:
    return _fixture_plan(
        function, "serve", lambda plan: _native.fixture_http(plan, body)
    )


def _async_worker(execute):
    from ._async import AsyncBridge

    with AsyncBridge() as await_result:
        return execute(await_result)


def _check_transport(target, entries, *, in_process=False):
    if not in_process and any(e.unversioned_only for e in entries):
        raise ValueError(
            "Use hug.asgi.Application for versions=False so header and query selectors are checked."
        )
    namespace = vars(target)
    for ns in (
        namespace,
        *(e.declaring_namespace for e in entries if e.http),
        *(getattr(e.function, "__globals__", {}) for e in entries if e.http),
    ):
        if in_process and ns is namespace:
            continue
        if (
            ns.get("__hug_middleware__")
            or ns.get("__hug_fallbacks__")
            or ns.get("__hug_inputs__")
        ):
            raise ValueError(
                "Serve the declaring module through hug.asgi.Application to preserve middleware, input formats and fallback routes."
            )


def _http_routes(target, plans, bridge, *, local_docs=False):
    """Compile the identical route table for the listener and in-process client."""
    from functools import partial

    from ._openapi import documentation_routes
    from ._providers import identify
    from ._registry import with_automatic_heads

    routes = []
    _check_transport(
        target,
        [entry for entry, _ in plans],
        in_process=getattr(bridge, "in_process", False),
    )
    for entry, plan in with_automatic_heads(plans):
        actor = None
        if entry.kind == "ui" and entry.provide:
            provider = entry.provide["_actor"]
            if hasattr(bridge, "unused_overrides"):
                bridge.unused_overrides.discard(id(provider))
            actor = partial(
                identify,
                getattr(bridge, "provider_overrides", {}).get(provider, provider),
            )
        kind = "template" if entry.template else entry.kind
        if kind == "head" and entry.auto_head and hasattr(plan[0], "__hug_request__"):
            # Request-aware checks and directives bind the HTTP method. Keep
            # the GET callback but let its checks observe the real HEAD.
            plan = _handler(
                entry.function,
                resolved_signature(entry.function, entry),
                "dev",
                entry,
                bridge,
                telemetry=vars(target).get("__hug_telemetry__"),
            )
        if entry.streaming:
            plan[0].__hug_stream__ = (entry.stream_format, entry.heartbeat)
        routes.append(
            (
                kind,
                entry.name,
                plan,
                entry.timeout_ms,
                entry.title,
                entry.button,
                actor,
            )
        )
    return routes + documentation_routes(
        target, plans, prefix=getattr(bridge, "docs_prefix", ""), local_docs=local_docs
    )


def describe_formats(fields, properties):
    """Attach codec metadata only to leaves already in the public native plan."""
    formats = dict(getattr(fields, "formats", {}))
    for key, text in getattr(fields, "descriptions", {}).items():
        formats[key] = {"description": text, **formats.get(key, {})}
    items = getattr(fields, "item_descriptions", {})
    for path in formats.keys() | items.keys():
        node = properties.get(path)  # Query parameters keep their full dotted names.
        if node is None:
            node = {"properties": properties}
            for part in path.split("."):
                node = node.get("items", node).get("properties", {}).get(part)
                if node is None:
                    break
        if node is not None:
            metadata = formats.get(path, {})
            # The native query schema explains how to request a null or empty default.
            existing = node.get("description")
            node.update(metadata)
            if (
                existing
                and metadata.get("description")
                and existing != node["description"]
            ):
                node["description"] += " " + existing
            if path in items and isinstance(node.get("items"), dict):
                node["items"]["description"] = items[path]


if __name__ == "__main__":
    sys.exit(main())
