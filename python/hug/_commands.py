"""Trusted console entry points and their in-process test runner."""

import inspect
import io
import json
import math
import os
import re
import sys
from collections.abc import Sequence
from contextlib import (
    chdir,
    contextmanager,
    nullcontext,
    redirect_stderr,
    redirect_stdout,
)
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from . import _native, console
from ._async import AsyncBridge
from ._lifespan import registered, resources
from ._registry import UNSET, _check_status
from ._signatures import _hide_default, shape, signature


@dataclass(frozen=True, slots=True)
class Option:
    """Make a parameter a named option. The long spelling follows its name."""

    short: str | None = None
    help: str = ""
    env: str | None = None
    prompt: str | None = None
    hide_input: bool = False
    confirmation: bool = False
    path: bool | Literal["file", "directory"] = False
    exists: bool = False
    aliases: Sequence[str] = ()
    negative: str | None = None
    format: Literal["json"] | None = None
    default: str | int | float | bool | None = UNSET

    def __post_init__(self):
        if (
            self.default is not UNSET
            and self.default is not None
            and type(self.default) not in (str, int, float, bool)
        ):
            raise TypeError("Use a scalar or None for an option default.")
        if isinstance(self.aliases, str):
            raise TypeError("Supply a sequence of long aliases.")
        object.__setattr__(self, "aliases", tuple(self.aliases))
        names = self.aliases + (() if self.negative is None else (self.negative,))
        if any(
            not isinstance(name, str)
            or not re.fullmatch("--[a-zA-Z][a-zA-Z0-9-]*", name)
            for name in names
        ):
            raise ValueError("Use long option names such as --output-dir.")
        if self.path not in (True, False, "file", "directory") or self.format not in (
            None,
            "json",
        ):
            raise ValueError("Use path='file', path='directory' or format='json'.")
        if self.short is not None and (
            not re.fullmatch("-[a-zA-Z]", self.short) or self.short == "-h"
        ):
            raise ValueError("Use a short option such as -s. Help reserves -h.")
        if self.env is not None and not re.fullmatch(
            "[a-zA-Z_][a-zA-Z_0-9]*", self.env
        ):
            raise ValueError("Use an environment variable name such as APP_REGION.")
        if (self.hide_input or self.confirmation) and not self.prompt:
            raise ValueError("Set prompt to enable masking or confirmation.")


@dataclass(frozen=True, slots=True)
class Argument:
    """Describe a required positional parameter without changing its spelling."""

    help: str = ""


class _Usage(ValueError):
    pass


def _named(kind, keyword, nullable, required):
    return (
        keyword
        or not required
        or nullable
        or kind in ("strings", "integers", "floats", "booleans", "records")
    )


def validate_metadata(sig):
    """Parameter options must describe the whole value, including omission."""

    def nested(hint):
        parts = get_args(hint)
        if get_origin(hint) is Annotated:
            return any(
                isinstance(item, (Option, Argument)) for item in parts[1:]
            ) or nested(parts[0])
        return any(nested(part) for part in parts)

    for name, param in sig.parameters.items():
        hint = param.annotation
        if get_origin(hint) is Annotated:
            hint = get_args(hint)[0]
        if nested(hint):
            raise _Usage(
                f"{name}: put Option or Argument on the outermost Annotated, "
                "for example Annotated[int | None, hug.Option()]."
            )


def has_command_metadata(sig):
    """Only explicit Option or Argument metadata opts a module command in."""
    validate_metadata(sig)
    return any(
        isinstance(item, (Option, Argument))
        for param in sig.parameters.values()
        if get_origin(param.annotation) is Annotated
        for item in get_args(param.annotation)[1:]
    )


