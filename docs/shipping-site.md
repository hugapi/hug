# Give the shipping calculator a second page

Start in an empty directory with Hug 3 installed. Save this as `file.py`.

```python
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
```

Run `hug ui --web calculate_shipping`. Enter 10 and compare the domestic quote
of 12.5 with the international quote of 45. Stop the server with
Ctrl+C in the terminal.

## Add a packing guide

Keep `file.py` as it is. Save this beside it as `app.py`.

```python
from file import calculate_shipping

import hug

hug.site(
    navigation=[("Quote", "/"), ("Packing guide", "/packing")],
    accent="#245c90",
    font="serif-headings",
)


def pickup_note():
    return hug.text("Weekday pickup closes at 4 pm.")


@hug.page("/")
def quote():
    return hug.column(
        hug.heading("Shipping calculator"),
        hug.text("Enter the weight in kilograms, including the box."),
        hug.form(calculate_shipping, button="Calculate shipping"),
        pickup_note(),
    )


@hug.page("/packing")
def packing():
    return hug.column(
        hug.heading("Packing guide"),
        hug.text("Choose a sturdy box. Fill any gaps so the contents stay in place."),
        hug.text("Seal the box before weighing it. Round up to the nearest gram."),
        pickup_note(),
    )
```

Both pages are public to anyone who can reach this server. Placing the
function in a form lets visitors run it. These are example rates and
calculating a quote places no order.

```sh
hug check --strict app.py
hug dev app.py
```

The check reads source. Starting the development server runs Python,
so use a project you trust. Open the local URL it prints and follow
**Packing guide**. Change 4 pm to 5 pm in `pickup_note`, save and
refresh. Check the **Quote** page too. Both pages use that one line.

## Add express delivery

Replace the contents of `file.py` with this version.

```python
from typing import Literal


def calculate_shipping(
    weight: float,
    international: bool = False,
    *,
    speed: Literal["standard", "express"] = "standard",
) -> float:
    """Calculate the cost of shipping a package."""
    base = weight * (4.50 if international else 1.25)
    return base + (8 if speed == "express" else 0)
```

Refresh the quote page. Choose express and international for 10 kg.
You should see 53.0. Leave `app.py` alone. In a second terminal in
the same directory, try the same change from the command line.

```sh
hug run calculate_shipping 10 --international --speed express
hug run calculate_shipping 10 --speed overnight
```

The second command rejects the unknown speed. Omitting the speed keeps
the original rates. Try adding a stray `[` after `weight: float` and
saving. The development server stops serving quotes while the source
is broken. Remove the bracket, save and refresh to recover.
