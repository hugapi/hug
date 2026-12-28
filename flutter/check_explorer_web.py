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

        def enter(name, value, search=False, *, keyboard=False):
            label = re.compile(re.escape(name)) if search else name
            field = page.get_by_role("textbox", name=label, exact=not search)
            if not keyboard:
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
        expect(page).to_have_title("Python standard library · Hug")
        expect(
            page.get_by_role("heading", name="Python standard library", level=1)
        ).to_be_attached()
        history = ["open"]
        for i, (module, symbol, arguments, expected) in enumerate(
            CASES + [METHOD] + CONVERSIONS, 1
        ):
            keyboard = module == "math"
            enter("Search modules", module, True, keyboard=keyboard)
            if keyboard:
                page.keyboard.press("Enter")
            else:
                choose(module, "source|package|builtin|extension|frozen")
            enter("Search symbols", symbol, True, keyboard=keyboard)
            if keyboard:
                page.keyboard.press("Enter")
            else:
                choose(symbol, "function|class|method")
            history.append("describe")
            expect(
                page.get_by_role(
                    "heading", name=f"{module}.{symbol}", level=2, exact=True
                )
            ).to_be_attached()
            if keyboard:
                domain_error = page.get_by_role(
                    "group", name=re.compile("^Error: .*domain error")
                )
                enter("x", "-1", keyboard=True)
                assert actions == history, actions
                page.keyboard.press("Control+Enter")
                expect(domain_error).to_be_attached()
                expect(page.get_by_role("textbox", name="x", exact=True)).to_have_value(
                    "-1"
                )
                history.append("run")
            for key, value in arguments.items():
                enter(key, value, keyboard=keyboard)
            if module == "calendar":
                page.set_viewport_size({"width": 375, "height": 812})
                expect(
                    page.get_by_role("textbox", name="year", exact=True)
                ).to_have_value("2024")
            assert actions == history, actions
            if keyboard:
                page.keyboard.press("Control+Enter")
            else:
                click(page, "Run")
            result(expected)
            history.append("run")
            assert actions == history, actions
            frames(page)
            prefix = "conversion-" if i > len(CASES) + 1 else ""
            page.screenshot(path=output / f"{prefix}{module}.{symbol}.png")
            if prefix and module == "re":
                # The same numeric inputs must now produce byte matches.
                click(page, "2 overloads")
                page.get_by_role(
                    "button", name=re.compile("pattern: bytes")
                ).dispatch_event("click")
                expect(
                    page.get_by_role("textbox", name="pattern", exact=True)
                ).to_have_value("")
                for key, value in arguments.items():
                    enter(key, value)
                assert actions == history, actions
                click(page, "Run")
                result(["b'1'"] * 3)
                history.append("run")
                assert actions == history, actions
                frames(page)
                page.screenshot(path=output / "overload-bytes.png")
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
