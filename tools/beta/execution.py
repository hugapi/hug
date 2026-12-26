"""Seed only new execution examples and the offline guides. Preserve the workshop."""

import argparse
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLAIN = runpy.run_path(str(HERE / "samples.py"))["_plain"]


def seed(home):
    projects = home.absolute() / "projects"
    if not PLAIN(projects):
        raise ValueError("Choose an existing beta home.")
    files = {
        name: ROOT / name for name in ("EXECUTION.md", "DEPLOYMENT.md", "MORNING.md")
    }
    files.update(
        {
            "greeting/file.py": ROOT / "examples/execution/greeting/file.py",
            "shipping/file.py": ROOT / "examples/invariants/file.py",
            "research/lambda-package.md": ROOT / "research/lambda-package.md",
            "research/lambda-lifecycle.md": ROOT / "research/lambda-lifecycle.md",
        }
    )
    for name in ("file.py", "README.md", "rehearse.py"):
        files["scheduled/" + name] = ROOT / "examples/execution/scheduled" / name
    data = {}
    for key, source in files.items():
        if not PLAIN(source, directory=False):
            raise ValueError(f"Missing guide or example {key}")
        data[key] = source.read_bytes()
    destination = projects / "execution"
    destination.mkdir(mode=0o700)
    for folder in ("greeting", "shipping", "research", "client", "scheduled"):
        (destination / folder).mkdir(mode=0o700)
    for key, content in data.items():
        with (destination / key).open("xb") as output:
            output.write(content)
    print(f"Created {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    seed(parser.parse_args().home)
