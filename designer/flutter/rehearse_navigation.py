"""Author a success destination and visit it after one confirmed write.

Run with studio and app-only wrappers as in rehearse_correction.py. The
disposable fixture records each effect, including accidental repeated writes.
"""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, pick

MODULE = "app.py"
SOURCE = rb"""from pathlib import Path

import hug

Path("imported").touch()


def reserve(item: str) -> str:
    if item == "taken":
        raise hug.InputError("item", "Choose a different seat.")
    with Path("reservations").open("a") as log:
        log.write(item + "\n")
    return "Confirmed"


@hug.page("/")
def book():
    return hug.column(
        hug.heading("Book a seat"),
        hug.form(reserve, button="Reserve", clear_on_success=["item"]),
    )


@hug.page("/thanks")
def thanks():
    return hug.heading("Reservation saved")
"""


def design(browser, launcher, root):
    module = root / MODULE
    module.write_bytes(SOURCE)
    expected = SOURCE.replace(
        b'clear_on_success=["item"]',
        b'clear_on_success=["item"], navigate_on_success="/thanks"',
    )
    command = [launcher, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1450})
        expect(button(page, "Open page book · app.py")).to_be_enabled()
        click(page, "Success destination")
        pick(page, "Destination after success", "thanks · /thanks")
        with exchange(page, "op", "manage") as review:
            click(page, "Review Python")
        payload = review.value.request.post_data_json
        assert payload["operation"] == {
            "kind": "set_success_destination",
            "path": [1],
            "destination": "/thanks",
        }
        result = review.value.json()["result"]
        assert 'navigate_on_success="/thanks"' in result["diff"]
        expect(button(page, "Save changes")).to_be_disabled()
        assert module.read_bytes() == SOURCE
        page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
        with exchange(page, "op", "manage") as save:
            click(page, "Save changes")
        assert save.value.request.post_data_json == {
            **payload,
            "mode": "save",
            "acknowledged": True,
            "digest": result["digest"],
        }
        expect(button(page, "Undo")).to_be_enabled()
        assert (
            "On success · Open /thanks in Flutter"
            in page.locator("body").aria_snapshot()
        )
        # Follow the placement in each direction without sending a live action.
        click(page, "Design thanks · /thanks")
        expect(button(page, "Undo")).to_have_count(0)
        click(page, "Show success from book · 0.1")
        expect(
            page.get_by_role("heading", name="form reserve · 0.1", exact=True)
        ).to_be_in_viewport()
        expect(button(page, "Undo")).to_be_enabled()
        assert module.read_bytes() == expected
        assert set(root.iterdir()) == {module}
    # A direct link has its own address even when it shares a destination.
    linked = expected.replace(
        b'hug.heading("Book a seat"),',
        b'hug.link("View receipt", "/thanks"),',
    )
    module.write_bytes(linked)
    with visit(browser, root, command) as page:
        expect(button(page, "Open page book · app.py")).to_be_enabled()
        options = button(page, "Design thanks · /thanks")
        expect(options).to_have_count(2)
        options.first.dispatch_event("click")
        click(page, "Show link from book · 0.0")
        expect(
            page.get_by_role("heading", name="link /thanks · 0.0", exact=True)
        ).to_be_in_viewport()
        assert set(root.iterdir()) == {module} and module.read_bytes() == linked
    module.write_bytes(expected)
    return expected


def exercise(browser, launcher, root):
    command = [launcher, "hug", "web", "--flutter", "--no-open", MODULE]
    writes = root / "reservations"
    with visit(browser, root, command) as page:
        enter(page, "Item (required)", "taken")
        assert (root / "imported").exists()
        actions = []

        def record(request):
            if request.method == "POST":
                actions.append(request.post_data_json.get("action"))

        page.on("request", record)
        click(page, "Reserve")
        expect(page.get_by_text("Choose a different seat.").first).to_be_attached()
        field = page.get_by_role("textbox", name="Item (required)")
        field.click()
        expect(field).to_have_value("taken")
        assert not writes.exists() and actions == ["submit"]
        enter(page, "Item (required)", "A7")
        with exchange(page, "action", "navigate") as visit_page:
            click(page, "Reserve")
        assert visit_page.value.request.post_data_json["path"] == "/thanks"
        expect(page.get_by_text("Reservation saved").first).to_be_attached()
        assert writes.read_text() == "A7\n"
        click(page, "Back")
        expect(button(page, "Reserve")).to_be_enabled()
        field.dispatch_event("click")
        expect(field).to_have_value("")
        assert actions == ["submit", "submit", "navigate", "back"]
        assert writes.read_text() == "A7\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        browser = playwright.chromium.launch()
        try:
            saved = design(browser, args.launcher.resolve(), root)
            exercise(browser, args.app_launcher.resolve(), root)
            assert (root / MODULE).read_bytes() == saved
        finally:
            browser.close()


if __name__ == "__main__":
    main()
