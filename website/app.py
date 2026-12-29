"""Hug's public website. The matching wheel supplies the offline manual."""

import hug

hug.assets("/assets", directory="assets")


@hug.page("/", template="home.html")
def home():
    return {"title": "Hug 3 · Python, from function to application"}


@hug.page("/es", template="home.html")
def spanish():
    return {"title": "Hug 3 · De función a aplicación", "spanish": True}


@hug.page("/start", template="start.html")
def start():
    return {"title": "Your first page · Hug 3"}
