"""Compose the visit form without importing the service."""

import json
import subprocess
from pathlib import Path

import hug
from hug.surface import document, inferred, save

facts = json.loads(
    subprocess.check_output(
        ["hug", "inspect", "visit.py:care_visit", "--json", "--presentation"]
    )
)
project = Path("visit")
project.mkdir(exist_ok=True)
save(
    document(
        "visit",
        "Bloom · Care visit",
        hug.column(
            hug.text("BLOOM   /   WINDOW GARDEN"),
            hug.heading("Plan a care visit"),
            hug.text(
                "Choose a finish after the start to count full minutes for watering."
            ),
            inferred(facts, action="/api/visit"),
        ),
        app_id="org.hugtrial.visit",
        tokens={
            "icon": "leaf",
            "paper": "#edf1e5",
            "ink": "#233925",
            "accent": "#39592d",
            "font": "Georgia, serif",
            "radius": "12px",
        },
    ),
    project / "surface.json",
)
