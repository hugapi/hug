"""Dispatch a local packing queue. No external shipments."""

import json
import sys
import tomllib
from pathlib import Path

import hug

queue = hug.Group("queue")
app = hug.Group(title="Dispatch")


def orders():
    source = Path("dispatch.toml")
    config = tomllib.loads(source.read_text())
    rows = json.loads(Path("orders.json").read_text())
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate parcel number")
    return [r for r in rows if r["hub"] == config["hub"]]


@queue.cli("list", output="json")
def pending() -> list[str]:
    """Show parcels assigned to this hub."""
    return [r["id"] for r in orders() if not r["packed"]]


@queue.cli("pack", output="json")
def pack(limit: int = 2) -> list[str]:
    """Pack up to LIMIT pending parcels and report progress on stderr."""
    if limit < 1:
        raise ValueError("Choose at least one parcel")
    selected = pending()[:limit]
    rows = json.loads(Path("orders.json").read_text())
    for i, parcel in enumerate(selected, 1):
        next(r for r in rows if r["id"] == parcel)["packed"] = True
        print(f"[{i}/{len(selected)}] {parcel}", file=sys.stderr)
    path = Path("orders.json")
    with path.with_suffix(".new").open("x") as out:
        json.dump(rows, out, indent=2)
    path.with_suffix(".new").replace(path)
    return selected


app.include(queue)
if __name__ == "__main__":
    sys.exit(app.main())
