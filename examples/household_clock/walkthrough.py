"""Run the Household Clock actions against a disposable journal."""

from contextlib import chdir
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import hug


def _check_total(app, activity, expected, review="All"):
    # Include both days in case the walkthrough crosses local midnight.
    rows = [
        row
        for window in ("Previous", "Current")
        for row in app.timeline(window=window, review=review).items
    ]
    total = sum(int(row["amount"]) for row in rows)
    if total != expected or any(
        row["activity"] != activity or row["unit"] != "ml" for row in rows
    ):
        raise AssertionError(f"Expected {expected} ml of {activity}, got {rows}")
    print(f"{activity} ({review}): {total} ml")


def _open_clock():
    source = Path(__file__).resolve().with_name("app.py")
    return SimpleNamespace(**run_path(str(source)))


def _walkthrough():
    app = _open_clock()

    app.create_activity("Paint", unit="ml")
    (paint,) = app.catalog().items
    app.record(paint["entry"], quantity="120")
    app.record(paint["entry"], quantity="120")
    _check_total(app, "Paint", 240)

    # Keep the selected entry and revision. Activity and unit are display fields.
    row = app.recent().items[0]
    edit = {k: v for k, v in row.items() if k not in ("activity", "unit")}
    try:
        app.correct(**(edit | {"quantity": "-10"}))
    except hug.InputError as error:
        if error.field != "quantity":
            raise
        print(f"Rejected -10: {error.message}")
    else:
        raise AssertionError("Accepted a negative amount")
    if app.recent().items[0] != row:
        raise AssertionError("Rejected correction changed the entry")

    edit.update(quantity="150", note="Cabinet", review="Checked")
    app.correct(**edit)
    _check_total(app, "Paint", 270)

    # Both logs refer to the same activity ID, even after a rename.
    app.change_activity(**(paint | {"name": "Glaze"}))
    app = _open_clock()
    print("Reopened the journal after renaming Paint to Glaze")
    _check_total(app, "Glaze", 270)
    _check_total(app, "Glaze", 120, "Pending")
    _check_total(app, "Glaze", 150, "Checked")


if __name__ == "__main__":
    with TemporaryDirectory() as folder, chdir(folder):
        _walkthrough()
