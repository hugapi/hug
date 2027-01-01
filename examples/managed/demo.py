"""Run with hug run demo.py add 1 2 or uvicorn demo:app --port 8080."""

import sys

import hug
from hug.asgi import Application


@hug.managed()
@hug.cli()
@hug.mcp()
@hug.web()
@hug.ui()
@hug.tui()
@hug.get("/add")
def add(a: int, b: int) -> int:
    """Add two whole numbers."""
    return a + b


app = Application(sys.modules[__name__], host="127.0.0.1:8080")