def _plan(function, bridge, entry=None, sig=None):
    from ._worker import _handler

    if sig is None:
        sig = signature(function, entry)
    validate_metadata(sig)
    if entry:
        _check_status(entry, sig.return_annotation, entry.result_origin)
    hints = dict(entry.command_options) if entry else {}
    paths = set()
    params = []
    for param in sig.parameters.values():
        # Root callbacks previously ran without arguments. Keep unannotated
        # closure defaults out of help and out of the user's control.
        if entry is None and param.annotation is param.empty:
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            if param.name.startswith("_"):
                params.append(param)
            elif param.kind == param.POSITIONAL_ONLY or param.default is param.empty:
                raise _Usage(
                    f"{param.name}: annotate root options or mark private defaults with _."
                )
            continue
        if entry and param.annotation is list and param.default is None:
            param = param.replace(annotation=list[str] | None)
        base = param.annotation
        if get_origin(base) is Annotated:
            base, *metadata = get_args(base)
            others = []
            for item in metadata:
                if isinstance(item, (Option, Argument)):
                    if param.name in hints:
                        raise _Usage(
                            f"{param.name}: declare only one Argument or Option."
                        )
                    hints[param.name] = item
                else:
                    others.append(item)
            param = param.replace(
                annotation=Annotated[base, *others] if others else base
            )
        hint = hints.get(param.name)
        if isinstance(hint, Option) and hint.format == "json":
            if param.annotation != base:
                raise _Usage(
                    f"{param.name}: do not combine JSON with other converters."
                )
            obj = base
            nullable = (
                get_origin(base) in (Union, UnionType)
                and type(None) in get_args(base)
                and len(get_args(base)) == 2
            )
            if nullable:
                obj = next(arg for arg in get_args(base) if arg is not type(None))
            if obj is not dict and not (
                get_origin(obj) is dict and get_args(obj) == (str, Any)
            ):
                raise _Usage(
                    f"{param.name}: use format='json' with dict or dict[str, Any]."
                )
            param = param.replace(annotation=str | None if nullable else str)
        if base is Path or base == (Path | None):
            paths.add(param.name)
        params.append(param)
    option_defaults = {
        key: hint.default
        for key, hint in hints.items()
        if isinstance(hint, Option) and hint.default is not UNSET
    }
    if option_defaults:
        if entry is None:
            raise _Usage("Use Option(default=...) on a command parameter.")
        entry = replace(entry, defaults={**option_defaults, **entry.defaults})
    handler, name, doc, fields = _handler(
        function, sig.replace(parameters=params), "command", entry, bridge
    )
    if unknown := hints.keys() - {f[0] for f in fields}:
        raise _Usage(
            f"{min(unknown)}: use Argument or Option on a public command field."
        )
    # Only change the wire description. Preserve positional-only calls.
    options = {}
    aliases = {}
    reserved = {"--help", "--version", "--completion", "--traceback"}
    for key, kind, _, _, _, nullable, required in fields:
        flag = "--" + key.replace("_", "-")
        reserved.add(flag)
        if nullable:
            reserved.add("--null-" + flag[2:])
        if kind == "bool" and not required:
            reserved.add("--no-" + flag[2:])
    for index, description in enumerate(fields):
        key, kind, choices, default, keyword, nullable, required = description
        hint = hints.get(key)
        keyword = keyword or isinstance(hint, Option) or entry is None
        if isinstance(hint, Argument):
            if _named(kind, keyword, nullable, required):
                raise _Usage(f"{key}: use Argument on a required positional parameter.")
            hint = Option(help=hint.help)
        if key in paths and not (hint and hint.path):
            hint = replace(hint or Option(), path=True)
        if hint:
            if (hint.exists or hint.path) and (kind != "str" or hint.format):
                raise _Usage(f"{key}: path checks need Path or str.")
            if hint.negative and (kind != "bool" or required):
                raise _Usage(f"{key}: negative requires an optional boolean flag.")
            options[key] = hint
            flag = "--" + key.replace("_", "-")
            names = list(hint.aliases)
            if hint.short:
                names.append(hint.short)
            if hint.negative:
                names.append(hint.negative)
            for alias in names:
                if (
                    alias in reserved
                    or alias in aliases
                    or (entry is None and alias == "--no-input")
                ):
                    label = "short option" if len(alias) == 2 else "option"
                    raise _Usage(f"Conflicting {label} {alias}.")
                aliases[alias] = "--no-" + flag[2:] if alias == hint.negative else flag
        fields[index] = key, kind, choices, default, keyword, nullable, required
    plan = (handler, name, doc, fields)
    if error := _native.check_plan(plan, True):
        raise _Usage(error)
    return plan, options, aliases


