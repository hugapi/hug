"""Compare mounted preview geometry and choose a placement without opening Python."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_previews import choose
from rehearse_visual import MODULE, canvas, fixture, safe

DESIGN = """[visual."activities.py"]
version = 1
blocks = [
  {id="shelf",kind="column",label="Shelf",children=[
    {id="caption",kind="text",text="Field notes",max_width=180},
    {id="history",kind="text",text="HISTORY",min_width=550,max_height=64},
    {id="intro",kind="text",text="Desktop only",variants={narrow={visible=false}}}
  ]}
]
""".replace("HISTORY", "Fictional history " * 50)


def report(page, index):
    page.get_by_role("button", name=f"Preview {index} display options").click()
    page.get_by_role("menuitem", name="Reading order & overflow", exact=True).click()
    expect(button(page, "Close")).to_be_attached()
    text = safe(page)
    assert "1. Shelf" in text and "2. Field notes" in text
    assert "text · caption · 180 ×" in text
    return text


def trial(page):
    canvas(page)
    page.set_viewport_size({"width": 1600, "height": 1450})
    posts = []
    page.on(
        "request",
        lambda req: posts.append(req.method) if req.method == "POST" else None,
    )
    small = report(page, 2)
    assert "Horizontal overflow 192 px" in small and "Vertical overflow" in small
    assert "4. Desktop only" not in small
    page.get_by_text("2. Field notes", exact=False).first.click()
    expect(button(page, "Run from block caption")).to_be_enabled()
    wide = report(page, 1)
    assert "4. Desktop only" in wide and "Horizontal overflow 192 px" not in wide
    button(page, "Close").click()
    choose(page, 2, "size", "Android · 360 × 800")
    android = report(page, 2)
    assert "Horizontal overflow 222 px" in android
    page.keyboard.press("Escape")
    expect(button(page, "Review changes")).to_be_disabled()
    assert not posts, posts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        root = Path(tmp)
        source = fixture(root)
        layout = root / "hug.layout.toml"
        layout.write_text(DESIGN)
        browser = p.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [args.launcher.resolve(), "hug", "design", "--web", "--no-open", "."],
            ) as page:
                trial(page)
        finally:
            browser.close()
        assert set(root.iterdir()) == {layout, root / MODULE}
        assert layout.read_text() == DESIGN and (root / MODULE).read_bytes() == source
    print(
        "Verified layout order, per-pane overflow at three sizes and placement selection without imports or writes."
    )
