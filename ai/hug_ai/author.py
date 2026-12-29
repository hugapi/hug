"""Select an ordered form layout from hug inspect FILE.py --data --json."""

import json
import keyword
from dataclasses import dataclass

from .session import Failure, Session


@dataclass
class Layout:
    forms: list[str]


def catalog(report: dict) -> dict:
    if report.get("version") != 1 or report.get("evidence") != "source":
        raise ValueError("Supply static Hug data inspection version 1")
    result = {}
    for row in report["functions"]:
        name = row["function"]
        if (
            not isinstance(name, str)
            or not name.isascii()
            or not name.isidentifier()
            or keyword.iskeyword(name)
            or name.startswith("_")
            or name in result
        ):
            raise ValueError("Choose distinct public function names")
        if name in {"hug", "home"}:
            raise ValueError(f"Page draft requires a free {name!r} name")
        if (
            row["private_inputs_required"] is not False
            or row["review_warnings"] != 0
            or any(not field["kind"] for field in row["inputs"])
        ):
            continue
        result[name] = [
            [field["name"], field["kind"], field["required"]] for field in row["inputs"]
        ]
    return result


async def suggest(
    session: Session, request: str, report: dict, selected: list[str]
) -> str:
    available = catalog(report)
    if not selected or not set(selected) <= available.keys():
        raise ValueError("Select reviewed functions from the source catalog")
    context = json.dumps({name: available[name] for name in selected})
    layout = await session.ask(
        f"Suggest form order for {request}. Choose from these functions with [field, control, required]: {context}",
        Layout,
    )
    if (
        not layout.forms
        or len(set(layout.forms)) != len(layout.forms)
        or not set(layout.forms) <= set(selected)
    ):
        raise Failure("Choose only distinct functions from the selection")
    forms = ",\n".join(f"        hug.form({name})" for name in layout.forms)
    return f"""# Review access and effects before running. Requires import hug.
@hug.page("/")
def home():
    return hug.column(
{forms},
    )
"""
