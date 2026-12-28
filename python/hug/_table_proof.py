"""A single explicitly projected table for a local form result."""

from contextlib import contextmanager
from contextvars import ContextVar

_current = ContextVar("hug_table_proof", default=None)


@contextmanager
def capture_table():
    records = {}
    batch = {}
    token = _current.set(batch)
    try:
        yield records
    finally:
        _current.reset(token)
        # An inherited context must not change a completed reply.
        records.update(batch)


def preview_table(rows: list[dict]) -> bool:
    """Show public rows beside a local Flutter or terminal form result.

    Pass 1–100 plain dictionaries with the same 1–16 public keys in order.
    Project only values intended for the caller. Cells can contain printable
    text (up to 256 characters), numbers, booleans or None. The whole preview
    may contain up to 8192 characters. Return False for unsupported tables,
    a second table or other hosts, so the caller can provide a text version.
    """
    records = _current.get()
    if (
        records is None
        or records
        or type(rows) is not list
        or not 1 <= len(rows) <= 100
    ):
        return False
    from ._presentation_objects import _hidden

    columns = []
    cells = []
    remaining = 8192
    for row in rows:
        if type(row) is not dict or not 1 <= len(row) <= 16:
            return False
        if any(
            type(key) is not str
            or not 1 <= len(key) <= 64
            or not key.strip()
            or key.strip() != key
            or not key.isprintable()
            or _hidden(key)
            for key in row
        ):
            return False
        if not columns:
            columns = list(row)
            remaining -= sum(map(len, columns))
        elif list(row) != columns:
            return False
        line = []
        for value in row.values():
            if type(value) is str:
                if len(value) > 256 or not value.isprintable():
                    return False
            elif type(value) is int:
                if value.bit_length() > 512:
                    return False
            elif (
                value is not None
                and type(value) is not bool
                and type(value) is not float
            ):
                return False
            text = "" if value is None else str(value)
            remaining -= len(text)
            if remaining < 0:
                return False
            line.append(text)
        cells.append(line)
    records.update(columns=columns, rows=cells)
    return True
