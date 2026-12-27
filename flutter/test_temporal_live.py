"""Run a local appointment fixture in installed Flutter app-only hosts."""

import argparse
import os
import runpy
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = """\
from datetime import date, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo
import hug

@hug.not_before("started", field="finished", message="Finish must be on or after start.")
def log(day: date, at: time, started: datetime,
        finished: datetime | None = None,
        length: Annotated[int, hug.Duration("seconds")] = 65):
    assert started.tzinfo is None and at.tzinfo is None
    instant = hug.schedule.instant(started, zone=ZoneInfo("America/Los_Angeles"), occurrence="later")
    with open("calls", "a") as output:
        print(day, at, started.isoformat(), finished.isoformat() if finished else None,
              length, instant.isoformat(), file=output)
    return "Saved timing."
"""
LAYOUT = """\
[appearance."file.py"]
version = 1
rules = { shared = { scale=140 } }
"""
DAY = "2028-02-29"
AT = "00:04:05.125"
START = "2026-11-01T01:15:04.250"
EARLY = "2026-11-01T01:05:00"
END = "2026-11-01T01:30:06.500"
TOGGLE = "Set Finished"
DURATION = "Choose duration for Length"
REJECT = "Finish must be on or after start."


def exercise(root, enter, click, toggle, visible, cancel, apply):
    enter("Day", DAY)
    enter("At", AT)
    enter("Started", START)
    click("Choose Day")
    cancel()
    click("Choose At")
    click("OK")
    click("Choose Started")
    click("OK")
    cancel()
    click(DURATION)
    enter("Hours", "5")
    cancel()
    toggle()
    enter("Finished", EARLY)
    toggle()
    toggle()
    click("Log")
    visible("Check your submission.")
    visible(REJECT)
    assert not (root / "calls").exists()
    enter("Finished", END)
    click(DURATION)
    enter("Hours", "1")
    visible("3665 seconds")
    apply()
    assert not (root / "calls").exists()
    click("Log")
    visible("Saved timing.")
    assert (root / "calls").read_text().strip() == (
        "2028-02-29 00:04:05.125000 2026-11-01T01:15:04.250000 "
        "2026-11-01T01:30:06.500000 3665 2026-11-01T09:15:04.250000+00:00"
    )


def browser_check(root, hug, chromium):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chromium) as browser,
        web["session"](browser, [hug, "web"], root, ".", 320) as (page, actions),
    ):
        page.set_default_timeout(6000)
        page.context.new_cdp_session(page).send(
            "Emulation.setTimezoneOverride", {"timezoneId": "Pacific/Kiritimati"}
        )

        def click(name):
            web["click"](page, name)
            web["frames"](page)

        def enter(label, value):
            field = page.get_by_role("textbox", name=label)
            field.focus()
            expect(field).to_be_focused()
            web["frames"](page)
            page.keyboard.press("Control+a")
            page.keyboard.type(value, delay=35)
            expect(field).to_have_value(value)

        def toggle():
            page.get_by_role("checkbox", name=TOGGLE).dispatch_event("click")
            web["frames"](page)

        def visible(value):
            expect(
                page.get_by_text(value, exact=False)
                .or_(page.get_by_role("group", name=value))
                .first
            ).to_be_attached()

        def cancel():
            expect(page.get_by_role("button", name="Cancel")).to_be_attached()
            web["frames"](page)
            page.keyboard.press("Escape")
            expect(page.get_by_role("button", name="Cancel")).not_to_be_attached()

        def apply():
            for key in ("Tab", "Tab", "Tab", "Enter"):
                page.keyboard.press(key)
                web["frames"](page)
            expect(
                page.get_by_role("button", name="Apply duration")
            ).not_to_be_attached()

        try:
            exercise(root, enter, click, toggle, visible, cancel, apply)
        except Exception:
            print(page.locator("body").aria_snapshot(), actions)
            raise
        assert actions == ["open", "log", "log"], actions


def native_check(root, hug):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        os.environ["TZ"] = "Pacific/Honolulu"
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
            if not controls.focused(label):
                controls.tap("text", label)
            wait(lambda: controls.focused(label), f"Focus {label}")
            if not Atspi.EditableText.set_text_contents(
                controls.find("text", label), value
            ):
                raise AssertionError(f"Cannot enter {label}")
            wait(lambda: controls.value(label) == value, f"Enter {label}")

        picker = None

        def click(label):
            nonlocal picker
            if label.startswith("Choose"):
                picker = label
            controls.tap("button", label)
            if label == "OK" and picker == "Choose Started":
                visible("Select time")
            if label in ("Cancel", "Apply duration"):
                wait(lambda: not controls.find("button", label), f"Close {label}")

        def toggle():
            wait(lambda: controls.find("check box", TOGGLE), TOGGLE)

            def selected():
                return (
                    controls.find("check box", TOGGLE)
                    .get_state_set()
                    .contains(Atspi.StateType.CHECKED)
                )

            before = selected()
            controls.tap("check box", TOGGLE)
            wait(lambda: selected() != before, "Toggle finish")

        with native["running"](hug, "ui", "."):
            try:
                exercise(
                    root,
                    enter,
                    click,
                    toggle,
                    visible,
                    lambda: click("Cancel"),
                    lambda: click("Apply duration"),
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
        dir=HERE.parent / "target", prefix="clock-"
    ) as folder:
        root = Path(folder)
        (root / "file.py").write_text(SOURCE)
        (root / "hug.layout.toml").write_text(LAYOUT)
        if args.native:
            native_check(root, hug)
        else:
            browser_check(root, hug, args.chromium)
    print("Verified wall times, duration, nullable correction and one accepted save.")
