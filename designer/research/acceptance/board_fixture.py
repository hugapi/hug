"""Shared expected files and requests for the two installed board editors."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from layout_edits import EDITS
from test_creation import BOARD_PAGE, POSTS

ENTRY = (
    BOARD_PAGE.replace(b"composer", b"create_post_form")
    .replace(b'"Share"', b'"Share a post"')
    .replace(b'"Post board"', b'"Neighborhood board"')
    .replace(b"page_size=2,", b"page_size=20,")
)

START = {"app.py": ENTRY.decode(), "posts.py": POSTS.decode()}
# Match the study cards to the actual names and existing caption produced
# by the two-module tutorial, without changing the behavior requested.
STEPS = EDITS.copy()
STEPS[2] = ('"Neighborhood board"', '"Dispatches"')
STEPS[3] = ('button="Share a post"', 'button="Share"')
STEPS[6] = tuple(part.replace("composer,", "create_post_form,") for part in STEPS[6])
LAYOUT = {3: "Dispatches", 4: "Share", 7: "Please use fictional data."}
TABLE = (2, 5, 6, 10)