def _command_plan(entry, bridge, sig=None):
    try:
        return _plan(entry.function, bridge, entry, sig)
    except (TypeError, ValueError, _native.PlanError) as error:
        raise _Usage(f"{entry.name}: {error}") from None


def _labels(fields, options):
    positionals = []
    flags = []
    for key, kind, choices, default, keyword, nullable, required in fields:
        option = options.get(key, Option())
        flag = key.replace("_", "-")
        named = _named(kind, keyword, nullable, required)
        label = f"--{flag}" if named else key
        if option.short:
            label = f"{option.short}, {label}"
        if option.aliases:
            label += ", " + ", ".join(option.aliases)
        if kind == "bool" and not required:
            label += " / " + (option.negative or f"--no-{flag}")
        elif option.format:
            label += " JSON OBJECT"
        elif option.path and kind == "str" and not choices:
            label += " PATH"
        elif kind == "str" and choices:
            label += " {" + ", ".join(repr(c) for c in choices) + "}"
        elif kind in ("range_int", "range_float", "length_str"):
            label += " " + choices[1]
        else:
            label += " " + {
                "strings": "TEXT (repeatable)",
                "integers": "INT (repeatable)",
                "floats": "FLOAT (repeatable)",
                "booleans": "BOOL (repeatable)",
                "records": "JSON ARRAY",
            }.get(kind, kind.upper())
        if nullable:
            label += f" / --null-{flag}"
        if required:
            label += " (required)"
        elif (
            not _hide_default(key)
            and not option.hide_input
            and (
                default is None
                or type(default) in (int, float, bool)
                or kind == "str"
                and choices
            )
        ):
            label += f" (default {default!r})"
        else:
            label += " (default hidden)"
        if option.env:
            label += f" [env {option.env}]"
        (flags if named else positionals).append(f"  {label}  {option.help}".rstrip())
    return positionals, flags


def _output(*parts, sep=" "):
    from ._worker import _print_command

    return _print_command(None, 0, sep.join(map(str, parts)))


def _help(plan, options, prog):
    _, name, doc, fields = plan
    positionals, flags = _labels(fields, options)
    _output(
        f"Usage: {prog} {name} [OPTIONS]", *(line.split()[0] for line in positionals)
    )
    if doc:
        _output("\n" + doc)
    if positionals:
        _output("\nArguments:", *positionals, sep="\n")
    _output("\nOptions:", *flags, "  -h, --help  Show this help.", sep="\n")


def _prompt(option, simulated):
    def read(label):
        if option.hide_input and not simulated:
            import getpass
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                return getpass.getpass(label + ": ", stream=sys.stderr)
        print(label + ": ", file=sys.stderr, end="", flush=True)
        return input()

    try:
        value = read(option.prompt)
        if option.confirmation and read("Repeat to confirm") != value:
            raise _Usage("Confirmation did not match.")
        return value
    except EOFError:
        raise _Usage("Input ended before the prompt was answered.") from None


def _switches(fields):
    return {
        "--" + key.replace("_", "-")
        for key, kind, *_, required in fields
        if kind == "bool" and not required
    }


