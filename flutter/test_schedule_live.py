"""Exercise the installed calendar on a private desktop or in Chromium."""

import argparse
import json
import runpy
import shutil
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAY = "2026-11-01"
REPEATED = DAY + "T01:30"
FIRST = REPEATED + ":00-07:00"
SECOND = REPEATED + ":00-08:00"


def exercise(enter, click, choose, visible):
    enter("Equipment", "Saw")
    enter("Due", REPEATED)
    click("Schedule")
    visible("This time occurs twice.")
    choose("Not set", "earlier")
    click("Schedule")
    visible("Scheduled check 1.")
    visible(FIRST)
    enter("Equipment", "Drill")
    choose("earlier", "later")
    click("Schedule")
    visible("Scheduled check 2.")
    visible(SECOND)
    enter("First", DAY)
    enter("Last", DAY)
    click("During")
    visible("Sunday, November 1, 2026, 2 records")


def browser_check(root, hug, chromium):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chromium) as browser,
        web["session"](browser, [hug, "web"], root, ".", 365) as (page, actions),
    ):

        def click(name):
            web["click"](page, name)
            web["frames"](page)

        def choose(before, after):
            click("Occurrence " + before)
            page.get_by_role("menuitem", name=after, exact=True).dispatch_event("click")
            expect(
                page.get_by_role("button", name="Occurrence " + after)
            ).to_be_attached()

        def visible(label):
            expect(
                page.get_by_text(label, exact=False)
                .or_(page.get_by_role("group", name=label))
                .or_(page.get_by_role("button", name=label))
                .first
            ).to_be_attached()

        def enter(label, value):
            field = page.get_by_role("textbox", name=label)
            field.focus()
            expect(field).to_be_focused()
            web["frames"](page)
            page.keyboard.press("Control+a")
            page.keyboard.type(value, delay=35)
            expect(field).to_have_value(value)

        try:
            exercise(enter, click, choose, visible)
            page.set_viewport_size({"width": 1100, "height": 850})
            web["frames"](page)
            visible("Sunday, November 1, 2026, 2 records")
            assert actions == [
                "open",
                "read",
                "schedule",
                "schedule",
                "read",
                "schedule",
                "read",
                "during",
            ], actions
        except Exception:
            print(page.locator("body").aria_snapshot(), actions)
            raise


def native_check(root, hug):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        controls = native["controls"]("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        wait = native["wait"]

        def visible(value):
            wait(
                lambda: any(
                    value in (node.get_name() or "") for node in controls.nodes()
                ),
                value,
            )

        def enter(label, value):
            # During a scroll AT-SPI may expose a node before its Tap
            # action, or replace it with the already focused editable.
            def ready():
                node = controls.find("text", label)
                return controls.focused(label) or (
                    node
                    and any(
                        node.get_action_name(i) == "Tap"
                        for i in range(node.get_n_actions())
                    )
                )

            wait(ready, f"Editable {label}")
            if not controls.focused(label):
                controls.tap("text", label)
            wait(lambda: controls.focused(label), f"Focus {label}")
            # Give the accessibility bridge time to publish the editable
            # node after the form has scrolled into view.
            time.sleep(0.25)
            if not Atspi.EditableText.set_text_contents(
                controls.find("text", label), value
            ):
                raise AssertionError(f"Cannot enter {label}")
            wait(lambda: controls.value(label) == value, f"Enter {label}")

        def click(name):
            wait(
                lambda: (
                    (node := controls.find("button", name)) and node.get_n_actions() > 0
                ),
                "Action " + name,
            )
            controls.tap("button", name)

        def choose(before, after):
            visible(before)
            click("Occurrence")
            click(after)
            visible(after)

        with native["running"](hug, "ui", "."):
            try:
                exercise(enter, click, choose, visible)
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
        dir=HERE.parent / "target", prefix="agenda-"
    ) as folder:
        root = Path(folder)
        for filename in ("file.py", "hug.layout.toml"):
            shutil.copyfile(
                HERE.parent / "examples/workshop_schedule" / filename, root / filename
            )
        if args.native:
            native_check(root, hug)
        else:
            browser_check(root, hug, args.chromium)
        stored = subprocess.check_output([hug, "run", "agenda"], cwd=root, timeout=10)
        assert json.loads(stored) == [
            {"equipment": "Saw", "due": FIRST},
            {"equipment": "Drill", "due": SECOND},
        ], stored
    print(
        "Two separate instants in one hour, one calendar day, two stored inspections."
    )
