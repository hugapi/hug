import hug
from hug.surface import document, node, save

save(
    document(
        "pulse",
        "Pulse",
        hug.column(
            hug.text("PULSE   /   LOCAL HOST"),
            hug.heading("System load"),
            node("feed", action="/api/sample", unit="1 min average", scale="adaptive"),
        ),
        app_id="org.hugtrial.pulse",
        tokens={
            "icon": "wave",
            "paper": "#101215",
            "ink": "#effff1",
            "accent": "#8aff8c",
            "font": "monospace",
        },
    ),
    "surface.json",
)
