"""Compare independently configured Flutter studio panes in an installed web host.

Pass a disposable studio launcher as in rehearse_visual.py. Dimensions and
platforms are simulated in Chromium. No physical device is required or tested.
"""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_decorative_native import LAYOUT
from rehearse_layer_move import focus
from rehearse_visual import MODULE, fixture, safe

STATES = {
    "Empty": "No entries yet.",
    "Single": "Morning walk",
    "Long text": "A long example that wraps across multiple lines",
    "Loading": "Loading…",
    "Invalid": "Check the inputs before saving.",
    "Denied": "You do not have access to this operation.",
    "Offline": "Offline. Reconnect before trying again.",
    "Failed": "The request failed. Check the service and try again.",
    "Saved, refresh failed": "Saved. Refresh failed. Retry the read without submitting again.",
    "Many": "Visit the pond",
}


def press_center(page, target):
    # Exercise the real pointer through Flutter's full-window semantics overlay.
    bounds = target.bounding_box()
    page.mouse.click(
        bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
    )


def choose(page, index, menu, option):
    target = page.get_by_role("button", name=f"Preview {index} {menu}")
    if menu == "platform":
        press_center(page, target)
    else:
        target.click()
    page.get_by_role("menuitemcheckbox", name=option, exact=True).click()
    expect(page.get_by_role("menu")).to_have_count(0)


def size(page, index, preset, dimensions, scene="Many"):
    expect(
        page.get_by_role(
            "button", name=f"Preview {index} size {preset} size {dimensions} · {scene}"
        )
    ).to_be_attached()


def sources(page, index, axes, dimensions):
    button(page, f"Preview {index} style sources").click()
    expect(button(page, "Close")).to_be_attached()
    assert axes + " " + dimensions in safe(page)
    button(page, "Close").click()
    expect(page.get_by_role("alertdialog")).to_have_count(0)


def trial(page):
    page.set_viewport_size({"width": 1690, "height": 1640})
    results = button(page, "Select Activities result")
    expect(results).to_have_count(1)
    assert "Styles apply to all platforms unless overridden." in safe(page)
    assert "Linux" not in safe(page)
    button(page, "Phone").click()
    size(page, 1, "iPhone", "390 × 844")
    button(page, "Tablet").click()
    size(page, 1, "Tablet", "820 × 1180")
    button(page, "Desktop").click()
    expect(
        page.get_by_role("button", name="Preview 1 size Fit canvas")
    ).to_be_attached()
    press_center(page, button(page, "Preview settings"))
    choose(page, 1, "platform", "Windows")
    expect(button(page, "Review changes")).to_be_disabled()
    choose(page, 1, "platform", "Linux")
    press_center(page, button(page, "Preview settings"))
    button(page, "Compare").click()
    size(page, 1, "Wide web", "840 × 810")
    button(page, "Single canvas").click()
    expect(results).to_have_count(1)
    button(page, "Compare").click()
    size(page, 2, "iPhone", "390 × 844")
    assert "No application code runs." in safe(page)
    results = button(page, "Select Activities result")
    expect(results).to_have_count(2)
    expect(button(page, "Create Activity").first).to_be_disabled()
    expect(button(page, "Create Activity").last).to_be_disabled()
    expect(button(page, "Review changes")).to_be_disabled()
    # Every adjustment is local to a pane, including simulation failures.
    operations = []
    page.on(
        "request",
        lambda req: (
            operations.append(req.post_data_json.get("op"))
            if req.method == "POST"
            else None
        ),
    )
    choose(page, 1, "size", "Desktop · 1280 × 800")
    size(page, 1, "Desktop", "1280 × 800")
    size(page, 2, "iPhone", "390 × 844")
    expect(results.first.get_by_role("table")).to_be_attached()
    expect(results.last.get_by_role("table")).to_have_count(0)
    choose(page, 2, "size", "Android · 360 × 800")
    size(page, 2, "Android", "360 × 800")
    # The platform remains pinned until the developer changes it explicitly.
    sources(page, 2, "Native · iOS · Light", "360 × 800 · Narrow · Many")
    choose(page, 2, "platform", "Android")
    choose(page, 2, "display options", "Dark appearance")
    sources(page, 2, "Native · Android · Dark", "360 × 800 · Narrow · Many")
    sources(page, 1, "Web · Linux · Light", "1280 × 800 · Wide · Many")
    headings = page.get_by_role("heading", name="Create Activity", exact=True)
    first = headings.first.bounding_box()["height"]
    second = headings.last.bounding_box()["height"]
    choose(page, 2, "display options", "Enlarged text")
    assert headings.first.bounding_box()["height"] == first
    assert headings.last.bounding_box()["height"] >= 1.5 * second
    pinned = results.first.aria_snapshot()
    assert "Visit the pond" in pinned
    for scene, message in STATES.items():
        choose(page, 2, "sample state", scene)
        size(page, 2, "Android", "360 × 800", scene)
        sample = results.last.aria_snapshot()
        assert message in sample, (scene, sample)
        assert ("Read outside" in sample) == (scene == "Many")
        assert ("Morning walk" in sample) == (scene in {"Many", "Single"})
        assert results.first.aria_snapshot() == pinned
        expect(button(page, "Create Activity").last).to_be_disabled()
    choose(page, 1, "size", "Tablet · 820 × 1180")
    choose(page, 1, "renderer", "Native")
    choose(page, 1, "platform", "macOS")
    sources(page, 1, "Native · macOS · Light", "820 × 1180 · Wide · Many")
    choose(page, 1, "size", "Narrow web · 480 × 800")
    choose(page, 1, "renderer", "Web")
    sources(page, 1, "Web · macOS · Light", "480 × 800 · Narrow · Many")
    button(page, "Expand Preview 1").click()
    expect(results).to_have_count(1)
    button(page, "Preview 1 at actual size").click()
    expect(page.get_by_role("button", name="Fit Preview 1 to width")).to_be_attached()
    button(page, "Compare").click()
    expect(results).to_have_count(2)
    size(page, 1, "Narrow web", "480 × 800")
    sources(page, 2, "Native · Android · Dark", "360 × 800 · Narrow · Many")
    assert headings.last.bounding_box()["height"] >= 1.5 * second
    expect(button(page, "Review changes")).to_be_disabled()
    # A shared design change updates both panes without changing their axes.
    export = button(page, "Select Export Activity")
    expect(export).to_have_count(2)
    button(page, "Exclude Export Activity").click()
    expect(export).to_have_count(0)
    expect(button(page, "Review changes")).to_be_enabled()
    button(page, "Undo").click()
    expect(export).to_have_count(2)
    expect(button(page, "Review changes")).to_be_disabled()
    size(page, 1, "Narrow web", "480 × 800")
    size(page, 2, "Android", "360 × 800")
    assert not operations, operations


