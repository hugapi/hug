"""Synthetic reporter and triage views with separate providers."""

import hug
from desk import mine, queue, reporter, reviewer, submit, update

__all__ = ["reports", "triage"]


@hug.page("/", provide={"_actor": reporter})
def reports(*, _actor):
    new_report = hug.form(
        submit,
        button="Open report",
        clear_on_success=["title", "contact"],
        focus_on_success="title",
    )
    return hug.column(
        hug.heading("My reports"),
        hug.text("Use a short title. Contact details stay out of the queue."),
        new_report,
        hug.table(
            mine,
            columns=["number", "title", "status", "revision"],
            page_size=10,
            refresh_on=new_report.success,
        ),
    )


@hug.page("/triage", provide={"_actor": reviewer})
def triage(*, _actor):
    change = hug.form(update, button="Update status")
    return hug.column(
        hug.heading("Review queue"),
        hug.text("Use the number and revision from the row you reviewed."),
        hug.table(
            queue,
            columns=["number", "title", "status", "revision"],
            page_size=10,
            refresh_on=change.success,
        ),
        change,
    )
