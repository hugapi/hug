"""Rearrange a group from Properties in both installed Flutter web layouts.

Use the studio and app-only wrappers from rehearse_visual.py. Only this trial's
fictional, disposable project is opened and edited.
"""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_layer_move import focus
from rehearse_reuse import headings, save
from rehearse_visual import MODULE, canvas, click, fixture, safe

DESIGN = """[visual."activities.py"]
version = 1
blocks = [
 {id = "first", kind = "card", label = "Arrival", children = [{id = "arrive", kind = "heading", text = "Morning tasks"}]},
 {id = "second", kind = "card", label = "Return", children = [{id = "leave", kind = "heading", text = "Evening tasks"}]},
]
"""
FIRST = "Morning tasks"
SECOND = "Evening tasks"


def action(page, name):
    trigger = page.get_by_role("button", name="Layer actions")
    focus(page, trigger)
    page.keyboard.press("Enter")
    item = page.get_by_role("menuitem", name=name, exact=True)
    expect(item).to_be_enabled()
    focus(page, item)
    page.keyboard.press("Enter")
    expect(item).to_have_count(0)


def design(page, root):
    canvas(page)
    focus(page, button(page, "Return card"))
    page.keyboard.press("Enter")
    action(page, "Move up")
    expect(button(page, "Move up")).to_be_disabled()
    first = safe(page)
    assert first.index("Return card") < first.index("Arrival card")
    action(page, "Move down")
    expect(button(page, "Move up")).to_be_enabled()
    page.set_viewport_size({"width": 390, "height": 980})
    properties = page.get_by_role("tab", name="Properties")
    expect(properties).to_be_attached()
    focus(page, properties)
    page.keyboard.press("Enter")
    action(page, "Nest in previous container")
    action(page, "Duplicate")
    action(page, "Ungroup and keep children")
    page.set_viewport_size({"width": 1450, "height": 1120})
    headings(page, FIRST, 2)
    headings(page, SECOND, 4)
    expect(button(page, "Return card")).to_have_count(1)
    click(page, "Undo")
    expect(button(page, "Return card")).to_have_count(2)
    click(page, "Redo")
    expect(button(page, "Return card")).to_have_count(1)
    layout = root / "hug.layout.toml"
    assert layout.read_text() == DESIGN
    (outer,) = save(page, layout)
    assert outer["id"] == "first"
    morning, nested, evening = outer["children"]
    assert morning["id"] == "arrive" and nested["id"] == "second"
    assert nested["children"][0]["id"] == "leave"
    assert evening["text"] == SECOND and evening["id"] != "leave"


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_text(DESIGN, encoding="utf-8")
    command = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, command) as page:
        design(page, root)
    saved = layout.read_bytes()
    with visit(browser, root, command) as page:
        canvas(page)
        headings(page, SECOND, 4)
        click(page, "Return card")
        expect(button(page, "Move to top level")).to_be_enabled()
    assert set(root.iterdir()) == {layout, root / MODULE}
    with visit(
        browser, root, [app, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        expect(button(page, "Create Activity")).to_be_enabled()
        for width in (390, 1450):
            page.set_viewport_size({"width": width, "height": 1040})
            headings(page, FIRST, 1)
            headings(page, SECOND, 2)
            text = safe(page)
            assert text.index(FIRST) < text.index(SECOND)
    assert layout.read_bytes() == saved and (root / MODULE).read_bytes() == original
    assert (root / "imported").exists() and not (root / "calls").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            trial(
                browser,
                Path(temp),
                args.launcher.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified wide and compact layer actions, undo, redo, exact save, reopen and independent browser rendering."
    )
