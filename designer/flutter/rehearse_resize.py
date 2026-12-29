"""Resize a column on the Flutter canvas and check independent app geometry."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_proportions import LAYOUT, frames, measure
from rehearse_visual import MODULE, canvas, click, exchange, fixture


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_bytes(LAYOUT)
    editor = [studio, "hug", "design", "--web", "--no-open", "."]
    print("Open both simulated panes and select the end-aligned column", flush=True)
    with visit(browser, root, editor) as page:
        canvas(page)
        button(page, "Select column").first.dispatch_event("click")
        grip = button(page, "Resize column in preview 1")
        expect(grip).to_be_attached()
        scale = button(page, "Select row").first.bounding_box()["width"] / 808
        bounds = grip.bounding_box()
        x = bounds["x"] + bounds["width"] / 2
        y = bounds["y"] + bounds["height"] / 2
        page.mouse.move(x, y)
        print("Drag the left edge from 440 to 520 logical pixels", flush=True)
        page.mouse.down()
        try:
            page.mouse.move(x - 80 * scale, y, steps=12)
            frames(page)
            measure(page, 840, 0, fixed=520)
            expect(button(page, "Review changes")).to_be_disabled()
        finally:
            page.mouse.up()
        print("Verify the entire drag is one undoable change", flush=True)
        expect(button(page, "Review changes")).to_be_enabled()
        click(page, "Undo")
        expect(button(page, "Review changes")).to_be_disabled()
        measure(page, 840, 0)
        click(page, "Redo")
        expect(button(page, "Review changes")).to_be_enabled()
        measure(page, 840, 0, fixed=520)
        print("Review and save the redone drag", flush=True)
        with exchange(page, "op", "adaptive_layout") as review:
            click(page, "Review changes")
        sent = review.value.request.post_data_json
        expected = tomllib.loads(LAYOUT.decode())["visual"][MODULE]["blocks"]
        expected[1].update(min_width=520, max_width=520)
        assert sent["visual"]["blocks"] == expected, sent["visual"]["blocks"]
        expect(button(page, "Save changes")).to_be_enabled()
        assert layout.read_bytes() == LAYOUT
        with exchange(page, "op", "adaptive_layout") as saved:
            click(page, "Save changes")
        assert saved.value.json()["result"]["saved"]
        expect(button(page, "Review changes")).to_be_disabled()
        assert tomllib.loads(layout.read_text())["visual"][MODULE]["blocks"] == expected
    saved_layout = layout.read_bytes()
    print("Reopen and check numeric entry independently of dragging", flush=True)
    with visit(browser, root, editor) as page:
        canvas(page)
        measure(page, 840, 0, fixed=520)
        measure(page, 390, 1, fixed=520)
        button(page, "Select column").first.dispatch_event("click")
        button(page, "Resize column in preview 1").click()
        enter(page, "Shared width", "480")
        click(page, "Apply size")
        expect(button(page, "Review changes")).to_be_enabled()
        measure(page, 840, 0, fixed=480)
        click(page, "Undo")
        expect(button(page, "Review changes")).to_be_disabled()
        measure(page, 840, 0, fixed=520)
    assert layout.read_bytes() == saved_layout
    assert set(root.iterdir()) == {root / MODULE, layout}
    assert (root / MODULE).read_bytes() == original
    print("Run the saved layout independently", flush=True)
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        expect(button(page, "Create Activity")).to_be_enabled()
        for width in (1280, 390, 840):
            page.set_viewport_size({"width": width, "height": 1140})
            frames(page)
            measure(page, width, fixed=520)
    assert not (root / "calls").exists()
    assert layout.read_bytes() == saved_layout


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(
            browser,
            Path(folder),
            args.launcher.resolve(),
            args.app_launcher.resolve(),
        )
