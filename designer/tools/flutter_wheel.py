"""Build an isolated Linux studio wheel from a revision and its paired Flutter release."""

import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from source import git, inputs, stage

RUNNER = "hug_studio/linux/hug_studio_flutter"


def assemble(commit, bundle, out):
    revision = git("rev-parse", "--verify", commit + "^{commit}").decode().strip()
    files = inputs(revision)
    for path in list(files):
        # The publication workspace is shared with the source distribution.
        if path == "hug_studio/publication.py":
            continue
        if (
            path.startswith("hug_studio/")
            and path.endswith(".py")
            and path.split("/")[-1]
            not in (
                "__init__.py",
                "session.py",
                "panels.py",
                "surface.py",
                "surface_history.py",
            )
        ):
            del files[path]

    def source(name):
        return git("show", f"{revision}:designer/flutter/{name}.py")

    files["hug_studio/__main__.py"] = source("entry")
    for name in ("launch", "web_host", "website"):
        data = source(name)
        if (bundle / (name + ".py")).read_bytes() != data:
            raise ValueError("Rebuild Flutter from this revision.")
        files[f"hug_studio/{name}.py"] = data
    assets = []
    for tree in ("linux", "web"):
        root = bundle / tree
        if root.is_symlink() or not root.is_dir():
            raise ValueError("Expected a release directory")
        for item in sorted(root.rglob("*")):
            if item.is_symlink() or not (item.is_dir() or item.is_file()):
                raise ValueError("Unexpected release entry")
            if item.is_dir():
                continue
            path = item.relative_to(bundle).as_posix()
            if path in {"web/.last_build_id", "web/flutter.js.map"}:
                continue
            if path.endswith((".map", ".pyc")) or any(
                part.startswith(".") for part in Path(path).parts
            ):
                raise ValueError(path)
            assets.append(path)
            files["hug_studio/" + path] = item.read_bytes()
    for path in (
        RUNNER,
        "hug_studio/linux/lib/libflutter_linux_gtk.so",
        "hug_studio/web/index.html",
        "hug_studio/web/main.dart.js",
    ):
        if not files.get(path):
            raise ValueError(path)
    for asset in ("icon.png", "logo.png"):
        expected_png = files["hug_studio/" + asset]
        for folder in ("web/assets", "linux/data/flutter_assets"):
            if files.get(f"hug_studio/{folder}/{asset}") != expected_png:
                raise ValueError(
                    "Rebuild both clients with the matching studio artwork."
                )
    if b'href="assets/icon.png"' not in files["hug_studio/web/index.html"]:
        raise ValueError("The browser client is missing the studio favicon.")
    config = files["pyproject.toml"].decode()
    before, after = config.split("[tool.setuptools]")
    config = (
        before.split("[project.optional-dependencies]")[0] + "[tool.setuptools]" + after
    )

    files["pyproject.toml"] = config.replace(
        '["icon.png", "logo.png", "surface.html"]',
        json.dumps(["icon.png", "logo.png", "surface.html", *assets]),
    ).encode()
    files["MANIFEST.in"] = "".join(
        f"include {name}\n" for name in sorted(files)
    ).encode()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "src"
        stage(files, root)
        (root / RUNNER).chmod(0o755)
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-m",
                "pip",
                "wheel",
                "--no-index",
                "--no-deps",
                "--no-build-isolation",
                "--no-cache-dir",
                "-w",
                tmp,
                str(root),
            ],
            check=True,
        )
        (wheel,) = Path(tmp).glob("*.whl")
        with zipfile.ZipFile(wheel) as archive:
            expected = {p for p in files if p.startswith("hug_studio/")}
            if {
                p for p in archive.namelist() if p.startswith("hug_studio/")
            } != expected or any(archive.read(p) != files[p] for p in expected):
                raise ValueError("Installed files differ from staged release")
            if not (archive.getinfo(RUNNER).external_attr >> 16 & 0o111):
                raise ValueError("Missing executable permission")
        checker = (
            Path(__file__).resolve().parents[2] / "tools/check_extension_boundaries.py"
        )
        subprocess.run([sys.executable, "-I", checker, wheel.name], cwd=tmp, check=True)
        out.mkdir(exist_ok=True, parents=True)
        with (out / wheel.name).open("xb") as dest:
            dest.write(wheel.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("bundle", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    assemble(args.revision, args.bundle, args.out)
