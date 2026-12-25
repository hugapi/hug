"""Opt-in single-file examples, one disposable process per adapter and case."""

import inspect
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_ADAPTERS = ("python", "cli", "http", "browser")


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


def _read(sidecar):
    fixture = _json(sidecar.read_text(encoding="utf-8"))
    if not isinstance(fixture, dict) or set(fixture) - {"version", "cases", "docs"}:
        raise ValueError("Use only version, cases and optional docs.")
    if type(fixture.get("version")) is not int or fixture["version"] != 1:
        raise ValueError("Use fixture version 1.")
    if "docs" in fixture and (
        not isinstance(fixture["docs"], str) or not fixture["docs"].strip()
    ):
        raise ValueError("Give docs an expected line of text.")
    cases = fixture.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Declare at least one disposable case.")
    for index, case in enumerate(cases, 1):
        try:
            _validate(case)
        except ValueError as error:
            raise ValueError(f"case {index}: {error}") from None
    return fixture


def _validate(case):
    if (
        not isinstance(case, dict)
        or not set(case).intersection(_ADAPTERS)
        or set(case) - {*_ADAPTERS, "expect", "error"}
    ):
        raise ValueError("Choose explicit python, cli, http or browser inputs.")
    http_only = set(case).intersection(_ADAPTERS) == {"http"}
    if "http" in case and not isinstance(case["http"], dict):
        raise ValueError("Give http a JSON object of inputs.")
    if "python" in case and (
        not isinstance(case["python"], dict)
        or not all(_scalar(v) for v in case["python"].values())
    ):
        raise ValueError("Give python an object of scalar inputs.")
    if "browser" in case:
        values = case["browser"]
        if not isinstance(values, dict) or not all(
            k.isidentifier() and not k.startswith("_") and type(v) in (str, bool)
            for k, v in values.items()
        ):
            raise ValueError(
                "Give browser public input names and text or boolean values."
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
            or not all(part.isidentifier() for part in error["field"].split("."))
            or ("." in error["field"] and not http_only)
        ):
            raise ValueError("Use error with field and code for external inputs only.")
    elif "expect" not in case:
        raise ValueError("Provide an independent expect value.")
    elif not http_only and not _scalar(case["expect"]):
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


def _exercise(adapter, name, case):
    """Called only in the fresh Python or in-process HTTP child."""
    from . import _worker

    module = _worker._load(Path("case.py").resolve())
    function, _ = _worker._select(module, "serve", name)[0]
    if adapter == "browser":
        from ._browser_fixture import run

        return run(function, case)
    if adapter == "python":
        value = function(**case["python"])
        if inspect.isawaitable(value):
            import asyncio

            value = asyncio.run(value)
        return _equal(value, case["expect"])
    status, media, text = _worker.fixture_http(function, json.dumps(case["http"]))
    if media.split(";")[0] != "application/json":
        return False
    result = _json(text)
    if "error" not in case:
        return status == 200 and _equal(result, case["expect"])
    expected = case["error"]
    return status == 400 and any(
        error.get("field") == expected["field"]
        and error.get("code") == expected["code"]
        and error.get("message")
        for error in result["errors"]
    )


def _cli_matches(proc, case, name):
    if "error" in case:
        error = case["error"]
        if proc.returncode != 2 or proc.stdout:
            return False
        # The first diagnostic carries the target, subsequent fields do not.
        prefix = f"{error['field']} / {error['code']} · "
        header = f"{name}: "
        if not proc.stderr.startswith(header):
            return False
        diagnostics = proc.stderr[len(header) :]
        if error["code"] == "input_error":
            return diagnostics.startswith(f"{error['field']} (input_error): ")
        return any(line.startswith(prefix) for line in diagnostics.splitlines())
    if proc.returncode or not proc.stdout.endswith("\n"):
        return False
    expected = case["expect"]
    if isinstance(expected, str):
        return proc.stdout == expected + "\n"
    return _equal(json.loads(proc.stdout), expected)


def _check(cli, source, name, adapter, case):
    target = f"case.py:{name}"
    if adapter == "cli":
        cmd = [cli, "run", target, *case["cli"]]
    elif adapter in ("docs", "test"):
        cmd = [cli, adapter, target]
    else:
        cmd = [sys.executable, "-I", "-B", "-m", "hug._fixtures", adapter, name]

    with tempfile.TemporaryDirectory(prefix="hug fixture ") as root:
        Path(root, "case.py").write_bytes(source)
        keys = ("SYSTEMROOT", "WINDIR", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "LANG")
        env = {k: os.environ[k] for k in keys if k in os.environ}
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
        env.update(
            HOME=root,
            USERPROFILE=root,
            TEMP=root,
            TMP=root,
            TMPDIR=root,
            HUG_PYTHON=sys.executable,
        )
        proc = subprocess.run(
            cmd,
            cwd=root,
            env=env,
            check=False,
            capture_output=True,
            input=json.dumps(case) if adapter in ("python", "http", "browser") else "",
            encoding="utf-8",
            timeout=35 if adapter == "browser" else 10,
        )
    if adapter == "test":
        if proc.returncode == 2 and "no runnable examples" in proc.stderr:
            return None
        return proc.returncode == 0 and "0 failed" in proc.stdout
    if adapter == "docs":
        return proc.returncode == 0 and case["docs"] in proc.stdout.splitlines()
    if adapter == "cli":
        return _cli_matches(proc, case, name)
    return proc.returncode == 0 and proc.stdout.splitlines()[-1:] == ["fixture passed"]


def run(path: Path, name: str, cli: Path) -> int:
    """Validate every case before importing even the first disposable copy."""
    sidecar = path.with_suffix(f".{name}.hug.json")
    try:
        fixture = _read(sidecar)
        source = path.read_bytes()
    except FileNotFoundError:
        print(
            f"Missing {sidecar.name}. Declare disposable test cases before using --interfaces.",
            file=sys.stderr,
        )
        return 2
    except (OSError, ValueError, RecursionError) as error:
        print(f"Invalid {sidecar.name}: {error}", file=sys.stderr)
        return 2

    checks = [("doctest", "test", {})]
    if "docs" in fixture:
        checks.append(("docs", "docs", fixture))
    else:
        print("docs: SKIP (not declared)")
    if any("browser" in case for case in fixture["cases"]):
        from importlib.util import find_spec

        from ._browser_fixture import browser_name

        try:
            engine = browser_name()
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 2
        if find_spec("playwright") is None:
            print(
                f"Install Hug with the browser extra and run python -m playwright install {engine}.",
                file=sys.stderr,
            )
            return 2
    for index, case in enumerate(fixture["cases"], 1):
        for key in _ADAPTERS:
            label = f"case {index} {key}"
            if key in case:
                checks.append((label, key, case))
            else:
                print(f"{label}: SKIP (not declared)")
    failed = False
    for label, adapter, case in checks:
        try:
            result = _check(cli, source, name, adapter, case)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            result = False
        if result is None:
            print(f"{label}: SKIP (no examples)")
        elif result:
            print(f"{label}: PASS")
        else:
            failed = True
            print(f"{label}: FAIL", file=sys.stderr)
    if failed:
        print(f"Reproduce: hug test {path.name}:{name} --interfaces", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    if not _exercise(sys.argv[1], sys.argv[2], json.load(sys.stdin)):
        sys.exit(1)
    print("fixture passed")
