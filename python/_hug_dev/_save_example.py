"""Keyboard authoring for a single public, independently specified assertion."""

import contextlib
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from functools import partial
from pathlib import Path

from . import _example_suite, _fixtures
from ._example_draft import Refused
from ._example_runs import _literal

_CLI = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
_EMPTY = _example_suite.EMPTY


def _cli(root, *args):
    return subprocess.run(
        [_CLI, *args],
        cwd=root,
        env=dict(os.environ, HUG_PYTHON=sys.executable),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def _inspect(root, target, *options):
    reply = _cli(root, "inspect", target, "--json", *options)
    if reply.returncode:
        raise Refused("Choose a public local function with file.py:function.")
    return json.loads(reply.stdout)


def _read(path, limit):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise Refused("Use regular local files (source ≤1 MiB, examples ≤64 KiB).")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise Refused("File grew during review. Start again.")
    return data


def _value(label, optional=False):
    raw = input(label + (" [Enter for default]" if optional else "") + "> ")
    return _parse(raw, optional)


def _parse(raw, optional=False):
    if optional and not raw:
        return ...
    try:
        value = _fixtures._json(raw)
        # The Rust catalog decides which scalar text can be published.
        if _fixtures._scalar(value):
            _literal(value)
        else:
            _example_suite.public_value(value)
        return value
    except (ValueError, RecursionError):
        raise Refused(
            "Use public JSON with unique keys, finite numbers and synthetic text."
        ) from None


def _validate(root, target, path, data):
    # Let the same Rust catalog as replay check eligibility, conflicts and values.
    path.write_bytes(data)
    report = _inspect(root, target, "--examples")
    if report["examples"]["issues"]:
        try:
            _example_suite.check_fields(report["fields"])
        except ValueError as exc:
            raise Refused(str(exc)) from None
        raise Refused(
            "Check public scalar fields, example names, unique inputs and safe "
            "values. Review existing cases with hug inspect TARGET --examples."
        )
    return report


def _prompt(target, report, existing):
    fields = report["fields"]
    print("Authoring", ascii(target))
    print("Use public synthetic JSON only. Quote text. Ctrl+C cancels.")
    label = input(
        "Example name (SUITE name for interface tests, OPEN name to revisit one)> "
    )
    if label.startswith("OPEN "):
        label = label.removeprefix("OPEN ")
        if existing is not None:
            fixture = _fixtures._read(existing)
            for index, case in enumerate(fixture["cases"]):
                if isinstance(case, dict) and case.get("name") == label:
                    return case, index, True
        raise Refused("Choose a saved interface example by its exact name.")
    suite = label.startswith("SUITE ")
    if suite:
        try:
            _example_suite.check_fields(fields)
        except ValueError as exc:
            raise Refused(str(exc)) from None
    label = label.removeprefix("SUITE ")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", label) or any(
        label in (case["id"], case.get("name")) for case in report["examples"]["cases"]
    ):
        raise Refused("Choose a unique short name starting with a letter or digit.")
    inputs = {}
    for field in fields:
        key = field["name"]
        value = _value(f"{key!a} ({field['type']!a})", not field["required"])
        if value is not ...:
            inputs[key] = value
    expected = _value("Expected return from your specification")
    return {"name": label, "inputs": inputs, "expect": expected}, None, suite


def _edit(original, case, index):
    # Locate just the selected JSON object (or the array end). A docs string
    # after cases may contain a literal closing bracket. Preserve all spacing.
    text = original.decode("utf-8")
    decoder = json.JSONDecoder()
    pos = text.index("{") + 1

    def skip(pos):
        return pos + len(text[pos:]) - len(text[pos:].lstrip())

    while True:
        key, pos = decoder.raw_decode(text, skip(pos))
        pos = skip(text.index(":", pos) + 1)
        if key == "cases":
            break
        _, pos = decoder.raw_decode(text, pos)
        pos = text.index(",", pos) + 1
    start = skip(pos + 1)
    number = 0
    while text[start] != "]":
        _, end = decoder.raw_decode(text, start)
        if number == index:
            break
        number += 1
        start = skip(end)
        if text[start] == ",":
            start = skip(start + 1)
    else:
        end = start
    addition = (b"," if index is None and number else b"") + json.dumps(case).encode()
    before, after = text[:start].encode(), text[end:].encode()
    proposed = before + addition + after
    if len(proposed) > 65536:
        raise Refused("Limit the examples file to 64 KiB.")
    return proposed, len(before), len(text[start:end].encode()), addition


def _observe(code, name, stub, case, extensions):
    result = _fixtures._process(
        [sys.executable, "-IB", "-m", "hug._example_suite", name],
        "http",
        code,
        json.dumps(case),
        stub=stub,
        extensions=extensions,
    )
    if result.returncode or not result.stdout:
        raise Refused(
            "Cannot verify this example. Check the HTTP input and result types."
        )
    return json.loads(result.stdout)


