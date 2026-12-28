"""Explore a fictional ceramics market in whole dollars."""

import csv
from pathlib import Path
from typing import Literal

from hug import InputError, preview_table

__all__ = ["report"]

VIEWS = {
    "Details": ("studio", "item", "units", "price", "sales"),
    "Revenue": ("studio", "item", "sales"),
    "Stock": ("item", "units"),
    "Prices": ("studio", "item", "price"),
}


def ledger():
    path = Path(__file__).with_name("sales.csv")
    try:
        with path.open(newline="", encoding="utf-8") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader, []) != ["studio", "item", "units", "price"]:
                raise InputError(
                    "studio", "Restore sales.csv with header studio,item,units,price."
                )
            for row in reader:
                if not row:
                    continue
                if (
                    len(row) != 4
                    or not all(name.strip() and name.isprintable() for name in row[:2])
                    or not all(n.isdecimal() and len(n) <= 9 for n in row[2:])
                ):
                    raise InputError(
                        "studio",
                        f"Fix sales.csv line {reader.line_num}. Use a studio, item, "
                        "units and price. Both numbers need 1–9 digits.",
                    )
                yield row[0], row[1], int(row[2]), int(row[3])
    except (OSError, UnicodeError, csv.Error):
        raise InputError(
            "studio", "Restore sales.csv as readable UTF-8 CSV with four columns."
        ) from None


def matches(studio, minimum, order, item, reverse, adjustment):
    if minimum < 0:
        raise InputError("minimum", "Choose zero or more units.")
    query = item.strip().casefold()
    rows = []
    for seller, name, units, price in ledger():
        if (
            studio not in ("All", seller)
            or units < minimum
            or query not in name.casefold()
        ):
            continue
        price += adjustment
        if price < 0:
            raise InputError(
                "adjustment", "Reduce the discount to keep prices at least $0."
            )
        rows.append(
            {
                "studio": seller,
                "item": name,
                "units": units,
                "price": price,
                "sales": units * price,
            }
        )
    rows.sort(key=lambda row: row[order], reverse=(order != "item") != reverse)
    return rows


def project(rows, columns):
    table = [{name: row[name] for name in VIEWS[columns]} for row in rows]
    return table, sum(row["sales"] for row in rows)


def select(studio, minimum, order, columns, item="", reverse=False, adjustment=0):
    """Replay the selection on the current ledger without creating a file."""
    return project(matches(studio, minimum, order, item, reverse, adjustment), columns)


def save(table):
    path = Path(__file__).with_name("selection.csv")
    try:
        with path.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
    except FileExistsError:
        raise InputError(
            "export", "Move selection.csv first or turn off export."
        ) from None
    except OSError:
        raise InputError(
            "export", "Check folder permissions and look for a partial selection.csv."
        ) from None


def report(
    studio: Literal["All", "Juniper", "Linden", "Cedar"] = "All",
    minimum: int = 1,
    order: Literal["sales", "units", "item", "price"] = "sales",
    columns: Literal["Details", "Revenue", "Stock", "Prices"] = "Details",
    export: bool = False,
    *,
    item: str = "",
    reverse: bool = False,
    adjustment: int = 0,
) -> str:
    """Sort items A–Z or numbers high to low. Sales = units × adjusted price."""

    rows = matches(studio, minimum, order, item, reverse, adjustment)
    if not rows:
        if item.strip():
            raise InputError(
                "item", "No sales match. Clear the item search or widen the filters."
            )
        raise InputError("minimum", "No sales match. Lower the minimum or choose All.")
    table, total = project(rows, columns)
    units = sum(row["units"] for row in rows)
    status = "Preview only"
    if export:
        save(table)
        status = "Saved selection.csv"
    labels = [f"{key} ({type(value).__name__})" for key, value in table[0].items()]
    preview = table[:20]
    if preview_table(preview):
        lines = [" · ".join(labels)]
    else:
        lines = [
            " | ".join(f"{cell:<14}" for cell in row).rstrip()
            for row in [labels, *(row.values() for row in preview)]
        ]
    if len(table) > len(preview):
        lines.append("First 20 shown. Totals, Python and export include every match.")
    args = (studio, minimum, order, columns)
    if item or reverse or adjustment:
        args += (item, reverse, adjustment)
    return "\n".join(
        [
            f"{len(table)} lines · ${total} sales · {status}",
            f"{units} units · ${total / len(rows):.2f} average per line",
            *lines,
            "",
            "Python",
            "from explorer import select",
            f"rows, sales = select{args!r}",
            "print(rows, sales)",
        ]
    )
