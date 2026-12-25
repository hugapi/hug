"""Optional browser task for rows copied directly from a spreadsheet."""

from typing import Annotated

from file import InvalidCSV, convert_csv

import hug


def spreadsheet_to_csv(
    text: Annotated[str, hug.TextArea(rows=8)], trim: bool = False
) -> str:
    """Paste tab-separated cells from a spreadsheet to get comma-separated text."""
    try:
        return convert_csv(text, source="tab", target="comma", trim=trim)
    except InvalidCSV:
        raise hug.InputError(
            "text", "Check the quotation marks and cell lengths in the pasted rows."
        ) from None
