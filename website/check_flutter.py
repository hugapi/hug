"""Check the fixed recordings against the paired Flutter renderer and capture a form."""

import json
import shutil
import subprocess
import tempfile
from importlib.metadata import version
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent


def check(folder):
    assert version("hug") == "3.0.0a2" and version("hug-flutter") == "0.1.0a1"
    shutil.copy(ROOT / "shipping.py", folder / "app.py")
    script = (ROOT / "assets/samples.js").read_text()
    rows = json.loads(script.removeprefix("const samples = ").rstrip(";\n"))["rows"]
    with (
        sync_playwright() as pw,
        subprocess.Popen(
            ["hug", "web", "--no-open", "app.py"],
            cwd=folder,
            stdout=subprocess.PIPE,
            text=True,
        ) as host,
    ):
        try:
            url = host.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:") and "#" in url
            browser = pw.chromium.launch()
            page = browser.new_page(
                viewport={"width": 800, "height": 540}, service_workers="block"
            )
            page.goto(url)
            field = page.get_by_role("textbox", name="Weight")
            action = page.get_by_role("button", name="Shipping", exact=True)
            for weight, (expected, _, _) in rows.items():
                field.dispatch_event("click")
                expect(field).to_be_focused()
                page.evaluate(
                    "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
                )
                page.keyboard.press("Control+a")
                page.keyboard.type(weight, delay=30)
                expect(field).to_have_value(weight)
                action.dispatch_event("click")
                expect(
                    page.locator("flt-semantics").get_by_text(expected, exact=True)
                ).to_be_attached()
                if weight == "4":
                    page.mouse.move(0, 0)
                    page.wait_for_timeout(400)
                    page.screenshot(path=ROOT / "assets/parcel.png")
            browser.close()
        finally:
            host.terminate()
    print("All 20 recordings match the installed Flutter browser form")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
