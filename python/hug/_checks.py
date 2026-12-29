"""Check a trusted import's final registrations without starting a server."""

import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

from . import _native
from ._invariants import control
from ._library import _BindingMismatch
from ._projection import planning
from ._registry import _RegistrationConflict, _RouteError, bindings, prepare_site
from ._signatures import signature as resolved_signature
from ._templates import _TemplateDependencyError

SCOPE = (
    "Runtime check of registered bindings. Import can execute code. "
    "Hug does not invoke providers, page builders or handlers here. Access remains unknown. "
    "Run hug check without --runtime to check source layouts."
)


def local_source(path, filename):
    """Show declarations relative to the selected app, never external paths."""
    if filename == str(path):
        return path.name
    if type(filename) is not str or not filename.endswith(".py"):
        return None
    try:
        source = Path(filename).resolve()
        relative = source.relative_to(path.resolve().parent).as_posix()
        if relative.isprintable() and source.is_file():
            return relative
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def _location(path, line):
    return {
        "file": str(path),
        "line": line,
        "column": 1,
        "end_line": line,
        "end_column": 1,
    }


def _diagnostic(
    path, line, code, reason, correction, severity="error", *, related=None
):
    return {
        **_location(path, line),
        "evidence": "runtime",
        "code": code,
        "reason": reason,
        "correction": correction,
        "severity": severity,
        "related": related,
    }


def _validate(path, load, handler):
    try:
        module = load(path)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - isolate application failures
        # Report only known local registration conflicts. Computed
        # route labels and unrelated exception messages may contain private data.
        if (
            type(exc) is _RegistrationConflict
            and (exc.filename != exc.previous_file or exc.filename == str(path))
            and (source := local_source(path, exc.filename))
            and (previous := local_source(path, exc.previous_file))
        ):
            if exc.method in ("MCP", "DESKTOP", "WEB", "TUI"):
                code = "HUG-TOOL-001"
                reason = f"Two {exc.method} tools use the same name."
                correction = "Give each tool a distinct name."
            elif exc.method == "CLI":
                code = "HUG-CLI-001"
                reason = "Two commands use the same name."
                correction = "Give each command a distinct name."
            else:
                code = "HUG-ROUTE-001"
                reason = (
                    f"Two registrations claim the same {exc.method} path."
                    if exc.method
                    in ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS")
                    else "Two route patterns overlap."
                )
                correction = "Use distinct routes or remove the duplicate registration."
            yield _diagnostic(
                source,
                exc.second,
                code,
                reason,
                correction,
                related=_location(previous, exc.first),
            )
            return
        line = 1
        frame = exc.__traceback__
        while frame:
            if frame.tb_frame.f_code.co_filename == str(path):
                line = frame.tb_lineno
            frame = frame.tb_next
        if type(exc) is _BindingMismatch:
            yield _diagnostic(
                path.name,
                line,
                "HUG-LIBRARY-001",
                "The library signature doesn't match the requested form.",
                "Check the installed function's public parameters and defaults. "
                "Update the names and types in hug.library.bind or use a typed wrapper.",
            )
            return
        if isinstance(exc, SyntaxError) and exc.filename == str(path):
            line = exc.lineno or line
        yield _diagnostic(
            path.name,
            line,
            "HUG-IMPORT-001",
            f"Import failed ({type(exc).__name__}).",
            "Check imports, registration conflicts and the selected Python environment.",
        )
        return
    try:
        prepare_site(module)
    except (Exception, SystemExit):  # noqa: BLE001 - never echo private settings
        yield _diagnostic(
            path.name,
            1,
            "HUG-SITE-001",
            "Cannot prepare site navigation or theme.",
            "Link only to composed pages. Check hug.site settings with hug inspect --runtime.",
        )
    entries = bindings(module)
    if not entries:
        yield _diagnostic(
            path.name,
            1,
            "HUG-REGISTRY-001",
            "No registered interfaces found.",
            "Use hug check without --runtime for ordinary functions.",
            "unresolved",
        )
    for entry in entries:
        source = local_source(path, entry.module_file) or "<external>"
        try:
            signature = resolved_signature(entry.function, entry)
            if entry.kind == "cli":
                from ._commands import validate_metadata

                try:
                    validate_metadata(signature)
                except ValueError:
                    yield _diagnostic(
                        source,
                        entry.line,
                        "HUG-PLAN-001",
                        "Nested command metadata cannot apply to the whole parameter.",
                        "Put Option or Argument on the outermost Annotated, for example Annotated[int | None, hug.Option()].",
                    )
                    continue
            plan = handler(
                entry.function,
                signature,
                entry.action,
                entry,
                None,
            )
            if entry.kind == "ui":
                _native.prepare_form(plan)
            elif conflict := _native.check_plan(plan, entry.kind == "cli"):
                yield _diagnostic(
                    source,
                    entry.line,
                    "HUG-FLAG-001",
                    conflict,
                    "Rename the option that collides with --help, --no- or --null-.",
                )
        except _RouteError:
            yield _diagnostic(
                source,
                entry.line,
                "HUG-ROUTE-004",
                "Cannot bind this route to its public parameters.",
                "Use /books/{book_id} with a required public scalar named book_id. Use a fixed address for hug.ui.",
            )
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - isolate application failures
            # User exceptions and annotation evaluation can contain secrets.
            reason = f"Cannot compile {entry.kind} registration ({type(exc).__name__})."
            if entry.template and isinstance(exc, _TemplateDependencyError):
                reason = "The template renderer could not import Jinja2."
                advice = "Install the hug[templates] extra in the selected Python environment and check the Jinja2 installation."
            elif entry.kind == "ui" and isinstance(exc, _native.PlanError):
                advice = "Check web inputs. For choices with CR or LF, use names such as 'lf' and 'crlf' instead."
            elif entry.kind == "cli" and entry.command_requires.difference(
                entry.provide
            ):
                advice = "Declare CLI provide= for shared private parameters. Providers for other interfaces do not authorize a command."
            elif entry.provide and isinstance(exc, TypeError):
                advice = "Bind each provider to a private parameter and accept one request. Use async providers on JSON routes or async streams."
            else:
                advice = "Check parameter types, private bindings, defaults and generated flags."
            yield _diagnostic(
                source,
                entry.line,
                "HUG-PLAN-001",
                reason,
                advice,
            )


