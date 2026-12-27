"""Measure adaptive sizing in two installed Flutter previews and a standalone app."""

import argparse
import re
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, canvas, fixture, safe

LAYOUT = b"""[modules."activities.py"]
hidden = ["activities.py:export_activity"]
layout = "stack"

[visual."activities.py"]
version = 1
blocks = [
    {id="row", kind="row", gap=16, padding=12, align="center", children=[
        {id="left", kind="heading", text="Intake", flex=2, min_height=96},
        {id="space", kind="spacer", flex=1},
        {id="right", kind="heading", text="Dispatch", flex=1},
    ]},
    {id="edge", kind="column", align="end", min_width=340, max_width=440, padding=10, children=[{id="fixed", kind="heading", text="Review"}]},
]
"""


def near(measured, expected):
    # Browser semantic bounds can round a scaled preview to a physical pixel.
    assert abs(measured - expected) <= 1, (measured, expected)


def measure(page, viewport, pane=None):
    available = min(viewport - 32, 1040)
    # Preview panes scale the whole simulated viewport. Obtain their scale
    # from the full outer row, independent of the authored child constraints.
    if pane is None:
        scale = 1
        start = (viewport - available) / 2
    else:
        row = button(page, "Select row").nth(pane).bounding_box()
        scale = row["width"] / available
        start = row["x"]

    def heading(name):
        matches = page.get_by_role("heading", name=re.compile(r"(?:^| )" + name + "$"))
        bounds = (matches if pane is None else matches.nth(pane)).bounding_box()
        return (
            (bounds["x"] - start) / scale,
            bounds["y"] / scale,
            bounds["width"] / scale,
            bounds["height"] / scale,
        )

    x, y, width, height = heading("Intake")
    right, top, w, h = heading("Dispatch")
    edge, _, limited, _ = heading("Review")
    near(x, 12)
    near(height, 96)
    near(right + w, available - 12)
    if viewport >= 796:
        # Both 16px gaps and the flexible spacer occupy space in the row.
        unit = (available - 24 - 32) / 4
        near(width, 2 * unit)
        near(w, unit)
        near(right - x - width, 32 + unit)
        near(top + h / 2, y + height / 2)
    else:
        near(right, x)
        near(width, available - 24)
        near(w, width)
        near(top - y - height, 16 + 16 + 16)
    # Flutter clips the semantic rectangle at the scroll viewport when
    # a 340px minimum keeps the right inset outside it on the smallest phone.
    content = min(max(available, 340), 440) - 20
    near(limited, min(content, available - 10))
    near(edge, max(0, available - 440) + 10)
    print(f"{viewport}px · Intake {width:.1f}, Dispatch {w:.1f}, Review {limited:.1f}")


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_bytes(LAYOUT)
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        canvas(page)
        expect(button(page, "Select row")).to_have_count(2)
        for pane, size in enumerate((840, 390)):
            measure(page, size, pane)
    assert set(root.iterdir()) == {root / MODULE, layout}
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        expect(button(page, "Create Activity")).to_be_enabled()
        assert (root / "imported").exists()
        enter(page, "Title (required)", "In progress")
        posts = []
        page.on(
            "request",
            lambda req: posts.append(req.url) if req.method == "POST" else None,
        )
        # 796 is exactly 740px of usable row width after page and row padding.
        for size in (1280, 840, 796, 795, 390, 367, 320, 1280):
            page.set_viewport_size({"width": size, "height": 1120})
            page.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
            )
            measure(page, size)
            expect(page.get_by_role("textbox", name="Title (required)")).to_have_value(
                "In progress"
            )
            assert "Export Activity" not in safe(page)
        assert not posts, posts
    assert not (root / "calls").exists()
    assert (root / MODULE).read_bytes() == original
    assert layout.read_bytes() == LAYOUT


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            trial(
                browser,
                Path(folder),
                args.launcher.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
