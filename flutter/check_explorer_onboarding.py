"""Check the installed explorer's editable starters and explicit reuse on private displays."""

import argparse
import re
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_smoke import controls, isolate, running, wait


def check_native(hug):
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch, ExitStack() as stack:
        isolate(scratch, stack, width=1366, height=850)
        stack.enter_context(running(hug, "ui", "stdlib"))
        ui = controls("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        def result(value):
            return any(
                Atspi.Text.get_text(node, 0, -1) == "Result\n" + value
                for node in ui.nodes()
                if node.get_role_name() == "text"
            )

        wait(lambda: ui.find("frame", "Python libraries · Hug"), "Explorer title")
        ui.tap("button", "Try pathlib.PurePath")
        args = '["reports", "trial.csv"]'
        wait(lambda: ui.value("args") == args, "Editable starter")
        ui.tap("button", "Check JSON for args")
        ui.tap("button", "Run")
        wait(lambda: result("reports/trial.csv"), "Construct path")
        ui.tap("button", "Explore PurePath")
        ui.tap("button", "PurePath.suffix")
        wait(lambda: ui.value("new.args") == args, "Constructor fields")
        ui.tap("button", "Run")
        wait(lambda: result(".csv"), "Suffix")
        ui.tap("button", "Keep result text")
        ui.tap("button", "Modules")
        ui.tap("button", "Try collections.Counter")
        wait(lambda: ui.value("iterable") == "aba", "Counter starter")
        ui.tap("button", "Replace iterable with text from pathlib.PurePath.suffix")
        wait(lambda: ui.value("iterable") == ".csv", "Reuse text")
        ui.tap("button", "Forget result from pathlib.PurePath.suffix")
        wait(lambda: not ui.find("button", "Forget result"), "Forget text")
        assert ui.value("iterable") == ".csv"
        print("Native title, editable starters, property and explicit reuse passed")


def check_web(hug):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import click, frames, session

    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
        session(browser, [hug, "web"], folder, "stdlib", 1280) as (page, actions),
    ):
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(10000)

        def editor(label):
            return page.get_by_role("textbox", name=label, exact=True)

        click(page, "Try pathlib.PurePath")
        expect(editor("args")).to_have_value('["reports", "trial.csv"]')
        click(page, "Check JSON for args")
        expect(page.get_by_text(re.compile("Valid JSON syntax"))).to_be_attached()
        assert actions == ["open", "describe"]
        click(page, "Run")
        expect(
            page.get_by_role("group", name="Result\nreports/trial.csv")
        ).to_be_attached()
        page.get_by_role("button", name=re.compile("Explore PurePath")).dispatch_event(
            "click"
        )
        page.get_by_role("menuitem", name="PurePath.suffix · property").dispatch_event(
            "click"
        )
        expect(editor("new.args")).to_have_value('["reports", "trial.csv"]')
        assert actions == ["open", "describe", "run"]
        click(page, "Run")
        expect(page.get_by_role("group", name="Result\n.csv")).to_be_attached()
        click(page, "Keep result text")
        click(page, "Modules")
        page.set_viewport_size({"width": 375, "height": 812})
        frames(page)
        page.get_by_role("button", name=re.compile("Try an example")).dispatch_event(
            "click"
        )
        page.get_by_role("menuitem", name="Try collections.Counter").dispatch_event(
            "click"
        )
        expect(editor("iterable")).to_have_value("aba")
        click(page, "Replace iterable with text from pathlib.PurePath.suffix")
        expect(editor("iterable")).to_have_value(".csv")
        click(page, "Forget result from pathlib.PurePath.suffix")
        expect(editor("iterable")).to_have_value(".csv")
        assert actions == ["open", "describe", "run", "run", "describe"], actions
        assert not errors, errors
        print(
            "Editable starters, JSON check, member selection and explicit reuse passed"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    check = check_native if args.native else check_web
    check(args.hug.resolve(strict=True))
