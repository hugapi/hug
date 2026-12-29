import csv
import json
from pathlib import Path
from typing import Annotated

import typer


def convert(source: Annotated[Path, typer.Argument(exists=True, dir_okay=False)]):
    with source.open(encoding="utf-8", newline="") as rows:
        print(json.dumps(list(csv.DictReader(rows))))


if __name__ == "__main__":
    typer.run(convert)
