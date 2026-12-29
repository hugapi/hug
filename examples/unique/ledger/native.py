"""Build the standalone entry screen from the same transaction validator."""

import json
import subprocess
from pathlib import Path

import hug
from hug.surface import document, inferred, save

facts = json.loads(
    subprocess.check_output(
        ["hug", "inspect", "app.py:record", "--presentation", "--json"]
    )
)
entry = inferred(facts, action="/api/record")
amount = next(item for item in entry["fields"] if item["name"] == "cents")
amount.update(
    label="Amount (USD)", control="currency", hint="Use a minus sign for expenses"
)
screen = document(
    "ledgerentry",
    "Ledger · New entry",
    hug.column(
        hug.text("LEDGER   /   TRANSACTIONS"),
        hug.heading("New entry"),
        entry,
    ),
    app_id="org.hugtrial.ledgerentry",
    tokens={
        "paper": "#f3f7f4",
        "ink": "#143228",
        "accent": "#09694d",
        "darkPaper": "#10291f",
        "darkInk": "#f2f8f5",
        "darkAccent": "#87e4b3",
        "gap": "20px",
        "icon": "angle",
    },
)
destination = Path("entry")
destination.mkdir()
save(screen, destination / "surface.json")
