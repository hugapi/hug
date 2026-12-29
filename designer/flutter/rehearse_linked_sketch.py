"""Carry a blank visual sketch into ordinary Python, then run it independently."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_promotion import TITLE, design
from rehearse_visual import click


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        root = Path(temp)
        browser = pw.chromium.launch()
        try:
            saved = design(root, browser, args.studio.resolve(), linked=True)
            with visit(
                browser,
                root,
                [args.app_launcher.resolve(), "hug", "web", "--no-open", "app.py"],
            ) as page:
                expect(page.get_by_text(TITLE, exact=True)).to_be_attached()
                expect(page.get_by_text("Bring a lamp.", exact=True)).to_have_count(0)
                for label, body, width in [
                    ("Hours", "Fridays at six", 1280),
                    ("Repairs", "Bring a lamp.", 390),
                    ("Home", TITLE, 390),
                ]:
                    page.set_viewport_size({"width": width, "height": 840})
                    expect(button(page, label)).to_be_enabled()
                    click(page, label)
                    expect(page.get_by_text(body, exact=True)).to_be_attached()
            assert (root / "app.py").read_bytes() == saved
        finally:
            browser.close()
    print(
        "Verified three linked pages, Python review, cancellation, creation, undo, redo, reopen and independent run."
    )


if __name__ == "__main__":
    main()
