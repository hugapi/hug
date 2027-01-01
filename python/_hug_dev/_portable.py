"""Sender-side assembly of a movable Linux application from trusted local inputs."""

import ast
import base64
import csv
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ._standalone import _check


def _copy_runtime(source, destination):
    if platform.machine() != "x86_64" or not (source / "bin/python").is_file():
        raise ValueError(
            "Choose a Linux x86-64 runtime directory containing bin/python"
        )
    if destination.resolve().is_relative_to(source):
        raise ValueError("Build outside the runtime directory")
    for path in source.rglob("*"):
        if path.is_symlink() and (
            path.readlink().is_absolute() or not path.resolve().is_relative_to(source)
        ):
            raise ValueError(f"Runtime link leaves the tree or is absolute: {path}")
        if path.name == "site-packages" and path.is_dir():
            for entry in path.iterdir():
                if entry.name not in ("pip", "README.txt") and not (
                    entry.name.startswith("pip-") and entry.name.endswith(".dist-info")
                ):
                    raise ValueError("Use a clean runtime with only bundled pip")
    shutil.copytree(
        source, destination, symlinks=True, ignore=shutil.ignore_patterns("__pycache__")
    )


def _relocate_scripts(runtime):
    """Replace pip's absolute Python shebangs, including its long-path shell form."""
    python = os.fsencode(runtime / "bin/python")
    quoted = b'"' + python + b'"' if b" " in python else python
    headers = (
        b"#!" + python + b"\n",
        b"#!/bin/sh\n'''exec' " + quoted + b' "$0" "$@"\n' + b"' '''\n",
    )
    relative = b"""#!/bin/sh
'''exec' "$(dirname -- "$0")/python" "$0" "$@"
' '''
"""
    # Match only installed scripts in bin. Never use an unchecked RECORD path
    # as a write destination, or change the contents of the original wheels.
    # Some Linux runtimes install platform wheels separately from pure Python.
    records = (
        record
        for library in ("lib", "lib64")
        for record in (runtime / library).glob(
            "python*/site-packages/*.dist-info/RECORD"
        )
    )
    for record in records:
        with record.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        changed = False
        for row in rows:
            if not row or Path(row[0]).parent != Path("../../../bin"):
                continue
            script = runtime / "bin" / Path(row[0]).name
            if script.is_symlink() or not script.is_file():
                continue
            with script.open("rb") as stream:
                prefix = stream.read(len(headers[1]))
                header = next((h for h in headers if prefix.startswith(h)), None)
                if not header:
                    continue
                data = relative + prefix[len(header) :] + stream.read()
            script.write_bytes(data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            row[1:] = ["sha256=" + digest.rstrip(b"=").decode(), str(len(data))]
            changed = True
        if changed:
            with record.open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerows(rows)


def _runtime_libraries(runtime):
    """Reject sender Python paths before pip and retain relative library locations."""
    probe = """
import json, sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
libraries = set()
for line in Path("/proc/self/maps").read_text().splitlines():
    parts = line.split(maxsplit=5)
    if len(parts) == 6 and Path(parts[5]).match("libpython*.so*"):
        libraries.add(parts[5])
for name in (sys.executable, sys.base_prefix, *sys.path, *libraries):
    if not Path(name).resolve().is_relative_to(root):
        sys.exit(1)
print(json.dumps(sorted(str(Path(name).relative_to(root)) for name in libraries)))
"""
    try:
        result = subprocess.run(
            [runtime / "bin/python", "-ISB", "-c", probe, runtime],
            check=True,
            capture_output=True,
            env={"PATH": os.defpath},
            timeout=15,
        )
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError) as error:
        raise ValueError(
            "Could not verify a self-contained Python runtime. Check the bundled "
            "interpreter, standard library and shared libpython, and Linux /proc access."
        ) from error


