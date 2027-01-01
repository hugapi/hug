"""Opt-in single-file examples, one disposable process per adapter and case."""

import hashlib
import inspect
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_SESSIONS = ("tui", "flutter", "flutter_web")
_FORMS = ("browser", "native", *_SESSIONS)
_ADAPTERS = ("python", "cli", "http", "browser", "native", *_SESSIONS, "mcp")
_OPTIONAL = (*_FORMS, "mcp")


class UnsupportedFixture(ValueError):
    """The requested example cannot be encoded for these adapters."""


def _unique(pairs):
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("Duplicate JSON key.")
    return data


def _json(text):
    value = json.loads(text, object_pairs_hook=_unique)
    # The decoder accepts non-finite numbers (including 1e400) and lone
    # surrogates. Check the whole document before starting any adapter.
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except ValueError:
        raise ValueError("Use finite JSON numbers and valid Unicode text.") from None
    return value


def _scalar(value):
    return value is None or type(value) in (str, bool, int, float)


def _read(raw):
    fixture = _json(raw.decode("utf-8"))
    if isinstance(fixture, dict) and fixture.get("version") == 2:
        from . import _page_case

        if len(raw) > 65536:
            raise ValueError("Use at most 64 KiB for page fixtures.")
        fixture = _page_case.validate(fixture)
        fixture["cases"] = [
            {"_page": case, **dict.fromkeys(case["adapters"], True)}
            for case in fixture["cases"]
        ]
        return fixture
    if not isinstance(fixture, dict) or set(fixture) - {"version", "cases", "docs"}:
        raise ValueError("Use only version, cases and optional docs.")
    if type(fixture.get("version")) is not int or fixture["version"] != 1:
        raise ValueError("Use fixture version 1 or 2.")
    if "docs" in fixture and (
        not isinstance(fixture["docs"], str) or not fixture["docs"].strip()
    ):
        raise ValueError("Give docs an expected line of text.")
    cases = fixture.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Declare at least one disposable case.")
    return fixture


def _prepare(cases, cli, path, source, name, stub=None):
    named = {}
    description = companion = suite = None
    previous = []
    for index, case in enumerate(cases, 1):
        try:
            fields = None
            selected = isinstance(case, dict) and "example" in case
            inline = isinstance(case, dict) and "name" in case
            if inline:
                from ._example_suite import validate

                if suite is None:
                    suite, companion = _examples(
                        cli, path, source, name, stub, suite=True
                    )
                fields = suite["fields"]
                validate(case, suite, previous)
                previous.append(case)
                case, named[index] = _wire(
                    fields,
                    case["inputs"],
                    case["expect"],
                    case["adapters"],
                )
                cases[index - 1] = case
            elif selected:
                if description is None:
                    description, companion = _examples(cli, path, source, name, stub)
                fields = description["fields"]
                case, named[index] = _expand(case, description)
                cases[index - 1] = case
            _validate_inputs(case, fields, inline=inline)
        except UnsupportedFixture as error:
            raise UnsupportedFixture(f"case {index}: {error}") from None
        except ValueError as error:
            raise ValueError(f"case {index}: {error}") from None
    return named, companion


def _validate_inputs(case, fields, *, inline=False):
    # Only expansion from the checked catalog may supply typed metadata.
    metadata = case.pop("_example", None) if fields is not None and not inline else None
    _validate(case, named=fields is not None, inline=inline)
    if metadata:
        case["_example"] = metadata
        if "correction" in metadata:
            case.pop("expect")
            case["error"] = {"code": "input_error", **metadata["correction"]}
    # Only trusted expansion can add this private shape. Explicit Python
    # cases retain their original keyword-only call semantics.
    if fields is not None and "python" in case:
        case["_parameters"] = [[f["name"], f["binding"], f["required"]] for f in fields]


