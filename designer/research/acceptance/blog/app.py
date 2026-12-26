"""Night shift, a fictional journal from an orchard after dark."""

import hug


def entry(*, headline: str, dateline: str, story: str):
    return hug.column(
        hug.heading(headline, level=2),
        hug.text(dateline),
        hug.text(story),
        hug.text("Field notes by Kit Lark."),
    )


@hug.page("/", title="Night shift | Orchard journal")
def journal():
    return hug.column(
        hug.heading("Night shift"),
        hug.text("A notebook from the orchard after dark."),
        entry(
            headline="An owl on the gate",
            dateline="6 December",
            story="A barn owl dipped from the gate and flew off with a mouse.",
        ),
    )


@hug.page("/about")
def about():
    return hug.column(
        hug.heading("About the orchard"),
        hug.text("Our volunteers care for forty pear trees and a row of old apples."),
        hug.heading("A note for visitors", level=2),
        hug.text("Please stay on the path. The long grass shelters nesting birds."),
    )
