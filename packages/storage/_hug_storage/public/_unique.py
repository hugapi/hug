"""Collection-local text keys. Compare without changing the stored spelling."""

from dataclasses import dataclass
from unicodedata import normalize, unidata_version

from hug._errors import InputError

MESSAGE = "Choose a different value. This one is already in use."


@dataclass(frozen=True, slots=True, kw_only=True)
class Unique:
    """Reserve each non-null text value at write time, including archived rows."""

    case_sensitive: bool = True
    __hug_stored__ = True  # Checked when a record is saved, and not before.

    def __post_init__(self):
        if type(self.case_sensitive) is not bool:
            raise TypeError("Choose True or False for case_sensitive.")

    def key(self, text):
        if self.case_sensitive:
            return text
        return normalize("NFC", normalize("NFC", text).casefold())

    def schema(self):
        return "exact" if self.case_sensitive else "fold-nfc-" + unidata_version


class Duplicate(InputError):
    def __init__(self, record, field):
        super().__init__(field, MESSAGE)
        self.record = record

    def correction(self, records):
        paths = [
            f"{path}.{self.field}" for path, cls, *_ in records if cls is self.record
        ]
        if len(paths) > 1:
            raise ValueError("Address the duplicate field explicitly.") from None
        return InputError(paths[0] if paths else self.field, MESSAGE)


def check(codec, values, others):
    rules = codec._unique
    keys = {
        k: rule.key(values[k]) for k, rule in rules.items() if values[k] is not None
    }
    if keys:
        for row in others:
            for k, key in keys.items():
                if row[k] is not None and rules[k].key(row[k]) == key:
                    raise Duplicate(codec._record, k)
