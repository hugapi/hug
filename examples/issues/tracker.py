"""A private inbox for the two disposable accounts in issues.py."""

from typing import Annotated

from issues import _current_user, create_issue, list_issues

import hug

__all__ = []


def open_issue(title: Annotated[str, hug.NonEmpty()], *, _actor: str):
    # The browser needs confirmation, not the issue ID returned by the API.
    create_issue(title, _actor=_actor)


def my_issues(*, _actor: str):
    return list_issues(_actor=_actor)[::-1]


@hug.page("/", provide={"_actor": _current_user})
def tracker(*, _actor: str):
    composer = hug.form(
        open_issue,
        button="Open issue",
        clear_on_success=["title"],
        focus_on_success="title",
    )
    return hug.column(
        hug.heading("Issue tracker"),
        composer,
        hug.table(
            my_issues,
            columns=["title", "status", "revision"],
            page_size=5,
            refresh_on=composer.success,
        ),
    )
