"""Check typography inheritance, a phone override and reset in installed Flutter."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_decorative_native import REPEATED
from rehearse_proportions import LAYOUT as ORIGINAL
from rehearse_proportions import frames, near
from rehearse_reuse import save
from rehearse_visibility import narrow
from rehearse_visual import MODULE, canvas, click, fixture, pick, safe

# Equal to the automatic default but still an explicit source.
LAYOUT = (
    ORIGINAL
    + b"\n[appearance.project]\nversion = 1\nrules = { shared = { scale = 100 } }\n"
)


def history(page, parent):
    click(page, "Preview 2 style sources")
    show = "Show all 3 text size sources"
    expect(button(page, show)).to_be_attached()
    assert f"Inherits {parent}% from edge · shared" in safe(page)
    click(page, show)
    expect(button(page, "Hide earlier text size sources")).to_be_attached()
    assert "100% from project · shared" in safe(page)
    click(page, "Close")
    expect(button(page, "Close canvas")).to_be_attached()


def preview(page, wide, phone):
    frames(page)
    for i, (viewport, factor) in enumerate(((840, wide), (390, phone))):
        scale = button(page, "Select row").nth(i).bounding_box()["width"] / (
            viewport - 32
        )
        for label, expected in (("Review", factor), ("Dispatch", 1)):
            bounds = button(page, "Select " + label).nth(i).bounding_box()
            near(bounds["height"] / scale, 36 * expected)


def child(page, size, parent=150):
    button(page, "Select Review").first.dispatch_event("click")
    narrow(page, "fixed")
    # Typography follows target-specific content in a scrollable inspector.
    box = button(page, "Target filters").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, 640)
    page.mouse.wheel(0, 920)
    expect(button(page, f"Text size {size}%")).to_be_attached()
    assert f"Inherits {parent}% from edge · Shared" in safe(page)


def standalone(browser, app, original, layout, narrow_height, wide_height=54):
    # Copy only the reviewed Python and TOML. Imported markers stay separate
    # from the studio filesystem, including while reopening the override.
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / MODULE).write_bytes(original)
        (root / "hug.layout.toml").write_bytes(layout.read_bytes())
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            print(
                "Check the saved heading on desktop and phone in the independent app",
                flush=True,
            )
            expect(button(page, "Create Activity")).to_be_enabled()
            for size, expected in ((840, wide_height), (390, narrow_height)):
                page.set_viewport_size({"width": size, "height": 1120})
                frames(page)
                for label, height in (("Review", expected), ("Dispatch", 36)):
                    bounds = page.get_by_role(
                        "heading", name=label, exact=True
                    ).bounding_box()
                    near(bounds["height"], height)
        assert (root / "imported").exists()
        assert not (root / "calls").exists()


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_bytes(LAYOUT)
    editor = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, editor) as page:
        canvas(page)
        print(
            "Change the column, checking both panes and the unaffected sibling",
            flush=True,
        )
        preview(page, 1, 1)
        button(page, "Select column").first.dispatch_event("click")
        click(page, "Style edge · All platforms")
        expect(button(page, "Reset text size")).to_be_disabled()
        pick(page, "Text size 100%", "Text size 150%")
        expect(button(page, "Reset text size")).to_be_enabled()
        assert "Set by edge · Shared" in safe(page)
        preview(page, 1.5, 1.5)
        print("Override only the narrow heading", flush=True)
        child(page, 150)
        expect(button(page, "Reset text size")).to_be_disabled()
        pick(page, "Text size 150%", "Text size 125%")
        expect(button(page, "Reset text size")).to_be_enabled()
        assert "Set by fixed · Narrow" in safe(page)
        assert "Inherits 150% from edge · Shared" in safe(page)
        preview(page, 1.5, 1.25)
        history(page, 150)
        assert layout.read_bytes() == LAYOUT
        blocks = tomllib.loads(LAYOUT.decode())["visual"][MODULE]["blocks"]
        blocks[1]["style"] = {"shared": {"scale": 150}}
        blocks[1]["children"][0]["style"] = {"narrow": {"scale": 125}}
        assert save(page, layout) == blocks
    standalone(browser, app, original, layout, 45)
    with visit(browser, root, editor) as page:
        canvas(page)
        preview(page, 1.5, 1.25)
        print(
            "Edit the parent while the child keeps its explicit phone size", flush=True
        )
        button(page, "Select column").first.dispatch_event("click")
        click(page, "Style edge · All platforms")
        pick(page, "Text size 150%", "Text size 100%")
        preview(page, 1, 1.25)
        blocks[1]["style"]["shared"]["scale"] = 100
        assert save(page, layout) == blocks
    standalone(browser, app, original, layout, 45, 36)
    with visit(browser, root, editor) as page:
        canvas(page)
        preview(page, 1, 1.25)
        print("Reset the child to inheritance and verify undo and redo", flush=True)
        child(page, 125, 100)
        history(page, 100)
        expect(button(page, "Reset text size")).to_be_enabled()
        click(page, "Reset text size")
        expect(button(page, "Text size 100%")).to_be_attached()
        expect(button(page, "Reset text size")).to_be_disabled()
        assert "Inherits 100% from edge · Shared" in safe(page)
        preview(page, 1, 1)
        click(page, "Undo")
        expect(button(page, "Review changes")).to_be_disabled()
        preview(page, 1, 1.25)
        click(page, "Redo")
        expect(button(page, "Review changes")).to_be_enabled()
        preview(page, 1, 1)
        del blocks[1]["children"][0]["style"]
        assert save(page, layout) == blocks
    assert set(root.iterdir()) == {root / MODULE, layout}
    assert (root / MODULE).read_bytes() == original
    standalone(browser, app, original, layout, 36, 36)
    layout.write_bytes(REPEATED)
    with visit(browser, root, editor) as page:
        canvas(page)
        button(page, "Select Labels").first.dispatch_event("click")
        expect(button(page, "Style name · All platforms")).to_be_attached()
        click(page, "Preview 2 style sources")
        click(page, "Show all 3 spacing sources")
        expect(button(page, "Hide earlier spacing sources")).to_be_enabled()
        text = safe(page)
        assert "Shelf (layer inner) · shared" in text, text
        assert "Inherits 21 px from Shelf (layer outer) · shared" in text, text
        assert "23 px from project · shared" in text, text
        click(page, "Close")
        expect(button(page, "Review changes")).to_be_disabled()
    assert layout.read_bytes() == REPEATED and (root / MODULE).read_bytes() == original
    assert set(root.iterdir()) == {root / MODULE, layout}
    print(
        "Distinct sources for equal labels and values, no project execution or edits."
    )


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
