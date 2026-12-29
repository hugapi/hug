import hug
from hug.surface import document, node, save

save(
    document(
        "bloom",
        "Bloom",
        hug.column(
            hug.text("THE WINDOW GARDEN   /   CARE JOURNAL"),
            hug.heading("Bloom"),
            node(
                "album",
                key="plants",
                items=[
                    {
                        "title": "Monstera · leaf study",
                        "date": "2027-01-05",
                        "photo": "leaf.jpg",
                    }
                ],
            ),
        ),
        app_id="org.hugtrial.bloom",
        tokens={
            "icon": "leaf",
            "paper": "#e5eadb",
            "ink": "#233925",
            "accent": "#39592d",
            "font": "Georgia, serif",
        },
    ),
    "surface.json",
)
