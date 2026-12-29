"""Prepare a fresh copy of a trusted uv Python 3.11 standalone tree for local Linux trials."""

import argparse
import ast
import shutil
import tempfile
from pathlib import Path


def prepare(source, output):
    source = source.resolve(strict=True)
    if (
        output.exists()
        or output.is_symlink()
        or output.resolve().is_relative_to(source)
    ):
        raise ValueError("Use a new output directory outside the runtime")
    lib = source / "lib/python3.11"
    if not (source / "BUILD").is_file() or not (lib / "site-packages/pip").is_dir():
        raise ValueError("Expected a standalone Python 3.11 runtime with pip")
    (config,) = lib.glob("_sysconfigdata*.py")
    tree = ast.parse(config.read_text())
    if (
        len(tree.body) != 1
        or not isinstance(tree.body[0], ast.Assign)
        or ast.unparse(tree.body[0].targets[0]) != "build_time_vars"
    ):
        raise ValueError("Expected static sysconfig data")
    values = ast.literal_eval(tree.body[0].value)
    if values["prefix"] != str(source) or values["exec_prefix"] != str(source):
        raise ValueError("Use the original uv-managed interpreter tree")

    def omit(folder, files):
        if Path(folder).name == "site-packages":
            extras = [
                file
                for file in files
                if file not in {"pip", "README.txt"} and not file.startswith("pip-")
            ]
            if any(
                not (
                    f in {"_distutils_hack", "distutils-precedence.pth", "setuptools"}
                    or f.startswith("setuptools-")
                )
                for f in extras
            ):
                raise ValueError("Use a fresh standalone Python with no extra packages")
            return extras
        return ["__pycache__"]

    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        copy = Path(tmp) / "runtime"
        shutil.copytree(source, copy, symlinks=True, ignore=omit)
        for link in copy.rglob("*"):
            if link.is_symlink() and (
                link.readlink().is_absolute() or not link.resolve().is_relative_to(copy)
            ):
                raise ValueError(
                    "Use a runtime containing only internal relative links"
                )
        target = copy / config.relative_to(source)
        if target.is_symlink():
            raise ValueError("Expected regular sysconfig data")
        # uv expands installation paths into the generated build variables.
        # Rebind only the selected prefix in string values when Python starts.
        with target.open("w", encoding="utf-8") as out:
            out.write("import sys\nbuild_time_vars = {\n")
            for key, value in values.items():
                expression = repr(value)
                if isinstance(value, str) and str(source) in value:
                    expression = " + sys.base_prefix + ".join(
                        map(repr, value.split(str(source)))
                    )
                out.write(f"    {key!r}: {expression},\n")
            out.write("}\n")
        copy.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.runtime, args.output.absolute())
