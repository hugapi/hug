"""Follow shared display, form and table placements without execution."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_promotion import approve
from rehearse_visual import click, exchange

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


def customize(browser, launcher, root, component):
    source = root / "app.py"
    # Preserve unrelated registered Python, including its comments and line endings.
    text = (
        SOURCE.replace("COMPONENT", component)
        + """
@hug.get("/status")
def status():
    # Independently authored route
    return {key: key.upper() for key in ("active", "open")}
"""
    )
    original = text.replace("\n", "\r\n").encode()
    changed = original.replace(b"Back desk", b"Returns")
    source.write_bytes(original)
    command = [launcher, "hug", "design", "--web", "--no-open", "app.py"]

    def loans(page):
        page.set_viewport_size({"width": 1540, "height": 1450})
        page.get_by_role("group", name="2 visible placements").first.dispatch_event(
            "click"
        )
        click(page, "Show intro on loans · 0.0.1")
        click(page, "Edit shared section")
        expect(page.get_by_text("Only loans at 0.0.1", exact=False)).to_be_attached()

    with visit(browser, root, command) as page:
        loans(page)
        enter(page, "Placement text", "Returns")
        with exchange(page, "op", "manage") as review:
            click(page, "Review Python")
        assert review.value.request.post_data_json["operation"] == {
            "kind": "set_section_argument",
            "path": [0, 1],
            "parameter": "title",
            "value": "Returns",
        }
        assert source.read_bytes() == original
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        assert source.read_bytes() == changed
        click(page, "Undo")
        approve(page)
        expect(button(page, "Redo")).to_be_enabled()
        assert source.read_bytes() == original
        click(page, "Redo")
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        assert source.read_bytes() == changed
    with visit(browser, root, command) as page:
        loans(page)
        entry = page.get_by_role("textbox", name="Placement text")
        entry.click()
        expect(entry).to_have_value("Returns")
    assert set(root.iterdir()) == {source} and source.read_bytes() == changed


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
                customize(browser, args.launcher.resolve(), Path(directory), component)
                exercise(browser, args.launcher.resolve(), Path(directory), component)
                print(
                    "Verified inert shared placement jumps and stale refusal for",
                    component,
                )
        finally:
            browser.close()
