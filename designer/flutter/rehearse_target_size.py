"""Set a narrow-only column width and verify the saved app keeps input focus."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_proportions import LAYOUT, frames, measure
from rehearse_reuse import save
from rehearse_visibility import narrow
from rehearse_visual import MODULE, canvas, click, fixture


def previews(page):
    frames(page)
    measure(page, 840, 0)
    measure(page, 390, 1, fixed=296)


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_bytes(LAYOUT)
    editor = [studio, "hug", "design", "--web", "--no-open", "."]
    print("Set a narrow-only width on the end-aligned column", flush=True)
    with visit(browser, root, editor) as page:
        canvas(page)
        measure(page, 390, 1)
        button(page, "Select column").first.dispatch_event("click")
        narrow(page, "column")
        click(page, "Target width · 340 – 440 px")
        click(page, "Fixed")
        enter(page, "Fixed width", "296")
        click(page, "Apply")
        expect(button(page, "Review changes")).to_be_enabled()
        previews(page)
        click(page, "Undo")
        expect(button(page, "Review changes")).to_be_disabled()
        measure(page, 390, 1)
        click(page, "Redo")
        expect(button(page, "Review changes")).to_be_enabled()
        previews(page)
        assert layout.read_bytes() == LAYOUT
        expected = tomllib.loads(LAYOUT.decode())
        blocks = expected["visual"][MODULE]["blocks"]
        blocks[1]["variants"] = {"narrow": {"width": 296}}
        assert save(page, layout) == blocks
        assert tomllib.loads(layout.read_text(encoding="utf-8")) == expected
    saved = layout.read_bytes()
    print("Reopen and measure both preview panes", flush=True)
    with visit(browser, root, editor) as page:
        canvas(page)
        previews(page)
    assert set(root.iterdir()) == {root / MODULE, layout}
    print("Resize the independent app while editing an unsaved title", flush=True)
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        page.set_viewport_size({"width": 390, "height": 1140})
        expect(button(page, "Create Activity")).to_be_enabled()
        expect(
            page.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        assert (root / "imported").exists()
        measure(page, 390, fixed=296)
        posts = []
        page.on(
            "request",
            lambda req: posts.append(req.url) if req.method == "POST" else None,
        )
        title = page.get_by_role("textbox", name="Title (required)")
        enter(page, "Title (required)", "Bench")
        for width in (840, 600, 599, 390):
            page.set_viewport_size({"width": width, "height": 1140})
            frames(page)
            measure(page, width, fixed=296 if width < 600 else None)
            expect(title).to_be_focused()
            expect(title).to_have_value("Bench")
        page.keyboard.type(" two")
        expect(title).to_have_value("Bench two")
        assert not posts, posts
    assert not (root / "calls").exists()
    assert (root / MODULE).read_bytes() == original
    assert layout.read_bytes() == saved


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
