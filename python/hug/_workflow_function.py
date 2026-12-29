"""Turn a reviewed session script into a single editable, ordinary function."""

import ast
import hashlib
import json
import textwrap

from ._adapt import _result
from ._objects import _public

_PROJECTIONS = (
    "raw",
    "text",
    "image",
    "records",
    "columns",
    "array",
    "items",
    "field",
    "hex",
    "utf-8",
    "ascii",
    "float",
    "integer",
)


def _literals(node, path):
    if isinstance(node, (ast.List, ast.Tuple)):
        for i, item in enumerate(node.elts):
            yield from _literals(item, f"{path}[{i}]")
    elif isinstance(node, ast.Dict):
        for key, item in zip(node.keys, node.values):
            yield from _literals(item, f"{path}[{key.value!r}]")
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
            int,
            float,
        ):
            yield node, path, -node.operand.value
    elif isinstance(node, ast.Constant) and type(node.value) in (int, str, float, bool):
        yield node, path, node.value


def _plan(source):
    names, assignments, inputs = set(), [], {}
    aliases = {}
    runner = None
    for stmt in ast.parse(source).body:
        if isinstance(stmt, ast.Import) and not assignments:
            for alias in stmt.names:
                names.add(alias.name.partition(".")[0])
                if alias.asname:
                    aliases[alias.asname] = alias.name
            continue
        if not isinstance(stmt, ast.Assign) or not isinstance(stmt.value, ast.Call):
            raise ValueError(  # noqa: TRY004 - unsupported operation in a valid script
                "This history needs an explicit replay stop. Review Export Python instead."
            )
        label = stmt.targets[0].id
        names.add(label)
        assignments.append(stmt)
        call = stmt.value
        # Async steps record the approved call inside a synchronous runner.
        # Keep the runner in the script, but expose the library's own inputs.
        if (
            isinstance(call.func, ast.Attribute)
            and isinstance(call.func.value, ast.Name)
            and aliases.get(call.func.value.id, call.func.value.id) == "asyncio"
            and call.func.attr == "run"
            and len(call.args) == 1
            and isinstance(call.args[0], ast.Call)
        ):
            runner = call.func.value.id
            call = call.args[0]
        operation = ast.unparse(call.func)
        root, dot, path = operation.partition(".")
        if root in aliases:
            operation = aliases[root] + dot + path
        args = [(f"argument {i}", node) for i, node in enumerate(call.args, 1)]
        args.extend((k.arg, k.value) for k in call.keywords)
        for key, arg in args:
            for node, path, value in _literals(arg, key):
                if len(inputs) >= 100 or len(path) > 256:
                    continue
                identifier = str(len(inputs) + 1)
                option = {
                    "id": identifier,
                    "label": f"{label} · {path}",
                    "operation": operation,
                    "type": type(value).__name__,
                }
                default = repr(value)
                if len(default) <= 256:
                    option["default"] = default
                elif type(value) is str:
                    option["required_only"] = True
                    option["default"] = f"Required only · {len(value)} characters"
                else:
                    continue
                inputs[identifier] = node, value, option
    if not assignments:
        raise ValueError("Run a call first, then choose Save as function.")
    return names, assignments, inputs, runner