def _expand(arg, aliases, switches):
    if arg.startswith("--"):
        name, equals, value = arg.partition("=")
        return [aliases.get(name, name) + equals + value]
    tokens = []
    while arg[:2] in aliases:
        flag, suffix = aliases[arg[:2]], arg[2:]
        if not suffix or suffix.startswith("="):
            return [*tokens, flag + suffix]
        if flag not in switches:
            return [*tokens, flag + "=" + suffix]
        tokens.append(flag)
        arg = "-" + suffix
    if tokens or (re.match(r"^-[a-zA-Z]", arg) and arg != "-h"):
        raise _Usage(f"Unknown short option {arg[:2]}. Use -- before positional text.")
    return [arg]


def _arguments(args, fields, options, aliases, simulated):
    # Apply fallbacks as attached values so environment or prompt text can
    # never become a second option. The native binder validates every value.
    stop = args.index("--") if "--" in args else len(args)
    tokens = []
    supplied = set()
    switches = _switches(fields)
    for arg in args[:stop]:
        for token in _expand(arg, aliases, switches):
            supplied.add(token.partition("=")[0])
            tokens.append(token)
    for key, kind, _, _, _, nullable, required in fields:
        if key not in options:
            continue
        option = options[key]
        name = key.replace("_", "-")
        flag = "--" + name
        if (
            flag in supplied
            or (nullable and "--null-" + name in supplied)
            or (kind == "bool" and not required and "--no-" + name in supplied)
        ):
            continue
        value = os.environ.get(option.env) if option.env else None
        if (
            value is None
            and option.prompt
            and simulated is not None
            and "CI" not in os.environ
            and (simulated or sys.stdin.isatty() and sys.stderr.isatty())
        ):
            value = _prompt(option, simulated)
        if value is None:
            continue
        if kind == "bool" and not required:
            if value.lower() not in ("true", "false"):
                raise _Usage(f"{flag}: use true or false.")
            tokens.append(flag if value.lower() == "true" else "--no-" + name)
        else:
            tokens.append(f"{flag}={value}")
    return tokens + args[stop:]


def _completion(paths, prog, shell):
    """Export public choices once. No app discovery or execution on Tab."""

    def inert(word):
        return bool(re.fullmatch(r"[A-Za-z0-9_.-]+", word))

    commands = {}
    with AsyncBridge() as bridge:
        for path, entry in paths.items():
            if not all(map(inert, path)):
                continue
            plan, options, _ = _command_plan(entry, bridge)
            flags = {}
            positional = []
            for key, kind, values, _, keyword, nullable, required in plan[3]:
                option = options.get(key, Option())
                choices = []
                if not option.hide_input and not _hide_default(key):
                    if kind == "str" and values:
                        choices = [v for v in values if inert(v)]
                    elif option.path:
                        choices = ["/"]
                if not _named(kind, keyword, nullable, required):
                    positional.append(choices)
                    continue
                name = key.replace("_", "-")
                if not inert(name):
                    continue
                if kind == "bool" and not required:
                    choices = None
                    flags[option.negative or "--no-" + name] = None
                if nullable:
                    flags["--null-" + name] = None
                flags["--" + name] = choices
                for alias in option.aliases:
                    flags[alias] = choices
                if option.short:
                    flags[option.short] = choices
            commands[" ".join(path)] = {"flags": flags, "positional": positional}
    script = _native.completion_script(
        shell, prog.removesuffix(".exe"), json.dumps(commands, sort_keys=True)
    )
    if not script:
        raise _Usage(
            "Use --completion bash, zsh, fish or powershell on a named console script."
        )
    return _output(script)


def _root_options(callback):
    if inspect.isfunction(callback) or inspect.ismethod(callback):
        for param in shape(callback).parameters.values():
            if not param.name.startswith("_") and param.annotation is not param.empty:
                yield param


