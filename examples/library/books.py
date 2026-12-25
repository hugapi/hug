"""Loopback demo only. Anyone can impersonate either fictional editor."""

from functools import partial
from threading import Lock

import hug

permissions = {"Ada": {7, 8}, "Lin": {7}}
titles = {
    7: [{"title": "Local History", "editor": "Catalog"}],
    8: [{"title": "Modern Gardens", "editor": "Catalog"}],
}
lock = Lock()


def identify(request):
    account = {"Demo Ada": "Ada", "Demo Lin": "Lin"}.get(request.authorization)
    if not account:
        raise PermissionError
    return account


def require_editor(book_id, actor):
    if book_id not in permissions.get(actor, ()):
        raise PermissionError


def rename(title: str, *, _book_id, _actor):
    with lock:
        require_editor(_book_id, _actor)
        if not title.strip():
            raise hug.InputError("title", "Enter a title.")
        latest = {"title": title.strip(), "editor": _actor}
        titles[_book_id] = [latest, *titles[_book_id][:2]]
    return "Title saved."


def history(*, _book_id, _actor, cursor, limit):
    with lock:
        require_editor(_book_id, _actor)
        return hug.Page(titles[_book_id][:limit])


@hug.page("/", provide={"_actor": identify})
def library(*, _actor):
    return hug.column(
        hug.heading(f"Library for {_actor}"),
        *(hug.link(f"Book {n}", book, book_id=n) for n in sorted(permissions[_actor])),
    )


@hug.page("/books/{book_id}", provide={"_actor": identify})
def book(book_id: int, *, _actor):
    require_editor(book_id, _actor)
    editor = hug.form(partial(rename, _book_id=book_id), button="Save title")
    return hug.column(
        hug.heading(f"Book {book_id}"),
        hug.link("Library", library),
        editor,
        hug.heading("Recent titles, newest first", level=2),
        hug.table(
            partial(history, _book_id=book_id),
            columns=["title", "editor"],
            page_size=3,
            refresh_on=editor.success,
        ),
    )