def _examples(cli, path, source, name, stub, *, suite=False):
    # Inspect exactly the bytes the children will get, before any trusted import.
    suffix = f".{name}.examples.json"
    companion = path.with_suffix(suffix)
    extra = None
    if companion.is_symlink() or (companion.exists() and not companion.is_file()):
        raise ValueError("Use a regular example companion file.")
    if companion.is_file():
        with companion.open("rb") as stream:
            contents = stream.read(65537)
        if len(contents) > 65536:
            raise ValueError("Limit the example companion to 64 KiB.")
        extra = ("case" + suffix, contents)
    companion_bytes = extra[1] if extra is not None else None
    if suite:
        from ._example_suite import EMPTY, check_source

        # Even an empty companion asks the catalog to enforce eligibility.
        extra = extra or ("case" + suffix, EMPTY)
    invalid = "Use valid public examples on an unregistered function. Check hug inspect TARGET --json --examples."
    try:
        result = _process(
            [cli, "inspect", f"case.py:{name}", "--json", "--examples"],
            "examples",
            source,
            companion=extra,
            stub=stub,
        )
        if result.returncode:
            raise ValueError
        description = _json(result.stdout)
        examples = description["examples"]
        fields = description["fields"]
        issues = (
            examples["version"] != 1
            or examples.get("issues")
            or description.get("authored_surfaces")
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        raise ValueError(invalid) from None
    if suite:
        check_source(source, name, stub, fields)
    if issues:
        raise ValueError(invalid)
    return description, companion_bytes


def _arguments(fields, inputs):
    # Keep options separate from positional text, including a literal "--help".
    flags, positional = [], []
    reserved = {"help"}
    for field in fields:
        key = field["name"]
        flag = key.replace("_", "-")
        nullable = field["control"].startswith("nullable_")
        named = (
            not field["required"]
            or field["binding"] == "keyword_only"
            or nullable
            or field["control"] == "repeatable_text"
        )
        if named:
            spellings = {flag}
            if nullable:
                spellings.add("null-" + flag)
            if not field["required"] and field["control"].endswith("checkbox"):
                spellings.add("no-" + flag)
            if reserved.intersection(spellings):
                raise ValueError(
                    "Resolve conflicting CLI flags before reusing examples."
                )
            reserved.update(spellings)
        if key not in inputs:
            continue
        value = inputs[key]
        text = str(value).lower() if type(value) is bool else str(value)
        if isinstance(value, list):
            flags.extend(f"--{flag}={item}" for item in value)
        elif value is None:
            flags.append(f"--null-{flag}")
        elif type(value) is bool and not field["required"]:
            flags.append(f"--{flag}" if value else f"--no-{flag}")
        elif not named:
            positional.append(text)
        else:
            flags.append(f"--{flag}={text}")
    return flags + (["--", *positional] if positional else [])


def _expand(case, description):
    selector = case.get("example")
    adapters = case.get("adapters")
    if (
        set(case) != {"example", "adapters"}
        or not isinstance(selector, str)
        or not selector.strip()
        or not isinstance(adapters, list)
        or not adapters
        or not all(item in _ADAPTERS for item in adapters)
        or len(set(adapters)) != len(adapters)
    ):
        raise ValueError(
            "Choose an example name or id and a nonempty list of distinct adapters."
        )
    matches = [
        item
        for item in description["examples"]["cases"]
        if selector in (item.get("id"), item.get("name"))
    ]
    if len(matches) != 1:
        raise ValueError("Choose one matching public example by its exact name or id.")
    return _expand_example(matches[0], description["fields"], adapters)


def _expand_example(example, fields, adapters, *, failures=False):
    expected = example["expectation"]
    failure = failures and "correction" in example
    if not failure and (expected["kind"] != "returns" or "value" not in expected):
        raise ValueError("Select an example with an independent returns expectation.")
    inputs = example["inputs"]
    if any(
        not field.get("control")
        or field["control"] == "file"
        or field["binding"]
        not in ("positional_only", "positional_or_keyword", "keyword_only")
        for field in fields
    ):
        raise UnsupportedFixture(
            "Use a supported scalar signature or specify explicit wire cases."
        )
    metadata = {
        key: example[key]
        for key in ("typed", "typed_return", "correction")
        if key in example
    }
    result = None if failure else expected["value"]
    if metadata.get("typed_return") == "decimal":
        from decimal import Decimal

        result = str(Decimal(result))
    case, notes = _wire(fields, inputs, result, adapters)
    if metadata:
        if failure:
            if "browser" in adapters or "native" in adapters:
                raise UnsupportedFixture(
                    "Choose supported example adapters for failures."
                )
            metadata["fields"] = [field["name"] for field in fields]
        case["_example"] = metadata
    for position, field in enumerate(fields, 1):
        key = field["name"]
        if (
            field["choices"]
            and not (field["type"] or "").startswith("Literal[")
            and type(inputs.get(key)) is str
            and key not in metadata.get("typed", {})
        ):
            notes.append((position, "enum"))
    return case, notes


def _wire(fields, inputs, expected, adapters):
    expanded = {"expect": expected}
    for adapter in adapters:
        if adapter == "cli":
            expanded[adapter] = _arguments(fields, inputs)
        elif adapter in _FORMS:
            expanded[adapter] = {
                key: value
                if value is None or type(value) in (bool, list)
                else str(value)
                for key, value in inputs.items()
            }
        else:
            expanded[adapter] = inputs
    # Use the resolved signature and original literal kinds before wire
    # conversion. Only ordinals leave this scope, never names or values.
    integer_inputs = [
        (position, "float")
        for position, field in enumerate(fields, 1)
        if field["type"] in ("float", "float | None")
        and type(inputs.get(field["name"])) is int
    ]
    return expanded, integer_inputs


def _public_path(name):
    return all(
        part.isidentifier() and not part.startswith("_") for part in name.split(".")
    )


def _validate(case, *, named=False, inline=False):
    if not named and isinstance(case, dict) and set(case).intersection(_SESSIONS):
        raise ValueError("Select sessions in a named example's adapters list.")
    if not named and isinstance(case, dict) and "mcp" in case:
        raise ValueError("Select mcp in a named example's adapters list.")
    if (
        not isinstance(case, dict)
        or not set(case).intersection(_ADAPTERS)
        or set(case) - {*_ADAPTERS, "expect", "error"}
    ):
        raise ValueError("Choose explicit python, cli, http, browser or native inputs.")
    http_only = set(case).intersection(_ADAPTERS) == {"http"}
    if "http" in case and not isinstance(case["http"], dict):
        raise ValueError("Give http a JSON object of inputs.")
    if "python" in case and (
        not isinstance(case["python"], dict)
        or (not inline and not all(_scalar(v) for v in case["python"].values()))
    ):
        raise ValueError("Give python an object of scalar inputs.")
    for adapter in _FORMS:
        if adapter not in case:
            continue
        values = case[adapter]
        if not isinstance(values, dict) or not all(
            _public_path(k)
            and (
                type(v) in (str, bool)
                or (named and v is None)
                or (inline and type(v) is list)
            )
            for k, v in values.items()
        ):
            raise ValueError(
                f"Give {adapter} public input names and text or boolean values."
            )
    if "cli" in case:
        args = case["cli"]
        if not isinstance(args, list) or not all(
            isinstance(s, str) and "\x00" not in s for s in args
        ):
            raise ValueError("Give cli a list of argument strings.")
    if "error" in case:
        error = case["error"]
        if (
            "expect" in case
            or "python" in case
            or not isinstance(error, dict)
            or set(error) != {"field", "code"}
            or not isinstance(error["code"], str)
            or not error["code"].isidentifier()
            or not isinstance(error["field"], str)
            or not _public_path(error["field"])
        ):
            raise ValueError("Use error with field and code for external inputs only.")
    elif "expect" not in case:
        raise ValueError("Provide an independent expect value.")
    elif not inline and not http_only and not _scalar(case["expect"]):
        raise ValueError("Use a separate HTTP-only case to expect an object or array.")


def _equal(actual, expected):
    if type(expected) is dict:
        return (
            type(actual) is dict
            and actual.keys() == expected.keys()
            and all(_equal(actual[k], v) for k, v in expected.items())
        )
    if type(expected) is list:
        return (
            type(actual) is list
            and len(actual) == len(expected)
            and all(_equal(a, b) for a, b in zip(actual, expected))
        )
    # JSON numbers may have different spellings. True must never pass for 1.
    numbers = (int, float)
    return actual == expected and (
        type(actual) is type(expected)
        or (type(actual) in numbers and type(expected) in numbers)
    )


def _assertion_args(signature, fields, inputs):
    """Check the same reviewed call shape for direct and fixture replay."""
    current = [
        [p.name, p.kind.name.lower(), p.default is p.empty]
        for p in signature.parameters.values()
    ]
    if current != fields:
        raise ValueError("The selected signature changed.")
    # A literal doctest can supply parameters before /. Restore only
    # the supplied prefix, in signature order. Leave defaults to Python.
    positional = []
    for param in signature.parameters.values():
        if param.kind != param.POSITIONAL_ONLY or param.name not in inputs:
            break
        positional.append(inputs.pop(param.name))
    signature.bind(*positional, **inputs)
    return positional


def _exercise(adapter, name, case):
    """Run one declared check inside its own disposable child."""
    from . import _worker

    if adapter == "native":
        from . import _native_fixture

        runtime = _native_fixture.probe()
    module = _worker._load(Path("case.py").resolve())
    if "_page" in case:
        from . import _page_case

        return _page_case.run(
            module,
            name,
            adapter,
            case["_page"],
            runtime if adapter == "native" else None,
        )
    function, _ = _worker._select(module, "serve", name)[0]
    if adapter in _SESSIONS:
        from ._fixture_sessions import run

        return run(adapter, function, case, Path("case.py"))
    if adapter == "browser":
        from ._browser_fixture import run

        return run(function, case, Path("case.py"))
    if adapter == "native":
        return _native_fixture.run(runtime, function, case, Path("case.py"))
    if adapter == "python":
        inputs = case["python"]
        metadata = case.get("_example", {})
        from ._example_runs import matches_correction, matches_result, typed_inputs

        typed_inputs(function, inputs, metadata.get("typed"))
        positional = ()
        if "_parameters" in case:
            from ._signatures import shape

            positional = _assertion_args(shape(function), case["_parameters"], inputs)
        from hug._errors import InputError

        try:
            value = function(*positional, **inputs)
            if inspect.isawaitable(value):
                import asyncio

                value = asyncio.run(value)
        except InputError as exc:
            return "correction" in metadata and matches_correction(
                exc, case["error"], metadata["fields"]
            )
        if "error" in case:
            return False
        if "typed_return" in metadata:
            return matches_result(
                function, value, case["expect"], metadata["typed_return"]
            )
        if type(value) is tuple and type(case["expect"]) is list:
            # Keep Python type equality strict. Only send a fixed marker out
            # of the child, never its data, type names or exception messages.
            print("fixture tuple for list")
            return False
        return _equal(value, case["expect"])
    status, media, text = _worker.fixture_http(function, json.dumps(case["http"]))
    if media.split(";")[0] != "application/json":
        return False
    result = _json(text)
    if "error" not in case:
        return status == 200 and _equal(result, case["expect"])
    if "_example" in case:
        return status == 400 and matches_errors(case, result.get("errors", []))
    expected = case["error"]
    return status == 400 and any(
        error.get("field") == expected["field"]
        and error.get("code") == expected["code"]
        and error.get("message")
        for error in result["errors"]
    )


def matches_errors(case, errors):
    if len(errors) != 1:
        return False
    item = errors[0]
    expected = case["error"]
    field, message = item.get("field"), item.get("message")
    from hug._errors import _safe_message

    return (
        field in case["_example"]["fields"]
        and item.get("code") == "input_error"
        and _safe_message(message)
        and expected["field"] in (None, field)
        and expected["message"] in (None, message)
    )


def _cli_matches(proc, case, name):
    if "error" in case:
        error = case["error"]
        if proc.returncode != 2 or proc.stdout:
            return False
        # The first diagnostic carries the target, subsequent fields do not.
        prefix = f"{error['field']} / {error['code']} · "
        header = f"{name}: "
        # A source-only decorator advisory can precede runtime corrections.
        stderr = proc.stderr.removeprefix(
            "Decorators may change the signature at runtime.\n"
        )
        # The plain launcher prefixes missing-input errors with usage and help.
        command = f"hug run [FILE.py]:{name}"
        if stderr.startswith(f"Usage: {command} [OPTIONS]"):
            _, _, rest = stderr.partition("\n")
            hint, _, stderr = rest.partition("\n")
            if hint != f"Try '{command} --help' for help.":
                return False
        if not stderr.startswith(header):
            return False
        diagnostics = stderr[len(header) :]
        if "_example" in case:
            field, marker, message = diagnostics.removesuffix("\n").partition(
                " (input_error): "
            )
            return bool(marker) and matches_errors(
                case, [{"field": field, "code": "input_error", "message": message}]
            )
        if error["code"] == "input_error":
            correction = f"{header}{error['field']} (input_error): "
            return any(line.startswith(correction) for line in stderr.splitlines())
        return any(line.startswith(prefix) for line in diagnostics.splitlines())
    if proc.returncode or not proc.stdout.endswith("\n"):
        return False
    expected = case["expect"]
    if isinstance(expected, str):
        return proc.stdout == expected + "\n"
    return _equal(json.loads(proc.stdout), expected)


def _environment(root):
    keys = ("SYSTEMROOT", "WINDIR", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "LANG")
    env = {k: os.environ[k] for k in keys if k in os.environ}
    env.update(
        HOME=root,
        USERPROFILE=root,
        TEMP=root,
        TMP=root,
        TMPDIR=root,
        HUG_PYTHON=sys.executable,
    )
    return env


class ExtensionSettingsError(ValueError):
    """Value-free diagnostic for project configuration outside a fixture."""


def _extension_settings() -> bytes | None:
    """Freeze only normalized distribution choices. Never copy project secrets."""
    from .extensions import _settings

    try:
        enabled, disabled = _settings()
    except (OSError, ValueError, RecursionError):
        raise ExtensionSettingsError(
            "Check [tool.hug.extensions] in pyproject.toml."
        ) from None
    if not enabled and not disabled:
        return None
    # _settings accepts only ASCII distribution names, valid in both JSON
    # and TOML strings. Disabled wins, independent of spelling or order.
    return (
        "[tool.hug.extensions]\n"
        f"enabled = {json.dumps(sorted(enabled - disabled))}\n"
        f"disabled = {json.dumps(sorted(disabled))}\n"
    ).encode("ascii")


def _stage(root, source, stub, extensions):
    if source is not None:
        Path(root, "case.py").write_bytes(source)
    if stub is not None:
        Path(root, "case.pyi").write_bytes(stub)
    if extensions is not None:
        Path(root, "pyproject.toml").write_bytes(extensions)


def _process(
    cmd,
    adapter,
    source=None,
    payload="",
    presentation=None,
    *,
    companion=None,
    stub=None,
    extensions=None,
):
    with tempfile.TemporaryDirectory(prefix="hug fixture ") as root:
        _stage(root, source, stub, extensions)
        if companion is not None:
            filename, contents = companion
            Path(root, filename).write_bytes(contents)
        if presentation is not None and adapter in _FORMS:
            Path(root, "case.hug.toml").write_bytes(presentation)
        env = _environment(root)
        if adapter == "test":
            env["HUG_INTERNAL_DOCTESTS_ONLY"] = "1"
        if adapter == "browser":
            from ._browser_fixture import browser_name

            env["HUG_BROWSER"] = browser_name()
            if "PLAYWRIGHT_BROWSERS_PATH" in os.environ:
                env["PLAYWRIGHT_BROWSERS_PATH"] = os.environ["PLAYWRIGHT_BROWSERS_PATH"]
            else:
                cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
                if sys.platform == "darwin":
                    cache = Path.home() / "Library" / "Caches"
                elif sys.platform == "win32":
                    cache = Path(
                        os.environ.get(
                            "LOCALAPPDATA", Path.home() / "AppData" / "Local"
                        )
                    )
                env["PLAYWRIGHT_BROWSERS_PATH"] = str(cache / "ms-playwright")
        return subprocess.run(
            cmd,
            cwd=root,
            env=env,
            check=False,
            capture_output=True,
            input=payload,
            encoding="utf-8",
            timeout=35 if adapter == "browser" else 10,
        )


def _ready(adapter):
    # Probe optional runtimes before copying any project files. Import checks
    # alone miss missing browser binaries and incompatible Flutter bridges.
    probe = {
        "tui": "from hug import tui, _app_session",
        "flutter": "from hug._native_fixture import probe; probe()",
        "flutter_web": "from hug._fixture_sessions import probe_web; probe_web()",
        "native": "from hug._native_fixture import probe; probe()",
        "browser": "from hug._browser_fixture import probe; probe()",
        "mcp": (
            "from mcp import ClientSession, StdioServerParameters; "
            "from mcp.client.stdio import stdio_client; "
            "from mcp.server import Server; "
            "from mcp.server.stdio import stdio_server"
        ),
    }[adapter]
    try:
        cmd = [sys.executable, "-I", "-B", "-c", probe]
        return _process(cmd, adapter).returncode == 0
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


class AdapterFailure(Exception):
    """A fixed, value-free reason safe to include in the suite report."""


def _check(cli, source, name, adapter, case, presentation, *, stub, extensions):
    if adapter == "mcp":
        from ._fixture_mcp import run

        return run(source, name, case, stub, extensions)
    target = f"case.py:{name}"
    payload = ""
    if adapter == "cli":
        cmd = [cli, "run", target, *case["cli"]]
    elif adapter in ("docs", "test"):
        cmd = [cli, adapter, target]
    else:
        cmd = [sys.executable, "-I", "-B", "-m", "hug._fixtures", adapter, name]
        payload = json.dumps(case)
    proc = _process(
        cmd, adapter, source, payload, presentation, stub=stub, extensions=extensions
    )
    if adapter == "test":
        if proc.returncode == 2 and "no runnable examples" in proc.stderr:
            return None
        return proc.returncode == 0 and "0 failed" in proc.stdout
    if adapter == "docs":
        return proc.returncode == 0 and case["docs"] in proc.stdout.splitlines()
    if adapter == "cli":
        return _cli_matches(proc, case, name)
    last = proc.stdout.splitlines()[-1:]
    if (
        adapter == "python"
        and proc.returncode == 1
        and last == ["fixture tuple for list"]
    ):
        raise AdapterFailure(
            "Python returned a tuple. The expected JSON array is a list. "
            "Return list(result) or review hug adapt --result items for up to 100 items."
        )
    return proc.returncode == 0 and last == ["fixture passed"]


def _revision(*parts):
    # Keep absent files distinct from empty ones. A revision identifies the
    # exact local inputs for a review, not permission to execute them.
    digest = hashlib.sha256(b"hug-fixture-plan-v1\0")
    for part in parts:
        length = -1 if part is None else len(part)
        digest.update(length.to_bytes(8, "big", signed=True))
        if part is not None:
            digest.update(part)
    return digest.hexdigest()


def _check_stub_roots(path):
    # Match hug-source's overrides_clear. Staging as case.py loses the
    # original lookup name, even when an override points at the script itself.
    from ._stubs import _candidates, _overrides

    def absent(candidate):
        try:
            candidate.lstat()
        except FileNotFoundError:
            return True
        return False

    for root in _overrides():
        if (
            not path.stem.isascii()
            or not path.stem.isidentifier()
            or path.stem.startswith("_")
            or not absent(path.with_name("__init__.py"))
            or not all(absent(p) for p in _candidates(root / path.stem))
        ):
            raise ValueError(
                "Unset HUG_STUB_PATH and use a regular adjacent .pyi for disposable checks."
            )


def _adjacent_stub(path):
    """Freeze the contract before staging a script under a different name."""
    from ._stubs import find_stub

    path = path.absolute()
    selected = find_stub(path.stem, path)
    if selected is None:
        return None
    _check_stub_roots(path)
    if (
        selected != path.with_suffix(".pyi")
        or selected.is_symlink()
        or not selected.is_file()
    ):
        raise ValueError(
            "Use a regular adjacent .pyi without external stub overrides for disposable checks."
        )
    with selected.open("rb") as stream:
        data = stream.read((1 << 20) + 1)
    if len(data) > 1 << 20:
        raise ValueError("Keep the adjacent stub within 1 MiB.")
    return data


def prepared(path, name, cli):
    """Validate and identify the same snapshots the adapters will receive."""
    sidecar = path.with_suffix(f".{name}.hug.json")
    if sidecar.is_symlink() or (sidecar.exists() and not sidecar.is_file()):
        raise ValueError("Use a regular fixture file.")
    raw = sidecar.read_bytes()
    fixture = _read(raw)
    source = path.read_bytes()
    stub = _adjacent_stub(path)
    page = fixture["version"] == 2
    if page:
        named, companion = {}, None
    else:
        named, companion = _prepare(fixture["cases"], cli, path, source, name, stub)
    return _snapshot(path, name, cli, source, stub, fixture, raw, named, companion)


def _snapshot(path, name, cli, source, stub, fixture, raw, named, companion):
    from ._fixture_files import check_files

    page = fixture["version"] == 2
    check_files(cli, path, name, fixture, source=source, stub=stub)
    selected = {key for case in fixture["cases"] for key in _ADAPTERS if key in case}
    presentation = None
    if selected.intersection(_FORMS):
        from . import _native

        if not hasattr(_native, "fixture_page" if page else "presentation_source"):
            raise ValueError(
                "UI fixture support is missing from the installed extension. "
                "Reinstall the matching Hug wheel."
            )
        if not page:
            presentation = _native.presentation_source(path)
    extensions = _extension_settings()
    revision = _revision(
        os.fsencode(path.absolute()),
        name.encode("utf-8"),
        source,
        raw,
        companion,
        presentation,
        stub,
        *((extensions,) if extensions else ()),
    )
    return fixture, source, named, selected, presentation, stub, extensions, revision


def unavailable(adapter):
    if adapter not in _OPTIONAL:
        return None
    if adapter == "browser":
        from ._browser_fixture import browser_name

        try:
            engine = browser_name()
        except ValueError as error:
            return "unsupported", f"{error} Check hug[browser]."
    if _ready(adapter):
        return None
    if adapter == "browser":
        message = f"Cannot start {engine}. Install hug[browser] and run python -m playwright install {engine}."
    elif adapter == "mcp":
        message = "MCP fixtures need hug[mcp-sdk] in the selected interpreter."
    elif adapter == "flutter_web":
        message = "Flutter web needs hug[app] with web assets and permission to listen on loopback."
    elif adapter == "tui":
        message = (
            "Terminal fixtures need a matching Hug session and Python curses support."
        )
    else:
        message = f"{adapter} fixtures need hug[app] with a matching Flutter bridge."
    return "missing_dependency", message


def run(path: Path, name: str, cli: Path, *, machine=False, metadata=None) -> int:
    """Validate every case before importing even the first disposable copy."""
    from ._fixture_files import FileFixtureError
    from ._fixture_report import Report

    report = Report(machine)
    sidecar = path.with_suffix(f".{name}.hug.json")
    try:
        snapshot = prepared(path, name, cli)
    except FileNotFoundError:
        return report.finish(
            "not_executed",
            diagnostic=f"Missing {sidecar.name}. Declare disposable test cases before using --interfaces.",
        )
    except ExtensionSettingsError as error:
        return report.finish("not_executed", diagnostic=str(error))
    except (OSError, ValueError, RecursionError) as error:
        status = (
            "unsupported"
            if isinstance(error, (UnsupportedFixture, FileFixtureError))
            else "not_executed"
        )
        return report.finish(status, diagnostic=f"Invalid {sidecar.name}: {error}")

    return _execute(path, name, cli, report, snapshot, metadata)


def _execute(path, name, cli, report, snapshot, metadata, *, options=""):
    fixture, source, named, selected, presentation, stub, extensions, revision = (
        snapshot
    )
    machine = report.machine
    report.binding_notes(named)
    checks = []
    direct = "origins" in fixture
    if not direct:
        if fixture["version"] == 2:
            report.record(None, "test", "skipped", "page state fixture")
        elif named:
            report.record(None, "test", "skipped", "explicit example selection")
        else:
            checks.append((None, "test", {}))
        if "docs" in fixture:
            checks.append((None, "docs", fixture))
        else:
            report.record(None, "docs", "skipped", "not declared")
    for index, case in enumerate(fixture["cases"], 1):
        for key in _ADAPTERS:
            if key in case:
                checks.append((index, key, case))
            elif not direct and (key in selected or key not in (*_SESSIONS, "mcp")):
                report.record(index, key, "skipped", "not declared")
    if metadata:
        from ._requirements import verify

        try:
            verify(metadata["requires_python"], metadata["dependencies"])
        except ValueError:
            for index, adapter, _ in checks:
                report.record(index, adapter, "not_executed")
            return report.finish(
                "missing_dependency",
                revision,
                "Check script requirements in the selected interpreter.",
            )
    blocked = {
        key: issue
        for key in _OPTIONAL
        if key in selected and (issue := unavailable(key))
    }
    if blocked:
        for index, adapter, _ in checks:
            report.record(
                index,
                adapter,
                blocked[adapter][0] if adapter in blocked else "not_executed",
            )
        status, message = next(iter(blocked.values()))
        return report.finish(status, revision, f"{message} No examples ran.")
    sessions = [key for key in ("native", *_SESSIONS) if key in selected]
    if sessions and not machine:
        print(
            f"Session checks ({', '.join(sessions)}) exercise adapters without rendering a UI."
        )
    failed = False
    check_settings = False
    for index, adapter, case in checks:
        reason = ""
        try:
            result = _check(
                cli,
                source,
                name,
                adapter,
                case,
                presentation,
                stub=stub,
                extensions=extensions,
            )
        except AdapterFailure as error:
            reason = str(error)
            result = False
        except subprocess.TimeoutExpired as error:
            reason = f"timed out after {error.timeout} seconds"
            result = False
        except (OSError, ValueError):
            result = False
        if result is None:
            report.record(index, adapter, "skipped", "no examples")
        elif result:
            report.record(index, adapter, "passed")
        else:
            failed = True
            if presentation is not None and adapter in _FORMS:
                check_settings = True
            report.record(index, adapter, "failed", reason)
    if check_settings and not machine:
        print(
            f"Check form overrides with hug inspect {path.name}:{name} --presentation",
            file=sys.stderr,
        )
    if failed and not machine:
        print(
            f"Reproduce: hug test {path.name}:{name} --interfaces{options}",
            file=sys.stderr,
        )
    return report.finish("failed" if failed else "passed", revision)


if __name__ == "__main__":
    if not _exercise(sys.argv[1], sys.argv[2], json.load(sys.stdin)):
        sys.exit(1)
    print("fixture passed")