def _run(root, local, label, stub, check, suite, code, name, case, extensions):
    check()
    if suite:
        passed, observed = _observe(code, name, stub, case, extensions)
    else:
        if stub is not None:
            raise Refused(
                "Direct Python replay cannot verify the stub. Use SUITE name to run through HTTP."
            )
        if _read(root / "pyproject.toml", len(extensions or b"")) != extensions:
            raise Refused("Staged extension selection changed. Start again.")
        result = _cli(
            root, "test", local, "--example", label, "--json", "--show-result"
        )
        if result.returncode not in (0, 1) or not result.stdout:
            raise Refused(
                "Cannot verify this standalone example. Check imports and signature."
            )
        passed, observed = (
            result.returncode == 0,
            json.loads(result.stdout)["observed"],
        )
    return ("PASS" if passed else "FAIL") + " Observed " + json.dumps(observed)


def _review(case, suite, run):
    print("Inputs", json.dumps(case["inputs"]))
    print(
        "Expected return",
        json.dumps(case["expect"] if suite else case["expectation"]["value"]),
    )
    print(
        "RUN imports and calls a temporary copy once. Effects can reach real resources."
    )
    if suite:
        print(
            "RUN checks the in-memory HTTP adapter. Other adapters run only on replay."
        )
    choice = input(
        "Trust this standalone script and show public result? [RUN/Enter to skip]> "
    )
    if choice == "RUN":
        print(run())
    elif choice:
        raise EOFError


def _author(target, ui=None):
    with contextlib.closing(_steps(target, ui is not None)) as steps:
        answer = None
        while True:
            try:
                action, *args = steps.send(answer)
            except StopIteration as finished:
                return finished.value
            answer = getattr(ui, action)(*args)


