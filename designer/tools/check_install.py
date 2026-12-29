"""Check trusted local hug and hug studio wheels, an offline upgrade and removal."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

from packaging.tags import sys_tags
from packaging.utils import parse_wheel_filename

DESIGNER = Path(__file__).resolve().parents[1]
ROOT = DESIGNER.parent
sys.path[:0] = [str(ROOT / "tools"), str(DESIGNER / "tests")]
from check_wheel import (
    clean_environment,
    verify_native_platform,
    verify_payload,
    verify_record,
    verify_source_paths,
)
from test_runtime import EDIT, NAME, SUFFIX, api, server


def build(destination):
    """Build from a complete checkout. Neither package fetches the other."""
    if any(destination.glob("*.whl")):
        raise ValueError("Choose an empty wheel directory.")
    for source in (ROOT, DESIGNER):
        env = os.environ.copy()
        if "CARGO_TARGET_DIR" in env:
            target = Path(env["CARGO_TARGET_DIR"]).resolve() / source.name
            env["CARGO_TARGET_DIR"] = str(target)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "wheel",
                "--no-index",
                "--no-deps",
                "--no-build-isolation",
                "--no-cache-dir",
                "--wheel-dir",
                destination,
                source,
            ],
            env=env,
            check=True,
        )


def wheel_files(archive):
    """Allow auditwheel's explicit parent directories, never extra payload."""
    members = set(archive.namelist())
    if len(members) != len(archive.namelist()):
        raise ValueError("Duplicate wheel members.")
    directories = [item for item in archive.infolist() if item.is_dir()]
    members.difference_update(item.filename for item in directories)
    for item in directories:
        if item.file_size or not any(
            name.startswith(item.filename) for name in members
        ):
            raise ValueError("Unexpected wheel directory.")
    return members


def verify_editor(wheel):
    name, version, _, tags = parse_wheel_filename(wheel.name)
    project = tomllib.loads((DESIGNER / "pyproject.toml").read_text("utf-8"))["project"]
    if name != "hug-studio" or project["version"] != str(version) or len(tags) != 1:
        raise ValueError("Expected the current hug studio wheel for one platform.")
    (tag,) = tags
    info = f"hug_studio-{version}.dist-info"
    record = f"{info}/RECORD"
    script = f"hug_studio-{version}.data/scripts/hug-studio{SUFFIX}"
    sources = {
        "hug_studio/surface.html": DESIGNER / "hug_studio/surface.html",
        "hug_studio/icon.png": DESIGNER / "hug_studio/icon.png",
        "hug_studio/logo.png": DESIGNER / "hug_studio/logo.png",
        "hug_studio/__init__.py": DESIGNER / "hug_studio/__init__.py",
        "hug_studio/__main__.py": DESIGNER / "hug_studio/__main__.py",
        **{
            f"hug_studio/{part}.py": DESIGNER / f"hug_studio/{part}.py"
            for part in (
                "surface",
                "surface_history",
                "desktop",
                "panels",
                "canvas",
                "overview",
                "overview_settings",
                "project_tree",
                "new_page",
                "success_choices",
                "sample_output",
                "example_edit",
                "library",
                "layer_clipboard",
                "home",
                "native_checks",
                "keyboard_help",
                "workspace",
                "comparison",
                "presentation_repair",
                "layer_settings",
                "repair",
                "chooser",
                "section_edit",
                "section_extract",
                "sections",
                "page_actions",
                "site",
                "publication",
                "options",
                "insert",
                "new_function",
                "recovery",
                "session",
            )
        },
        f"{info}/licenses/LICENSE": DESIGNER / "LICENSE",
        f"{info}/licenses/THIRD_PARTY_NOTICES.txt": DESIGNER
        / "THIRD_PARTY_NOTICES.txt",
    }
    expected = set(sources) | {script, record, f"{info}/METADATA", f"{info}/WHEEL"}
    with zipfile.ZipFile(wheel) as archive:
        if wheel_files(archive) - {f"{info}/top_level.txt"} != expected:
            raise ValueError("Unexpected files or missing editor payload.")
        verify_record(archive, record, sources)
        metadata = BytesHeaderParser().parsebytes(archive.read(f"{info}/METADATA"))
        details = BytesHeaderParser().parsebytes(archive.read(f"{info}/WHEEL"))
        if (
            metadata["Name"] != name
            or metadata.get_all("Summary") != [project["description"]]
            or metadata["Version"] != str(version)
            or metadata.get_all("License-File") != project["license-files"]
            or metadata["License-Expression"] != project["license"]
            or metadata["Requires-Python"] != project["requires-python"]
            or tag.interpreter != "py3"
            or tag.abi != "none"
            or tag not in sys_tags()
            or metadata.get_all("Provides-Extra") != ["native"]
            or metadata.get_all("Requires-Dist")
            != project["dependencies"]
            + ['PySide6-Essentials<7,>=6.8; extra == "native"']
            or details.get_all("Tag") != [str(tag)]
            or details["Root-Is-Purelib"] != "false"
            or tag.platform == "any"
        ):
            raise ValueError("Editor metadata, platform or dependencies disagree.")
        binary = archive.read(script)
        verify_source_paths(binary, ROOT)
        verify_native_platform(archive, tag.platform, script)
    return version