def decorations(page):
    page.set_viewport_size({"width": 1680, "height": 1500})
    button(page, "Compare").click()
    zoom = button(page, "Expand Preview 1")
    expect(zoom).to_have_count(1)
    for label in (
        "Workshop",
        "Supply list",
        "Bring tools",
        "Star icon",
        "End of notes",
        "Before details",
        "Library",
    ):
        expect(button(page, "Select " + label)).to_have_count(2)
    layer = button(page, "Star icon")
    # The layer list precedes the focused Compare toggle in tab order.
    focus(page, layer, reverse=True)
    for direction, first, clean in (
        ("Up", False, False),
        ("Up", True, False),
        ("Up", True, False),
        ("Down", False, False),
        ("Down", False, True),
    ):
        page.keyboard.press("Alt+Arrow" + direction)
        for name, disabled in (("Move up", first), ("Review changes", clean)):
            if disabled:
                expect(button(page, name)).to_be_disabled()
            else:
                expect(button(page, name)).to_be_enabled()
        expect(layer).to_be_focused()
    zoom.click()
    star = button(page, "Select Star icon")
    expect(star).to_have_count(1)
    button(page, "Preview 1 at actual size").click()
    expect(button(page, "Fit Preview 1 to width")).to_have_count(1)
    star.click()
    expect(button(page, "Run from block symbol")).to_be_enabled()
    button(page, "Fit Preview 1 to width").click()
    button(page, "Compare").click()
    expect(star).to_have_count(2)
    button(page, "Select Before details").last.click()
    expect(button(page, "Run from block space")).to_be_enabled()
    expect(button(page, "Review changes")).to_be_disabled()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        original = fixture(root)
        browser = playwright.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [
                    args.launcher.resolve(),
                    "hug",
                    "design",
                    "--web",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                trial(page)
            assert set(root.iterdir()) == {root / MODULE}
            assert (root / MODULE).read_bytes() == original
            layout = root / "hug.layout.toml"
            layout.write_bytes(LAYOUT)
            with visit(
                browser,
                root,
                [
                    args.launcher.resolve(),
                    "hug",
                    "design",
                    "--web",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                decorations(page)
            assert set(root.iterdir()) == {root / MODULE, layout}
            assert (root / MODULE).read_bytes() == original
            assert layout.read_bytes() == LAYOUT
        finally:
            browser.close()
    print(
        "Verified six size presets, independent renderer, platform, appearance, text scale and ten synthetic states without imports or saves."
    )


if __name__ == "__main__":
    main()
