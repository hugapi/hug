"""Stage only the tracked hug studio source and its local Rust dependencies."""

import argparse
import gzip
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from email.parser import BytesHeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRATES = ("hug-author", "hug-core", "hug-render", "hug-source")
FILES = {
    "Cargo.toml",
    "LICENSE",
    "pyproject.toml",
    "tools/check_wheel.py",
    "examples/board/board.py",
    "designer/flutter/fixtures/activities.py",
    "designer/Cargo.toml",
    "designer/Cargo.lock",
    "designer/setup.py",
    "designer/LICENSE",
    "designer/THIRD_PARTY_NOTICES.txt",
    "designer/pyproject.toml",
    "designer/hug_studio/icon.png",
    "designer/hug_studio/logo.png",
    "designer/hug_studio/__init__.py",
    "designer/hug_studio/__main__.py",
    "designer/hug_studio/desktop.py",
    "designer/hug_studio/panels.py",

    "designer/hug_studio/surface.py",
    "designer/hug_studio/surface_history.py",
    "designer/hug_studio/surface.html",
    "designer/hug_studio/session.py",
    "designer/hug_studio/canvas.py",
    "designer/hug_studio/overview.py",
    "designer/hug_studio/overview_settings.py",
    "designer/hug_studio/project_tree.py",
    "designer/hug_studio/new_page.py",
    "designer/hug_studio/success_choices.py",
    "designer/hug_studio/sample_output.py",
    "designer/hug_studio/example_edit.py",
    "designer/hug_studio/library.py",
    "designer/hug_studio/layer_clipboard.py",
    "designer/hug_studio/home.py",
    "designer/hug_studio/native_checks.py",
    "designer/hug_studio/keyboard_help.py",
    "designer/hug_studio/workspace.py",
    "designer/hug_studio/comparison.py",
    "designer/hug_studio/presentation_repair.py",
    "designer/hug_studio/layer_settings.py",
    "designer/hug_studio/repair.py",
    "designer/hug_studio/chooser.py",
    "designer/hug_studio/section_edit.py",
    "designer/hug_studio/section_extract.py",
    "designer/hug_studio/sections.py",
    "designer/hug_studio/page_actions.py",
    "designer/hug_studio/site.py",
    "designer/hug_studio/publication.py",
    "designer/hug_studio/options.py",
    "designer/hug_studio/insert.py",
    "designer/hug_studio/new_function.py",
    "designer/hug_studio/recovery.py",
    *(f"crates/{crate}/Cargo.toml" for crate in CRATES),
}
TREES = {
    "designer/src": (".rs",),
    "designer/static": (".html", ".js", ".css"),
    **{f"crates/{crate}/src": (".rs", ".css", ".js") for crate in CRATES},
}


def git(*args, stdin=None):
    return subprocess.check_output(["git", *args], cwd=ROOT, input=stdin)


def stage_workspace(paths):
    """Keep all local crates under one workspace for stable Cargo package IDs."""
    root = paths["Cargo.toml"]
    editor = paths["designer/Cargo.toml"]
    members = b'members = ["crates/*"]'
    profile = b'[profile.release]\nstrip = "debuginfo"'
    nested = b"[workspace]\n\n"
    release = b"[profile.release]\nstrip = true"
    if (
        root.count(members) != 1
        or root.count(profile) != 1
        or not editor.startswith(nested)
        or editor.count(release) != 1
    ):
        raise ValueError("Review the editor workspace and release profile.")
    paths["Cargo.toml"] = root.replace(
        members, b'members = ["crates/*", "designer"]\ndefault-members = ["designer"]'
    ).replace(profile, release)
    paths["designer/Cargo.toml"] = editor.removeprefix(nested).replace(release, b"")
    paths["Cargo.lock"] = paths.pop("designer/Cargo.lock")
    # These crates ship as libraries. Their own test-only edges are absent
    # from the editor lock. Never drop a subsequent production section.
    for crate in CRATES:
        name = f"crates/{crate}/Cargo.toml"
        original = paths[name]
        library = original.partition(b"[dev-dependencies]")[0]
        expected = tomllib.loads(original.decode())
        expected.pop("dev-dependencies", None)
        if tomllib.loads(library.decode()) != expected:
            raise ValueError(f"Review test dependencies in {name}.")
        paths[name] = library


