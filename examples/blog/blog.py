"""A journal with two read-only pages and one shared layout."""

from dataclasses import dataclass
from datetime import date

import hug


@dataclass(frozen=True)
class Entry:
    day: str
    title: str
    text: str


entries = [
    Entry(
        "2026-04-08",
        "The heron’s second try",
        "I watched a heron miss a fish this morning. It stood with its beak open "
        "for a moment, as if surprised. Then it folded itself back into the same "
        "patient shape. I had time to finish my coffee before it struck again. "
        "This time a little silver line travelled down its neck.",
    ),
    Entry(
        "2026-04-15",
        "A pocket full of glass",
        "There’s a strip of shingle below the old steps where the tide sorts "
        "things by size. Today it held a row of green glass, every piece smaller "
        "than my thumbnail. I picked up seven before I found one with a letter "
        "on it, the raised curve of an R.",
    ),
    Entry(
        "2026-04-22",
        "The sound under the pier",
        "At low water the pier makes a hollow knocking sound. For weeks I blamed "
        "a loose board. Today I crouched at the end of the slipway and saw a "
        "single mussel shell on a strand of weed. Each little wave lifted it "
        "just high enough to tap the wood.",
    ),
]


@hug.page("/", template="home.html")
def home():
    return {
        "title": "Notes from the inlet",
        "entries": sorted(entries, key=lambda entry: entry.day, reverse=True),
    }


@hug.page("/about", template="about.html")
def about():
    first_day = min(date.fromisoformat(entry.day) for entry in entries)
    return {"title": "About the journal", "since": first_day.strftime("%B %Y")}


hug.assets("/assets", directory="assets")
