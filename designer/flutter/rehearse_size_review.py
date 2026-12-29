"""Review pending numeric changes before focus leaves the inspector."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, canvas, click, exchange, fixture

DESIGN = """[visual."activities.py"]
version = 1
blocks = [{id="panel", kind="column", label="Details", gap=12}]
"""


def review(page, value):
    with exchange(page, "op", "adaptive_layout") as diff:
        page.keyboard.press("Control+s")
    request = diff.value.request.post_data_json
    assert "digest" not in request
    (panel,) = request["visual"]["blocks"]
    assert panel["gap"] == value
    expect(button(page, "Save changes")).to_be_enabled()
    return request, diff.value.json()["result"]


def trial(page, layout):
    canvas(page)
    click(page, "Details column")
    click(page, "Size & spacing")
    enter(page, "Gap", "28")
    request, _ = review(page, 28)
    assert layout.read_text() == DESIGN
    click(page, "Cancel")
    expect(button(page, "Review changes")).to_be_enabled()
    expect(page.get_by_role("textbox", name="Gap")).to_be_focused()
    enter(page, "Gap", "129")
    page.keyboard.press("Control+s")
    expect(page.get_by_text("Use 0 to 128.", exact=False).first).to_be_attached()
    gap = page.get_by_role("textbox", name="Gap")
    expect(gap).to_be_focused()
    expect(gap).to_have_value("129")
    expect(button(page, "Save changes")).to_have_count(0)
    enter(page, "Gap", "36")
    change, receipt = review(page, 36)
    assert change != request
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {**change, "digest": receipt["digest"]}
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        root = Path(folder)
        python = fixture(root)
        layout = root / "hug.layout.toml"
        layout.write_text(DESIGN)
        browser = p.chromium.launch()
        command = [args.studio.resolve(), "hug", "design", "--web", "--no-open", "."]
        try:
            with visit(browser, root, command) as page:
                trial(page, layout)
            assert (
                tomllib.loads(layout.read_text())["visual"][MODULE]["blocks"][0]["gap"]
                == 36
            ), layout.read_text()
            with visit(browser, root, command) as page:
                canvas(page)
                click(page, "Details column")
                click(page, "Size & spacing")
                page.get_by_role("textbox", name="Gap").click()
                expect(page.get_by_role("textbox", name="Gap")).to_have_value("36")
        finally:
            browser.close()
        assert set(root.iterdir()) == {root / MODULE, layout}
        assert (root / MODULE).read_bytes() == python
    print(
        "Verified pending size review, cancellation, invalid input, correction and reopen."
    )
