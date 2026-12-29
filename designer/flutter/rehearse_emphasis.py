"""Verify visible text weight and the source of a phone size in real Flutter."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_proportions import LAYOUT, frames
from rehearse_reuse import save
from rehearse_visual import MODULE, canvas, click, fixture, pick, safe


def snapshot(page, node):
    # Exclude handles, focus outline and the end of the heading's row.
    page.mouse.move(1, 1)
    page.wait_for_timeout(400)
    frames(page)
    box = node.bounding_box()
    return page.screenshot(
        clip={
            "x": box["x"] + 8,
            "y": box["y"] + 6,
            "width": min(125, box["width"] - 40),
            "height": box["height"] - 12,
        }
    )


def rendered(browser, app, source, layout):
    with tempfile.TemporaryDirectory() as path:
        root = Path(path)
        (root / MODULE).write_bytes(source)
        (root / "hug.layout.toml").write_bytes(layout)
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            expect(button(page, "Create Activity")).to_be_enabled()
            image = snapshot(
                page, page.get_by_role("heading", name="Review", exact=True)
            )
        assert not (root / "calls").exists()
        return image


def trial(browser, root, studio, app):
    original = fixture(root)
    path = root / "hug.layout.toml"
    base = LAYOUT.replace(b'id="edge",', b'id="edge", variants={narrow={width=296}},')
    path.write_bytes(base)
    expected = tomllib.loads(base.decode())
    blocks = expected["visual"][MODULE]["blocks"]
    auto = rendered(browser, app, original, base)
    editor = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, editor) as page:
        canvas(page)
        button(page, "Select column").first.dispatch_event("click")
        button(page, "Preview 2 style sources").click()
        expect(button(page, "Close")).to_be_attached()
        text = safe(page)
        assert (
            "Width · 296 px" in text
            and "Inherits 340 – 440 px from edge · shared" in text
        ), text[-1500:]
        button(page, "Close").click()
        expect(page.get_by_role("alertdialog")).to_have_count(0)
        heading = button(page, "Select Review").first
        heading.dispatch_event("click")
        click(page, "Style fixed · All platforms")
        expect(button(page, "Reset emphasis")).to_be_disabled()
        baseline = snapshot(page, heading)
        pick(page, "Emphasis By role", "Emphasis Normal")
        expect(button(page, "Reset emphasis")).to_be_enabled()
        normal = snapshot(page, heading)
        assert normal != baseline, "Normal should lighten the default bold heading"
        pick(page, "Emphasis Normal", "Emphasis Bold")
        assert snapshot(page, heading) == baseline, (
            "Bold should restore the default heading weight"
        )
        click(page, "Reset emphasis")
        expect(button(page, "Review changes")).to_be_disabled()
        pick(page, "Emphasis By role", "Emphasis Normal")
        assert snapshot(page, heading) == normal
        blocks[1]["children"][0]["style"] = {"shared": {"emphasis": "normal"}}
        assert save(page, path) == blocks
        assert tomllib.loads(path.read_text()) == expected
    normal_app = rendered(browser, app, original, path.read_bytes())
    assert normal_app != auto
    with visit(browser, root, editor) as page:
        canvas(page)
        button(page, "Select Review").first.dispatch_event("click")
        click(page, "Style fixed · All platforms")
        expect(button(page, "Emphasis Normal")).to_be_attached()
        click(page, "Reset emphasis")
        del blocks[1]["children"][0]["style"]
        assert save(page, path) == blocks
    assert rendered(browser, app, original, path.read_bytes()) == auto
    assert set(root.iterdir()) == {root / MODULE, path}
    assert (root / MODULE).read_bytes() == original
    print(
        "Verified target source and inherited limits, rendered normal and bold heading, review, reset and standalone output."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as root,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(browser, Path(root), args.studio.resolve(), args.app_launcher.resolve())
