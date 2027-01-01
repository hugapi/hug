"""Small, inspectable Linux source bundles for the installed Hug CLI."""

import argparse
import ast
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

from . import _standalone

_LIMIT = 2 * 1024 * 1024
_FORMAT = "hug-source-1"
_LAUNCH_USAGE = (
    "launch [web|flutter-web|ui|tui|run] [arguments] or "
    "launch test (--example NAME | --interfaces [--plan])"
)
_IDENTIFIER = r"[A-Za-z_][A-Za-z_0-9]*"
_TARGET = re.compile(rf"({_IDENTIFIER})\.py(?::({_IDENTIFIER}))?")
_FILE = re.compile(
    rf"{_IDENTIFIER}(?:\.csv|\.pyi?|\.hug\.toml|\.{_IDENTIFIER}\.(?:hug|examples)\.json)"
)


def _bytes(path, *, archive=False):
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError(f"Expected a regular file at {path}")
        prefix = f.read(4)
        standalone = archive and prefix == b"PK\x03\x04"
        limit = _standalone._MAX if standalone else _LIMIT
        data = prefix + f.read(limit + 1 - len(prefix))
    if standalone:
        if len(data) > limit:
            raise ValueError("Keep standalone archives within 128 MiB")
        return _standalone.unpack(data, _LIMIT)
    if len(data) > _LIMIT:
        raise ValueError("Keep the bundle and each input within 2 MiB")
    return data, {}


def _read(path):
    return _bytes(path)[0].decode("utf-8")


