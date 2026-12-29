import hug
from hug.surface import document, node, save

stories = [
    {
        "title": "The shore at half speed",
        "alt": "Vermilion sun above black tidal bands",
        "paragraphs": [
            "At the end of the ferry slip a boy was trying to draw a wave. Each time he looked down at the page, the subject slipped away.",
            "His sister held a piece of tracing paper against the glass. She marked the waterline every minute. By the time we docked she had drawn a small mountain range.",
        ],
    },
    {
        "title": "A pocket of weather",
        "alt": "A green sun rising over curves of dark water",
        "paragraphs": [
            "Our town has a rain gauge at the post office and another on the roof of the school. The two have never agreed.",
            "Between them stands a cedar broad enough to keep a dozen bicycles dry. On my walk home, I always check the one beneath the tree.",
        ],
    },
]
save(
    document(
        "ink",
        "Ink · Coastal dispatches",
        hug.column(hug.heading("INK / 04"), node("story", items=stories)),
        app_id="org.hugtrial.ink",
        tokens={
            "icon": "tide",
            "paper": "#f7eddb",
            "ink": "#202a2d",
            "accent": "#9a321d",
            "font": "Georgia, serif",
        },
        description="Two illustrated essays about tides, weather and drawing on the coast.",
    ),
    "surface.json",
)
