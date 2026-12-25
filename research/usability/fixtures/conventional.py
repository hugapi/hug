"""Facilitator reference. Copy examples/express/file.py alongside this file."""

import argparse
from dataclasses import dataclass
from typing import Annotated, Literal, get_args

from file import calculate_shipping

Speed = Literal["standard", "express"]


@dataclass
class Quote:
    weight: float
    international: bool = False
    speed: Speed = "standard"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weight", type=float)
    parser.add_argument("--international", action="store_true")
    parser.add_argument("--speed", choices=get_args(Speed), default="standard")
    print(calculate_shipping(**vars(parser.parse_args())))
else:
    from fastapi import Depends, FastAPI
    from fastapi.responses import HTMLResponse

    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def home():
        return '<a href="/calculator">Calculate shipping</a>'

    @app.get("/calculator", response_class=HTMLResponse)
    def calculator():
        choices = "".join(f"<option>{speed}</option>" for speed in get_args(Speed))
        return f"""<!doctype html><html lang="en"><title>Shipping</title>
        <main><h1>Calculate shipping</h1>
        <form action="/quote">
          <label>Weight <input name="weight" type="number" step="any" required></label>
          <label><input name="international" type="checkbox"> International</label>
          <label>Speed <select name="speed">{choices}</select></label>
          <button>Calculate shipping</button>
        </form></main></html>"""

    @app.get("/quote", response_class=HTMLResponse)
    def quote(inputs: Annotated[Quote, Depends()]):
        amount = calculate_shipping(**vars(inputs))
        return f'<output>{amount}</output> <a href="/calculator">Another quote</a>'

    @app.post("/calculate_shipping")
    def api(inputs: Quote):
        return calculate_shipping(**vars(inputs))
