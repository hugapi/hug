"""Check an installed standalone app. Use Playwright Python with --chromium
or system Python and --native for an isolated KWin and AT-SPI session.
"""

import argparse
import runpy
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = """\
from dataclasses import dataclass
from typing import Annotated, Literal
import hug

@dataclass
class Task:
    title: str
    station: str

_tasks = [Task("Plane rail", "Bench"), Task("Turn bowl", "Lathe")]

def _mark(event):
    with open("calls", "a") as log:
        print(event, file=log)

def record(title: Annotated[str, hug.NonEmpty()]):
    _mark("record")
    _tasks.insert(0, Task(title, "Bench"))
    return "Recorded."

def recent(*, station: Literal["All", "Bench", "Lathe"] = "All") -> list[Task]:
    _mark(station)
    return [t for t in _tasks if station == "All" or t.station == station]

hug.refresh(recent, after=record)
"""
FILTER = "Station · Recent"
APPLY = "Apply filters · Recent"


def exercise(root, click, choose, visible, absent, rejected, enter, resize=None):
    def calls(*events):
        actual = (root / "calls").read_text().splitlines()
        assert actual == list(events), actual

    visible("Plane rail")
    visible("Turn bowl")
    choose("All", "Bench")
    click(APPLY)
    absent("Turn bowl")
    visible("Plane rail")
    calls("All", "Bench")
    choose("Bench", "Lathe")
    if resize:
        resize(1160)
    click("Record")
    rejected()
    calls("All", "Bench")
    enter("Cut oak")
    click("Record")
    visible("Cut oak")
    absent("Turn bowl")
    calls("All", "Bench", "record", "Bench")
    if resize:
        resize(360)
    click(APPLY)
    visible("Turn bowl")
    absent("Cut oak")
    calls("All", "Bench", "record", "Bench", "Lathe")


def browser_check(root, hug, chromium):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chromium) as browser,
        web["session"](browser, [hug, "web"], root, ".", 360) as (page, actions),
    ):
        title = page.get_by_role("textbox", name="Title")

        def click(label):
            web["click"](page, label)

        def choose(current, value):
            click(f"{FILTER} {current}")
            page.get_by_role("menuitem", name=value, exact=True).dispatch_event("click")
            expect(
                page.get_by_role("button", name=f"{FILTER} {value}")
            ).to_be_attached()

        def result(label):
            return (
                page.get_by_role("group", name=label)
                .or_(page.get_by_role("cell", name=label))
                .or_(page.get_by_text(label, exact=False))
                .first
            )

        def enter(text):
            title.focus()
            expect(title).to_be_focused()
            web["frames"](page)
            page.keyboard.type(text, delay=35)
            expect(title).to_have_value(text)

        def resize(width):
            page.set_viewport_size({"width": width, "height": 860})
            web["frames"](page)
            expect(page.get_by_role("button", name=FILTER + " Lathe")).to_be_attached()

        try:
            exercise(
                root,
                click,
                choose,
                lambda value: expect(result(value)).to_be_attached(),
                lambda value: expect(result(value)).not_to_be_attached(),
                lambda: expect(title).to_have_accessible_description(
                    "title must be more than whitespace."
                ),
                enter,
                resize,
            )
        except Exception:
            print(page.locator("body").aria_snapshot(), actions)
            raise
        assert actions == [
            "open",
            "read",
            "read",
            "record",
            "record",
            "read",
            "read",
        ], actions


def native_check(root, hug):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        controls = native["controls"]("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        wait = native["wait"]

        def visible(label):
            wait(
                lambda: any(
                    label in (node.get_name() or "") for node in controls.nodes()
                ),
                label,
            )

        def click(label):
            controls.tap("button", label)

        def choose(current, value):
            visible(current)
            click(FILTER)
            click(value)

        def enter(text):
            field = controls.find("text", "Title")
            if not Atspi.EditableText.set_text_contents(field, text):
                raise AssertionError("Could not enter title.")
            wait(lambda: controls.value("Title") == text, "Set title")

        with native["running"](hug, "ui", "."):
            try:
                exercise(
                    root,
                    click,
                    choose,
                    visible,
                    lambda label: wait(
                        lambda: all(
                            label not in (node.get_name() or "")
                            for node in controls.nodes()
                        ),
                        "Hide " + label,
                    ),
                    lambda: wait(lambda: controls.focused("Title"), "Validation focus"),
                    enter,
                )
            except Exception:
                for node in controls.nodes():
                    print(node.get_role_name(), node.get_name())
                raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    hug = args.venv.resolve(strict=True) / "bin/hug"
    with tempfile.TemporaryDirectory(
        dir=HERE.parent / "target", prefix="filter-"
    ) as folder:
        root = Path(folder)
        (root / "file.py").write_text(SOURCE, encoding="utf-8")
        if args.native:
            native_check(root, hug)
        else:
            browser_check(root, hug, args.chromium)
        assert (root / "file.py").read_text(encoding="utf-8") == SOURCE
        assert (root / "calls").read_text().splitlines() == [
            "All",
            "Bench",
            "record",
            "Bench",
            "Lathe",
        ]
    print("One accepted write, one applied-filter refresh, pending choice retained.")
