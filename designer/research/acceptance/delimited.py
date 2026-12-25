"""Editable paste form for two dialects and recoverable row errors."""

from typing import Literal

import hug
from file import InvalidCSV, convert_csv


def change_delimiters(
    text: str,
    *,
    source: Literal["comma", "semicolon", "tab"] = "comma",
    target: Literal["comma", "semicolon", "tab"] = "tab",
    trim: bool = False,
) -> str:
    """Convert a pasted export, preserving quoted cells and leading zeros."""
    try:
        return convert_csv(text, source=source, target=target, trim=trim)
    except InvalidCSV:
        raise hug.InputError(
            "text", "Check the input delimiter, paired quotes and cell lengths."
        ) from None
