"""Convert small spreadsheet exports without guessing a dialect or reading files."""

import csv
from io import StringIO
from typing import Literal

_DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}


class InvalidCSV(ValueError):
    """A row could not be read or written using the selected dialect."""


def convert_csv(
    text: str,
    *,
    source: Literal["comma", "semicolon", "tab"] = "comma",
    target: Literal["comma", "semicolon", "tab"] = "tab",
    trim: bool = False,
) -> str:
    """Convert comma-separated rows to tab-separated text by default.

    Preserve leading zeros. Choose source and target to change delimiters.

    >>> convert_csv('001;"Oak, Inc."', source="semicolon", target="comma")
    '001,"Oak, Inc."'
    >>> convert_csv('A , B', target="semicolon", trim=True)
    'A;B'
    """
    return _convert(text, source, target, trim)[0]


def _convert(text, source, target, trim):
    rows = csv.reader(
        StringIO(text, newline=""), delimiter=_DELIMITERS[source], strict=True
    )
    count = 0
    result = StringIO(newline="")
    writer = csv.writer(result, delimiter=_DELIMITERS[target])
    try:
        for count, row in enumerate(rows, start=1):
            writer.writerow([cell.strip() for cell in row] if trim else row)
    except csv.Error:
        raise InvalidCSV(f"Check the CSV near line {rows.line_num}.") from None
    return result.getvalue().removesuffix("\r\n"), count
