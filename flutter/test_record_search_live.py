"""Search the current projection without dispatching another read or write."""

import argparse
import runpy
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

helpers = runpy.run_path(str(Path(__file__).with_name("test_browser.py")))
session, frames = helpers["session"], helpers["frames"]

SOURCE = """from dataclasses import dataclass, field

@dataclass
class Activity:
    title: str
    author: str
    _internal: str = field(default="private-example", init=False)

_activities: list[Activity] = [Activity("Pottery","Zigzag"),Activity("Painting","Rae")]

def create_activity(activity: Activity):
    _activities.append(activity)

def activities() -> list[Activity]:
    return _activities
"""

SETTINGS = """[visual."activities.py"]
version=1
members=["activities.py:create_activity","activities.py:activities"]
[visual."activities.py".results."activities.py:activities"]
shared = { kind="table", fields=["title"], search=true }
"""


def exercise(browser, launcher, work):
    (work / "activities.py").write_text(SOURCE)
    (work / "hug.layout.toml").write_text(SETTINGS)
    with session(browser, [launcher, "hug", "web"], work, "activities.py", 390) as (
        page,
        actions,
    ):

        def text(value):
            return page.locator("flt-semantics").get_by_text(value, exact=False).first

        field = page.get_by_role(
            "textbox", name="Search this page · Activities", exact=True
        )
        expect(text("Pottery")).to_be_attached()
        expect(field).to_be_enabled()
        for query in ("Zigzag", "private-example", "PoTt"):
            field.click(timeout=4000)
            expect(field).to_be_focused()
            frames(page)
            page.keyboard.press("Control+a")
            page.keyboard.type(query, delay=35)
            expect(field).to_have_value(query)
            expect(
                page.get_by_role(
                    "group",
                    name="1 of 2 on this page"
                    if query == "PoTt"
                    else "No matches on this page.",
                )
            ).to_be_attached()
            expect(text("Painting")).not_to_be_attached()
        page.set_viewport_size({"width": 1040, "height": 920})
        frames(page)
        expect(field).to_have_value("PoTt")
        page.get_by_role("button", name="Clear search").click(timeout=4000)
        expect(text("Painting")).to_be_attached()
        expect(text("Pottery")).to_be_attached()
        # After Clear the DOM alone can show the next query. Check the rows too.
        field.click(timeout=4000)
        expect(field).to_be_focused()
        frames(page)
        page.keyboard.type("Paint", delay=35)
        expect(field).to_have_value("Paint")
        expect(text("Pottery")).not_to_be_attached()
        expect(text("Painting")).to_be_attached()
        expect(page.get_by_role("group", name="1 of 2 on this page")).to_be_attached()
        # Tab from the query to Clear. Enter should return focus to search.
        page.keyboard.press("Tab")
        frames(page)
        page.keyboard.press("Enter")
        expect(field).to_have_value("")
        expect(text("Pottery")).to_be_attached()
        frames(page)
        page.keyboard.type("Pott", delay=45)
        expect(field).to_have_value("Pott")
        expect(text("Painting")).not_to_be_attached()
        assert actions == ["open", "read"], actions


def resize(browser, launcher, work):
    """Keep a draft and a local query through both sides of the 600px boundary."""
    settings = """[modules."activities.py"]
layout="stack"
[visual."activities.py"]
version=1
blocks=[
  { id="create", kind="tool", target="activities.py:create_activity", min_width=450, max_width=500, variants={narrow={width="auto",height=290},wide={width={max=558},height="auto"}} },
  { id="list", kind="tool", target="activities.py:activities", variants={narrow={width=310},wide={width=520}} }
]
[visual."activities.py".results."activities.py:activities"]
shared = {kind="table", fields=["title"], search=true}
"""
    (work / "activities.py").write_text(SOURCE)
    (work / "hug.layout.toml").write_text(settings)
    with session(browser, [launcher, "hug", "web"], work, "activities.py", 1040) as (
        page,
        actions,
    ):
        title = page.get_by_role(
            "textbox", name="Activity · Title (required)", exact=True
        )
        search = page.get_by_role(
            "textbox", name="Search this page · Activities", exact=True
        )
        expect(search).to_be_enabled()
        for control, draft in [(title, "Unsent practice"), (search, "Pott")]:
            control.click(timeout=4000)
            frames(page)
            page.keyboard.type(draft, delay=35)
            sizes = []
            for width in (1040, 390, 599, 600, 1040):
                page.set_viewport_size({"width": width, "height": 1024})
                frames(page)
                frames(page)
                expect(control).to_be_focused()
                expect(control).to_have_value(draft)
                expect(title).to_have_value("Unsent practice")
                sizes.append(
                    [round(c.bounding_box()["width"]) for c in (title, search)]
                )
            # Compare deltas so that theme padding and borders can change.
            assert sizes[0] == sizes[-1] and sizes[0][0] > sizes[1][0] + 100, sizes
            assert abs(sizes[0][1] - sizes[1][1] - (520 - 310)) < 4, sizes
            assert sizes[1][1] == sizes[2][1] and sizes[3][1] == sizes[0][1], sizes
            assert actions == ["open", "read"], actions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
        tempfile.TemporaryDirectory() as scratch,
    ):
        exercise(browser, args.launcher.resolve(), Path(scratch))
        resize(browser, args.launcher.resolve(), Path(scratch))
    print(
        "Local search matched only displayed titles, with one initial read and no writes."
    )
