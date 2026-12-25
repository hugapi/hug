"""A fixed two-book catalog. Test identities only, never expose this server."""

from threading import Lock

import hug

titles = {7: "Local History", 8: "Modern Gardens"}
permissions = {"Ada": {7, 8}, "Lin": {7}}
lock = Lock()


def identify(request):
    # Only a local test fixture can trust these invented headers.
    account = {"Demo Ada": "Ada", "Demo Lin": "Lin"}.get(request.authorization)
    if not account:
        raise PermissionError
    return account


def require_editor(book_id, actor):
    if book_id not in permissions.get(actor, ()):
        raise PermissionError


def rename(book_id: int, title: str, *, _actor):
    with lock:
        require_editor(book_id, _actor)
        if not title.strip():
            raise hug.InputError("title", "Enter a title.")
        titles[book_id] = title.strip()
    return f"Renamed book {book_id}."


# A form action receives the actor and submitted fields. Bind the resource
# here so there is no editable book ID in the form.
def rename_history(title: str, *, _actor):
    return rename(7, title, _actor=_actor)


def rename_gardens(title: str, *, _actor):
    return rename(8, title, _actor=_actor)


actions = {7: rename_history, 8: rename_gardens}


@hug.page("/books/{book_id}", provide={"_actor": identify})
def edit(book_id: int, *, _actor):
    with lock:
        require_editor(book_id, _actor)
        current = titles[book_id]
    return hug.column(
        hug.heading(f"Book {book_id}"),
        hug.text(f"Current title: {current}"),
        hug.form(actions[book_id], key="rename", button="Save title"),
    )