def _install(runtime, wheels):
    python = runtime / "bin/python"
    libraries = _runtime_libraries(runtime)
    with tempfile.TemporaryDirectory(dir=runtime.parent) as directory:
        staging = Path(directory)
        hashes = {}
        for path in wheels:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Expected a regular wheel at {path}")
            copy = staging / path.name
            shutil.copyfile(path, copy)
            with copy.open("rb") as stream:
                hashes[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
        # Resolve by project name in a closed wheelhouse. No direct_url.json
        # pointing back to the sender, and no dependency URLs followed.
        projects = [name.split("-")[0] for name in hashes]
        pip = [
            python,
            "-IB",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--no-cache-dir",
        ]
        for args in (
            [
                "install",
                "--prefix",
                runtime,
                "--no-index",
                "--find-links=.",
                "--no-deps",
                "--no-compile",
                "--only-binary=:all:",
                *projects,
            ],
            ["check"],
        ):
            try:
                subprocess.run(
                    [*pip, *args],
                    cwd=staging,
                    check=True,
                    env={
                        "PATH": os.defpath,
                        "PIP_CONFIG_FILE": os.devnull,
                        "TMPDIR": directory,
                    },
                )
            except subprocess.CalledProcessError as error:
                raise ValueError(
                    "Offline build failed. Check bundled pip, wheel compatibility "
                    "and supply --wheel for each dependency."
                ) from error
    if not (runtime / "bin/hug").is_file():
        raise ValueError("Hug wheel did not provide a launcher")
    _relocate_scripts(runtime)
    return hashes, libraries


def _review_imports(runtime, bundle):
    """Check direct entry-point imports without loading application or wheel code."""
    entry = bundle["target"].partition(":")[0]
    files = bundle["files"]
    lines = {}
    for node in ast.parse(files[entry], filename=entry).body:
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module]
        else:
            continue
        for name in names:
            root = name.partition(".")[0]
            if root + ".py" not in files:
                lines.setdefault(root, node.lineno)
    if not lines:
        return

    # Use the target's stdlib and extension suffixes. -S skips .pth hooks.
    # Only look up roots: resolving dotted names could execute a parent package.
    sites = [
        path
        for library in ("lib", "lib64")
        for path in (runtime / library).glob("python*/site-packages")
    ]
    probe = """
import json, sys
from importlib.machinery import PathFinder
for name in json.load(sys.stdin):
    if name in sys.stdlib_module_names:
        continue
    if PathFinder.find_spec(name, sys.argv[1:]) is None:
        print(ascii(name))
"""
    result = subprocess.run(
        [runtime / "bin/python", "-ISB", "-c", probe, *sites],
        input=json.dumps(list(lines)).encode(),
        capture_output=True,
        env={"PATH": os.defpath},
        check=False,
    )
    if result.returncode:
        return "Could not check direct imports. Review the entry point and test a disposable copy.\n"
    missing = set(result.stdout.splitlines())
    if missing:
        locations = "".join(
            f"  {entry}:{line}  {name!a}\n"
            for name, line in lines.items()
            if ascii(name).encode() in missing
        )
        return (
            "Direct import names not found at build time (IMPORTS.txt):\n"
            + locations
            + "Ask the sender to rebuild with --include for a sibling Python file "
            "or --wheel for a trusted distribution providing the import. "
            "Distribution names can differ from import names.\n"
        )


def _app_runtime(folder, runtime, wheels, source):
    """Stage one reviewed app.py beside a self-contained Linux interpreter."""
    interpreter = folder.resolve() / "runtime"
    _copy_runtime(Path(runtime).resolve(), interpreter)
    hashes, libraries = _install(interpreter, wheels)
    missing = _review_imports(
        interpreter, {"target": "app.py", "files": {"app.py": source}}
    )
    if missing:
        raise ValueError(
            "Check direct imports and trusted wheels before packaging app.py: "
            + missing[:500]
        )
    (folder / "app.py").write_bytes(source.encode())
    return hashes, libraries


def build(output, source, wheels, bundle, data, launcher):
    _check(path.name for path in wheels)
    output.mkdir(mode=0o700)
    try:
        runtime = output.resolve() / "runtime"
        _copy_runtime(source.resolve(), runtime)
        hashes, libraries = _install(runtime, wheels)
        if review := _review_imports(runtime, bundle):
            (output / "IMPORTS.txt").write_text(review, encoding="utf-8")
            if len(review) > 2048:
                print(
                    review[:2048] + "... See IMPORTS.txt for all names and guidance.",
                    file=sys.stderr,
                )
            else:
                print(review, file=sys.stderr, end="")
        (output / "source.hug").write_bytes(data)
        (output / "wheels.json").write_text(json.dumps(hashes, indent=2) + "\n")
        app = output / "app"
        app.mkdir()
        for name, contents in bundle["files"].items():
            (app / name).write_bytes(contents.encode())
        script = output / "launch"
        script.write_text(launcher(bundle["target"], None, libraries=libraries))
        script.chmod(0o700)
        print(
            "Checked wheel dependencies. Application imports were not run. "
            "Test a disposable copy before sharing."
        )
    except BaseException:
        shutil.rmtree(output)
        raise