def draft(source, message):
    """Only accept source freshly rendered by ObjectSession, never client Python."""
    revision = hashlib.sha256(source.encode()).hexdigest()
    names, assignments, inputs, runner = _plan(source)
    labels = [stmt.targets[0].id for stmt in assignments]
    if message["op"] == "function_options":
        return {
            "options": {
                "revision": revision,
                "results": labels,
                "projections": list(_PROJECTIONS),
                "inputs": [option for _, _, option in inputs.values()],
            }
        }
    if message.get("revision") != revision:
        raise ValueError("History changed. Choose Save as function again.")
    name = message.get("name")
    if not _public(name) or name in names or name in ("str", "int", "float", "bool"):
        raise ValueError("Choose a distinct public function name.")
    names.add(name)
    parameters = message.get("parameters", {})
    if type(parameters) is not dict or len(parameters) > 32:
        raise ValueError("Choose up to 32 function inputs.")
    require_inputs = message.get("require_inputs", False)
    if type(require_inputs) is not bool or (require_inputs and not parameters):
        raise ValueError("Name at least one input to omit its recorded default.")
    if require_inputs and "expected_json" in message:
        raise ValueError("Add a public example with new inputs after saving.")
    result = message.get("result")
    projection = message.get("projection")
    if result not in labels or projection not in _PROJECTIONS:
        raise ValueError("Choose a recorded result and return format.")
    field = message.get("field") if projection == "field" else None
    if projection == "field" and not _public(field):
        raise ValueError("Choose a public field name.")
    notes = []
    encoding = projection if projection in ("hex", "utf-8", "ascii") else None
    lines = source.split("\n")
    params = []
    defaults = {}
    # AST columns are UTF-8 byte offsets. Replace from the right so that every
    # other literal retains its original location, including repeated values.
    edits = []
    for key in sorted(parameters.keys() & inputs.keys(), key=int):
        param = parameters[key]
        if not _public(param) or param in names:
            raise ValueError(
                "Use distinct public input names, separate from modules and results."
            )
        names.add(param)
        node, value, option = inputs[key]
        declaration = f"{param}: {type(value).__name__}"
        if not require_inputs:
            if option.get("required_only"):
                raise ValueError(
                    "Long text cannot be a default. Choose Require named inputs "
                    "or Preview without defaults in the terminal."
                )
            defaults[param] = value
            declaration += f" = {value!r}"
        params.append(declaration)
        edits.append((node.lineno - 1, node.col_offset, node.end_col_offset, param))
    if len(params) != len(parameters):
        raise ValueError("Choose literals from this history.")
    for row, start, end, param in sorted(edits, reverse=True):
        line = lines[row].encode()
        lines[row] = (line[:start] + param.encode() + line[end:]).decode()
    # Keep all per-operation review comments inside the function.
    split = next(i for i, line in enumerate(lines) if not line.strip())
    header = lines[:split]
    if projection == "text":
        header.append("from builtins import str as _text")
    if projection == "items":
        header.append("from itertools import islice as _islice")
    signature = ", ".join(params)
    if len(signature) > 60:
        signature = "\n    " + ",\n    ".join(params) + ",\n"
    body = "\n".join(lines[split + 1 :]).rstrip()
    if runner or projection in ("image", "float", "integer"):
        header.append("import builtins as _builtins")
    if runner:
        # Check before any recorded step creates an awaitable or changes state.
        body = (
            f"try:\n    {runner}.get_running_loop()\n"
            "except _builtins.RuntimeError:\n    pass\n"
            "else:\n"
            '    raise _builtins.RuntimeError("Use asyncio.to_thread from a running event loop.")\n'
            + body
        )
    if projection in ("float", "integer"):
        # Some complex scalars implement float() by discarding the imaginary part.
        kind = "Real" if projection == "float" else "Integral"
        header.append(f"from numbers import {kind} as _{kind}")
        body += (
            f"\nif _builtins.isinstance({result}, _builtins.bool) or "
            f"not _builtins.isinstance({result}, _{kind}):"
            f'\n    raise _builtins.TypeError("Expected a non-boolean numbers.{kind} result.")'
        )
        if projection == "float":
            header.append("from math import isfinite as _isfinite")
            body += (
                "\n# float() may run custom code and lose precision."
                f"\n_number = _builtins.float({result})"
                "\nif not _isfinite(_number):"
                '\n    raise _builtins.ValueError("Expected a finite float result.")'
            )
            annotation, expression = "float", "_number"
        else:
            header.append("from operator import index as _index")
            notes.append("index() may run custom code. It does not truncate fractions.")
            annotation, expression = "int", "_index({})"
    else:
        annotation, expression = _result("", notes, encoding, projection, field)
    returns = f" -> {annotation}" if annotation else ""
    if projection == "image":
        # Public JSON arrays compare to Python lists in a seven-adapter fixture.
        # A grayscale pixel remains an integer. An empty image has no sample.
        body += (
            f"\n_pixel = {result}.getpixel((0, 0)) if {result}.width and {result}.height else None"
            "\nif _builtins.type(_pixel) is _builtins.tuple:"
            "\n    _pixel = [*_pixel]"
        )
        expression = "[{0}.mode, [*{0}.size], _pixel]"
    generated = "\n".join(
        [
            *header,
            "",
            "",
            f"def {name}({signature}){returns}:",
            '    """Run the recorded steps in order."""',
            textwrap.indent(body, "    "),
            *("    # " + note for note in notes),
            "    return " + expression.format(result),
            "",
        ]
    )
    if "expected_json" in message:
        from ._flutter_adapt import _with_example

        # Use the public values chosen as defaults. The expected result must
        # come from the author, never from the live object or its preview.
        if name == "hug":
            raise ValueError("Choose a name other than hug when adding an example.")
        try:
            expected = json.loads(message["expected_json"])
        except (ValueError, TypeError, RecursionError) as exc:
            raise ValueError(
                "Enter an expected JSON value. Put text in double quotes."
            ) from exc
        generated = _with_example(generated, defaults, expected)
    ast.parse(generated)
    return {
        "source": generated,
        "digest": hashlib.sha256(generated.encode()).hexdigest(),
    }
