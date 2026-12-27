"""Exercise the same installed duration form through Chromium and Linux AT-SPI.

Run this file via a Playwright Python with --venv PATH --chromium PATH or
system Python with --venv PATH --native. The venv needs hug and its renderer.
"""

import argparse
import re
import runpy
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = """\
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import hug


@hug.requires_positive("minutes", field="alarm", message="Set minutes first.")
@dataclass
class Options:
    minutes: Annotated[int, hug.Duration("minutes")] = 0
    alarm: bool = False


def schedule(options: Options):
    if type(options) is not Options or type(options.minutes) is not int:
        raise TypeError
    with Path("calls").open("a") as log:
        print(options.minutes, options.alarm, file=log)
    return f"Scheduled {options.minutes} minutes"
"""
TARGET = "app.py:schedule"
FIELD = "Options · Minutes"
PICKER = f"Choose duration for {FIELD}"
HINT = "Set minutes first."


def exercise(root, click, enter, switch, toggle, visible, focus, rejected):
    calls = root / "calls"
    switch(False, False)
    click(PICKER)
    enter("Hours", "1")
    enter("Minutes", "5")
    visible("65 minutes")
    click("Apply duration")
    focus()
    switch(True, False)
    toggle()
    switch(True, True)

    # The user's choice is retained. Only the worker can reject a submit.
    enter(FIELD, "0")
    switch(True, True, warning=True)
    click("Schedule")
    rejected()
    switch(True, True, warning=True)
    if calls.exists():
        raise AssertionError("A rejected submission reached the handler")

    enter(FIELD, "5")
    switch(True, True)
    enter(FIELD, "0")
    switch(True, True, warning=True)
    toggle()
    switch(False, False)
    click(PICKER)
    enter("Hours", "1")
    click("Cancel")
    focus()
    switch(False, False)
    enter(FIELD, "65")
    switch(True, False)
    toggle()
    click("Schedule")
    visible("Scheduled 65 minutes")
    if calls.read_text().splitlines() != ["65 True"]:
        raise AssertionError("Expected just one deliberate valid submission")


def browser_check(root, hug, chromium):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chromium) as browser,
        web["session"](browser, [hug, "web"], root, TARGET, 375) as (page, actions),
    ):
        alarm = page.get_by_role("checkbox", name="Alarm")
        minutes = page.get_by_role("textbox", name=FIELD)

        def switch(enabled, checked, warning=False):
            expect(alarm).to_be_enabled(enabled=enabled)
            expect(alarm).to_be_checked(checked=checked)
            if warning or not enabled:
                expect(alarm).to_have_accessible_name(re.compile(re.escape(HINT)))
            else:
                expect(alarm).not_to_have_accessible_name(re.compile(re.escape(HINT)))

        def visible(text):
            expect(
                page.get_by_role("group", name=text)
                .or_(page.get_by_text(text, exact=True))
                .first
            ).to_be_attached()

        def enter(label, value):
            field = page.get_by_role("textbox", name=label)
            if not field.evaluate("(e) => document.activeElement === e"):
                field.dispatch_event("click")
            expect(field).to_be_focused()
            web["frames"](page)
            page.keyboard.press("Control+a")
            page.keyboard.type(value, delay=35)
            expect(field).to_have_value(value)

        try:
            exercise(
                root,
                click=lambda name: web["click"](page, name),
                enter=enter,
                switch=switch,
                toggle=lambda: alarm.dispatch_event("click"),
                visible=visible,
                focus=lambda: expect(minutes).to_be_focused(),
                rejected=lambda: expect(alarm).to_be_focused(),
            )
        except Exception:
            print(page.locator("body").aria_snapshot(), actions)
            raise
        if actions != ["open", "schedule", "schedule"]:
            raise AssertionError(f"Unexpected actions {actions}")


def native_check(root, hug):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        controls = native["controls"]("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        wait = native["wait"]

        def switch(enabled, checked, warning=False):
            def ready():
                node = controls.find("check box", "Alarm")
                if not node:
                    return False
                flags = node.get_state_set()
                return (
                    flags.contains(Atspi.StateType.ENABLED) == enabled
                    and flags.contains(Atspi.StateType.CHECKED) == checked
                    and ((warning or not enabled) == (HINT in node.get_name()))
                )

            wait(ready, f"Switch enabled={enabled} checked={checked}")

        def visible(text):
            wait(
                lambda: any(text in (n.get_name() or "") for n in controls.nodes()),
                text,
            )

        def enter(label, value):
            wait(lambda: controls.find("text", label), label)
            if not controls.focused(label):
                controls.tap("text", label)
            wait(lambda: controls.focused(label), f"Focus {label}")
            field = controls.find("text", label)
            if not Atspi.EditableText.set_text_contents(field, value):
                raise AssertionError(f"Cannot set {label}")
            wait(lambda: controls.value(label) == value, f"Set {label}")

        with native["running"](hug, "ui", TARGET):
            try:
                exercise(
                    root,
                    click=lambda name: controls.tap("button", name),
                    enter=enter,
                    switch=switch,
                    toggle=lambda: controls.tap("check box", "Alarm"),
                    rejected=lambda: wait(
                        lambda: (
                            controls.find("check box", "Alarm")
                            .get_state_set()
                            .contains(Atspi.StateType.FOCUSED)
                        ),
                        "Focus rejected value",
                    ),
                    visible=visible,
                    focus=lambda: wait(
                        lambda: controls.focused(FIELD), "Minutes focus"
                    ),
                )
            except Exception:
                for node in controls.nodes():
                    print(
                        node.get_role_name(),
                        node.get_name(),
                        [f.value_nick for f in node.get_state_set().get_states()],
                    )
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    hug = (args.venv / "bin" / "hug").resolve(strict=True)
    scratch = HERE.parent / "target" / "views-tmp"
    scratch.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="dur-") as folder:
        root = Path(folder)
        (root / "app.py").write_text(SOURCE, encoding="utf-8")
        if args.native:
            native_check(root, hug)
        else:
            browser_check(root, hug, args.chromium)
    print("Picker, focus, guidance, rejected zero and valid alarm passed.")


if __name__ == "__main__":
    main()
