"""Facilitator reference. Copy examples/express/file.py alongside this file."""

from file import calculate_shipping

import hug

hug.ui("/calculator")(calculate_shipping)
hug.post("/calculate_shipping")(calculate_shipping)


@hug.page("/")
def home():
    return hug.html('<a href="/calculator">Calculate shipping</a>')