def _split_root(args, plan, aliases):
    # Find the command boundary only. Leave all parsing and validation to Rust.
    flags = {}
    for key, kind, _, _, _, nullable, required in plan[3]:
        name = key.replace("_", "-")
        switch = kind == "bool" and not required
        flags["--" + name] = switch
        if switch:
            flags["--no-" + name] = True
        if nullable:
            flags["--null-" + name] = True
    if reserved := flags.keys() & {
        "--version",
        "--no-input",
        "--completion",
        "--traceback",
    }:
        raise _Usage(f"Reserved root option {min(reserved)}.")
    switches = _switches(plan[3])
    index = 0
    while index < len(args) and args[index].startswith("-"):
        if args[index] in ("--help", "-h"):
            break
        flag, equals, _ = _expand(args[index], aliases, switches)[-1].partition("=")
        if flag not in flags:
            raise _Usage(f"Unknown root option {flag}.")
        index += 1
        if not flags[flag] and not equals:
            if (
                index == len(args)
                or args[index].startswith("--")
                or re.match(r"^-[a-zA-Z]", args[index])
            ):
                raise _Usage(f"Missing value for {flag}.")
            index += 1
    return args[:index], args[index:]


def _select(paths, args, prog, flags, introduction):
    prefix = ()
    while prefix not in paths:
        depth = len(prefix)
        children = {}
        for parts, entry in sorted(paths.items()):
            if parts[:depth] == prefix:
                doc = inspect.getdoc(entry.function) or ""
                children[parts[depth]] = (
                    doc.split("\n")[0] if len(parts) == depth + 1 else ""
                )
        if len(args) == depth or args[depth] in ("--help", "-h"):
            _output(
                "Usage:",
                prog,
                *prefix,
                "COMMAND [ARGS]..." if depth else "[OPTIONS] COMMAND [ARGS]...",
            )
            if not depth and introduction:
                _output("\n" + introduction)
            _output("\nCommands:")
            for key, summary in children.items():
                _output(f"  {key}  {summary}".rstrip())
            if not depth:
                _output(
                    "\nOptions:",
                    *flags,
                    "  --no-input  Disable prompts.",
                    "  --traceback  Show application errors (may reveal private data).",
                    "  --completion SHELL  Print a completion script.",
                    "  -h, --help  Show this help.",
                    sep="\n",
                )
            return None
        if args[depth] not in children:
            raise _Usage(f"Unknown command. Choose from {', '.join(children)}.")
        prefix += (args[depth],)
    return paths[prefix], args[len(prefix) :]


def _finite_number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Expected a finite number.")
    return value


def _validate(values, options, fields):
    """Validate bound inputs before resources, callbacks or handlers run."""
    for key, _, _, default, *_ in fields:
        option = options.get(key)
        if option is None:
            continue
        # Rust omits absent inputs so that Python defaults stay intact.
        value = values.get(key, default)
        if value is None:
            continue
        flag = "--" + key.replace("_", "-")
        if option.format == "json":
            try:
                obj = json.loads(
                    value, parse_constant=_finite_number, parse_float=_finite_number
                )
            except (ValueError, RecursionError):
                raise _Usage(f"{flag}: expected a JSON object.") from None
            if not isinstance(obj, dict):
                raise _Usage(f"{flag}: expected a JSON object.")
            values[key] = obj
        if option.exists or option.path in ("file", "directory"):
            path = Path(value)
            try:
                exists = path.exists()
                if option.exists and not exists:
                    raise _Usage(f"{flag}: path does not exist.")
                if exists and option.path == "file" and not path.is_file():
                    raise _Usage(f"{flag}: expected a file.")
                if exists and option.path == "directory" and not path.is_dir():
                    raise _Usage(f"{flag}: expected a directory.")
            except OSError:
                raise _Usage(f"{flag}: cannot inspect path.") from None


