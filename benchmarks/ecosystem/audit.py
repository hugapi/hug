"""Exercise installed Hug against only the frozen, reviewed operations."""

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIGEST = "ddd287b678508d18ef8d70cd220432b593f8900757da06571f49a3e22be60da5"
HUG = Path(sys.executable).with_name("hug")


def targets():
    data = (ROOT / "targets.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected manifest. Review inputs before executing.")
    return json.loads(data)


def cli_args(values):
    return [x if isinstance(x, str) else json.dumps(x) for x in values]


def environment():
    env = dict(
        os.environ,
        HUG_PYTHON=sys.executable,
        OPENBLAS_NUM_THREADS="1",
        PYTHONNOUSERSITE="1",
        TZ="UTC",
        LC_ALL="C.UTF-8",
    )
    for key in ("PYTHONPATH", "PYTHONHOME", "HUG_STUB_PATH"):
        env.pop(key, None)
    env["HUG_BROWSER"] = "chromium"
    return env


def command(directory, *args):
    try:
        result = subprocess.run(
            [HUG, *args],
            check=False,
            cwd=directory,
            env=environment(),
            text=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=75 if args[0] == "test" else 30,
        )
    except subprocess.TimeoutExpired:
        return None, "timeout"
    if result.returncode:
        message = (result.stderr or result.stdout).strip()
        message = message.replace(str(directory), "<project>").replace(
            sys.prefix, "<venv>"
        )
        message = message.replace(str(Path.home()), "<home>")
        output = result.stdout + result.stderr if args[0] == "test" else None
        return output, message[:400] or f"exit {result.returncode}"
    return result.stdout.removesuffix("\n"), None


def navigation(directory, rows):
    """Require a visible path from distribution metadata to each declaration."""
    listing, error = command(directory, "library", "--installed", "--json")
    distributions = json.loads(listing)["distributions"] if listing else []
    roots = {d["name"].casefold(): d["roots"] for d in distributions}
    cache = {}
    for row in rows:
        name = row["target"]
        package = row["package"]
        module = name.partition(".")[0]
        path = []
        row.update(navigation=path, reachable=False)
        if module not in roots.get(package.casefold(), ()):
            row["navigation_error"] = error or "Missing public import root."
            continue
        while True:
            path.append(module)
            if module not in cache:
                result, problem = command(directory, "library", module, "--json")
                cache[module] = (json.loads(result) if result else {}, problem)
            data, problem = cache[module]
            if problem or data.get("module") != module:
                row["navigation_error"] = problem or "Different module selected."
                break
            member = name[len(module) + 1 :]
            if any(s["name"] == member for s in data["symbols"]):
                row["reachable"] = True
                break
            child, dot, _ = member.partition(".")
            module += "." + child
            if not dot or module not in data.get("children", ()):
                row["navigation_error"] = "Missing child module or declaration."
                break


def static(directory, name):
    catalog, browse_error = command(directory, "library", name, "--only", "--json")
    types, types_error = command(directory, "inspect", name, "--types", "--json")
    plain, plain_error = command(directory, "inspect", name, "--json")
    shared, forms_error = command(directory, "library", name, "--forms", "--json")
    shared_catalog = json.loads(shared) if shared else {}
    description = json.loads(plain) if plain else {}
    # Older wheels returned a v1 file catalog. Measure the same public
    # command, keeping disabled forms and unrelated siblings out of the score.
    listing = json.loads(catalog) if catalog else {}
    if "symbols" in listing:
        symbols = listing["symbols"]
        entry = (
            symbols[0] if listing.get("target") == name and len(symbols) == 1 else {}
        )
    else:
        entry = next(
            (
                x
                for x in listing.get("callables", [])
                if x["name"] == name.split(".")[-1]
            ),
            {},
        )
    review = json.loads(types) if types else {}
    item = (
        next((x for x in review.get("items", [review]) if x.get("target") == name), {})
        if types
        else {}
    )
    fields = entry.get("parameters", entry.get("fields", []))
    if description.get("target") != name:
        description = {}
    symbols = shared_catalog.get("symbols", [])
    same_form = bool(
        description
        and len(symbols) == 1
        and shared_catalog.get("target") == name
        and {
            **symbols[0],
            **{k: v for k, v in shared_catalog.items() if k != "symbols"},
        }
        == description
    )
    parameters = description.get("parameters", [])
    form = (
        bool(description.get("signature"))
        and "parameters" in description
        and all(p.get("control") for p in parameters if p["required"])
    )
    signatures = list(
        dict.fromkeys(
            s
            for s in [
                entry.get("signature"),
                entry.get("stub_signature"),
                description.get("signature"),
                *(v.get("signature") for v in description.get("variants", [])),
                item.get("signature"),
                *item.get("declarations", []),
            ]
            if s
        )
    )
    return {
        "inspect": bool(description),
        "shared_catalog_match": same_form,
        "shared_catalog_error": forms_error,
        "reviewed_origin": description.get("origin"),
        "varargs_at": next(
            (i for i, p in enumerate(parameters) if p.get("kind") == "VAR_POSITIONAL"),
            None,
        ),
        "kind": description.get("kind"),
        "form": form,
        "enabled": form and not description.get("reason"),
        "reason": description.get("reason"),
        "parameters": {p["name"]: p.get("control") for p in parameters},
        "inspect_error": plain_error,
        "library": bool(entry),
        "inspect_types": bool(item),
        "origin": listing.get("origin") or entry.get("origin"),
        "source": description.get("source")
        or item.get("source")
        or entry.get("evidence"),
        "signatures": signatures,
        "typed_input": any(re.search(r"\w+: (?!\?|Any\b)", s) for s in signatures),
        "inspect_controls": {
            f["name"]: f.get("control") for f in item.get("inputs", [])
        },
        "controls": {f["name"]: f.get("control") for f in fields},
        "library_form": bool(entry)
        and not entry.get("requires_own_interface")
        and not entry.get("reason")
        and ("symbols" not in listing or bool(entry.get("signature")))
        and all(f.get("control") for f in fields if f["required"]),
        "library_error": browse_error,
        "types_error": types_error,
    }


