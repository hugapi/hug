"""Rehearse the Pillow walkthrough in Chromium and run the edited Python independently."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from test_browser import frames, session, type_in


def exercise(page, folder, python):
    def press(label):
        button = page.get_by_role("button", name=label, exact=True)
        expect(button).to_be_enabled(timeout=15000)
        button.dispatch_event("click")

    def field(label, value):
        type_in(page, re.compile(rf"^{label}\b"), value)

    def method(name):
        press(name)
        # Wait for the fresh method form and its focus transition.
        expect(
            page.get_by_role("button", name="Review and run", exact=True)
        ).to_be_enabled()
        frames(page)

    def run(label):
        press("Review and run")
        press("Run once")
        expect(page.get_by_role("img", name=label, exact=True)).to_be_attached(
            timeout=15000
        )

    field("mode", "RGB")
    field("size", "[640, 480]")
    press("More options (1)")
    field("color", "blue")
    press("Open inputs in Objects")
    run("640 × 480 · RGB")
    method("resize")
    field("size", "[160, 120]")
    run("160 × 120 · RGB")
    for name, size in (("result_1", "640 × 480"), ("result_2", "160 × 120")):
        page.get_by_role("checkbox", name=name, exact=True).dispatch_event("click")
        expect(
            page.get_by_role("img", name=f"{size} · RGB", exact=True)
        ).to_be_attached()
    method("convert")
    field("mode", "L")
    run("160 × 120 · L")
    press("Export Python")
    field("Python filename", "thumbnail.py")
    press("Save Python")
    expect(
        page.locator("flt-semantics").get_by_text(
            "Saved thumbnail.py in the launch folder.", exact=True
        )
    ).to_be_attached()
    script = folder / "thumbnail.py"
    source = script.read_text()
    for width in (160, 80):
        script.write_text(
            source.replace("[160, 120]", f"[{width}, 120]")
            + "\nprint(result_1.size, result_2.size, result_3.mode, result_3.getpixel((0, 0)))\n"
        )
        actual = subprocess.check_output(
            [python, "-I", script], text=True, cwd=folder, timeout=20
        ).strip()
        if actual != f"(640, 480) ({width}, 120) L 29":
            raise AssertionError(f"Unexpected replay result {actual!r}")
        print(actual)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path, help="Installed Hug executable beside Python")
    hug = parser.parse_args().hug.absolute()
    with (
        tempfile.TemporaryDirectory() as scratch,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
        session(browser, [hug, "web"], scratch, "PIL.Image.new", 1280) as (page, _),
    ):
        exercise(page, Path(scratch), hug.with_name("python"))
