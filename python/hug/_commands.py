"""Trusted console entry points and their in-process test runner."""

import inspect
import io
import os
import re
import sys
from contextlib import (
    chdir,
    contextmanager,
    redirect_stderr,
    redirect_stdout,
)
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, get_args, get_origin

from . import _native
from ._async import AsyncBridge
from ._lifespan import resources
from ._signatures import _hide_default, signature


@dataclass(frozen=True, slots=True)
class Option:
    """Make a parameter a named option. The long spelling follows its name."""

    short: str | None = None
    help: str = ""
    env: str | None = None
    prompt: str | None = None
    hide_input: bool = False
    confirmation: bool = False
    path: bool = False

    def __post_init__(self):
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


class _Usage(ValueError):
    pass


def _plan(entry, bridge):
    from ._worker import _handler

    sig = signature(entry.function)
    options = {}
    params = []
    for param in sig.parameters.values():
        if get_origin(param.annotation) is Annotated:
            base, *metadata = get_args(param.annotation)
            others = []
            for item in metadata:
                if isinstance(item, Option):
                    if param.name in options:
                        raise _Usage(f"{param.name}: declare only one Option.")
                    options[param.name] = item
                else:
                    others.append(item)
            param = param.replace(
                annotation=Annotated[base, *others] if others else base
            )
        params.append(param)
    handler, name, doc, fields = _handler(
        entry.function, sig.replace(parameters=params), "command", entry, bridge
    )
    # Mark explicit options as named in the wire description only. Preserve the
    # original Python signature, including positional-only calling conventions.
    fields = [
        (key, kind, choices, default, keyword or key in options, nullable, required)
        for key, kind, choices, default, keyword, nullable, required in fields
    ]
    if unknown := options.keys() - {f[0] for f in fields}:
        raise _Usage(f"{min(unknown)}: use Option on a public command field.")
    shorts = {}
    for key, option in options.items():
        if option.short:
            if option.short in shorts:
                raise _Usage(f"Conflicting short option {option.short}.")
            shorts[option.short] = "--" + key.replace("_", "-")

    def call(*args, **kwargs):
        with resources((), bridge):
            for callback in entry.callbacks:
                bridge(callback())
            return handler(*args, **kwargs)

    return (call, name, doc, fields), options, shorts


def _help(plan, options, prog):
    _, name, doc, fields = plan
    if error := _native.check_plan(plan, True):
        raise _Usage(error)
    positionals = []
    flags = []
    for key, kind, choices, default, keyword, nullable, required in fields:
        option = options.get(key, Option())
        flag = key.replace("_", "-")
        named = keyword or not required or nullable or kind in ("strings", "records")
        label = f"--{flag}" if named else key
        if option.short:
            label = f"{option.short}, {label}"
        if kind == "bool" and not required:
            label += f" / --no-{flag}"
        elif kind == "str" and choices:
            label += " {" + ", ".join(repr(c) for c in choices) + "}"
        elif kind in ("range_int", "range_float", "length_str"):
            label += " " + choices[1]
        else:
            label += " " + {
                "strings": "TEXT (repeatable)",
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
    print(f"Usage: {prog} {name} [OPTIONS]", *(line.split()[0] for line in positionals))
    if doc:
        print("\n" + doc)
    if positionals:
        print("\nArguments:", *positionals, sep="\n")
    print("\nOptions:", *flags, "  -h, --help  Show this help.", sep="\n")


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


def _arguments(args, fields, options, shorts, simulated):
    # Apply fallbacks as attached values so environment or prompt text can
    # never become a second option. The native binder validates every value.
    stop = args.index("--") if "--" in args else len(args)
    tokens = []
    supplied = set()
    for arg in args[:stop]:
        flag, equals, value = arg.partition("=")
        flag = shorts.get(flag, flag)
        if re.match(r"^-[a-zA-Z]", flag):
            raise _Usage(f"Unknown short option {flag}. Use -- before positional text.")
        supplied.add(flag)
        tokens.append(flag + equals + value)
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
    import json

    def inert(word):
        return bool(re.fullmatch(r"[A-Za-z0-9_.-]+", word))

    commands = {}
    with AsyncBridge() as bridge:
        for path, entry in paths.items():
            if not all(map(inert, path)):
                continue
            plan, options, _ = _plan(entry, bridge)
            if error := _native.check_plan(plan, True):
                raise _Usage(error)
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
                if (
                    required
                    and not keyword
                    and not nullable
                    and kind not in ("strings", "records")
                ):
                    positional.append(choices)
                    continue
                name = key.replace("_", "-")
                if not inert(name):
                    continue
                if kind == "bool" and not required:
                    choices = None
                    flags["--no-" + name] = None
                if nullable:
                    flags["--null-" + name] = None
                flags["--" + name] = choices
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
    print(script)
    return 0


def _dispatch(group, args, overrides, simulated):
    paths = {}
    for entry in group.__hug_bindings__:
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
    if args[:1] == ["--completion"]:
        if len(args) != 2:
            raise _Usage("Choose bash, zsh, fish or powershell.")
        return _completion(paths, prog, args[1])
    if args[:1] == ["--no-input"]:
        simulated = None
        args = args[1:]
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
            print("Usage:", prog, *prefix, "COMMAND [ARGS]...")
            print("\nCommands:")
            for key, summary in children.items():
                print(f"  {key}  {summary}".rstrip())
            if not depth:
                print(
                    "\nOptions:\n  --no-input  Disable prompts.\n  --completion SHELL  Print a completion script."
                )
            return 0
        if args[depth] not in children:
            raise _Usage(f"Unknown command. Choose from {', '.join(children)}.")
        prefix += (args[depth],)
    entry = paths[prefix]
    args = args[len(prefix) :]
    with AsyncBridge() as bridge:
        bridge.provider_overrides = overrides
        try:
            plan, options, shorts = _plan(entry, bridge)
        except (TypeError, ValueError) as error:
            raise _Usage(str(error)) from None
        if args in (["--help"], ["-h"]):
            _help(plan, options, prog)
            return 0
        tokens = _arguments(args, plan[3], options, shorts, simulated)
        from ._lifespan import resources

        with redirect_stdout(sys.stderr), resources((), bridge):
            code, text = _native.run_command(plan, tokens, entry.output == "json")
    print(text, file=sys.stderr if code else sys.stdout)
    return code


def _run(group, args, overrides, simulated):
    try:
        return _dispatch(group, list(args), overrides, simulated), None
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
    except Exception as exc:  # noqa: BLE001 - never echo application exceptions
        print("Command failed. Check the outcome before trying again.", file=sys.stderr)
        return 1, exc


def main(group, argv=None) -> int:
    """Return a console entry point's exit status."""
    return _run(group, sys.argv[1:] if argv is None else argv, {}, False)[0]


@dataclass(frozen=True, slots=True)
class CliResult:
    exit_code: int
    stdout: str
    stderr: str
    exception: BaseException | None = field(repr=False)

    @property
    def output(self):
        return self.stdout


class CliRunner:
    """Run trusted commands serially. Streams, environment and cwd are process-wide."""

    def __init__(self, group, *, overrides=None):
        self.group = group
        self.overrides = dict(overrides or {})

    @contextmanager
    def isolated_filesystem(self):
        with TemporaryDirectory() as directory, chdir(directory):
            yield Path(directory)

    def invoke(self, args, *, input=None, env=None, cwd=None, prog_name=None):
        from unittest.mock import patch

        args = list(args)
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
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
        return CliResult(code, stdout.getvalue(), stderr.getvalue(), error)