def _check_name(name):
    if name not in ("README.md", "requirements.txt") and not _FILE.fullmatch(name):
        raise ValueError(
            f"Unsupported file {name!a}. Use flat CSV, Python or Hug files, README.md or requirements.txt"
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


def _bindings(bindings, suffix):
    widgets = {}
    for binding in bindings:
        tag, _, file = binding.partition("=")
        path = Path(file)
        if (
            not re.fullmatch("[a-z][a-z0-9]*-[a-z0-9-]+", tag)
            or tag in widgets
            or path.suffix != suffix
            or path.is_symlink()
            or not path.is_file()
            or path.stat().st_size > _LIMIT
        ):
            raise ValueError(
                f"Choose a distinct tag and trusted {suffix} file up to two MiB"
            )
        widgets[tag] = path.read_bytes()
    return widgets


def _build(args):
    if args.export_flutter:
        from .flutter_project import export

        if (
            args.target != "."
            or not args.output
            or any(
                (
                    args.platform,
                    args.service,
                    args.terminal,
                    args.runtime,
                    args.wheel,
                    args.trusted_action,
                    args.trusted_channel,
                    args.trusted_feed,
                    args.include,
                    args.unsigned,
                    args.capability,
                    args.standalone,
                    args.android_arch,
                    args.build_number != 1,
                )
            )
        ):
            raise ValueError(
                "Use hug build . --export-flutter --output NEW_DIRECTORY with optional --trusted-widget DIST==VERSION"
            )
        return export(args.output, args.trusted_widget)

    if args.service is not None and (
        args.platform != "linux" or args.terminal is not None
    ):
        raise ValueError("Use --service with a Linux Flutter app")
    if args.terminal is not None:
        from .surface.terminal import build

        if args.platform != "linux" or not args.runtime or not args.output:
            raise ValueError(
                "Use --terminal APP_ID with --platform linux, --runtime, --wheel and --output"
            )
        if (
            args.trusted_widget
            or args.trusted_channel
            or args.trusted_action
            or args.trusted_feed
            or args.unsigned
            or args.capability
            or args.standalone
        ):
            raise ValueError(
                "Keep terminal packaging separate from source bundles and renderer grants"
            )
        return build(
            Path(args.target),
            args.terminal,
            args.output,
            args.build_number,
            args.runtime,
            args.wheel,
            args.include,
        )
    if args.platform:
        from .surface.distribution import build

        if (
            args.include
            or args.capability
            or args.standalone
            or (args.service is None and (args.runtime or args.wheel))
        ):
            raise ValueError("Keep source bundle options separate from --platform")
        if args.platform in ("android", "ios") and not (
            Path(args.target).is_dir() and (Path(args.target) / "surface.json").exists()
        ):
            from . import _mobile

            return _mobile.build(args)
        if (
            not Path(args.target).is_dir()
            and Path(args.target.partition(":")[0]).suffix == ".py"
        ):
            command = "web" if args.platform == "web" else "ui"
            raise ValueError(
                f"Run Python with hug {command} {args.target}. For a source bundle use "
                f"hug build {args.target}. This platform builder needs a surface.json directory"
            )
        widgets = _bindings(
            args.trusted_widget, ".js" if args.platform == "web" else ".dart"
        )
        if args.trusted_channel and args.platform not in ("android", "ios"):
            raise ValueError("Use --trusted-channel with android or ios")
        channels = _bindings(
            args.trusted_channel, ".kt" if args.platform == "android" else ".swift"
        )
        return build(
            Path(args.target),
            args.platform,
            args.output,
            args.build_number,
            args.android_arch or "android-arm64",
            trusted_widgets=widgets,
            trusted_actions=args.trusted_action,
            trusted_feeds=args.trusted_feed,
            trusted_android=channels if args.platform == "android" else None,
            trusted_ios=channels if args.platform == "ios" else None,
            unsigned=args.unsigned,
            service=args.service,
            runtime=args.runtime,
            wheels=args.wheel,
        )
    if (
        args.trusted_widget
        or args.trusted_channel
        or args.unsigned
        or args.trusted_action
        or args.trusted_feed
    ):
        raise ValueError(
            "Use --trusted-widget, --trusted-channel, --trusted-action, --trusted-feed or --unsigned with --platform"
        )

    from ._stubs import find_stub, provenance

    if args.runtime and not args.standalone:
        raise ValueError("Use --standalone with --runtime")
    if args.wheel and not args.standalone:
        raise ValueError("Use --standalone with --wheel")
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
    if args.runtime:
        from ._portable import build

        build(output, args.runtime, args.wheel, bundle, data, _launcher)
        print(
            f"Built {output}. Review source.hug, wheels.json and runtime before launch."
        )
        return
    if args.standalone:
        _standalone.build(output, data, args.wheel)
    else:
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


def _launcher(target, executable, *, libraries=()):
    if executable is None:
        python = '"$PWD/runtime/bin/python"'
        hug = '"$HUG_CLIENT"'
        checks = "".join(
            f"test -f {shlex.quote('runtime/' + library)} || "
            "{ echo 'Missing bundled Python library. Restore the complete application folder.' >&2; exit 1; }\n"
            for library in libraries
        )
        setup = (
            checks
            + """unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1
HUG_CLIENT="$PWD/runtime/bin/hug"
cd app"""
        )
    else:
        python = shlex.quote(str(executable))
        hug = shlex.quote(str(executable.with_name("hug")))
        setup = ""
    return f"""#!/bin/sh
set -eu
unset CDPATH
cd -- "$(dirname -- "$0")"
export HUG_PYTHON={python}
{setup}
mode=web
if [ "$#" -gt 0 ]; then
    mode=$1
    shift
fi
case "$mode" in
    web) exec {hug} web --html "$@" {shlex.quote(target)} ;;
    flutter-web) exec {hug} web "$@" {shlex.quote(target)} ;;
    ui|tui|run) exec {hug} "$mode" {shlex.quote(target)} "$@" ;;
    test)
        if [ "${{1-}}" = --interfaces ] ||
           {{ [ "$#" -ge 2 ] && [ "$1" = --example ]; }}; then
            exec {hug} test {shlex.quote(target)} "$@"
        fi
        echo 'Use launch test --example NAME or launch test --interfaces [--plan]' >&2; exit 2 ;;
    *) echo {shlex.quote("Use " + _LAUNCH_USAGE)} >&2; exit 2 ;;
esac
"""


def _install(args):
    raw, wheels = _bytes(args.file, archive=True)
    bundle = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    name = _validate(bundle)
    data = _encode(bundle)
    print(
        "Declared capabilities are unverified. Launching runs Python with your account's access.",
        file=sys.stderr,
    )
    if args.inspect:
        if wheels:
            print(
                json.dumps(
                    {
                        "source": bundle,
                        "wheels_sha256": _standalone.inventory(wheels),
                        "launch": _LAUNCH_USAGE,
                    },
                    indent=2,
                )
            )
        else:
            print(data.decode(), end="")
        return
    if args.installer and not wheels:
        raise ValueError("Use an installed Hug environment for ordinary source bundles")
    if wheels and not args.accept_wheels:
        raise ValueError(
            "Review with --inspect and trust all wheels before using --accept-wheels"
        )
    if not wheels and args.accept_wheels:
        raise ValueError("Only standalone bundles contain wheels")
    destination = args.to or Path(name)
    try:
        destination.mkdir(mode=0o700)
    except FileExistsError as error:
        raise ValueError(
            f"{error.filename!a} already exists. Use --to with a new directory name"
        ) from error
    try:
        executable = (
            _standalone.install(destination, wheels) if wheels else Path(sys.executable)
        )
        for filename, source in bundle["files"].items():
            with (destination / filename).open("xb") as stream:
                stream.write(source.encode())
        launcher = destination / "launch"
        with launcher.open("x") as stream:
            stream.write(_launcher(bundle["target"], executable))
        launcher.chmod(0o700)
    except (OSError, ValueError):
        shutil.rmtree(destination)
        raise
    if wheels:
        print(
            f"Installed in {destination} with {len(wheels)} wheels. No application source run."
        )
    else:
        print(
            f"Installed in {destination}. No dependencies installed or application code run."
        )
    print(
        f"After reviewing and trusting the files, run {shlex.quote(str(launcher.absolute()))}"
    )


def _build_options(commands):
    build = commands.add_parser(
        "build",
        allow_abbrev=False,
        description="Share a Python source bundle. Requires an installed Hug environment on Linux.",
    )
    build.add_argument(
        "target", metavar="TARGET", help="function, file.py or file.py:function"
    )
    build.add_argument(
        "--export-flutter",
        action="store_true",
        help="create an editable component host with the Flutter SDK",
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
    build.add_argument(
        "--standalone",
        action="store_true",
        help="include offline Linux wheels and create a separate installer",
    )
    build.add_argument(
        "--runtime",
        type=Path,
        help="copy a trusted clean python-build-standalone tree into a movable folder with --standalone",
    )
    build.add_argument(
        "--wheel",
        type=Path,
        action="append",
        default=[],
        help="trusted wheels of hug, hug-cli, hug-storage, hug-tui, hug-dev and each dependency, repeat for each",
    )
    build.add_argument(
        "--platform",
        choices=("web", "linux", "windows", "macos", "android", "ios"),
        help="build a surface.json directory or an offline Android Python file",
    )
    build.add_argument(
        "--service",
        metavar="FILE.py:GROUP",
        help="bundle a trusted Python group for Linux, granting local /api/ paths with --trusted-action or --trusted-feed",
    )
    build.add_argument(
        "--terminal",
        metavar="APP_ID",
        help="package app.py with a trusted Linux runtime and wheels, using --include for public JSON or TOML seeds",
    )
    build.add_argument(
        "--trusted-widget",
        action="append",
        default=[],
        metavar="TAG=FILE",
        help="enable reviewed JavaScript or Dart with application privileges",
    )
    build.add_argument(
        "--trusted-action",
        action="append",
        default=[],
        metavar="URL",
        help="connect a native form to its reviewed full HTTPS endpoint, repeat per route",
    )
    build.add_argument(
        "--trusted-feed",
        action="append",
        default=[],
        metavar="URL",
        help="allow repeated public GET samples from this exact native feed endpoint",
    )
    build.add_argument(
        "--trusted-channel",
        action="append",
        default=[],
        metavar="TAG=FILE",
        help="bind reviewed Kotlin or Swift to an explicitly enabled mobile widget",
    )
    build.add_argument(
        "--unsigned",
        action="store_true",
        help="omit the Android development signature for external signing",
    )
    build.add_argument("--build-number", type=int, default=1)
    build.add_argument(
        "--android-arch",
        choices=("android-x64", "android-arm64"),
        help="offline Python defaults to the configured ABI, surface apps to arm64",
    )
    build.set_defaults(action=_build)


def main(*, installer=False):
    parser = argparse.ArgumentParser(prog="hug", allow_abbrev=False)
    commands = parser.add_subparsers(required=True)
    if not installer:
        _build_options(commands)
    install = commands.add_parser(
        "install",
        allow_abbrev=False,
        description="Inspect or unpack a source bundle without running it.",
    )
    install.add_argument("file", metavar="FILE", type=Path)
    options = install.add_mutually_exclusive_group()
    options.add_argument(
        "--inspect",
        action="store_true",
        help="print source and wheel hashes without installing",
    )
    options.add_argument(
        "--to", type=Path, help="new installation directory (default ./NAME)"
    )
    install.add_argument(
        "--accept-wheels",
        action="store_true",
        help="install all reviewed wheels in a private environment",
    )
    install.set_defaults(action=_install, installer=installer)
    args = parser.parse_args()
    if getattr(args, "inspect", False) and args.accept_wheels:
        parser.error("Inspect before accepting wheels")
    if sys.platform != "linux" and not getattr(args, "platform", None):
        parser.error("Source bundles currently require Linux")
    try:
        args.action(args)
    except FileExistsError as error:
        parser.error(f"{error.filename!a} already exists. Choose a new path")
    except (
        ValueError,
        TypeError,
        OSError,
        SyntaxError,
        RecursionError,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
        NotImplementedError,
    ) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
