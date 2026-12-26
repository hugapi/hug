"""Shared test fixture. The synthetic credential is for isolated tests only."""

from calendar import isleap
from pathlib import Path

import hug

leap = hug.library.bind(isleap, year=int)


def identify(request):
    if request.authorization != "Demo synthetic-value":
        raise PermissionError
    account = Path("account").read_text()
    if account not in {"Ada", "Lin"}:
        raise PermissionError
    return account


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    Path("opened").touch()
    return hug.form(
        leap,
        button="Check leap year",
        clear_on_success=["year"],
        focus_on_success="year",
    )