def _steps(target, ui):
    if target.startswith("-"):
        raise Refused("Use hug example file.py:function.")
    selected = _inspect(Path.cwd(), target)
    filename, _, name = selected["target"].rpartition(":")
    source = Path(filename)
    if (
        not selected["public"]
        or selected["evidence"] != "source"
        or source.suffix != ".py"
        or source.is_absolute()
        or ".." in source.parts
        or source.resolve() != source.absolute()
        or not name.isidentifier()
        or name.startswith("_")
    ):
        raise Refused("Choose a public function in a local Python file.")
    companion = source.with_suffix(f".{name}.examples.json")

    fixture = source.with_suffix(f".{name}.hug.json")

    def snapshot():
        if source.parent.resolve() != source.parent.absolute():
            raise Refused("Project directory changed. Start again.")
        try:
            stub = _fixtures._adjacent_stub(source)
            extensions = _fixtures._extension_settings()
        except ValueError as exc:
            raise Refused(str(exc)) from None
        return (
            _read(source, 1 << 20),
            _read(companion, 65536),
            stub,
            _read(fixture, 65536),
            extensions,
        )

    def check():
        if snapshot() != (code, catalog, stub, existing, extensions):
            raise Refused(
                "Source, stub, examples or extension selection changed. Review again before saving."
            )

    code, catalog, stub, existing, extensions = snapshot()
    if stub is not None and not ui:
        print("Adjacent stub found. Use SUITE name to verify adapter contracts.")
    if code is None:
        raise Refused("Source disappeared. Start again.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        script = root / source.name
        local = f"{source.name}:{name}"
        staged = root / companion.name
        script.write_bytes(code)
        if extensions is not None:
            (root / "pyproject.toml").write_bytes(extensions)
        if stub is not None:
            script.with_suffix(".pyi").write_bytes(stub)
        report = _validate(root, local, staged, _EMPTY if catalog is None else catalog)
        _example_suite.check_source(code, name, stub, report["fields"])
        if report["fields"] != selected["fields"] or report["warnings"]:
            raise Refused("Choose a standalone function with a clear static signature.")
        if any(
            f["binding"] not in ("positional_or_keyword", "keyword_only")
            for f in report["fields"]
        ):
            raise Refused("Choose a function with named parameters.")

        if ui:
            cases = []
            if existing is not None:
                fixture_data = _fixtures._read(existing)
                if fixture_data["version"] != 1:
                    raise Refused("Choose a version 1 interface fixture.")
                cases = fixture_data["cases"]
                try:
                    _fixtures._prepare(cases.copy(), _CLI, script, code, name, stub)
                except ValueError:
                    raise Refused(
                        "Check the existing suite with hug test TARGET --interfaces --plan."
                    ) from None
            yield "browse", selected["target"], report, cases, stub is not None
        else:
            draft, index, requested = _prompt(selected["target"], report, existing)
            if index is not None:
                _fixtures._prepare(
                    _fixtures._read(existing)["cases"], _CLI, script, code, name, stub
                )
                print("Reopened", ascii(draft["name"]), "for", *draft["adapters"])
        while True:
            if ui:
                draft, index, requested = yield "edit", _parse
            label, inputs, expected = draft["name"], draft["inputs"], draft["expect"]
            suite = (
                requested
                or isinstance(expected, (list, dict))
                or any(
                    f.get("type_source") == "adjacent" or f["type"] == "list[str]"
                    for f in report["fields"]
                )
            )
            if ui and index is not None and suite != requested:
                yield (
                    "error",
                    "Create a new interface case for structured data or stub inputs.",
                )
                continue
            if suite:
                staged.write_bytes(_EMPTY if catalog is None else catalog)
                if "adapters" in draft:
                    adapters = draft["adapters"]
                else:
                    print("Interface fixture. Choose from", *_example_suite.ADAPTERS)
                    choices = input(
                        "Adapters (space separated, ALL for seven, Enter for python cli http)> "
                    )
                    adapters = _example_suite.adapter_choices(choices)
                destination, old = fixture, existing
                if old is not None and _fixtures._read(old)["version"] != 1:
                    raise Refused("Choose a version 1 interface fixture.")
            else:
                destination, old = companion, catalog
            original = _EMPTY if old is None else old
            try:
                case = {"name": label, "inputs": inputs}
                if suite:
                    case.update(expect=expected, adapters=adapters)
                else:
                    case.update(
                        id=label, expectation={"kind": "returns", "value": expected}
                    )
                proposed, offset, removed, addition = _edit(original, case, index)
                if old is None:
                    proposed += b"\n"
                if suite:
                    try:
                        _fixtures._prepare(
                            _fixtures._read(proposed)["cases"],
                            _CLI,
                            script,
                            code,
                            name,
                            stub,
                        )
                    except ValueError as exc:
                        raise Refused(str(exc)) from None
                else:
                    _validate(root, local, staged, proposed)
                    if ui and cases:
                        try:
                            _fixtures._prepare(
                                cases.copy(), _CLI, script, code, name, stub
                            )
                        except ValueError:
                            raise Refused(
                                "This edit conflicts with an existing interface case."
                            ) from None
            except Refused as exc:
                if not ui:
                    raise
                yield "error", str(exc)
                continue

            run = partial(
                _run,
                root,
                local,
                label,
                stub,
                check,
                suite,
                code,
                name,
                case,
                extensions,
            )

            if ui:
                if (yield "approve", draft, suite, run):
                    break
                continue
            _review(case, suite, run)
            decision = input(
                f"Approve expected return {json.dumps(expected)}? [APPROVE/EDIT]> "
            )
            if decision == "APPROVE":
                break
            if decision != "EDIT":
                raise EOFError
            replacement = _value("Replacement expected return from your specification")
            if not suite and isinstance(replacement, (dict, list)):
                raise Refused(
                    "Start with SUITE name to change to a structured expectation."
                )
            draft["expect"] = replacement
            # Keep the original format and adapter selection during text edits.
            if suite:
                draft["adapters"] = adapters
            requested = suite
    title = "Exact edit to " + ascii(str(destination))
    if old is None:
        edit = f"Create with bytes {proposed!r}"
    elif removed:
        edit = f"Replace {removed} bytes at byte offset {offset} with {addition!r}"
    else:
        edit = f"Insert at byte offset {offset} {addition!r}"
    if ui:
        yield "save", title, edit
    else:
        print(title)
        print(edit)
        if input("Save this assertion for future tests? [SAVE]> ") != "SAVE":
            raise EOFError
    with tempfile.TemporaryDirectory(dir=source.parent) as directory:
        temp = Path(directory) / destination.name
        temp.touch(mode=0o666)
        temp.write_bytes(proposed)
        check()
        if old is None:
            os.link(temp, destination)
        else:
            temp.chmod(stat.S_IMODE(destination.stat().st_mode) & 0o777)
            temp.replace(destination)
    return label, destination, suite


def _start(target, interactive):
    if not interactive:
        return _author(target)
    if (
        not sys.stdin.isatty()
        or not sys.stdout.isatty()
        or os.getenv("TERM") in (None, "", "dumb")
    ):
        raise Refused(
            "Use --tui in an interactive terminal or omit --tui for text prompts."
        )
    try:
        import curses

        from ._example_tui import Author
    except ImportError:
        raise Refused(
            "Install Python with curses or omit --tui for text prompts."
        ) from None
    try:
        curses.setupterm()
        return curses.wrapper(lambda window: _author(target, Author(window)))
    except curses.error:
        raise Refused(
            "Check your terminal settings or omit --tui for text prompts."
        ) from None


def main():
    try:
        if sys.argv[2:] not in ([], ["--tui"], ["--ui"]) or len(sys.argv) < 2:
            raise Refused("Use hug example file.py:function [--tui | --ui].")
        if sys.argv[2:] == ["--ui"]:
            from ._example_flutter import launch

            label, destination, suite = launch(sys.argv[1])
        else:
            label, destination, suite = _start(sys.argv[1], len(sys.argv) == 3)
        print("Saved", ascii(label), "in", ascii(str(destination)))
        target = (
            shlex.quote(sys.argv[1])
            if sys.argv[1].isascii() and sys.argv[1].isprintable()
            else "TARGET"
        )
        if suite:
            print(
                f"Review with hug test {target} --interfaces --plan. Replay trusted code with hug test {target} --interfaces."
            )
        else:
            print(f"Replay trusted code with hug test {target} --example", label)
    except (KeyboardInterrupt, EOFError):
        print("Cancelled.", file=sys.stderr)
        return 1
    except Refused as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
        print("Check local files, permissions and example data.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
