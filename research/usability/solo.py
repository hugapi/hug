"""Bundle one offline owner walkthrough, separate from the archived study."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent


def bundle(wheel, destination):
    import sys

    sys.path.insert(0, str(HERE))
    from prepare import prepare

    with TemporaryDirectory() as tmp:
        kit = Path(tmp) / "exercise.zip"
        details = prepare(wheel, kit)
        cards = (HERE / "cards.md").read_text(encoding="utf-8").split("\n---\n")
        start = """# Try hug 3 locally

Use a standard CPython environment matching the wheel in wheelhouse.
Keep all work local. Nothing is collected or sent back.

Open a terminal in this extracted folder.

```sh
python3 -m venv .venv
. .venv/bin/activate
cd project
python -m pip install --no-index --find-links ../wheelhouse --only-binary=:all: --pre hug
hug --version
```

Read quickstart.md starting at the clock example. Open A.md first. Try B when you
have a quote. For C, use the command line as your second interface.
D is a separate board project and F is a list of later changes to it.
Stop whenever you like. Use local help, the manual or your editor whenever
you need them. If you want to share feedback, “I tried …, expected …,
saw …” is enough. Mention anything you copied or remembered.

Wheel SHA-256 for this build

"""
        with ZipFile(kit) as original, ZipFile(destination, "x") as output:
            for item in original.infolist():
                output.writestr(item, original.read(item))
            output.writestr(
                ZipInfo("README.md"), start + details["wheel_sha256"] + "\n"
            )
            for part in cards[1:]:
                title = part.strip().split()[1]
                if title in ("A", "B", "C", "D", "F"):
                    # The archived study assigned interfaces at random. The
                    # solo walkthrough always starts with the browser.
                    text = (
                        part.strip()
                        .replace("interface assigned to you", "browser form")
                        .replace(
                            "Add your second assigned interface", "Add a command line"
                        )
                    )
                    output.writestr(ZipInfo(title + ".md"), text + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    bundle(args.wheel, args.destination)
