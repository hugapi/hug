"""Read a saved page image only after an explicit click in Flutter studio."""

import argparse
import sys
import tempfile
from base64 import b64decode
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_image import MODULE, PNG, design
from rehearse_visual import click, exchange


def preview(browser, launcher, root, saved):
    source = root / MODULE
    assets = root / "art"
    assets.mkdir()
    image = assets / "plan.png"
    reads = []
    resource_requests = []

    def observe(request):
        if request.method == "POST":
            data = request.post_data_json
            if data.get("op") == "image_preview":
                reads.append(data)
        elif urlsplit(request.url).path.startswith(("/media/", "/art/")):
            resource_requests.append(request.resource_type)

    def inspect(page, status):
        before = len(reads)
        with exchange(page, "op", "image_preview") as result:
            button(page, "Preview saved PNG").click()
        assert len(reads) == before + 1
        assert reads[-1].keys() == {"op", "target", "revision", "path"}
        assert reads[-1]["path"] == [2]
        assert result.value.status == status
        assert result.value.headers["cache-control"] == "no-store"
        data = result.value.json()
        if status == 200:
            pixels = data["result"]
            assert pixels.keys() == {"width", "height", "rgba"}
            assert pixels["width"] == pixels["height"] == 2
            assert len(b64decode(pixels["rgba"], validate=True)) == 16
            expect(page.get_by_role("img", name="Floor plan")).to_have_count(1)
        else:
            assert data.keys() == {"ok", "error"}
            expect(page.get_by_text(data["error"]).first).to_be_attached()
        button(page, "Close preview").click()
        expect(button(page, "Preview saved PNG")).to_be_enabled()
        expect(page.get_by_role("img", name="Floor plan")).to_have_count(0)
        return data.get("error")

    command = [launcher, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.on("request", observe)
        page.set_viewport_size({"width": 1320, "height": 1260})
        click(page, "Edit image")
        expect(button(page, "Preview saved PNG")).to_be_enabled()
        enter(page, "PNG path", "draft.png")
        expect(button(page, "Preview saved PNG")).to_have_count(0)
        enter(page, "PNG path", "plan.png")
        enter(page, "Text alternative", "Unsaved caption")
        assert not reads
        assert "readable" in inspect(page, 409)
        image.write_bytes(PNG)
        inspect(page, 200)
        # Flutter web attaches the real input only while a field has focus.
        caption = page.get_by_role("textbox", name="Text alternative")
        caption.click()
        expect(caption).to_be_focused()
        expect(caption).to_have_value("Unsaved caption")
        image.write_bytes(b"private-canary")
        assert "valid" in inspect(page, 409)
        assert "private-canary" not in page.locator("body").aria_snapshot()
        image.write_bytes(PNG)
        source.write_bytes(saved + b"\n# Saved by another editor\n")
        assert "changed" in inspect(page, 409)
        assert source.read_bytes() == saved + b"\n# Saved by another editor\n"
        assert reads == [reads[0]] * 4
    with visit(browser, root, command) as page:
        page.on("request", observe)
        click(page, "Edit image")
        expect(button(page, "Preview saved PNG")).to_be_enabled()
        assert len(reads) == 4
        inspect(page, 200)
        assert reads[-1]["revision"] != reads[0]["revision"]
    assert not resource_requests
    assert not (root / "imported").exists()
    assert image.read_bytes() == PNG
    assert source.read_bytes() == saved + b"\n# Saved by another editor\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        browser = playwright.chromium.launch()
        try:
            launcher = args.launcher.resolve()
            saved = design(browser, launcher, root)
            preview(browser, launcher, root, saved)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
