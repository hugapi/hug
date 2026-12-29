import idna

import hug


def domain(name: str) -> str:
    try:
        return idna.encode(name).decode("ascii")
    except idna.IDNAError:
        raise hug.InputError("name", "Invalid domain label.") from None