# Only these reviewed calls need anything beyond str(result).
PROJECTIONS = {
    "idna.encode": "result.decode('ascii')",
    "PIL.Image.new": "(result.mode, result.size, result.getpixel((0, 0)))",
    "pandas.DataFrame": "result.to_dict('list')",
    "numpy.array": "result.tolist()",
    "numpy.add": "result.tolist()",
    "pandas.isna": "result.tolist()",
    "more_itertools.chunked": "list(result)",
    "more_itertools.distinct_permutations": "list(result)",
    "toolz.partition_all": "list(result)",
    "msgpack.packb": "result.hex()",
    "msgpack.Packer": "result.pack(1).hex()",
    "rich.color.Color.parse": "result.name",
    "bs4.dammit.UnicodeDammit": "result.unicode_markup",
    "jinja2.Template": "result.render(name='Ada')",
}


def wrapper(name, values, expected=None):
    module = name.rpartition(".")[0]
    if name == "rich.color.Color.parse":
        module = "rich.color"
    parameters, arguments, inputs = [], [], {}
    for index, value in enumerate(values):
        key = f"arg{index}"
        structured = isinstance(value, (dict, list))
        inputs[key] = json.dumps(value) if structured else value
        parameters.append(f"{key}: {type(inputs[key]).__name__}")
        arguments.append(f"json.loads({key})" if structured else key)
    sample = ", ".join(f"{k}={v!r}" for k, v in inputs.items())
    header = "import json\n" if "json.loads" in ", ".join(arguments) else ""
    if expected is not None:
        header += f'import hug\n\n@hug.example({sample}).named("Audit").returns({expected!r})\n'
    return f"""{header}def probe({", ".join(parameters)}) -> str:
    import {module}
    result = {name}({", ".join(arguments)})
    return str({PROJECTIONS.get(name, "result")}).rstrip()
"""


def terminal(directory, values, *, name=None, expected=None):
    """Exercise the default form in a PTY and require the selected target at confirmation."""
    import pexpect
    import pyte

    screen = pyte.Screen(180, 50)
    stream = pyte.Stream(screen)
    with pexpect.spawn(
        str(HUG),
        ["tui", name or "file.py:probe"],
        cwd=directory,
        env=dict(environment(), TERM="xterm-256color"),
        dimensions=(50, 180),
        encoding="utf-8",
        timeout=10,
    ) as child:

        def observe(*labels):
            index = child.expect_exact(list(labels))
            stream.feed(child.before + child.after)
            return labels[index]

        try:
            observe("q Quit")
            keys = "".join("\r" + arg + "\r" for arg in cli_args(values))
            if name:
                if not any(f"Run {name}  [r]" in line for line in screen.display):
                    return "no run control"
                child.send(keys + "r")
                observe("Type yes or click Confirm")
                prompt = "".join("".join(screen.display).replace("│", "").split())
                if "Trust" not in prompt or f"Run{name}?" not in prompt:
                    return "unexpected confirmation"
                child.send("yes\r")
                outcome = observe("Result", "Error ·")
                observe("q Quit")
            else:
                child.send("\t" + keys + "\r")
                observe("Completed")
            child.send("q")
            child.expect(pexpect.EOF)
            lines = [line.strip() for line in screen.display]
            if not name:
                return "matched" if expected in lines else "mismatch"
            if outcome == "Error ·":
                return "call failed"
            if any(
                line.startswith("Result") and lines[i + 1]
                for i, line in enumerate(lines[:-1])
            ):
                return "displayed"
            return "no result"
        except pexpect.TIMEOUT:
            return "timeout"
        except pexpect.EOF:
            return "exited early"


