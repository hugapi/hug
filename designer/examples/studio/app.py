"""A public print studio schedule with fictional classes and no sign-in."""

from typing import Literal

import hug

hug.site(
    navigation=[("Workshops", "/"), ("Open studio", "/studio")],
    accent="#245c90",
    font="serif-headings",
    spacing="comfortable",
)


def workshops(*, process: Literal["Any", "Relief", "Screen"] = "Any"):
    classes = [
        ("Tuesday · 18:00", "Two-colour linocut", "Relief"),
        ("Thursday · 17:30", "Botanical posters", "Screen"),
        ("Saturday · 10:00", "Woodblock textures", "Relief"),
    ]
    return [
        {"time": time, "workshop": title, "process": method}
        for time, title, method in classes
        if process in ("Any", method)
    ]


def schedule(*, title: str):
    """Designer: List public workshops by printing process."""
    return hug.column(
        hug.heading(title, level=2),
        hug.table(
            workshops,
            key="classes",
            columns=["time", "workshop", "process"],
            filters=["process"],
        ),
    )


def visitor_note(*, detail: str):
    """Designer.detail: Give directions for this visit."""
    return hug.column(hug.heading("Before you visit", level=2), hug.text(detail))


@hug.page("/")
def welcome():
    return hug.column(
        hug.heading("Tidepool Print Studio"),
        hug.text("Small classes in relief and screen printing by the harbour."),
        schedule(title="This week at the press"),
        visitor_note(detail="All materials are included. Wear clothes you can ink."),
    )


@hug.page("/studio")
def studio():
    return hug.column(
        hug.heading("Open studio"),
        hug.text("Members can use the press between classes from 10:00 to 16:00."),
        visitor_note(detail="Bring your own paper and check in at the blue door."),
        schedule(title="When the presses are in use"),
    )
