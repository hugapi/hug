"""Hug's public website. The matching wheel supplies the offline manual."""

import hug

hug.assets("/assets", directory="assets")


@hug.page("/", template="home.html")
def home():
    return {"title": "hug everything. · Hug 3 for Python"}


@hug.page("/es", template="home.html")
def spanish():
    return {"title": "hug everything. · Hug 3 para Python", "spanish": True}


@hug.page("/start", template="start.html")
def start():
    return {"title": "Your first page · Hug 3"}


@hug.page("/showcase", template="showcase.html")
def showcase():
    return {"title": "Showcase · Hug 3"}


@hug.page("/mcp", template="mcp.html")
def mcp():
    return {"title": "A local MCP tool · Hug 3"}


@hug.page("/migration", template="migration.html")
def migration():
    return {"title": "Moving from Hug 2 · Hug 3"}


@hug.page("/stdlib", template="stdlib.html")
def stdlib():
    return {"title": "Explore the standard library · Hug 3"}


@hug.page("/roadmap", template="roadmap.html")
def roadmap():
    return {"title": "Roadmap and HOPEs · Hug 3"}


@hug.page("/built", template="built.html")
def built():
    return {"title": "Built with Hug · Hug 3"}


@hug.page("/extend", template="extend.html")
def extend():
    return {"title": "Make your own interface · Hug 3"}


@hug.page("/phone", template="phone.html")
def phone():
    return {"title": "A native Android calculator · Hug 3"}


@hug.page("/handbook", template="handbook.html")
def handbook():
    return {"title": "Search the manual and try examples · Hug 3"}


@hug.page("/change", template="change.html")
def change():
    return {"title": "Ask for a change · Hug 3"}


@hug.page("/es/change", template="change.html")
def cambio():
    return {
        "title": "Pide un cambio · Hug 3",
        "spanish": True,
    }


@hug.page("/evidence", template="evidence.html")
def evidence():
    return {"title": "What did a working change cost? · Hug 3"}


@hug.page("/film", template="film.html")
def film():
    return {"title": "Build more. Understand everything. · Hug 3"}


@hug.page("/records", template="records.html")
def records():
    return {"title": "Trial records · Hug 3"}
