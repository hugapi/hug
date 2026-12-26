"""Add the reviewed overnight examples to a fresh directory in the private beta."""

import argparse
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLAIN = runpy.run_path(str(HERE / "samples.py"))["_plain"]
FILES = {
    "label": ("file.py",),
    "typed": ("file.py",),
    "bounded": ("file.py",),
    "history": ("file.py",),
    "remember": ("file.py",),
    "journal": ("file.py", "review.py"),
    "quick": ("file.py",),
    "shared": ("file.py", "trial.py"),
    "invariants": ("file.py", "file.quote_shipping.hug.json"),
    "blank": (),
}


def seed(home):
    projects = home.absolute() / "projects"
    if not PLAIN(projects):
        raise ValueError("Choose the existing private beta with a projects folder.")
    source = ROOT / "examples/workshop"
    copies = {
        "MORNING.md": source / "MORNING.md",
        "README.md": source / "README.md",
    }
    for folder, names in FILES.items():
        for name in names:
            parent = ROOT / "examples" if folder == "invariants" else source
            copies[f"{folder}/{name}"] = parent / folder / name
    data = {}
    for name, path in copies.items():
        if not PLAIN(path, directory=False):
            raise FileNotFoundError(name)
        data[name] = path.read_bytes()
    # Exclusive creation guards existing work, including an empty directory.
    destination = projects / "workshop"
    destination.mkdir(mode=0o700)
    for folder in FILES:
        (destination / folder).mkdir()
    for name, content in data.items():
        with (destination / name).open("xb") as stream:
            stream.write(content)
    print(f"Created {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    seed(parser.parse_args().home)