def _dispatch(group, args, overrides, simulated, sig, inferred):
    from ._registry import Group, bindings
    from ._worker import _print_command

    paths = {}
    for entry in (inferred,) if inferred else bindings(group):
        if entry.kind == "cli":
            for path in (entry.name, *entry.aliases):
                parts = tuple(path.split())
                if parts in paths:
                    raise _Usage(f"Conflicting command {path}.")
                paths[parts] = entry
    for path in paths:
        if any(path[:index] in paths for index in range(1, len(path))):
            raise _Usage(f"Command hides a nested command: {' '.join(path)}.")
    prog = Path(sys.argv[0]).name
    if inspect.ismodule(group) and getattr(group, "__file__", None):
        prog = f"hug run {Path(group.__file__).name}"
    if args[:1] == ["--completion"]:
        if len(args) != 2:
            raise _Usage("Choose bash, zsh, fish or powershell.")
        return _completion(paths, prog, args[1])
    root = isinstance(group, Group)
    if root and args == ["--version"]:
        return _output(prog, group.version)
    with AsyncBridge() as bridge:
        bridge.provider_overrides = overrides
        flags = ["  --version  Show the application version."] if root else []
        callback = group.callbacks[0] if root and group.callbacks else None
        root_plan = None
        try:
            if any(_root_options(callback)):
                root_plan, settings, aliases = _plan(callback, bridge)
                root_args, args = _split_root(args, root_plan, aliases)
                flags.extend(_labels(root_plan[3], settings)[1])
            selected = _select(paths, args, prog, flags, group.cli_help if root else "")
            if selected is None:
                return 0
            entry, args = selected
            if root_plan and (
                not entry.callbacks or entry.callbacks[0] is not callback
            ):
                raise _Usage("Set the root callback before registering commands.")
            from ._surfaces import check_policy

            check_policy(group, entry.function, entry)
        except (TypeError, ValueError) as error:
            raise _Usage(str(error)) from None
        if args == ["--version"] and entry.command_version is not None:
            return _output(entry.name, entry.command_version)
        plan, options, command_aliases = _command_plan(entry, bridge, sig)
        if args in (["--help"], ["-h"]):
            _help(plan, options, prog)
            return 0
        if root_plan:
            # Bind root options with the native parser, but defer the callback
            # until command validation succeeds. No application code on help.
            bound = {}

            def collect(_authorization, /, **values):
                bound.update(values)

            root_tokens = _arguments(
                root_args, root_plan[3], settings, aliases, simulated
            )
            code, text = _native.run_command(
                (collect, prog, "", root_plan[3]), root_tokens, False
            )
            if code:
                raise _Usage(text)
            _validate(bound, settings, root_plan[3])
        elif not root and entry.callbacks:
            # A mount retains callbacks but has no single root option namespace.
            for param in _root_options(entry.callbacks[0]):
                if param.default is param.empty and param.kind not in (
                    param.VAR_POSITIONAL,
                    param.VAR_KEYWORD,
                ):
                    option = "--" + param.name.replace("_", "-")
                    raise _Usage(
                        f"{entry.name} requires root option {option}. "
                        f"Use the installed command with {option} before {entry.name} "
                        "or give the root callback a default."
                    )
        tokens = _arguments(args, plan[3], options, command_aliases, simulated)
        silent = False
        failed = False

        def call(authorization, /, **kwargs):
            nonlocal silent, failed
            _validate(kwargs, options, plan[3])
            with resources(registered(group, http=False), bridge):
                callbacks = entry.callbacks
                if root_plan:
                    root_plan[0](**bound)
                    callbacks = callbacks[1:]
                for prepare in callbacks:
                    bridge(prepare())
                value = plan[0](authorization, **kwargs)
                if entry.command_result == "status":
                    if type(value) is not bool:
                        raise TypeError("Use result='status' with a boolean result.")
                    failed = not value
                if entry.command_result in ("status", "silent"):
                    silent = True
                    return None
                # Native text rendering cannot distinguish None from the string "null".
                silent = value is None and entry.grouped and entry.output is None
                return value

        inherit = root and group.cli_stdout == "inherit"
        with nullcontext() if inherit else redirect_stdout(sys.stderr):
            code, text = _native.run_command(
                (call, *plan[1:]), tokens, entry.output == "json"
            )
    if failed and not code:
        return 1
    return _print_command(bridge, code, text, silent)