def interfaces(directory, name, values, expected):
    Path(directory, "file.py").write_text(wrapper(name, values))
    output, cli_error = command(directory, "run", "file.py:probe", *cli_args(values))
    results = {
        "cli": output == expected,
        "tui": terminal(directory, values, expected=expected) == "matched",
    }
    adapters = ["python", "http", "native", "browser", "mcp"]
    source = wrapper(name, values, expected)
    Path(directory, "file.py").write_text(source)
    case = {"example": "Audit", "adapters": adapters}
    Path(directory, "file.probe.hug.json").write_text(
        json.dumps({"version": 1, "cases": [case]})
    )
    stdout, error = command(directory, "test", "file.py:probe", "--interfaces")
    for adapter in adapters:
        match = re.search(
            rf"^case 1 {adapter}: (PASS|FAIL)", stdout or "", re.MULTILINE
        )
        results[adapter] = match[1] == "PASS" if match else None
    return results, error or cli_error


def generated(directory, name):
    """Check for a parseable function, never run unreviewed generated code."""
    text, error = command(directory, "adapt", name)
    if error:
        return False, error
    sources = [p.read_text() for p in Path(directory).glob("*.py")]
    for source in sources + [text]:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        if any(isinstance(node, ast.FunctionDef) for node in tree.body):
            return True, None
    return False, "No top-level function in stdout or generated Python files."


TRANSPORTS = ("native_session", "web_session", "http", "mcp_call")


def semantic_match(name, result, expected, truncated=False):
    """Allow only reversible changes to the reviewed representation."""
    if truncated:
        return False
    if str(result).rstrip() == expected:
        return True
    if name in {"idna.encode", "msgpack.packb"}:
        raw = (
            expected.encode("ascii")
            if name == "idna.encode"
            else bytes.fromhex(expected)
        )
        return result == repr(raw)
    if isinstance(result, dict) and expected.startswith("{"):
        # Object order is not significant in JSON. Compare serialized values
        # so bool, number and string differences remain visible.
        reference = ast.literal_eval(expected)
        return (
            isinstance(reference, dict)
            and all(isinstance(k, str) for k in reference)
            and json.dumps(result, sort_keys=True)
            == json.dumps(reference, sort_keys=True)
        )
    if isinstance(result, list) and expected.startswith(("(", "[(")):
        # Parse only trusted wrapper expectations. JSON arrays lose tuple
        # identity, but preserve nesting and element types (including bool).
        reference = ast.literal_eval(expected)
        return json.dumps(result) == json.dumps(reference)
    return False


