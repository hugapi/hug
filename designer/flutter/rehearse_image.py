"""Review two page components and verify them in an independent Flutter app.

Each launcher receives the hug command and arguments. No image directory exists
until Studio closes. The installed app then reads only a disposable local PNG.
"""

import argparse
import sys
import tempfile
from base64 import b64decode
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, pick

MODULE = "app.py"
SOURCE = b"""from pathlib import Path

import hug

hug.assets("/media", directory="art")
Path("imported").touch()


@hug.page("/")
def gallery():
    return hug.column(
        hug.heading("Workshop gallery"),
    )


@hug.page("/details")
def details():
    return hug.heading("Tool library")
"""
# The two by two image from the image_tool demonstration.
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNg+M/EwAAABAgBAveh/HQAAAAASUVORK5CYII="
)


def save(page, module, operation, expected):
    before = module.read_bytes()
    with exchange(page, "op", "manage") as review:
        click(page, "Review Python")
    payload = review.value.request.post_data_json
    result = review.value.json()["result"]
    assert payload["operation"] == operation
    assert expected in result["diff"]
    assert module.read_bytes() == before
    expect(button(page, "Save changes")).to_be_disabled()
    page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
    with exchange(page, "op", "manage") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {
        **payload,
        "mode": "save",
        "digest": result["digest"],
        "acknowledged": True,
    }
    assert saved.value.json()["ok"]
    expect(button(page, "Undo")).to_be_enabled()
    assert expected.encode() in module.read_bytes()
    assert set(module.parent.iterdir()) == {module}


def design(browser, launcher, root):
    module = root / MODULE
    module.write_bytes(SOURCE)
    command = [launcher, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 365, "height": 780})
        # Let the page transition settle through Playwright actionability.
        # An early synthetic dispatch can precede the menu's pointer target.
        for current, target in (("gallery", "details"), ("details", "gallery")):
            button(page, f"Open page {current} · app.py").click()
            page.get_by_role("menuitem", name=f"{target} · app.py", exact=True).click()
        expect(button(page, "Open page gallery · app.py")).to_be_enabled()
        page.set_viewport_size({"width": 1450, "height": 1600})
        click(page, "Insert in column 0")
        pick(page, "Component", "Page link")
        pick(page, "Link destination", "details · /details")
        enter(page, "Link label", "Tools")
        save(
            page,
            module,
            {
                "kind": "insert",
                "parent": [],
                "index": 1,
                "component": {"kind": "link", "path": "/details", "label": "Tools"},
            },
            'hug.link("Tools", "/details")',
        )
        click(page, "Edit link")
        enter(page, "Link label", "View tools")
        save(
            page,
            module,
            {
                "kind": "set_link",
                "path": [1],
                "label": "View tools",
                "destination": "/details",
            },
            'hug.link("View tools", "/details")',
        )

        click(page, "Insert in column 0")
        pick(page, "Component", "Local PNG")
        pick(page, "Asset mount", "/media")
        enter(page, "PNG path", "line.png")
        page.get_by_role("checkbox", name="Decorative image").dispatch_event("click")
        save(
            page,
            module,
            {
                "kind": "insert",
                "parent": [],
                "index": 2,
                "component": {"kind": "image", "path": "/media/line.png", "alt": ""},
            },
            'hug.image("/media/line.png", alt="")',
        )
        click(page, "Edit image")
        page.get_by_role("checkbox", name="Decorative image").dispatch_event("click")
        enter(page, "PNG path", "plan.png")
        enter(page, "Text alternative", "Floor plan")
        save(
            page,
            module,
            {
                "kind": "set_image",
                "path": [2],
                "image_path": "/media/plan.png",
                "alt": "Floor plan",
            },
            'hug.image("/media/plan.png", alt="Floor plan")',
        )
        assert "Not loaded in preview" in page.locator("body").aria_snapshot()
    return module.read_bytes()


def exercise(browser, launcher, root):
    command = [launcher, "hug", "web", "--flutter", "--no-open", MODULE]
    assets = root / "art"
    assets.mkdir()
    with visit(browser, root, command) as page:
        expect(page.get_by_text("Image unavailable. Floor plan").first).to_be_attached()
        expect(button(page, "View tools")).to_be_enabled()
    (assets / "plan.png").write_bytes(PNG)
    with visit(browser, root, command) as page:
        image = page.get_by_role("img", name="Floor plan")
        expect(image).to_have_count(1)
        with exchange(page, "action", "navigate") as destination:
            click(page, "View tools")
        assert destination.value.request.post_data_json["path"] == "/details"
        expect(page.get_by_text("Tool library").first).to_be_attached()
        click(page, "Back")
        expect(image).to_have_count(1)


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