def environment(directory, interpreter, *, capture_output=False):
    # Keep the installed commands and test projects in paths containing spaces.
    subprocess.run(
        [interpreter, "-I", "-m", "venv", "--without-pip", directory],
        check=True,
        capture_output=capture_output,
        timeout=60,
    )
    scripts = directory / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / f"python{SUFFIX}"
    env = clean_environment(directory, scripts)

    def pip(*args):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "--no-cache-dir",
                "--python",
                python,
                *args,
            ],
            cwd=directory,
            env=env,
            check=True,
            capture_output=capture_output,
            timeout=90,
        )

    return python, env, pip


def runtime_suites(tests):
    """Keep baseline checks first, then discover backend suites without Playwright."""
    first = ["test_runtime.py", "test_layout_runtime.py"]
    for name in first:
        yield tests / name
    for path in sorted(tests.glob("test_*_runtime.py")):
        if path.name not in first and path.name != "test_signature_runtime.py":
            yield path


def check(wheels, previous, interpreters):
    (hug,) = wheels.glob("hug-*.whl")
    (editor,) = wheels.glob("hug_studio-*.whl")
    verify_payload(hug)
    version = verify_editor(editor)
    if previous:
        name, old, _, _ = parse_wheel_filename(previous.name)
        if name != "hug-studio" or old >= version:
            raise ValueError("Expected an older hug studio wheel.")
        with zipfile.ZipFile(previous) as archive:
            verify_record(archive, f"hug_studio-{old}.dist-info/RECORD", {})
    for file in (hug, editor, previous):
        if file:
            print(
                f"{file.name} sha256={hashlib.sha256(file.read_bytes()).hexdigest()}",
                flush=True,
            )

    for interpreter in interpreters:
        subprocess.run([interpreter, "-I", "--version"], check=True, timeout=10)
        install_pair(hug, editor, previous, interpreter)


def install_pair(hug, editor, previous, interpreter):
    with tempfile.TemporaryDirectory(prefix="gui install ") as folder:
        # Expand Windows short directory aliases before creating either venv.
        root = Path(folder).resolve(strict=True)
        only, _, install_only = environment(root / "hug only", interpreter)
        both, env, pip = environment(root / "with editor", interpreter)
        install = ["install", "--no-index", "--only-binary=:all:"]
        install_only(*install, hug)
        install_only("check")
        pip(*install, hug, previous or editor)
        pip("check")
        cli = both.parent / f"hug{SUFFIX}"
        project = root / "shipping project"
        project.mkdir()
        source = (ROOT / "examples/shipping/file.py").read_bytes()
        (project / "file.py").write_bytes(source)
        settings = project / "file.hug.toml"
        native = subprocess.run(
            [cli, "design", NAME],
            check=False,
            cwd=project,
            env=dict(env, HUG_PYTHON=str(both), QT_QPA_PLATFORM="offscreen"),
            capture_output=True,
            timeout=15,
        )
        if (
            not native.returncode
            or b"hug-studio[native]" not in native.stderr
            or native.stdout
        ):
            raise RuntimeError(
                "Native launch without Qt must give install help and stop."
            )
        command = [cli, "design", NAME, "--no-open"]
        with server(project, *command, python=both) as url:
            state = api(url, "open", target=0)
            draft = {"revision": state["revision"], "target": 0, "overrides": EDIT}
            review = api(url, "review", **draft)
            api(url, "save", digest=review["digest"], **draft)
        saved = settings.read_bytes()
        print(
            "Checking version upgrade."
            if previous
            else "Checking same-version reinstall.",
            flush=True,
        )
        pip(*install, "--upgrade", "--force-reinstall", "--no-deps", editor)
        pip("check")
        with server(project, *command, python=both) as url:
            if api(url, "open", target=0)["overrides"] != EDIT:
                raise RuntimeError("The new editor lost the shipping design.")
        for suite in runtime_suites(DESIGNER / "tests"):
            subprocess.run(
                [both, "-IB", suite, "-v"],
                cwd=root,
                env=dict(env, GUIBUILDER_HUG_ONLY_PYTHON=str(only)),
                check=True,
                timeout=180,
            )
        pip("uninstall", "-y", "hug-studio")
        pip("check")
        if (both.parent / f"hug-studio{SUFFIX}").exists():
            raise RuntimeError("Uninstall left the native editor installed.")
        subprocess.run(
            [
                both,
                "-I",
                "-c",
                "import importlib.util; raise SystemExit(importlib.util.find_spec('hug_studio') is not None)",
            ],
            env=env,
            cwd=root,
            check=True,
            timeout=10,
        )
        output = subprocess.check_output(
            [cli, "inspect", NAME, "--presentation", "--json"],
            cwd=project,
            env=env,
            timeout=10,
        )
        if (
            json.loads(output)["presentation"]["button"]["value"] != EDIT["button"]
            or (project / "file.py").read_bytes() != source
            or settings.read_bytes() != saved
        ):
            raise RuntimeError("The project changed during upgrade or removal.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheels", type=Path)
    parser.add_argument(
        "--build", action="store_true", help="Build both wheels in an empty directory."
    )
    parser.add_argument(
        "--previous",
        type=Path,
        help="Trusted older editor wheel compatible with the same hug.",
    )
    parser.add_argument(
        "--python",
        action="append",
        dest="interpreters",
        help="Trusted Python for the offline environments. Repeat to test the same wheel pair.",
    )
    args = parser.parse_args()
    try:
        directory = args.wheels.resolve()
        if args.build:
            build(directory)
        check(
            directory,
            args.previous.resolve(strict=True) if args.previous else None,
            args.interpreters or [sys.executable],
        )
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        parser.error(str(error))
