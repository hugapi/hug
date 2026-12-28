"""Explore a fictional ceramics market in whole dollars."""

import csv
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import Annotated, Literal

import hug
from hug import InputError, preview_table

__all__ = ["open_csv", "report", "selection"]

VIEWS = {
    "Details": ("studio", "item", "units", "price", "sales"),
    "Revenue": ("studio", "item", "sales"),
    "Stock": ("item", "units"),
    "Prices": ("studio", "item", "price"),
}


def ledger(data):
    try:
        if data is None:
            field, source = "studio", "sales.csv"
            stream = (
                Path(__file__)
                .with_name("sales.csv")
                .open(newline="", encoding="utf-8-sig")
            )
        elif isinstance(data, list):
            field, source = "lines", "the input"
            stream = StringIO("\n".join(data), newline="")
        else:
            field, source = "data", "the chosen CSV"
            stream = StringIO(data.decode("utf-8-sig"), newline="")
        with stream:
            reader = csv.reader(stream, strict=True)
            if field != "lines" and next(reader, []) != [
                "studio",
                "item",
                "units",
                "price",
            ]:
                raise InputError(
                    field, f"Restore {source} with header studio,item,units,price."
                )
            for row in reader:
                if not row:
                    continue
                where = f"Fix {source} line {reader.line_num}"
                if len(row) != 4:
                    raise InputError(
                        field,
                        f"{where}. Expected studio,item,units,price. "
                        "Quote cells that contain commas.",
                    )
                for name, value in zip(("studio", "item"), row[:2], strict=True):
                    if not value.strip() or not value.isprintable():
                        raise InputError(
                            field, f"{where}. Use visible text for {name}."
                        )
                for name, value in zip(("units", "price"), row[2:], strict=True):
                    if not value.isdecimal() or len(value) > 9:
                        raise InputError(
                            field,
                            f"{where}. Enter {name} as 1–9 digits without "
                            "symbols or decimals.",
                        )
                yield row[0], row[1], int(row[2]), int(row[3])
    except csv.Error:
        raise InputError(
            field, f"Check CSV quoting in {source} near line {reader.line_num}."
        ) from None
    except (OSError, UnicodeError):
        raise InputError(
            field, f"Restore {source} as readable UTF-8 CSV with four columns."
        ) from None


def selected_columns(columns):
    preset = columns.strip().title()
    if preset in VIEWS:
        return VIEWS[preset]
    names = [name.strip().lower() for name in columns.split(",")]
    if not all(name in VIEWS["Details"] for name in names):
        raise InputError(
            "columns",
            f"Choose from {', '.join(VIEWS['Details'])}. Separate names with commas.",
        )
    if len(set(names)) != len(names):
        raise InputError("columns", "List each column only once.")
    return names


def analyze(studio, minimum, order, columns, item, reverse, adjustment, data=None):
    if minimum < 0:
        raise InputError("minimum", "Choose zero or more units.")
    names = selected_columns(columns)
    query = item.strip().casefold()
    rows = []
    for seller, name, units, price in ledger(data):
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
    return {
        "rows": [{name: row[name] for name in names} for row in rows],
        "summary": {
            "units": sum(row["units"] for row in rows),
            "sales": sum(row["sales"] for row in rows),
        },
    }


def select(
    studio, minimum, order, columns, item="", reverse=False, adjustment=0, *, data=None
):
    """Replay the selection without creating a file."""
    result = analyze(studio, minimum, order, columns, item, reverse, adjustment, data)
    return result["rows"], result["summary"]["sales"]


def selection(
    lines: list[str],
    studio: str = "All",
    minimum: int = 1,
    order: Literal["sales", "units", "item", "price"] = "sales",
    columns: Literal["Details", "Revenue", "Stock", "Prices"] = "Details",
    item: str = "",
    reverse: bool = False,
    adjustment: int = 0,
) -> dict:
    """Enter one studio,item,units,price row per line without a header. Return rows and totals."""
    return analyze(studio, minimum, order, columns, item, reverse, adjustment, lines)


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

    return build(studio, minimum, order, columns, export, item, reverse, adjustment)


def open_csv(
    data: Annotated[bytes, hug.File(max_bytes=24_000, accept="text/csv")],
    studio: str = "All",
    minimum: int = 1,
    order: Literal["sales", "units", "item", "price"] = "sales",
    columns: str = "Details",
    item: str = "",
    reverse: bool = False,
    adjustment: int = 0,
    export: bool = False,
) -> str:
    """Choose UTF-8 CSV with header studio,item,units,price. Reselect after each submission."""
    return build(
        studio, minimum, order, columns, export, item, reverse, adjustment, data
    )


def build(
    studio, minimum, order, columns, export, item, reverse, adjustment, data=None
):
    result = analyze(studio, minimum, order, columns, item, reverse, adjustment, data)
    table = result["rows"]
    if not table:
        if item.strip():
            raise InputError(
                "item", "No sales match. Clear the item search or widen the filters."
            )
        raise InputError("minimum", "No sales match. Lower the minimum or choose All.")
    units = result["summary"]["units"]
    total = result["summary"]["sales"]
    average = Decimal(total) / len(table)
    status = "Preview only"
    if export:
        save(table)
        status = "Saved selection.csv"
    summary = [
        f"{len(table)} lines · ${total} sales · {status}",
        f"{units} units · ${average:.2f} average per line",
    ]
    preview = table[:20]
    if len(table) > len(preview):
        summary.append("First 20 shown. Totals, Python and export include every match.")
    args = (studio, minimum, order, columns)
    if item or reverse or adjustment:
        args += (item, reverse, adjustment)
    recipe = ["", "Python", "from explorer import select"]
    if data is None:
        recipe.append(f"rows, sales = select{args!r}")
    else:
        recipe.extend(
            [
                "from pathlib import Path",
                "from sys import argv",
                f"rows, sales = select(*{args!r}, data=Path(argv[1]).read_bytes())",
            ]
        )
    recipe.append("print(rows, sales)")
    labels = [f"{key} ({type(value).__name__})" for key, value in table[0].items()]
    preview_table(preview, caption="\n".join([*summary, " · ".join(labels), *recipe]))
    lines = [
        " | ".join(f"{cell:<14}" for cell in row).rstrip()
        for row in [labels, *(row.values() for row in preview)]
    ]
    return "\n".join([*summary, *lines, *recipe])
