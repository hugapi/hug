import hug
from hug.surface import document, node, save

notes = [
    {
        "title": "The winter garden",
        "body": "**Plant garlic** before the first frost.\n\nLeave the seed heads for the finches.",
    },
    {"title": "Reading list", "body": "A field guide to the coastal ranges."},
]
save(
    document(
        "pocket",
        "Pocket",
        hug.column(hug.heading("Pocket"), node("notebook", key="notes", items=notes)),
        app_id="org.hugtrial.pocket",
        tokens={
            "icon": "note",
            "paper": "#fcf6ec",
            "accent": "#8c3823",
            "font": "Georgia, serif",
        },
    ),
    "surface.json",
)
