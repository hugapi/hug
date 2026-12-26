"""Check signed shipping input on an installed wheel. See numeric-entry.md."""

import argparse
import hashlib
import os
import shutil
import sys
import sysconfig
import tempfile
from importlib.metadata import version
from itertools import product
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    from check_wheel import verify_installed


def exercise(page, url, mode, site, locale):
    from test_accessibility import AccessibilityTests
    from test_unstyled import check_layout, presentation, tab

    def layout():
        # Reapply the presentation after each full navigation.
        if mode == "zoom":
            presentation(page, "zoom")
            check_layout(page, "zoom")
        elif mode == "large":
            page.evaluate("document.documentElement.style.fontSize = '200%'")
        width, available = page.locator("html").evaluate(
            "root => [root.scrollWidth, root.clientWidth]"
        )
        if width > available + 1:
            raise AssertionError(f"Horizontal overflow: {width} > {available}")

    def submit(value, status):
        expect(weight).to_have_value(value)
        with page.expect_response(lambda r: r.request.method == "POST") as response:
            page.keyboard.press("Enter")
        post = response.value
        if post.status != status:
            raise AssertionError(f"Expected HTTP {status}, got {post.status}")
        if parse_qs(post.request.post_data, keep_blank_values=True).get("weight") != [
            value
        ]:
            raise AssertionError(f"Weight did not reach the server as {value!r}")

    page.goto(url)
    if page.evaluate("navigator.language") != locale:
        raise AssertionError(f"Browser locale did not change to {locale}")
    weight = page.get_by_role("textbox", name="Weight")
    summary = page.get_by_role("region", name="Check your submission")
    result = page.locator("form pre, #hug-result")
    expect(weight).to_have_attribute("inputmode", "decimal")
    expect(weight).to_have_accessible_description("")
    layout()
    if site:
        tab(page, page.get_by_role("link", name="Quote"))
        tab(page, page.get_by_role("link", name="Packing guide"))
    tab(page, weight)
    page.keyboard.type("1,25")
    submit("1,25", 400)
    expect(summary).to_be_focused()
    expect(summary).to_be_in_viewport()
    expect(result).to_have_count(0)
    expect(weight).to_have_value("1,25")
    expect(weight).to_have_attribute("data-code", "invalid_float")
    expect(weight).to_have_attribute("aria-invalid", "true")
    expect(weight).to_have_accessible_description(
        "Weight must be a finite number. Use a decimal point, for example 1.25."
    )
    layout()
    if mode == "normal":
        scanner = AccessibilityTests()
        scanner.page = page
        scanner.scan("invalid shipping weight")

    tab(page, summary.get_by_role("link"))
    if mode == "zoom":
        tab(page, weight)
    else:
        page.keyboard.press("Enter")
        expect(weight).to_be_focused()
        expect(weight).to_be_in_viewport()
    for value, answer in (("+2.5", "3.125"), ("-0.5", "-0.625")):
        weight.press("ControlOrMeta+a")
        page.keyboard.type(value)
        submit(value, 303 if site else 200)
        expect(result).to_have_text(answer)
        expect(summary).to_have_count(0)
        expect(weight).to_have_accessible_description("")
        layout()


def scenarios(browser, root, target):
    from test_shipping import ui_server

    with ui_server(root, "--web", target=target) as url:
        for locale, mode in product(
            ("en-US", "de-DE", "fr-FR"), ("normal", "zoom", "large")
        ):
            print(browser.browser_type.name, target, locale, mode, flush=True)
            zoom = mode == "zoom"
            with browser.new_context(
                locale=locale,
                java_script_enabled=not zoom,
                viewport={"width": 640 if zoom else 320, "height": 800},
            ) as context:
                exercise(context.new_page(), url, mode, target == "app.py", locale)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path, help="Trusted wheel already installed here")
    wheel = parser.parse_args().wheel
    try:
        verify_installed(wheel)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    # Run the executable and Python from the same verified environment.
    os.environ["PATH"] = sysconfig.get_path("scripts") + os.pathsep + os.environ["PATH"]
    os.environ["HUG_PYTHON"] = sys.executable
    print("Wheel SHA-256", hashlib.sha256(wheel.read_bytes()).hexdigest())
    print("Playwright", version("playwright"))
    print("axe-core", "4.10.3 requested" if os.getenv("HUG_AXE_JS") else "skipped")
    sys.path.insert(0, str(ROOT / "browser_tests"))

    with sync_playwright() as pw, tempfile.TemporaryDirectory() as root:
        for file in ("file.py", "app.py"):
            shutil.copy(ROOT / "examples/shipping" / file, root)
        for engine in (pw.webkit, pw.chromium):
            with engine.launch(headless=True) as browser:
                print(engine.name, browser.version)
                for target in ("calculate_shipping", "app.py"):
                    scenarios(browser, root, target)
    print("36 numeric entry checks passed")


if __name__ == "__main__":
    main()
