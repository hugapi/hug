"""Follow shared display, form and table placements without execution."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit

SOURCE = """from pathlib import Path
import hug

Path('imported').touch()

def save_note(text: str):
    raise AssertionError

def recent(*, cursor=None, limit=20):
    raise AssertionError

def intro(*, title: str):
    return hug.column(hug.heading(title, level=2), COMPONENT)

@hug.page("/")
def home():
    return hug.column(hug.heading("Library"), intro(title="Front desk"))

@hug.page("/loans")
def loans():
    return hug.column(hug.row(hug.text("Check the shelf"), intro(title="Back desk")))
"""


def exercise(browser, launcher, root, component):
    source = root / "app.py"
    original = SOURCE.replace("COMPONENT", component).encode()
    source.write_bytes(original)
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", "app.py"]
    ) as page:
        page.set_viewport_size({"width": 840, "height": 600})
        expect(button(page, "Open page home · app.py")).to_be_enabled()

        def follow(name, address):
            page.get_by_role("group", name="2 visible placements").first.dispatch_event(
                "click"
            )
            button(page, f"Show intro on {name} · {address}").dispatch_event("click")

        follow("loans", "0.0.1")
        expect(
            page.get_by_role("heading", name="section intro · 0.0.1", exact=True)
        ).to_be_in_viewport()
        follow("home", "0.1")
        expect(
            page.get_by_role("heading", name="section intro · 0.1", exact=True)
        ).to_be_in_viewport()
        assert source.read_bytes() == original
        source.write_bytes(original + b"\n# Changed externally\n")
        follow("loans", "0.0.1")
        expect(
            page.get_by_text("The page connection changed", exact=False).first
        ).to_be_visible()
        assert source.read_bytes() == original + b"\n# Changed externally\n"
    assert set(root.iterdir()) == {source}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for component in (
                'hug.text("Use the returns slot")',
                'hug.form(save_note, key="notes")',
                'hug.table(recent, key="stock", columns=["title"])',
            ):
                exercise(browser, args.launcher.resolve(), Path(directory), component)
                print(
                    "Verified inert shared placement jumps and stale refusal for",
                    component,
                )
        finally:
            browser.close()
