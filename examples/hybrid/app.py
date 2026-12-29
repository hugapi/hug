"""Public HTML and two routes that stay on the server."""

import os

import hug


@hug.page("/")
def home():
    return hug.html(
        '<h1>Field office</h1><a href="/account">My account</a>'
        '<form action="/contact" method="post"><label>Message '
        '<input name="message" required></label><button>Send</button></form>'
    )


@hug.post("/contact")
def contact(message: str):
    return {"received": len(message)}


def identify(request):
    key = os.environ.get("FIELD_OFFICE_KEY")
    if not key or request.authorization != f"Bearer {key}":
        raise PermissionError
    return "Field editor"


@hug.page("/account", provide={"_actor": identify})
def account(*, _actor):
    return hug.heading(f"Welcome, {_actor}")
