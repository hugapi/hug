"""Review explicit local grants and package a private Python route group."""

import io
import json
import re
import shutil
import tokenize
from pathlib import Path

from .._bundle import _read
from .._portable import _app_runtime
from .._standalone import _check


def review(target, runtime, wheels, actions, feeds, trusted_actions, trusted_feeds):
    filename, sep, group = target.rpartition(":")
    if (
        not sep
        or not filename.endswith(".py")
        or not re.fullmatch("[A-Za-z][A-Za-z_0-9]*", group)
    ):
        raise ValueError("Select a service as FILE.py:GROUP")
    if not runtime or not wheels:
        raise ValueError("Supply a trusted --runtime and --wheel for the local service")
    if not actions and not feeds:
        raise ValueError(
            "Select a connected form, register or feed before bundling a service"
        )
    for paths, granted, flag in (
        (actions, trusted_actions, "--trusted-action"),
        (feeds, trusted_feeds, "--trusted-feed"),
    ):
        if sorted(paths) != sorted(granted or ()):
            raise ValueError(f"Grant each local {flag} /api/path exactly once")
    _check(p.name for p in wheels)
    source = _read(Path(filename))
    encoding, _ = tokenize.detect_encoding(io.BytesIO(source.encode()).readline)
    if encoding not in ("utf-8", "utf-8-sig"):
        raise ValueError("Use UTF-8 source for the local service")
    compile(source, "app.py", "exec")
    grants = {"group": group, "POST": sorted(actions), "GET": sorted(feeds)}
    return source, grants


def package(artifact, runtime, wheels, service):
    source, grants = service
    folder = artifact / "hug-service"
    folder.mkdir()
    hashes, libraries = _app_runtime(folder, runtime, wheels, source)
    (folder / "routes.json").write_text(json.dumps(grants, sort_keys=True) + "\n")
    shutil.copyfile(Path(__file__).with_name("worker.py"), folder / "worker.py")
    return {
        "service": {
            **grants,
            "runtime": "python",
            "wheels": hashes,
            "libraries": libraries,
        }
    }
