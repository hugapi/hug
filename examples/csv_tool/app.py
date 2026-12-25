"""Optional browser task for rows copied directly from a spreadsheet."""

from typing import Annotated, Literal

from file import InvalidCSV, convert_csv

import hug


def spreadsheet_to_csv(
    text: Annotated[str, hug.TextArea(rows=8)],
    trim: bool = False,
    *,
    source: Literal["comma", "semicolon", "tab"] = "tab",
    target: Literal["comma", "semicolon", "tab"] = "comma",
) -> str:
    """Convert pasted rows. The defaults turn tab-separated cells into CSV."""
    try:
        return convert_csv(text, source=source, target=target, trim=trim)
    except InvalidCSV:
        raise hug.InputError(
            "text", "Check the quotation marks and cell lengths in the pasted rows."
        ) from None
