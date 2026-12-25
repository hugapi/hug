"""Time fresh Hug launches through a keyboard-only shipping quote in Chromium."""

import argparse
import json
import math
import platform
import shutil
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_runtime import FIXTURE, server

VIEWPORT = {"width": 1024, "height": 900}


def sample(root, page):
    form = page.locator("form")
    weight = page.get_by_role("spinbutton", name="Weight")
    international = page.get_by_role("checkbox", name="International")
    action = page.get_by_role("button", name="Calculate Shipping")
    answer = page.get_by_role("region", name="Result").locator("pre")

    start = perf_counter_ns()
    with server(root, "calculate_shipping") as host:
        url = f"http://{host}/"
        response = page.goto(url, timeout=10_000)
        if response is None or response.status != 200:
            raise RuntimeError("Expected the shipping form over loopback.")
        # An unstyled HTML response or an off-screen action is not ready.
        expect(form).to_have_css("display", "grid")
        expect(form).to_be_in_viewport(ratio=1)
        expect(action).to_be_visible()
        visible = perf_counter_ns()

        page.keyboard.press("Tab")
        expect(weight).to_be_focused()
        tab = perf_counter_ns()
        page.keyboard.type("10")
        expect(weight).to_have_value("10")
        typed = perf_counter_ns()

        page.keyboard.press("Tab")
        expect(international).to_be_focused()
        expect(international).not_to_be_checked()
        page.keyboard.press("Space")
        expect(international).to_be_checked()
        page.keyboard.press("Tab")
        expect(action).to_be_focused()
        with page.expect_response(
            lambda r: r.url == url and r.request.method == "POST", timeout=10_000
        ) as submission:
            page.keyboard.press("Enter")
        if submission.value.status != 200:
            raise RuntimeError(f"Submission returned {submission.value.status}.")
        expect(answer).to_have_text("45.0")
        expect(answer).to_be_in_viewport(ratio=1)
        result = perf_counter_ns()
    return {
        "first_visible": (visible - start) / 1e6,
        "first_tab": (tab - start) / 1e6,
        "first_input": (typed - start) / 1e6,
        "first_result": (result - start) / 1e6,
    }


def percentile(samples, percent):
    rank = math.ceil(len(samples) * percent / 100) - 1
    return {key: sorted(row[key] for row in samples)[rank] for key in samples[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("Use at least one sample.")
    samples = []
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
        root = Path(folder)
        shutil.copy(FIXTURE, root)
        browser = playwright.chromium.launch()
        try:
            chromium = browser.version
            for _ in range(args.samples):
                context = browser.new_context(
                    java_script_enabled=False, viewport=VIEWPORT
                )
                try:
                    samples.append(sample(root, context.new_page()))
                finally:
                    context.close()
        finally:
            browser.close()

    report = {
        "system": platform.platform(),
        "python": platform.python_version(),
        "hug": version("hug"),
        "playwright": version("playwright"),
        "chromium": chromium,
        "viewport": VIEWPORT,
        "javascript": False,
        "launches": len(samples),
        "smoke": len(samples) < 100,
        "p50_ms": percentile(samples, 50),
        "p95_ms": percentile(samples, 95),
        "p99_ms": percentile(samples, 99),
        "samples_ms": samples,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
