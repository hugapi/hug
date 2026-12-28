"""Use the installed local Flutter browser client in an isolated Chromium context."""

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from explorer_cases import CASES, CONVERSIONS, METHOD
from test_browser import click, frames, session


def check(hug, output):
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
        session(browser, [hug, "web"], folder, "stdlib", 1280) as (page, actions),
    ):
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(6000)

        def enter(name, value, search=False):
            label = re.compile(re.escape(name)) if search else name
            field = page.get_by_role("textbox", name=label, exact=not search)
            field.dispatch_event("click")
            expect(field).to_be_focused()
            frames(page)
            page.keyboard.press("Control+a")
            page.keyboard.insert_text(value)
            expect(field).to_have_value(value)
            frames(page)

        def choose(name, kind):
            button = page.get_by_role(
                "button",
                name=re.compile("^" + re.escape(name) + r"\s+" + "(?:" + kind + ")$"),
            )
            button.dispatch_event("click")

        def result(expected):
            value = (
                expected
                if isinstance(expected, str)
                else json.dumps(expected, indent=2)
            )
            expect(
                page.get_by_role("group", name="Result\n" + value, exact=True)
            ).to_be_attached()

        # The static shell is public on loopback, the request path is private.
        from urllib.parse import urlsplit

        origin = urlsplit(page.url)
        endpoint = f"{origin.scheme}://{origin.netloc}"
        denied = page.request.post(
            endpoint + "/session",
            data={"action": "inventory"},
            headers={"Origin": endpoint},
        )
        assert denied.status == 403
        history = ["open"]
        for i, (module, symbol, arguments, expected) in enumerate(
            CASES + [METHOD] + CONVERSIONS, 1
        ):
            enter("Search modules", module, True)
            choose(module, "source|package|builtin|extension|frozen")
            enter("Search symbols", symbol, True)
            choose(symbol, "function|class|method")
            history.append("describe")
            if module == "math":
                domain_error = page.get_by_role(
                    "group", name=re.compile("^Error: .*domain error")
                )
                enter("x", "-1")
                click(page, "Run")
                expect(domain_error).to_be_attached()
                expect(page.get_by_role("textbox", name="x", exact=True)).to_have_value(
                    "-1"
                )
                history.append("run")
            for key, value in arguments.items():
                enter(key, value)
            if module == "calendar":
                page.set_viewport_size({"width": 375, "height": 812})
                expect(
                    page.get_by_role("textbox", name="year", exact=True)
                ).to_have_value("2024")
            assert actions == history, actions
            click(page, "Run")
            result(expected)
            history.append("run")
            assert actions == history, actions
            frames(page)
            prefix = "conversion-" if i > len(CASES) + 1 else ""
            page.screenshot(path=output / f"{prefix}{module}.{symbol}.png")
            if module == "calendar":
                page.set_viewport_size({"width": 1280, "height": 812})
                frames(page)
            click(page, "Modules")
            expect(page.get_by_role("textbox", name="Search symbols")).to_have_count(0)
            print(f"{module}.{symbol} passed", flush=True)
        assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    check(args.hug.resolve(strict=True), args.output.resolve())