def transport_results(directory, name, expected):
    # Bound the whole tree, including listeners that fail to announce a port.
    # Keep completed observations even if a later transport hangs.
    with subprocess.Popen(
        [sys.executable, "-IB", ROOT / "transports.py", name],
        env=environment(),
        cwd=directory,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as worker:
        failure = "Worker stopped before reporting."
        try:
            output, errors = worker.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            os.killpg(worker.pid, signal.SIGKILL)
            output, errors = worker.communicate()
            failure = "Transport worker timed out."
    observations = {}
    for line in output.splitlines():
        try:
            key, result = json.loads(line)
        except (ValueError, TypeError):
            continue
        if key in TRANSPORTS and isinstance(result, dict):
            observations[key] = result
    for key in TRANSPORTS:
        row = observations.setdefault(key, {"error": failure + errors[-250:]})
        if "error" in row:
            row["error"] = (
                row["error"]
                .replace(str(directory), "<project>")
                .replace(sys.prefix, "<venv>")
                .replace(str(Path.home()), "<home>")
            )
        valid = "output" in row and "error" not in row
        row["success"] = valid
        row["result_match"] = str(row["output"]).rstrip() == expected if valid else None
        row["semantic_match"] = (
            semantic_match(name, row["output"], expected, row.get("truncated"))
            if valid
            else None
        )
    return observations


def direct(directory, name, values, expected):
    args = cli_args(values)
    _, untrusted_error = command(directory, "run", name, *args)
    text, error = command(directory, "run", name, "--trust-library", "--json", *args)
    try:
        reply = json.loads(text) if text else {}
    except json.JSONDecodeError:
        reply = {}
    valid = (
        isinstance(reply, dict)
        and "result" in reply
        and isinstance(reply.get("display"), str)
        and type(reply.get("truncated")) is bool
    )
    if not valid and not error:
        error = "Expected result, display and truncation flag."
    result = reply["result"] if valid else None
    match = str(result).rstrip() == expected if valid else None
    # Only non-text cases provide evidence about conversion from CLI strings.
    needs_conversion = any(not isinstance(value, str) for value in values)
    return {
        "untrusted_success": untrusted_error is None,
        "trust_denial": "--trust-library" in (untrusted_error or ""),
        "untrusted_error": untrusted_error,
        "cli": valid,
        "output": result,
        "display": reply["display"] if valid else None,
        "truncated": reply["truncated"] if valid else None,
        "error": error,
        "result_match": match,
        "semantic_match": semantic_match(name, result, expected, reply["truncated"])
        if valid
        else None,
        "needs_conversion": needs_conversion,
        "conversion_match": match if needs_conversion else None,
    }


def probe(case):
    package, name, values, expected, direct_only = case
    with tempfile.TemporaryDirectory() as directory:
        row = dict(package=package, target=name, **static(directory, name))
        _, row["mcp_preview_error"] = command(directory, "mcp", name, "--preview")
        row["mcp_preview"] = not row["mcp_preview_error"]
        row.update(direct(directory, name, values, expected))
        row["transports"] = transport_results(directory, name, expected)
        if not direct_only:
            # One JSON array supplies all trailing positional values on a form.
            index = row["varargs_at"]
            draft = values if index is None else values[:index] + [values[index:]]
            row["terminal"] = terminal(directory, draft, name=name)
        row["generated"], row["generation_error"] = generated(directory, name)
    if not direct_only:
        with tempfile.TemporaryDirectory() as directory:
            row["wrapper"], row["wrapper_error"] = interfaces(
                directory, name, values, expected
            )
    return row


def summarize(rows):
    keys = (
        "inspect",
        "library",
        "inspect_types",
        "typed_input",
        "library_form",
        "untrusted_success",
        "trust_denial",
        "form",
        "enabled",
        "cli",
        "result_match",
        "needs_conversion",
        "conversion_match",
        "mcp_preview",
        "generated",
    )
    counts = {k: sum(row[k] is True for row in rows) for k in keys}
    counts["signature"] = sum(bool(row["signatures"]) for row in rows)
    counts["discovery"] = sum(row["library"] or row["inspect"] for row in rows)
    if "reachable" in rows[0]:
        counts["reachable"] = sum(row["reachable"] for row in rows)
    if "shared_catalog_match" in rows[0]:
        counts["shared_catalog_match"] = sum(
            row["shared_catalog_match"] is True for row in rows
        )
    if "semantic_match" in rows[0]:
        counts["semantic_match"] = sum(row["semantic_match"] is True for row in rows)
    if "transports" in rows[0]:
        counts["transports"] = {
            key: {
                metric: sum(row["transports"][key][metric] is True for row in rows)
                for metric in ("success", "result_match", "semantic_match")
            }
            for key in TRANSPORTS
        }
    if "wrapper" in rows[0]:
        counts["terminal"] = sum(row["terminal"] == "displayed" for row in rows)
        counts["wrapper"] = {
            key: sum(row["wrapper"][key] is True for row in rows)
            for key in rows[0]["wrapper"]
        }
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument(
        "--direct-only",
        action="store_true",
        help="Skip the slower wrapper suite and PTY",
    )
    options = parser.parse_args()
    manifest = targets()
    expected = json.loads((ROOT / "expected.json").read_text())
    cases = [
        (package, name, args, expected[name], options.direct_only)
        for package, group in manifest.items()
        for name, args in group.items()
    ]
    versions = {d.name: d.version for d in metadata.distributions()}
    with ThreadPoolExecutor(options.jobs) as pool:
        rows = list(pool.map(probe, cases))
    with tempfile.TemporaryDirectory() as directory:
        navigation(directory, rows)
    report = {
        "manifest_sha256": DIGEST,
        "python": platform.python_version(),
        "cli_sha256": hashlib.sha256(HUG.read_bytes()).hexdigest(),
        "packages": versions,
        "untested_direct": (["tui"] if options.direct_only else [])
        + ["native_rendered", "flutter_web_rendered", "browser"],
        "hug_records": {
            pkg: hashlib.sha256(
                metadata.distribution(pkg).read_text("RECORD").encode()
            ).hexdigest()
            for pkg in ("hug", "hug-flutter")
            if pkg in versions
        },
        "counts": summarize(rows),
        "rows": rows,
    }
    options.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    )
    print(json.dumps(report["counts"]))


if __name__ == "__main__":
    main()
