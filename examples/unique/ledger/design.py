import json
import subprocess

import hug
from hug.surface import calculation, document, inferred, save

facts = json.loads(
    subprocess.check_output(
        ["hug", "inspect", "app.py:record", "--json", "--presentation"]
    )
)
form = inferred(facts, action="/api/record")
for field in form["fields"]:
    if field["name"] == "cents":
        field.update(control="currency", label="Amount (USD)")
rows = [
    {"label": "Illustration", "cents": 180000},
    {"label": "Paper", "cents": -16000},
    {"label": "Studio rent", "cents": -46000},
]


@hug.component
def journal(header, entry, *, variant="register"):
    return hug.column(
        header,
        {**entry, "kind": variant, "items": rows, "persist": True, "currency": "USD"},
        calculation(
            "Plan a print run",
            key="estimate",
            inputs={
                "copies": {"label": "Copies", "min": 1, "max": 200, "initial": 40},
                "price": {
                    "label": "Price per print (USD)",
                    "min": 5,
                    "max": 100,
                    "initial": 30,
                },
                "cost": {
                    "label": "Cost per print (USD)",
                    "min": 1,
                    "max": 60,
                    "initial": 12,
                },
            },
            outputs={
                "Sales (USD)": ["*", "copies", "price"],
                "Margin (USD)": ["*", "copies", ["-", "price", "cost"]],
            },
        ),
    )


save(
    document(
        "ledger",
        "Ledger",
        journal(hug.heading("Studio ledger"), form),
        app_id="org.hugtrial.ledger",
        tokens={
            "icon": "angle",
            "paper": "#102d36",
            "ink": "#f5faf3",
            "accent": "#87e4b3",
            "gradient": "linear-gradient(135deg, #102d36, #164747)",
            "hover": "#b5f1cf",
            "focus": "#ffcd8f",
            "radius": "12px",
            "border": "1px",
            "shadow": "0px 3px 6px #081d25",
            "duration": "140ms",
        },
    ),
    "surface.json",
)
