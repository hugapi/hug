"""Fictional pages for checking explicit same-provider navigation."""

from pathlib import Path

import hug

Path("loaded").touch()


def identify(request) -> str:
    with Path("checks").open("a") as log:
        print("check", file=log)
    if request.authorization != "fictional" or Path("revoked").exists():
        raise PermissionError
    return "June" if Path("changed").exists() else "Ari"


def manager(request) -> str:
    Path("other-provider").touch()
    raise PermissionError


def save_note(note: str, *, _actor: str) -> str:
    Path("called").touch()
    return "Saved"


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(
        hug.heading("Repair desk"),
        hug.form(save_note, key="note", button="Save note"),
        hug.link("View history", "/history"),
        hug.link("Manager", "/private"),
    )


@hug.page("/history", provide={"_actor": identify})
def history(*, _actor):
    return hug.column(hug.heading("Repair history"), hug.text("Parts ordered"))


@hug.page("/private", provide={"_actor": manager})
def private(*, _actor):
    return hug.column(hug.heading("Other department"))
