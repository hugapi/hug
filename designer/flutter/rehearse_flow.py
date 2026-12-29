"""Save a crowded row, then compare its mounted width with the standalone app."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_previews import choose
from rehearse_size_review import review
from rehearse_visual import MODULE, canvas, click, exchange, fixture, safe

DESIGN = """[visual."activities.py"]
version = 1
blocks = [
  {id="places",kind="row",label="Places",gap=12,wrap=false,children=[
    {id="north",kind="label",text="Oak"},
    {id="south",kind="label",text="Elm"},
    {id="west",kind="label",text="Fir"},
    {id="east",kind="label",text="Ash"}
  ]}
]
"""


def inspect(page, index, enlarged=False):
    page.get_by_role("button", name=f"Preview {index} display options").click()
    page.get_by_role("menuitem", name="Reading order & overflow", exact=True).click()
    expect(button(page, "Close")).to_be_attached()
    text = safe(page)
    assert "1. Places" in text
    if enlarged:
        assert "Horizontal overflow 334 px" in text
        assert "label · north · 77 ×" in text
    elif index == 2:
        assert "Horizontal overflow 218 px" in text
        assert "label · north · 48 ×" in text
    else:
        assert "Horizontal overflow 218 px" not in text
        assert "label · north · 106 ×" in text
    button(page, "Close").click()
    expect(button(page, "Close")).to_have_count(0)


def run(browser, studio, app, root):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    layout.write_text(DESIGN)
    command = [studio, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, command) as page:
        canvas(page)
        page.set_viewport_size({"width": 1650, "height": 1550})
        click(page, "Places row")
        click(page, "Size & spacing")
        enter(page, "Gap", "128")
        proposal, receipt = review(page, 128)
        assert layout.read_text() == DESIGN
        with exchange(page, "op", "adaptive_layout") as event:
            click(page, "Save changes")
        assert event.value.request.post_data_json == {
            **proposal,
            "digest": receipt["digest"],
        }
        assert event.value.json()["result"]["saved"]
        expect(button(page, "Review changes")).to_be_disabled()
    expected = tomllib.loads(DESIGN)
    expected["visual"][MODULE]["blocks"][0]["gap"] = 128
    saved = layout.read_bytes()
    assert tomllib.loads(saved.decode()) == expected
    with visit(browser, root, command) as page:
        canvas(page)
        page.set_viewport_size({"width": 1650, "height": 1550})
        inspect(page, 2)
        inspect(page, 1)
        choose(page, 2, "display options", "Enlarged text")
        inspect(page, 2, enlarged=True)
    assert set(root.iterdir()) == {root / MODULE, layout}
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        expect(button(page, "Create Activity")).to_be_enabled()
        label = page.get_by_text("Oak", exact=True)
        expect(label).to_be_attached()
        widths = []
        for width, expected in [(390, 48), (840, 106), (390, 48)]:
            page.set_viewport_size({"width": width, "height": 980})
            # Wait for layout. Flutter positions the accessibility DOM
            # using fractional CSS pixels, including during resize.
            for _ in range(120):
                page.evaluate("() => new Promise(requestAnimationFrame)")
                box = label.bounding_box()
                if box and abs(box["width"] - expected) < 2:
                    widths.append(box["width"])
                    break
            else:
                raise AssertionError((width, expected, box))
        assert abs(widths[0] - widths[2]) < 1
        print("Mounted widths", widths)
    assert saved == layout.read_bytes() and (root / MODULE).read_bytes() == original
    assert not (root / "calls").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            run(browser, args.studio.resolve(), args.app_launcher.resolve(), Path(tmp))
        finally:
            browser.close()
    print(
        "Verified crowded row spacing, review, reopen, measured overflow and independent app widths."
    )
