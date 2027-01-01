"""Offline wheel, ownership, interoperability and Linux PTY acceptance."""

import argparse
import csv
import email
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from build_runtimes import MODULES, ROOT, VERSION, stage
from runtime_pty import exercise, interact

BUDGET = {
    "core": 50000,
    "tui": 500000,
    "http": 12000,
    "mcp": 12000,
}


def audit(folder, root):
    owned = set()
    wheels = {}
    for name in MODULES:
        module = f"hug_{name}"
        (wheel,) = folder.glob(f"{module}-*.whl")
        wheels[name] = wheel
        assert wheel.stat().st_size < BUDGET[name], wheel
        with zipfile.ZipFile(wheel) as archive:
            (record,) = (
                path
                for path in archive.namelist()
                if path.endswith(".dist-info/RECORD")
            )
            files = {
                row[0] for row in csv.reader(archive.read(record).decode().splitlines())
            }
            assert files == set(archive.namelist()) and not files & owned
            owned.update(files)
            assert wheel.name.endswith("py3-none-any.whl")
            info = record.removesuffix("RECORD")
            metadata = email.message_from_bytes(archive.read(info + "METADATA"))
            assert metadata["Version"] == VERSION
            deps = metadata.get_all("Requires-Dist", [])
            assert [d for d in deps if ";" not in d] == (
                [] if name == "core" else [f"hug-core=={VERSION}"]
            )
            assert (
                archive.read(info + "licenses/LICENSE")
                == (ROOT / "LICENSE").read_bytes()
            )
            source = stage(name, root / "expected") / module
            expected = {
                f"{module}/{p.relative_to(source)}": p.read_bytes()
                for p in source.rglob("*")
                if p.is_file()
            }
            assert {
                path: archive.read(path) for path in files if not path.startswith(info)
            } == expected
    return wheels


def check(args, root):
    folder = args.folder.resolve()
    wheels = audit(folder, root)
    cases = root / "cases.py"
    shutil.copyfile(ROOT / "tools/runtime_cases.py", cases)

    def run(*cmd, fail=False):
        result = subprocess.run(
            cmd,
            check=False,
            cwd=root,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=90,
        )
        if bool(result.returncode) != fail:
            raise AssertionError((cmd, result.stdout[-800:], result.stderr[-1500:]))
        return result.stdout

    def env(name):
        path = root / name
        run(args.python, "-m", "venv", "--without-pip", path)
        return path / "bin/python"

    def pip(*cmd, fail=False):
        return run(
            sys.executable,
            "-m",
            "pip",
            "--isolated",
            "--python",
            python,
            *cmd,
            fail=fail,
        )

    def install(*packages, fail=False):
        pip("install", "--no-index", "--find-links", folder, *packages, fail=fail)
        if not fail:
            pip("check")

    def remove(*packages):
        pip("uninstall", "-y", *packages)
        pip("check")

    def case(*names):
        run(python, "-I", cases, *names)

    # Make a neighboring build in scratch, without changing version-controlled files.
    python = env("changes")
    prior = []
    editable = root / "editable"
    editable.mkdir()
    for name in ("core", "http"):
        project = stage(name, root / "prior")
        for path in (project / "pyproject.toml", project / f"hug_{name}/__init__.py"):
            path.write_text(path.read_text().replace(VERSION, "3.0.0a1"))
        run(sys.executable, "-m", "build", "--no-isolation", "--wheel", project)
        prior.extend((project / "dist").glob("*.whl"))
        current = stage(name, root / "live")
        run(
            sys.executable,
            "-c",
            "import os,sys; from hatchling.build import build_editable; os.chdir(sys.argv[1]); build_editable(sys.argv[2])",
            current,
            editable,
        )
    install(*prior)
    case("http")
    install(wheels["core"], wheels["http"])
    case("http")
    install(*prior)
    case("http")
    remove("hug-http", "hug-core")
    install(*editable.glob("*.whl"))
    case("http")
    run(
        python, "-I", "-c", "import hug_http; assert '/live/http/' in hug_http.__file__"
    )
    remove("hug-http", "hug-core")

    for name in MODULES:
        python = env(name)
        install(wheels[name])
        assert len(
            json.loads(pip("list", "--format=json", "--disable-pip-version-check"))
        ) == (1 if name == "core" else 2)
        if name == "core":
            run(
                python,
                "-I",
                "-c",
                "import hug_core; hug_core.require('wrong')",
                fail=True,
            )
            install(wheels["http"], "hug-core==0", fail=True)
        else:
            case(name)
        if name == "tui":
            exercise(python, root)
        print("isolated", name, flush=True)
    python = env("both")
    project = root / "app-display"
    shutil.copytree(ROOT / "packaging/runtimes/display", project)
    run(sys.executable, "-m", "build", "--no-isolation", "--wheel", project)
    install(*(project / "dist").glob("*.whl"))
    interact([python.with_name("display")], root, b"Empty", b"\n", b"Added 1")
    workflow = """from hug_tui import form
def count(value: int = 3) -> int:
    return value * 2
raise SystemExit(form(count))
"""
    interact(
        [python, "-I", "-c", workflow], root, b"Submit", b"\n\x151234\n\t\n", b"2468"
    )
    remove("display")
    case("tui")
    install(wheels["tui"], wheels["mcp"], wheels["http"])
    if args.full:
        full = args.full.resolve()
        pip("install", "--no-index", "--find-links", full, *full.glob("*.whl"))
        case("mixed")
        case("mixed", "reverse")
        remove("hug-dev", "hug-cli", "hug")
        case("tui")
    if args.fast:
        install(*args.fast.resolve().glob("orjson-*.whl"))
        case("http", "fast")
        case("mcp", "fast")
    print("mixed and launchers passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--full", type=Path)
    parser.add_argument("--fast", type=Path)
    parser.add_argument("--python", default=sys.executable)
    with tempfile.TemporaryDirectory() as tmp:
        check(parser.parse_args(), Path(tmp))
