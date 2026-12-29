"""Bind an existing record module without modifying it."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_blank import HEADING, IMPLEMENTED, MODULE, run_app
from rehearse_visual import click, exchange, pick


def trial(browser, root, studio, standalone):
    initial = b"# Keep this project note.\n"
    source = root / MODULE
    layout = root / "hug.layout.toml"
    editor = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, editor) as page:
        source.write_text(IMPLEMENTED.replace("count: int", "count: bool"))
        layout.write_bytes(initial)
        page.set_viewport_size({"width": 1470, "height": 1170})
        button(page, "Blank canvas").first.dispatch_event("click")
        click(page, "Add heading")
        enter(page, "Heading text", HEADING)
        click(page, "Add collection")
        enter(page, "Record name", "Repair")
        click(page, "Add field")
        enter(page, "Field 2 name", "count")
        pick(page, "Field 2 type", "Integer · int")
        expect(page.get_by_role("checkbox", name="Generated timestamp")).to_be_checked()
        with exchange(page, "op", "sketch") as preview:
            click(page, "Open canvas")
        projected = preview.value.json()["result"]
        assert set(projected) == {"visual"} and projected["visual"]["attach_only"]
        click(page, "Repairs Result")
        click(page, "Table")
        click(page, "Connect to existing module")
        expect(
            page.get_by_text("No matching writer.", exact=False).first
        ).to_be_attached()
        expect(button(page, "Use these functions")).to_have_count(0)
        click(page, "Cancel")
        assert layout.read_bytes() == initial
        source.write_text(IMPLEMENTED)
        with exchange(page, "op", "rescan"):
            click(page, "Connect to existing module")
        click(page, "Use these functions")
        expect(button(page, "Back to sketch")).to_be_enabled()
        with exchange(page, "op", "adaptive_layout") as review:
            click(page, "Review changes")
        receipt = review.value.json()["result"]
        assert (
            HEADING in receipt["diff"] and "NotImplementedError" not in receipt["diff"]
        )
        assert layout.read_bytes() == initial
        with exchange(page, "op", "adaptive_layout") as write:
            click(page, "Save changes")
        assert write.value.json()["result"]["saved"]
        assert write.value.request.post_data_json["digest"] == receipt["digest"]
        saved = layout.read_bytes()
        assert saved.startswith(initial)
        design = tomllib.loads(saved.decode())["visual"][MODULE]
        assert design["results"][MODULE + ":repairs"]["shared"]["kind"] == "table"
    with visit(browser, root, editor) as page:
        expect(button(page, "Run app")).to_be_enabled()
        expect(button(page, "Select " + HEADING).first).to_be_attached()
        assert set(root.iterdir()) == {source, layout}
        assert source.read_bytes() == IMPLEMENTED.encode()
    run_app(browser, root, standalone)
    assert layout.read_bytes() == saved and source.read_bytes() == IMPLEMENTED.encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            trial(
                browser,
                Path(directory).resolve(),
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print("Verified type repair, layout-only save, reopening and independent app.")
