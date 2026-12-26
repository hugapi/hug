"""Bundle one offline owner walkthrough, separate from the archived study."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent


# Only the form is in play for B. A select prevents an unsupported speed,
# so exercise that rejection once the owner reaches the command line in C.
SOLO_TASKS = {
    "B": """Add a delivery speed. Standard keeps the old price. Express adds a flat 8.
Only these two choices are valid. Show both choices in the form.
Choose international and express, leave the weight blank and submit.
Check what the form kept. Correct the weight to 10 and show the quote.
Show that the original domestic request still works.""",
    "C": """Use the command line to run the same calculation. Try an unsupported
speed and check that you get a correction without a quote. Then request
international express delivery for weight 10.

Create a local home page with a working link to the calculator form.
Follow it and compare the quote with your command line result. Keep
one calculation to maintain.""",
}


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

Open a terminal in this extracted folder. On macOS or Linux, run

```sh
python3 -m venv .venv
. .venv/bin/activate
unset HUG_PYTHON
cd project
python -m pip install --no-index --find-links ../wheelhouse --only-binary=:all: --pre hug
hug --version
```

In Windows Command Prompt, replace the first three lines with
`py -m venv .venv`, `.venv\\Scripts\\activate.bat` and `set HUG_PYTHON=`.
Continue at `cd project`.

For the default desktop form, use the native install step in
`quickstart.md`. It needs two separately supplied Qt wheels and a display.
With the included wheel alone, use `hug ui --web` for each form or page.
Try the clock example in a separate folder so `project` stays blank.

- Start with `A.md` in `project`. Try B when you have a quote. For C, use
  the command line as your second interface.
- For `D.md`, close the window or stop the server. From `project` run `cd ..`,
  `mkdir board` and `cd board`. For a file named `board.py`, use
  `hug ui board.py` or `hug ui --web board.py`. Keep it for `F.md`.

The manual works offline. Run `hug docs --manual` or export it with
`hug docs --manual --build ../guide` and open `../guide/index.html`.
It includes worked examples under **First steps** and **Message board**.

Stop whenever you like. If you want to share feedback, “I tried …,
expected …, saw …” is enough. Mention anything you copied or remembered.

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
                    heading, body = part.strip().split("\n\n", 1)
                    if title == "A":
                        body = body.replace(
                            "interface assigned to you", "desktop or browser form"
                        )
                    text = heading + "\n\n" + SOLO_TASKS.get(title, body)
                    output.writestr(ZipInfo(title + ".md"), text + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    bundle(args.wheel, args.destination)
