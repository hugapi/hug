"""Static selection for a single offline Python application."""

import ast
import contextlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

from . import _app_session, _native
from ._bundle import _bytes, _resolve


def select(target):
    if not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("Use a Linux build host for offline Python apps")
    directory = Path(target)
    if directory.is_dir():
        if directory.is_symlink():
            raise ValueError("Choose a directory without a symbolic link")
        inventory = json.loads(_native.project_sources(directory.resolve(), [], None))
        files = list(inventory["modules"])
        if len(files) != 1:
            raise ValueError(
                "Choose one entry file with hug build DIR/app.py --platform android"
            )
        target = str((directory / files[0]).absolute())
    path, function = _resolve(target)
    if path.is_symlink() or Path(os.path.abspath(path)) != path.resolve():
        raise ValueError("Choose a Python file without symbolic links")
    if any(
        p.exists()
        for p in (
            path.parent / "hug.layout.toml",
            path.with_suffix(".pyi"),
            path.with_suffix(".hug.toml"),
        )
    ):
        raise ValueError(
            "Use a self-contained Python file without adjacent stubs or saved layouts"
        )
    source = _bytes(path)[0]
    tree = ast.parse(source, filename=path.name)
    available = (sys.stdlib_module_names | {"hug"}) - {
        "tkinter",
        "idlelib",
        "turtle",
        "test",
        "winreg",
        "msvcrt",
        "winsound",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            modules = [node.module] if not node.level else [None]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            if not module or module.split(".")[0] not in available:
                raise ValueError(
                    f"Line {node.lineno}: offline builds need a self-contained file. Remove relative, unavailable or third-party imports"
                )
    # Review exactly the bytes to be packaged. No project code or neighboring
    # examples, configuration, dependencies or data enter the build directory.
    with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp):
        Path(path.name).write_bytes(source)
        _, names, _, presentation = _app_session.select(path.name, surface="ui")
        plan = presentation.get("surface_plan")
        if not names or not plan or plan.mode != "inferred" or plan.composed:
            raise ValueError("Choose ordinary public functions for an offline app")
        if function:
            plan.narrow([function])
            names = [function]
        if presentation.get("paged_readers"):
            raise ValueError("Choose self-contained functions without paged readers")
        return path.stem, source, names


def _sources(folder, *, besides=None):
    return {
        path.relative_to(folder): path.read_bytes()
        for path in folder.rglob("*.py")
        if path != besides
    }


def build(args):
    if any(
        (
            args.trusted_widget,
            args.trusted_channel,
            args.trusted_action,
            args.trusted_feed,
            args.unsigned,
        )
    ):
        raise ValueError(
            "Use renderer grants and --unsigned only with a surface.json directory"
        )
    if args.build_number < 1 or args.build_number > 2100000000:
        raise ValueError("Choose an Android build number from 1 to 2100000000")
    name, source, names = select(args.target)
    if args.platform == "ios":
        raise ValueError(
            "Offline iOS needs macOS, Xcode and an embedded Python runner. Only resource staging is available. See flutter/mobile/ios/README.md"
        )
    root = Path(os.environ.get("HUG_MOBILE_SDK", ""))
    builder = root / "flutter/mobile/build_offline.py"
    if (
        not root.is_absolute()
        or not builder.is_file()
        or not (root / "flutter/runtime.py").is_file()
    ):
        raise ValueError(
            "Set HUG_MOBILE_SDK to an absolute, trusted matching Hug checkout. See Offline Android app in hug docs --manual"
        )
    output = args.output or Path(f"{name}-android")
    if output.exists() or output.is_symlink():
        raise FileExistsError(17, "Choose a new output directory", str(output))
    try:
        # The native toolchain and Rust checkout are trusted build inputs.
        # Match the selector, runtime and framework Python to the wheel.
        import _hug_storage
        import _hug_tui

        import _hug_cli
        import hug

        pairs = (
            (root / "packages/core/hug", Path(hug.__file__).parent),
            *(
                (root / f"packages/{name}/_hug_{name}", Path(part.__file__).parent)
                for name, part in (
                    ("cli", _hug_cli),
                    ("storage", _hug_storage),
                    ("tui", _hug_tui),
                )
            ),
            (root / "python/_hug_dev", Path(__file__).parent),
        )
        bridge = Path(_app_session.__file__)
        if (root / "flutter/runtime.py").read_bytes() != bridge.read_bytes() or any(
            _sources(trusted) != _sources(installed, besides=bridge)
            for trusted, installed in pairs
        ):
            raise ValueError(
                "HUG_MOBILE_SDK Python sources differ from the wheel. Reinstall from the trusted checkout"
            )
        application = runpy.run_path(str(builder)).get("application")
        if not application:
            raise ValueError("Update HUG_MOBILE_SDK to the matching Hug checkout")
        application(
            name, source, names, output.absolute(), args.android_arch, args.build_number
        )
    except subprocess.CalledProcessError as error:
        raise ValueError(
            f"{error.cmd[0]} failed. Check the build log and the Offline Android app guide in hug docs --manual"
        ) from None
