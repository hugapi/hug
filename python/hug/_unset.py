from typing import Any


class _Unset:
    __slots__ = ()

    def __repr__(self):
        return "hug.UNSET"

    def __reduce__(self):
        return "UNSET"


UNSET: Any = _Unset()