@planning()
def report(path, args, load, handler):
    with open(os.devnull, "w") as sink, redirect_stdout(sink):
        diagnostics = list(_validate(path, load, handler))
    if "--json" in args:
        print(
            json.dumps(
                {
                    "version": 1,
                    "evidence": "runtime",
                    "scope": SCOPE,
                    "diagnostics": diagnostics,
                }
            )
        )
    else:
        for d in diagnostics:
            print(
                f"{d['file']}:{d['line']}:1  {d['code']} {d['severity']}\n"
                f"  {d['reason']}\n  {d['correction']}",
                file=sys.stderr,
            )
            if related := d["related"]:
                print(
                    f"  Related declaration at {related['file']}:{related['line']}:1",
                    file=sys.stderr,
                )
        print(SCOPE, file=sys.stderr)
    return int(any(d["severity"] == "error" or "--strict" in args for d in diagnostics))


def explain_inputs(source, signature, fields):
    """Compare only public shapes. Never echo defaults, choices or names."""
    unknown = {name for name, _, kind, _ in source if kind is None}
    actual = {}
    for name, kind, choices, _, _, nullable, required in fields:
        root, _, leaf = name.partition(".")
        param = signature.parameters[root]
        binding = param.kind.name.lower()
        if leaf:
            if root in unknown:
                # The source parser may not know an imported record.
                actual[root] = (binding, None, param.default is param.empty)
                continue
            binding = "keyword_only"
        kind, choices, _ = control(kind, choices)
        if kind == "str" and choices:
            kind = "choices"
        elif kind in ("email", "nonempty", "textarea", "nonempty_textarea"):
            kind = "str"
        elif kind == "strings":
            kind = "list[str]"
        elif kind == "file":
            kind = "bytes"
        actual[name] = (binding, kind + (" | None" if nullable else ""), required)

    changes = []
    if len(actual) != len(source):
        changes.append(f"public input count {len(source)} -> {len(actual)}")
    for index, (before, after) in enumerate(zip(source, actual.items()), 1):
        name, binding, kind, required = before
        new_name, (new_binding, new_kind, new_required) = after
        details = []
        if name != new_name:
            details.append("name changed")
        if kind is not None and kind != new_kind:
            details.append(f"{kind} -> {new_kind}")
        if binding != new_binding:
            details.append(f"{binding} -> {new_binding}")
        if required != new_required:
            details.append(
                "required -> optional" if required else "optional -> required"
            )
        if details:
            changes.append(f"input {index}: " + ", ".join(details))
    if changes:
        print(
            "Runtime signature differs from source. "
            + ". ".join(changes)
            + ". Use functools.wraps to preserve the original signature or declare a typed wrapper.",
            file=sys.stderr,
        )
