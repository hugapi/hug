"""Build the Python-only workshop resource. Supply CPython separately in the Runner."""

import argparse
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

HERE = Path(__file__).resolve().parent


def stage(output):
    # Use the same reviewed source selection as the Android rehearsal.
    # An empty prefix excludes all host standard library and native modules.
    package = runpy.run_path(str(HERE.parent / "build_offline.py"))["package"]
    with TemporaryDirectory() as empty, ZipFile(output, "x", ZIP_STORED) as bundle:
        package(bundle, Path(empty))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="New workshop.zip resource path")
    stage(parser.parse_args().archive)