def committed_files(commit):
    """Read blobs without checkout filters, line-ending or export attributes."""
    tree = git("ls-tree", "-rz", "--full-tree", commit, "--", *sorted(FILES), *TREES)
    if tree and not tree.endswith(b"\0"):
        raise ValueError("Incomplete Git tree.")
    objects = {}
    for entry in tree.split(b"\0")[:-1]:
        header, raw_name = entry.split(b"\t", 1)
        mode, kind, oid = header.split()
        name = raw_name.decode("ascii")
        if (
            mode not in (b"100644", b"100755")
            or kind != b"blob"
            or name in objects
            or not all(c.isalnum() or c in "./_-" for c in name)
            or any(part in ("", ".", "..") for part in name.split("/"))
        ):
            raise ValueError("Unexpected source member.")
        if name not in FILES and not any(
            name.startswith(base + "/") and name.endswith(suffixes)
            for base, suffixes in TREES.items()
        ):
            raise ValueError(f"Review new source input {name}.")
        objects[name] = oid
    if missing := FILES - objects.keys():
        raise ValueError(f"Missing required inputs {sorted(missing)}")

    # Each reply is an object header, exactly size bytes and one delimiter.
    request = b"".join(oid + b"\n" for oid in objects.values())
    batch = io.BytesIO(git("cat-file", "--batch", stdin=request))
    paths = {}
    for name, oid in objects.items():
        header = batch.readline().split()
        if len(header) != 3 or header[:2] != [oid, b"blob"]:
            raise ValueError(f"Unexpected Git object for {name}.")
        paths[name] = batch.read(int(header[2]))
        if batch.read(1) != b"\n":
            raise ValueError(f"Incomplete Git object for {name}.")
    if batch.read(1):
        raise ValueError("Unexpected trailing Git data.")
    return paths


def inputs(commit):
    """Select Git objects directly. Ignore untracked, ignored and local changes."""
    paths = committed_files(commit)

    def metadata(name):
        return tomllib.loads(paths[name].decode())

    hug = metadata("pyproject.toml")["project"]
    editor = metadata("designer/pyproject.toml")["project"]
    if editor["dependencies"] != ["hug==" + hug["version"]]:
        raise ValueError("Review the exact hug version required by this editor.")
    if (
        paths["LICENSE"] != paths["designer/LICENSE"]
        or hug["license"] != editor["license"]
        or editor["license"] != "MIT"
        or editor["license-files"] != ["LICENSE", "THIRD_PARTY_NOTICES.txt"]
        or metadata("Cargo.toml")["workspace"]["package"]["license"] != "MIT"
        or metadata("designer/Cargo.toml")["package"]["license"] != "MIT"
        or any(
            metadata(f"crates/{crate}/Cargo.toml")["package"]["license"]
            != {"workspace": True}
            for crate in CRATES
        )
    ):
        raise ValueError("Review the shared hug and designer licenses.")
    for name in (
        "LICENSE",
        "THIRD_PARTY_NOTICES.txt",
        "pyproject.toml",
        "hug_studio/__init__.py",
        "hug_studio/__main__.py",
        "hug_studio/desktop.py",
        "hug_studio/panels.py",

        "hug_studio/surface.py",
        "hug_studio/surface_history.py",
        "hug_studio/surface.html",
        "hug_studio/session.py",
        "hug_studio/canvas.py",
        "hug_studio/overview.py",
        "hug_studio/overview_settings.py",
        "hug_studio/project_tree.py",
        "hug_studio/new_page.py",
        "hug_studio/success_choices.py",
        "hug_studio/sample_output.py",
        "hug_studio/example_edit.py",
        "hug_studio/library.py",
        "hug_studio/layer_clipboard.py",
        "hug_studio/home.py",
        "hug_studio/native_checks.py",
        "hug_studio/keyboard_help.py",
        "hug_studio/workspace.py",
        "hug_studio/comparison.py",
        "hug_studio/presentation_repair.py",
        "hug_studio/layer_settings.py",
        "hug_studio/repair.py",
        "hug_studio/chooser.py",
        "hug_studio/section_edit.py",
        "hug_studio/section_extract.py",
        "hug_studio/sections.py",
        "hug_studio/page_actions.py",
        "hug_studio/site.py",
        "hug_studio/publication.py",
        "hug_studio/options.py",
        "hug_studio/insert.py",
        "hug_studio/new_function.py",
        "hug_studio/recovery.py",
    ):
        paths[name] = paths.pop("designer/" + name)
    # Rust embeds the same PNGs that Qt loads from the installed package.
    for image in ("icon.png", "logo.png"):
        paths[f"hug_studio/{image}"] = paths[f"designer/hug_studio/{image}"]
    stage_workspace(paths)
    config = paths["pyproject.toml"]
    if config.count(b'path = "Cargo.toml"') != 1:
        raise ValueError("Review the Cargo manifest location.")
    paths["pyproject.toml"] = config.replace(
        b'path = "Cargo.toml"', b'path = "designer/Cargo.toml"'
    )
    paths["setup.py"] = b"""from pathlib import Path
from runpy import run_path

run_path(str(Path(__file__).parent / "designer/setup.py"), run_name="__main__")
"""
    paths["README.md"] = f"""# hug studio for hug 3

This source package contains the editor and its local Rust dependencies.
Build from this folder using Python 3.11 or later and a stable Rust toolchain.
Use cargo test --locked --manifest-path designer/Cargo.toml for native tests.
Install the matching hug wheel and run hug design from your application.

Source revision {commit}
""".encode()
    paths["MANIFEST.in"] = "".join(
        f"include {name}\n" for name in sorted(paths)
    ).encode()
    return paths


