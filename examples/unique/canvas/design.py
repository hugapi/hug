import hug
from hug.surface import document, node, save


@hug.component
def project(title, workspace):
    return hug.column(
        hug.text("CANVAS   /   PROJECT 08"), hug.heading(title), workspace
    )


cards = [
    {
        "title": "Walk the shoreline",
        "detail": "Scout the north cove at low tide.",
        "x": 2,
        "y": 4,
    },
    {
        "title": "Collect field recordings",
        "detail": "Waves, wind and the ferry bell.",
        "x": 98,
        "y": 45,
    },
    {
        "title": "Edit the first cut",
        "detail": "Keep it under three minutes.",
        "x": 2,
        "y": 88,
    },
]
save(
    document(
        "canvas",
        "Field trip",
        project("Field trip", node("board", key="trip", items=cards)),
        app_id="org.hugtrial.canvas",
        tokens={"icon": "panels", "paper": "#f2f3eb", "accent": "#4140c9"},
    ),
    "surface.json",
)
