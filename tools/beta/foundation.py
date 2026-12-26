"""Create fresh editable copies of the four tested offline lessons."""

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LESSONS = ("01-text", "02-tools", "03-rules", "practice")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="A new directory")
    dest = parser.parse_args().destination
    guide = (ROOT / "docs/offline-trial.md").read_text(encoding="utf-8")
    sources = re.findall(r"```python\n(.*?)```", guide, re.DOTALL)
    stages = dict(zip(LESSONS, sources, strict=True))
    if stages["practice"] != (ROOT / "examples/foundation/file.py").read_text(
        encoding="utf-8"
    ):
        parser.error("The practice lesson and its tested source differ.")
    try:
        dest.mkdir(mode=0o700)
    except FileExistsError:
        parser.error("Choose a fresh folder. Existing files were left untouched.")
    (dest / "blank").mkdir()
    (dest / "README.md").write_text(guide, encoding="utf-8")
    for folder, source in stages.items():
        (dest / folder).mkdir()
        (dest / folder / "file.py").write_text(source, encoding="utf-8")
    print(dest)


if __name__ == "__main__":
    main()
