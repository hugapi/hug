"""Shot lengths in seconds. Captions describe motion and carry the argument."""

import json
import re
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]
ART = SITE / "assets"
DATA = json.loads((ART / "changes.js").read_text().split(" = ", 1)[1].strip()[:-1])
VIEWS = re.findall(r"\('([A-Za-z]+)',", (SITE / "templates/views.html").read_text())
BASE = DATA[""]["source"].splitlines()
EXPRESS = DATA["express"]
DIFF = EXPRESS["diff"]
OLD = DATA[""]["rows"]["4"][0]
CLI, HTTP, MCP = EXPRESS["rows"]["4+"]
RUN = "hug run app.py shipping 4 --express"
POST = '{"weight": 4, "express": true}'
SHOTS = {
    "ask": (
        5,
        "A developer asks for a shipping calculator. A koala reaches for a parcel.",
    ),
    "pile": (6, "Illustration. Files pile up faster than the koala can read them."),
    "pause": (4, "Pause. Which line sets the price?"),
    "plain": (
        7,
        "The ribbons untangle. One Python function multiplies weight by 1.25.",
    ),
    "unfold": (7, "Seven views unfold. The last ribbon is yours to extend."),
    "ordinary": (5, f"Recorded CLI. A four-kilogram parcel costs ${OLD}0."),
    "request": (6, "Add express for ten dollars. Keep ordinary delivery unchanged."),
    "diff": (
        10,
        "The agent proposes an optional Boolean. Only express adds ten dollars.",
    ),
    "predict": (
        6,
        "Predict the old call before approving. Does shipping four kilograms change?",
    ),
    "approve": (
        5,
        "The reviewer approves a preview. Light follows the edit. No purchase is authorized.",
    ),
    "cli": (5, f"CLI. Add --express and the recorded result is {CLI}."),
    "http": (5, f"HTTP. Post the same choice as JSON and receive {HTTP}."),
    "mcp": (
        6,
        f"MCP. A client discovers a Boolean and calls shipping. The recorded result is {CLI}.",
    ),
    "limits": (
        6,
        "Android illustration. Rebuild the experimental APK to run the changed Python offline.",
    ),
    "apps": (6, "Real examples. Low Tide, Seconds and Field notes."),
    "site": (5, "Hug built this website too. Static pages replay recorded runs."),
    "end": (6, "Build more. Understand everything. Try the change yourself."),
}
EDITS = {
    "launch": list(SHOTS.items()),
    "social": [
        (key, (length, SHOTS[key][1]))
        for key, length in zip(
            ["ask", "plain", "request", "diff", "approve", "cli", "end"],
            [3, 4, 4, 7, 3, 5, 4],
        )
    ],
    "web-cut": [
        (key, (length, SHOTS[key][1]))
        for key, length in zip(["request", "diff", "cli", "end"], [3, 5, 4, 3])
    ],
}
FORMS = {
    "CLI": ("Recorded command", RUN, CLI),
    "HTTP": ("Recorded POST /shipping", POST, HTTP),
    "MCP": ("Recorded tools/call · shipping", POST, MCP),
    "Web": (
        "Modeled Flutter form · CLI value",
        "hug web app.py",
        "Weight  4 kg     [x] Express     $15.00",
    ),
    "Desktop": (
        "Model only · native Flutter required",
        "hug ui app.py",
        "Weight  4 kg     [x] Express     $15.00",
    ),
    "TUI": (
        "Modeled terminal · CLI value",
        "hug tui app.py",
        "Weight  4 kg     [x] Express     $15.00",
    ),
    "Phone": (
        "Modeled offline form · rebuild APK",
        "hug build app.py --platform android",
        "Express   $15.00",
    ),
}
for name in VIEWS:
    label, command, result = FORMS[name]
    EDITS[name.lower()] = [
        ("view-" + name, (8, f"{name}. {label}. {command}. {result}"))
    ]

