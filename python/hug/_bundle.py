"""Small, inspectable Linux source bundles for the installed Hug CLI."""

import argparse
import ast
import json
import os
import re
import shlex
import shutil
import stat
import sys
from pathlib import Path

from ._stubs import find_stub, provenance

_LIMIT = 2 * 1024 * 1024
_FORMAT = "hug-source-1"
_IDENTIFIER = r"[A-Za-z_][A-Za-z_0-9]*"
_TARGET = re.compile(rf"({_IDENTIFIER})\.py(?::({_IDENTIFIER}))?")
_FILE = re.compile(
    rf"{_IDENTIFIER}(?:\.pyi?|\.hug\.toml|\.{_IDENTIFIER}\.(?:hug|examples)\.json)"
)


def _read(path):
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError(f"Expected a regular file at {path}")
        data = f.read(_LIMIT + 1)
    if len(data) > _LIMIT:
        raise ValueError("Keep the bundle and each input within 2 MiB")
    return data.decode("utf-8")


def _check_name(name):
    if name not in ("README.md", "requirements.txt") and not _FILE.fullmatch(name):
        raise ValueError(
            f"Unsupported file {name!a}. Use flat Python or Hug files, README.md or requirements.txt"
        )


def _functions(source, path):
    return {
        node.name
        for node in ast.parse(source, filename=str(path)).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _resolve(target):
    if re.fullmatch(_IDENTIFIER, target):
        matches = []
        for path in sorted(Path.cwd().glob("*.py")):
            if path.is_symlink() or not path.is_file():
                continue
            if target in _functions(_read(path), path):
                matches.append(path)
        if len(matches) != 1:
            raise ValueError(
                f"Found {len(matches)} functions named {target}. Choose file.py:function explicitly"
            )
        return matches[0], target
    filename, separator, function = target.partition(":")
    path = Path(filename)
    if not _TARGET.fullmatch(path.name + separator + function):
        raise ValueError("Choose a function, file.py or file.py:function")
    return path, function


def _build(args):
    path, function = _resolve(args.target)
    source = _read(path)
    functions = _functions(source, path)
    if function and function not in functions:
        raise ValueError(f"No top-level function {function} in {path}")
    files = {path.name: source}
    extras = list(args.include)
    settings = path.with_suffix(".hug.toml")
    if settings.exists():
        extras.append(settings.name)
    if function:
        for kind in ("hug", "examples"):
            cases = path.with_suffix(f".{function}.{kind}.json")
            if cases.exists():
                extras.append(cases.name)
    for name in [path.name, *args.include]:
        _check_name(name)
        if not name.endswith(".py"):
            continue
        module = path.absolute().with_name(name)
        adjacent = module.with_suffix(".pyi")
        selected = find_stub(module.stem, module)
        if selected and selected != adjacent:
            raise ValueError(
                f"{name} uses {provenance(selected)} declarations from {selected}. "
                f"Review and copy them to {adjacent.name} beside {name}, then rebuild "
                "with HUG_STUB_PATH unset and no matching stub package."
            )
        if selected or adjacent.is_symlink():
            extras.append(adjacent.name)
    for name in extras:
        if name not in files:
            files[name] = _read(path.parent / name)
            if sum(map(len, files.values())) > _LIMIT:
                raise ValueError("Keep the bundle within 2 MiB")
    bundle = {
        "format": _FORMAT,
        "target": path.name + (f":{function}" if function else ""),
        "capabilities": args.capability,
        "files": files,
    }
    _validate(bundle)
    data = _encode(bundle)
    output = args.output or Path(f"{function or path.stem}.hug")
    with os.fdopen(
        os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as stream:
        stream.write(data)
    print(f"Built {output} with {', '.join(files)}")
    print(
        f"Review before sharing with hug install {shlex.quote(str(output))} --inspect"
    )


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate bundle key")
    return result


def _encode(bundle):
    data = (json.dumps(bundle, indent=2, ensure_ascii=True) + "\n").encode()
    if len(data) > _LIMIT:
        raise ValueError("Keep the bundle within 2 MiB")
    return data


def _validate(bundle):
    if (
        not isinstance(bundle, dict)
        or bundle.keys() != {"format", "target", "capabilities", "files"}
        or bundle["format"] != _FORMAT
        or not isinstance(bundle["target"], str)
        or not (match := _TARGET.fullmatch(bundle["target"]))
        or not isinstance(bundle["capabilities"], list)
        or not all(isinstance(item, str) for item in bundle["capabilities"])
        or not isinstance(bundle["files"], dict)
        or match[1] + ".py" not in bundle["files"]
    ):
        raise ValueError("Expected a hug-source-1 bundle with a Python entry point")
    if len(bundle["files"]) > 64:
        raise ValueError("Include at most 64 files")
    for name, source in bundle["files"].items():
        _check_name(name)
        if not isinstance(source, str) or "\0" in source:
            raise ValueError(f"Expected text for {name}")
        source.encode("utf-8")
    return match[2] or match[1]


def _launcher(target):
    python = shlex.quote(sys.executable)
    hug = shlex.quote(str(Path(sys.executable).with_name("hug")))
    return f"""#!/bin/sh
set -eu
unset CDPATH
cd -- "$(dirname -- "$0")"
export HUG_PYTHON={python}
mode=web
if [ "$#" -gt 0 ]; then
    mode=$1
    shift
fi
case "$mode" in
    web) exec {hug} web --html "$@" {shlex.quote(target)} ;;
    ui|run) exec {hug} "$mode" {shlex.quote(target)} "$@" ;;
    *) echo 'Use launch [web|ui|run] [arguments]' >&2; exit 2 ;;
esac
"""


def _install(args):
    bundle = json.loads(_read(args.file), object_pairs_hook=_unique)
    name = _validate(bundle)
    data = _encode(bundle)
    print(
        "Declared capabilities are unverified. Launching runs Python with your account's access.",
        file=sys.stderr,
    )
    if args.inspect:
        print(data.decode(), end="")
        return
    destination = args.to or Path(name)
    destination.mkdir(mode=0o700)
    try:
        for filename, source in bundle["files"].items():
            with (destination / filename).open("xb") as stream:
                stream.write(source.encode())
        launcher = destination / "launch"
        with launcher.open("x") as stream:
            stream.write(_launcher(bundle["target"]))
        launcher.chmod(0o700)
    except OSError:
        shutil.rmtree(destination)
        raise
    print(
        f"Installed in {destination}. No dependencies installed or application code run."
    )
    print(
        f"After reviewing and trusting the files, run {shlex.quote(str(launcher.absolute()))}"
    )


def main():
    parser = argparse.ArgumentParser(prog="hug", allow_abbrev=False)
    commands = parser.add_subparsers(required=True)
    build = commands.add_parser(
        "build",
        allow_abbrev=False,
        description="Share a Python source bundle. Requires an installed Hug environment on Linux.",
    )
    build.add_argument(
        "target", metavar="TARGET", help="function, file.py or file.py:function"
    )
    build.add_argument("--output", type=Path, help="new bundle path (default NAME.hug)")
    build.add_argument(
        "--include",
        action="append",
        default=[],
        help="additional sibling filename, repeat for more files",
    )
    build.add_argument(
        "--capability",
        action="append",
        default=[],
        help="describe application access or effects, repeat as needed",
    )
    build.set_defaults(action=_build)
    install = commands.add_parser(
        "install",
        allow_abbrev=False,
        description="Inspect or unpack a source bundle without running it.",
    )
    install.add_argument("file", metavar="FILE", type=Path)
    options = install.add_mutually_exclusive_group()
    options.add_argument(
        "--inspect", action="store_true", help="print every file without installing"
    )
    options.add_argument(
        "--to", type=Path, help="new installation directory (default ./NAME)"
    )
    install.set_defaults(action=_install)
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Source bundles currently require Linux")
    try:
        args.action(args)
    except FileExistsError as error:
        parser.error(f"{error.filename!a} already exists. Choose a new path")
    except (ValueError, OSError, SyntaxError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
