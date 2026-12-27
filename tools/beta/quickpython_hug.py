"""Print the opt-in Hug menu for QuickPython's QUICKPYTHON_PLUGINS setting."""

import json

MENU = {
    "menu": "Hug",
    "actions": [
        {"label": "Open in Hug Design", "command": ["hug", "design", "{file}"]},
        {"label": "Start Hug UI", "command": ["hug", "ui", "{name}"]},
        {
            "label": "Hug Run...",
            "command": ["hug", "run", "{file}:{arg}"],
            "prompt": "Function and arguments, e.g. calculate_shipping 10",
            "pause": True,
        },
        {
            "label": "Run registered command...",
            "command": ["hug", "run", "{file}"],
            "prompt": "Registered command and arguments (blank for file default)",
            "pause": True,
        },
    ],
}


if __name__ == "__main__":
    print(json.dumps(MENU, indent=2))