# Each chapter advances the same reproducible investigation.
LESSONS = [
    (
        "Start with the rule",
        "How much does a 4 kg parcel cost?",
        "app.py",
        BASE,
        "A float names the input. The application owns the rate.",
    ),
    (
        "Check the arithmetic",
        "Read the return before running it.",
        "Python",
        ["4 * 1.25", f"→ {OLD}"],
        "Keep a known answer to compare after the edit.",
    ),
    (
        "Try the terminal",
        "Save the two lines as app.py.",
        "Recorded CLI",
        ["$ hug run app.py shipping 4", OLD],
        "Hug converts the argument and prints the return.",
    ),
    (
        "Inspect the wire",
        "Start the local server with hug serve app.py.",
        "Recorded HTTP",
        ["POST /shipping", '{"weight": 4}', f"→ {OLD}"],
        "The response is a number. A client can multiply it.",
    ),
    (
        "Read discovery",
        "A local MCP client asks for tools/list.",
        "Recorded schema",
        ["shipping", "weight   number · required"],
        "Discovery describes a call. It does not grant permission.",
    ),
    (
        "Follow the client",
        "Call shipping through the stdio client.",
        "Recorded MCP",
        ["tools/call shipping", '{"weight": 4}', DATA[""]["rows"]["4"][2]],
        "The tool wraps the same number in a result field.",
    ),
    (
        "Ask for one change",
        "Add $10 for express. Keep existing prices.",
        "Request",
        ["shipping(4)                 ?", "shipping(4, express=True)   ?"],
        "Write down both predictions before reading on.",
    ),
    (
        "Inspect the proposal",
        "Read the default first.",
        "Python diff",
        DIFF,
        "False preserves calls that omit the option.",
    ),
    (
        "Trace both branches",
        "The fee is per parcel, not per kilogram.",
        "Python",
        ["4 * 1.25 + 0   → 5.0", "4 * 1.25 + 10  → 15.0"],
        "Multiplying the fee by weight would charge $45 instead.",
    ),
    (
        "Separate the decisions",
        "Reviewing a quote cannot buy postage.",
        "Review",
        [
            "Approve preview   → show new examples",
            "Decline           → keep original",
            "Undo              → return to review",
        ],
        "A purchase needs a fresh check of the payer and price.",
    ),
    (
        "Replay the old call",
        "The original CLI still works.",
        "Recorded CLI",
        ["$ hug run app.py shipping 4", EXPRESS["rows"]["4"][0]],
        "Existing callers can keep their command.",
    ),
    (
        "Turn on express",
        "A Boolean gets a switch.",
        "Recorded CLI",
        ["$ " + RUN, CLI],
        "Use --express alone. Do not append the word true.",
    ),
    (
        "Compare requests",
        "The server receives a JSON Boolean.",
        "Recorded POST /shipping",
        [POST, "→ " + HTTP],
        "Use true without quotes. Compare with the omitted field.",
    ),
    (
        "Review the schema",
        "Check the required fields again.",
        "Recorded MCP",
        [
            '"express": {"default": false,',
            '            "type": "boolean"}',
            '"required": ["weight"]',
        ],
        "An old client can still send only weight.",
    ),
    (
        "Ask the agent",
        "Use tools/call with the shipping arguments.",
        "Recorded MCP",
        [POST, "→ " + MCP],
        "A tool result can be checked against the CLI.",
    ),
    (
        "Try another weight",
        "Test the fee at the far end of the recording.",
        "Recorded CLI",
        [
            "shipping 20            → " + EXPRESS["rows"]["20"][0],
            "shipping 20 --express  → " + EXPRESS["rows"]["20+"][0],
        ],
        "The difference is still $10. Look for a per-kg error.",
    ),
    (
        "Inspect invalid input",
        "Send a word in place of a number.",
        "Recorded rejection",
        [
            'POST /shipping   {"weight": "oops"}',
            "HTTP 400",
            "CLI error  ·  MCP isError",
        ],
        "Input conversion failed. No price was returned.",
    ),
    (
        "Change the contract",
        "Choose the weight limit instead of express.",
        "Python",
        DATA["limit"]["source"].splitlines(),
        "Look for the change from a number to a string.",
    ),
    (
        "Find the boundary",
        "Test exactly 15, then one kilogram more.",
        "Recorded CLI",
        [
            "15 kg   → " + DATA["limit"]["rows"]["15"][0],
            "16 kg   → " + DATA["limit"]["rows"]["16"][0],
        ],
        "A client expecting a numeric response must handle refusal.",
    ),
    (
        "Review another request",
        "Start again from the original function.",
        "Recorded CLI",
        [
            "shipping 4                  → 5.0",
            "shipping 4 --international  → " + DATA["international"]["rows"]["4+"][0],
        ],
        "This proposal adds $18 once. It does not include express.",
    ),
    (
        "Read the terminal view",
        "A keyboard user selects a weight and an option.",
        "Modeled TUI",
        list(FORMS["TUI"][1:]),
        "This illustration uses the CLI result. Try the real host locally.",
    ),
    (
        "Check the browser",
        "The original form was captured in Flutter.",
        "Recorded baseline",
        ["parcel.png"],
        "The review uses HTML controls for the proposed edit.",
    ),
    (
        "Check the desktop",
        "Native forms require a matching Flutter client.",
        "Modeled desktop",
        list(FORMS["Desktop"][1:]),
        "The picture here replays a recorded CLI result.",
    ),
    (
        "Rebuild for Android",
        "The experimental APK bundles the entire Python file.",
        "Modeled offline form",
        ["weight = 4", "express = True   → $15.00"],
        "Review the file and rebuild after every change.",
    ),
    (
        "Add your own ribbon",
        "Imagine a scale with a one-line display.",
        "Extension sketch",
        ["QUOTE 5.00", "unknown operation → refuse"],
        "Register and enable a protocol before invoking it.",
    ),
    (
        "Follow the recording",
        "Recreate the fixtures with the installed wheel.",
        "Trusted build",
        ["python website/record_changes.py", "→ assets/changes.js"],
        "The recorder compares CLI, HTTP and MCP before writing.",
    ),
    (
        "Inspect the export",
        "The page function supplies template data.",
        "website/app.py",
        [
            '@hug.page("/change", template="change.html")',
            "def change():",
            '    return {"title": "Ask for a change · Hug 3"}',
        ],
        "The visitor gets a static replay. There is no Python server.",
    ),
    (
        "Build it locally",
        "Use a fresh output directory.",
        "Development wheel",
        ["hug build website --static", "python website/verify.py"],
        "The verifier compares two exports and checks local links.",
    ),
    (
        "Hand off the decision",
        "What if every quote bought a label?",
        "Review exercise",
        ["Retry after a timeout?", "Who can pay?", "Which address leaves the service?"],
        "Decline until authority and recovery are explicit.",
    ),
    (
        "Measure carefully",
        "Can a new maintainer predict all of that?",
        "Evidence",
        [
            "Working changes  ·  count failures",
            "Tokens            ·  include the guide",
            "Understanding     ·  ask people",
        ],
        "Our local completions did not measure human comprehension.",
    ),
    (
        "Take the next turn",
        "Open Ask for a change. Pick a different view.",
        "Your turn",
        ["Predict   →   inspect   →   decide", "Share the link with the same weight."],
        "Try a decline and undo it. Check that the old call still works.",
    ),
]
EDITS["walkthrough"] = [
    (f"lesson-{i}", (10, f"{title}. {prompt} {note}"))
    for i, (title, prompt, _, _, note) in enumerate(LESSONS)
]