def stage(files, folder):
    folder.mkdir()
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def inspect_archive(archive, files, *, raw=False):
    """Compare tracked bytes and generated metadata without extraction."""
    project = tomllib.loads(files["pyproject.toml"].decode())["project"]
    base = "hug_studio-" + project["version"]
    egg = "hug_studio.egg-info/"
    extras = {
        "PKG-INFO",
        "setup.cfg",
        egg + "PKG-INFO",
        egg + "SOURCES.txt",
        egg + "dependency_links.txt",
        egg + "requires.txt",
        egg + "top_level.txt",
    }
    expected = set(files) | extras
    if archive.name != base + ".tar.gz":
        raise ValueError("Unexpected editor source filename.")
    members = {}
    with tarfile.open(archive, "r:gz") as src:
        for item in src:
            if not raw and (
                item.uid
                or item.gid
                or item.uname
                or item.gname
                or item.mtime
                or item.mode != 0o644
                or item.pax_headers
            ):
                raise ValueError("Unexpected ownership, timestamp or file metadata.")
            if (
                raw
                and item.isdir()
                and (
                    item.name == base
                    or any(
                        (base + "/" + path).startswith(item.name + "/")
                        for path in expected
                    )
                )
            ):
                continue
            name = item.name.removeprefix(base + "/")
            if (
                not item.isfile()
                or name not in expected
                or name == item.name
                or name in members
            ):
                raise ValueError("Unexpected editor archive member.")
            data = src.extractfile(item).read()
            if name in files and data != files[name]:
                raise ValueError(f"Changed source input {name}.")
            members[name] = data
    if members.keys() != expected:
        raise ValueError("Missing editor archive member.")
    names = members[egg + "SOURCES.txt"].decode().splitlines()
    if len(set(names)) != len(names) or set(names) != expected - {
        "PKG-INFO",
        "setup.cfg",
    }:
        raise ValueError("Unexpected source manifest.")
    info = BytesHeaderParser().parsebytes(members["PKG-INFO"])
    if (
        info["Name"] != project["name"]
        or info.get_all("Summary") != [project["description"]]
        or info["Version"] != project["version"]
        or info["Requires-Python"] != project["requires-python"]
        or info.get_all("Provides-Extra") != ["native"]
        or info.get_all("Requires-Dist")
        != project["dependencies"] + ['PySide6-Essentials<7,>=6.8; extra == "native"']
        or info["License-Expression"] != project["license"]
        or info.get_all("License-File") != project["license-files"]
        or members[egg + "PKG-INFO"] != members["PKG-INFO"]
        or members[egg + "top_level.txt"].strip() != b"hug_studio"
        or members[egg + "requires.txt"].decode().splitlines()
        != project["dependencies"] + ["", "[native]", "PySide6-Essentials<7,>=6.8"]
        or members[egg + "dependency_links.txt"].strip()
        or members["setup.cfg"].split()
        != b"[egg_info] tag_build = tag_date = 0".split()
        or any(
            b"/" in members[path] or b"\\" in members[path]
            for path in extras - {egg + "SOURCES.txt"}
        )
    ):
        raise ValueError("Unexpected editor metadata.")
    return members


def write_archive(path, members):
    """Avoid carrying local ownership, file modes and wall time into the sdist."""
    base = path.name.removesuffix(".tar.gz")
    with (
        path.open("xb") as stream,
        gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w") as dest,
    ):
        for name, data in sorted(members.items()):
            info = tarfile.TarInfo(base + "/" + name)
            info.size = len(data)
            dest.addfile(info, io.BytesIO(data))


def build(files, destination):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        stage(files, folder / "src")
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-m",
                "build",
                "--sdist",
                "--no-isolation",
                "--outdir",
                folder / "dist",
                folder / "src",
            ],
            check=True,
        )
        (archive,) = (folder / "dist").glob("*.tar.gz")
        members = inspect_archive(archive, files, raw=True)
        destination.mkdir(exist_ok=True, parents=True)
        final = destination / archive.name
        write_archive(final, members)
        return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", help="Trusted commit to package or compare.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--outdir", type=Path, help="Build a new editor source archive.")
    mode.add_argument(
        "--check", type=Path, help="Compare an existing editor source archive."
    )
    args = parser.parse_args()
    commit = (
        git("rev-parse", "--verify", "--end-of-options", args.revision + "^{commit}")
        .decode()
        .strip()
    )
    files = inputs(commit)
    archive = args.check or build(files, args.outdir)
    members = inspect_archive(archive, files)
    print(f"{commit}, {len(members)} files")
    print(archive.name, hashlib.sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
