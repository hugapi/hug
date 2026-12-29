"""Run with hug dev app.py from this folder."""

from inventory import app

import hug

hug.mount(app)
