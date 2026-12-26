"""Check the editor's own locked Rust dependencies against its packaged notices."""

import argparse
import hashlib
import os
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR.parent / "tools"))
from check_notices import generate, graph

PRODUCTS = ("hug-studio",)
NOTICES = EDITOR / "THIRD_PARTY_NOTICES.txt"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        type=Path,
        metavar="OUTPUT",
        help="Write a candidate file instead of checking.",
    )
    args = parser.parse_args()
    try:
        lock = tomllib.loads((EDITOR / "Cargo.lock").read_text("utf-8"))
        cache = (
            Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
            / "registry/cache"
        )
        selected = graph(root=EDITOR, products=PRODUCTS)
        data = generate(
            lock,
            selected,
            cache,
            products=PRODUCTS,
            title="hug studio native dependency notices",
            description="Normal Cargo dependencies of the hug studio editor across the listed targets.",
        )
        if args.write:
            args.write.write_bytes(data)
        elif NOTICES.read_bytes().replace(b"\r\n", b"\n") != data:
            raise ValueError(
                "Editor dependency notices differ. Regenerate with --write OUTPUT and review."
            )
        print(f"{len(data):,} bytes   SHA-256 {hashlib.sha256(data).hexdigest()}")
    except (
        OSError,
        ValueError,
        KeyError,
        tarfile.TarError,
        subprocess.TimeoutExpired,
    ) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
