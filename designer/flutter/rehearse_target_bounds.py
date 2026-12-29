"""Check one-sided bounds, explicit automatic sizing and inherited reset."""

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


def trial(browser, root, studio, app):
    source = fixture(root)
    settings = root / "hug.layout.toml"
    settings.write_bytes(LAYOUT)
    expected = tomllib.loads(LAYOUT.decode())
    blocks = expected["visual"][MODULE]["blocks"]
    for previous, value, width in (
        ("340 – 440 px", {"max": 310}, 310),
        ("Up to 310 px", "auto", 567),
        ("Automatic", None, 440),
    ):
        print(f"Replace {previous} with {value}", flush=True)
        with visit(
            browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
        ) as page:
            canvas(page)
            button(page, "Select column").first.dispatch_event("click")
            narrow(page, "edge")
            label = "Target width · " + previous
            expect(button(page, label)).to_be_attached()
            if value is None:
                click(page, "Reset target width")
                blocks[1].pop("variants")
            else:
                click(page, label)
                if value == "auto":
                    click(page, "Automatic")
                else:
                    enter(page, "Maximum width", "310")
                    click(page, "Apply")
                    expect(
                        page.get_by_text("Maximum must be at least the minimum.")
                    ).to_be_attached()
                    minimum = page.get_by_role("textbox", name="Minimum width")
                    minimum.click()
                    expect(minimum).to_be_focused()
                    frames(page)
                    page.keyboard.press("Control+a")
                    page.keyboard.press("Backspace")
                    expect(minimum).to_have_value("")
                click(page, "Apply")
                blocks[1]["variants"] = {"narrow": {"width": value}}
            expect(button(page, "Review changes")).to_be_enabled()
            frames(page)
            measure(page, 840, 0)
            measure(page, 390, 1, fixed=min(358, width))
            assert save(page, settings) == blocks
            assert tomllib.loads(settings.read_text()) == expected
        assert not (root / "imported").exists()
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            page.set_viewport_size({"width": 599, "height": 1140})
            expect(button(page, "Create Activity")).to_be_enabled()
            measure(page, 599, fixed=width)
            page.set_viewport_size({"width": 600, "height": 1140})
            frames(page)
            measure(page, 600)
        (root / "imported").unlink()
        assert (root / MODULE).read_bytes() == source
        assert not (root / "calls").exists()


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
            browser, Path(folder), args.launcher.resolve(), args.app_launcher.resolve()
        )
