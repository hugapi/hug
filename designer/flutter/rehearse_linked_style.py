"""Measure linked headings before and after changing one presentation property."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, visit
from rehearse_proportions import frames, near
from rehearse_reuse import save
from rehearse_visual import MODULE, canvas, click, fixture, pick, safe

LAYOUT = (HERE / "fixtures/linked_style.toml").read_bytes()


def live(browser, app, original, design, *, wide=45, narrow=54):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / MODULE).write_bytes(original)
        (root / "hug.layout.toml").write_bytes(design)
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            expect(button(page, "Create Activity")).to_be_enabled()
            requests = []
            page.on(
                "request",
                lambda r: requests.append(r.method) if r.method == "POST" else None,
            )
            for width in (390, 1100, 599, 600, 390):
                page.set_viewport_size({"width": width, "height": 1400})
                frames(page)
                first, second = [
                    page.get_by_role("heading", name=name, exact=True)
                    for name in ("Shelves", "Returns")
                ]
                expect(first).to_have_count(2)
                expect(second).to_have_count(2)
                for index in (0, 1):
                    start = first.nth(index).bounding_box()
                    end = second.nth(index).bounding_box()
                    near(start["height"], narrow if width < 600 else wide)
                    near(
                        end["y"] - start["y"] - start["height"],
                        8 if width < 600 else 24,
                    )
            assert not requests, requests
        assert (root / "imported").is_file() and not (root / "calls").exists()


def select(page):
    canvas(page)
    button(page, "Select Annex").first.dispatch_event("click")
    expect(button(page, "Detach copy")).to_be_enabled()


def sources(page, index, expected):
    click(page, f"Preview {index} style sources")
    expect(button(page, "Close")).to_be_enabled()
    snapshot = safe(page)
    for phrase in expected:
        assert phrase in snapshot, (phrase, snapshot[-1800:])
    click(page, "Close")


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_bytes(LAYOUT)
    command = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, command) as page:
        select(page)
        sources(
            page,
            1,
            [
                "Text size · 125%",
                "Spacing · 24 px",
                "Copy Annex (layer annex) · shared",
                "Inherits #225E98 from Original Main (layer main) · shared",
            ],
        )
        sources(
            page,
            2,
            [
                "Text size · 150%",
                "Spacing · 8 px",
                "Original Main (layer main) · narrow",
            ],
        )
        click(page, "Style annex · All platforms")
        expect(button(page, "Reset accent")).to_be_enabled()
        assert "Inherits 125% from Original Main (layer main) · Shared" in safe(page), (
            safe(page)[-1700:]
        )
        click(page, "Reset accent")
        expect(button(page, "Reset accent")).to_be_disabled()
        click(page, "Undo")
        expect(button(page, "Review changes")).to_be_disabled()
        click(page, "Style annex · All platforms")
        pick(page, "Style target Shared", "Narrow")
        pick(page, "Text size 150%", "Text size 175%")
        sources(
            page,
            2,
            [
                "Text size · 175%",
                "Copy Annex (layer annex) · narrow",
                "Inherits 150% from Original Main (layer main) · narrow",
            ],
        )
        click(page, "Reset text size")
        expect(button(page, "Review changes")).to_be_disabled()
        button(page, "Select Main").first.dispatch_event("click")
        click(page, "Style main · All platforms")
        pick(page, "Text size 125%", "Text size 100%")
        main, copy = save(page, layout)
        assert main["style"]["shared"]["scale"] == 100
        assert copy["style"] == {"shared": {"accent": "#6747A6"}}
    assert b"# Only the copy changes accent." in layout.read_bytes()
    live(browser, app, original, layout.read_bytes(), wide=36)
    with visit(browser, root, command) as page:
        select(page)
        sources(page, 1, ["Text size · 100%", "Original Main (layer main) · shared"])
        click(page, "Detach copy")
        expect(button(page, "Review changes")).to_be_enabled()
        main, detached = save(page, layout)
        assert detached["kind"] == "column" and detached["id"] != "annex"
        assert detached["style"] == {
            "shared": {"scale": 100, "spacing": 24, "accent": "#6747A6"},
            "narrow": {"scale": 150, "spacing": 8},
        }
    live(browser, app, original, layout.read_bytes(), wide=36)
    assert set(root.iterdir()) == {root / MODULE, layout}
    assert (root / MODULE).read_bytes() == original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        trial(
            browser,
            Path(directory),
            args.studio.resolve(),
            args.app_launcher.resolve(),
        )
    print(
        "Verified linked sources, sparse reset, original edits, detached appearance and rendered geometry."
    )
