"""Keyboard authoring for a single public, independently specified assertion."""

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from ._examples import _literal

_CLI = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
_EMPTY = b'{"version":1,"cases":[]}'


class Refused(Exception):
    pass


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


def _scalar(label, optional=False):
    raw = input(label + (" [Enter for default]" if optional else "") + "> ")
    if optional and not raw:
        return ...
    try:
        value = json.loads(raw)
        _literal(value)
        return value
    except (ValueError, RecursionError):
        raise Refused('Use a JSON scalar such as 2, true, "sample" or null.') from None


def _validate(root, target, path, data):
    # Let the same Rust catalog as replay check eligibility, conflicts and values.
    path.write_bytes(data)
    report = _inspect(root, target, "--examples")
    if report["examples"]["issues"]:
        raise Refused(
            "Check public scalar fields, example names, unique inputs and safe "
            "values. Review existing cases with hug inspect TARGET --examples."
        )
    return report


def _prompt(target, report):
    fields = report["fields"]
    if any(
        f["binding"] not in ("positional_or_keyword", "keyword_only") for f in fields
    ):
        raise Refused("Choose a function with named scalar parameters.")

    print("Authoring", ascii(target))
    print("Use public synthetic JSON scalars only. Quote text. Ctrl+C cancels.")
    label = input("Example name (letters, digits, - or _)> ")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", label) or any(
        label in (case["id"], case["name"]) for case in report["examples"]["cases"]
    ):
        raise Refused("Choose a unique short name starting with a letter or digit.")
    inputs = {}
    for field in fields:
        key = field["name"]
        value = _scalar(f"{key!a} ({field['type']!a})", not field["required"])
        if value is not ...:
            inputs[key] = value
    expected = _scalar("Expected return from your specification")
    return {
        "id": label,
        "name": label,
        "inputs": inputs,
        "expectation": {"kind": "returns", "value": expected},
    }


def _author(target):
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

    from ._fixtures import _adjacent_stub

    def snapshot():
        if source.parent.resolve() != source.parent.absolute():
            raise Refused("Project directory changed. Start again.")
        try:
            stub = _adjacent_stub(source)
        except ValueError as exc:
            raise Refused(str(exc)) from None
        return _read(source, 1 << 20), _read(companion, 65536), stub

    def check():
        if snapshot() != (code, old, stub):
            raise Refused(
                "Source, stub or examples changed. Review again before saving."
            )

    code, old, stub = snapshot()
    if stub is not None:
        print(
            "Adjacent stub found. Enter values for the inline signature. Skip RUN and use --interfaces to check adapter contracts."
        )
    if code is None:
        raise Refused("Source disappeared. Start again.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / source.name).write_bytes(code)
        local = f"{source.name}:{name}"
        staged = root / companion.name
        original = _EMPTY if old is None else old
        report = _validate(root, local, staged, original)
        if report["fields"] != selected["fields"] or report["warnings"]:
            raise Refused("Choose a standalone function with a clear static signature.")
        case = _prompt(selected["target"], report)
        inputs, label = case["inputs"], case["id"]
        expected = case["expectation"]["value"]
        # In a validated v1 document the only top-level array is cases.
        # Insert before its closing bracket without reprinting any old values.
        offset = original.rindex(b"]")
        addition = (b"," if json.loads(original)["cases"] else b"") + json.dumps(
            case
        ).encode()
        proposed = original[:offset] + addition + original[offset:]
        if old is None:
            proposed += b"\n"
        _validate(root, local, staged, proposed)
        print("Inputs", json.dumps(inputs))
        print("Expected return", json.dumps(expected))
        print(
            "RUN imports and calls a temporary copy once. Effects can reach real resources."
        )
        choice = input(
            "Trust this standalone script and show public result? [RUN/Enter to skip]> "
        )
        if choice == "RUN":
            check()
            if stub is not None:
                raise Refused(
                    "Direct Python replay cannot verify the stub. Skip RUN and use hug test TARGET --interfaces."
                )
            result = _cli(
                root, "test", local, "--example", label, "--json", "--show-result"
            )
            if result.returncode not in (0, 1) or not result.stdout:
                raise Refused(
                    "Cannot verify this standalone example. Check imports and signature."
                )
            print(
                "PASS" if result.returncode == 0 else "FAIL",
                "Observed",
                json.dumps(json.loads(result.stdout)["observed"]),
            )
        elif choice:
            raise EOFError

    if (
        input(f"Approve expected return {json.dumps(expected)}? [APPROVE]> ")
        != "APPROVE"
    ):
        raise EOFError
    print("Exact edit to", ascii(str(companion)))
    if old is None:
        print("Create with bytes", repr(proposed))
    else:
        print("Insert at byte offset", offset, repr(addition))
    if input("Save this assertion for future tests? [SAVE]> ") != "SAVE":
        raise EOFError
    with tempfile.TemporaryDirectory(dir=source.parent) as directory:
        temp = Path(directory) / companion.name
        temp.touch(mode=0o666)
        temp.write_bytes(proposed)
        check()
        if old is None:
            os.link(temp, companion)
        else:
            temp.chmod(stat.S_IMODE(companion.stat().st_mode) & 0o777)
            temp.replace(companion)
    print("Saved", ascii(label), "in", ascii(str(companion)))
    print("Replay trusted code with hug test TARGET --example", label)


def main():
    try:
        if len(sys.argv) != 2:
            raise Refused("Use hug example file.py:function.")
        _author(sys.argv[1])
    except (KeyboardInterrupt, EOFError):
        print("Cancelled.", file=sys.stderr)
        return 1
    except Refused as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print("Check local files, permissions and example data.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