def _run(group, args, overrides, simulated, sig=None, *, inferred=None):
    args = list(args)
    diagnostic = False
    while args and args[0] in ("--traceback", "--no-input"):
        if args.pop(0) == "--traceback":
            diagnostic = True
        else:
            simulated = None
    token = console._input_enabled.set(simulated is not None)
    try:
        return _dispatch(group, args, overrides, simulated, sig, inferred), None
    except console.CommandError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1, exc
    except console.Exit as exc:
        return exc.code, None
    except (_Usage, _native.PlanError) as exc:
        print(f"{exc} Try --help.", file=sys.stderr)
        return 2, exc
    except PermissionError as exc:
        print("Permission denied.", file=sys.stderr)
        return 1, exc
    except KeyboardInterrupt as exc:
        print("Interrupted.", file=sys.stderr)
        return 130, exc
    except SystemExit as exc:
        return (
            0 if exc.code is None else exc.code if type(exc.code) is int else 1
        ), exc
    except Exception as exc:  # noqa: BLE001 - keep application errors private by default
        if diagnostic:
            import traceback

            traceback.print_exc()
        print("Command failed. Check the outcome before trying again.", file=sys.stderr)
        return 1, exc
    finally:
        console._input_enabled.reset(token)


def main(group, argv=None) -> int:
    """Return a console entry point's exit status."""
    args = sys.argv[1:] if argv is None else argv
    if sys.stderr is None:
        # print(file=None) would mix diagnostics into a data pipeline.
        with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stderr(sink):
            return _run(group, args, {}, False)[0]
    return _run(group, args, {}, False)[0]


@dataclass(frozen=True, slots=True)
class CliResult:
    exit_code: int
    stdout: str
    stderr: str
    exception: BaseException | None

    def __repr__(self):
        error = type(self.exception).__name__ if self.exception is not None else None
        return (
            f"CliResult(exit_code={self.exit_code}, stdout={self.stdout!r}, "
            f"stderr={self.stderr!r}, exception={error})"
        )

    @property
    def output(self):
        return self.stdout


@contextmanager
def _capture(fd, capture_fds):
    """Include inherited child writes in the same stream as Python writes."""
    if not capture_fds:
        yield io.StringIO()
        return
    stream = sys.stdout if fd == 1 else sys.stderr
    if stream is not None:
        stream.flush()
    inheritable = os.get_inheritable(fd)
    saved = os.dup(fd)
    try:
        with TemporaryFile(
            mode="w+", encoding="utf-8", errors="replace", buffering=1
        ) as output:
            os.dup2(output.fileno(), fd)
            try:
                yield output
            finally:
                os.dup2(saved, fd, inheritable=inheritable)
    finally:
        os.close(saved)


class CliRunner:
    """Run trusted commands serially. Streams, environment and cwd are process-wide."""

    def __init__(self, group, *, overrides=None, capture_fds=False):
        self.capture_fds = capture_fds
        self.group = group
        self.overrides = dict(overrides or {})

    @contextmanager
    def isolated_filesystem(self):
        with TemporaryDirectory() as directory, chdir(directory):
            yield Path(directory)

    def invoke(self, args, *, input=None, env=None, cwd=None, prog_name=None):
        from unittest.mock import patch

        args = list(args)
        with (
            _capture(1, self.capture_fds) as stdout,
            _capture(2, self.capture_fds) as stderr,
            patch.dict(os.environ),
            chdir(cwd or Path.cwd()),
            patch.object(sys, "stdin", io.StringIO(input or "")),
            patch.object(sys, "argv", [prog_name or sys.argv[0], *args]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            for key, value in (env or {}).items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            code, error = _run(self.group, args, self.overrides, input is not None)
            stdout.seek(0)
            stderr.seek(0)
            return CliResult(code, stdout.read(), stderr.read(), error)
