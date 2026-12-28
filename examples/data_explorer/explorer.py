"""Explore a fictional ceramics market in whole dollars."""

import csv
from pathlib import Path
from typing import Literal

from hug import InputError

__all__ = ["report"]


def select(studio, minimum, order, columns):
    rows = []
    with (
        Path(__file__)
        .with_name("sales.csv")
        .open(newline="", encoding="utf-8") as stream
    ):
        for row in csv.DictReader(stream):
            row["units"] = int(row["units"])
            row["price"] = int(row["price"])
            row["sales"] = row["units"] * row["price"]
            if row["units"] >= minimum and studio in ("All", row["studio"]):
                rows.append(row)
    rows.sort(key=lambda row: row[order], reverse=order != "item")
    names = {
        "Details": ["studio", "item", "units", "price", "sales"],
        "Revenue": ["studio", "item", "sales"],
        "Stock": ["item", "units"],
    }[columns]
    table = [{name: row[name] for name in names} for row in rows]
    return table, sum(row["sales"] for row in rows)


def report(
    studio: Literal["All", "Juniper", "Linden", "Cedar"] = "All",
    minimum: int = 1,
    order: Literal["sales", "units", "item"] = "sales",
    columns: Literal["Details", "Revenue", "Stock"] = "Details",
    export: bool = False,
) -> str:
    """Sort items A–Z or numbers high to low. Revenue is units × price."""

    if minimum < 0:
        raise InputError("minimum", "Choose zero or more units.")
    try:
        table, total = select(studio, minimum, order, columns)
    except (OSError, KeyError, TypeError, ValueError, csv.Error):
        raise InputError(
            "studio",
            "Restore sales.csv with studio, item, units and whole-dollar price.",
        ) from None
    if not table:
        raise InputError("minimum", "No sales match. Lower the minimum or choose All.")
    status = "Preview only"
    if export:
        try:
            with (
                Path(__file__)
                .with_name("selection.csv")
                .open("x", newline="", encoding="utf-8") as stream
            ):
                writer = csv.DictWriter(stream, fieldnames=list(table[0]))
                writer.writeheader()
                writer.writerows(table)
        except FileExistsError:
            raise InputError(
                "export", "Move selection.csv first or turn off export."
            ) from None
        status = "Saved selection.csv"
    labels = [f"{key} ({type(value).__name__})" for key, value in table[0].items()]
    lines = [
        " | ".join(f"{cell:<14}" for cell in row)
        for row in [labels, *(row.values() for row in table)]
    ]
    recipe = (
        "from explorer import select\n"
        f"rows, sales = select({studio!r}, {minimum!r}, {order!r}, {columns!r})\n"
        "print(rows, sales)"
    )
    return "\n".join(
        [
            f"{len(table)} lines · ${total} sales · {status}",
            *lines,
            "",
            "Python",
            recipe,
        ]
    )
