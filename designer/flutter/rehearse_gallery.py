"""Check responsive list, grid and explicit automatic views across two installs."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, pick, safe

MODULE = "inventory.py"
READER = "inventory.py:stock"
SOURCE = b"""from dataclasses import dataclass, field
from pathlib import Path

with Path('imports').open('a') as marker:
    marker.write('I')


@dataclass
class Part:
    label: str
    units: int
    shelf: str
    _internal: str = field(default='private-example', init=False)


_parts: list[Part] = [
    Part('Hinge', 12, 'Cabinet'),
    Part('Clip', 6, 'Bin'),
    Part('Bolt', 4, 'Box'),
]


def store(part: Part):
    Path('written').touch()
    _parts.append(part)


def stock() -> list[Part]:
    return _parts
"""


SHARED = {"kind": "list", "fields": ["label", "units"], "title": "label"}
BASE = {"shared": SHARED, "narrow": {"kind": "auto"}}
WIDE = {**BASE, "wide": {"kind": "grid"}}


def design(page, root, reset):
    page.set_viewport_size({"width": 1540, "height": 1480})
    expect(button(page, "Close canvas")).to_be_attached()
    expect(button(page, "Review changes")).to_be_disabled()
    if not reset:
        pick(page, "Layout", "Stack")
    click(page, "Stock Result")
    if not reset:
        click(page, "List")
        click(page, "Hide shelf")
        pick(page, "Title field", "label")
    expect(button(page, "Title field label")).to_be_attached()
    expect(button(page, "Calendar")).to_be_disabled()
    page.get_by_role("checkbox", name="Wide", exact=True).dispatch_event("click")
    if reset:
        click(page, "Reset Wide")
        expect(button(page, "Reset Wide")).to_have_count(0)
        click(page, "Undo")
        expect(page.get_by_role("checkbox", name="Wide", exact=True)).to_be_checked()
        expect(button(page, "Reset Wide")).to_be_attached()
        click(page, "Redo")
        expect(page.get_by_role("checkbox", name="Wide", exact=True)).to_be_checked()
        expect(button(page, "Reset Wide")).to_have_count(0)
    else:
        click(page, "Grid")
        page.get_by_role("checkbox", name="Narrow", exact=True).dispatch_event("click")
        click(page, "Automatic")
        expect(
            page.get_by_text("Showing 2 of 3 public fields", exact=False)
        ).to_be_attached()
        click(page, "Move units up")
        click(page, "Reset fields")
        expect(button(page, "Move units up")).to_be_attached()
        expect(button(page, "Reset Narrow")).to_be_attached()
    expected = {READER: BASE if reset else WIDE}
    layout = root / "hug.layout.toml"
    previous = layout.read_bytes() if reset else None
    with exchange(page, "op", "adaptive_layout") as reviewed:
        click(page, "Review changes")
    payload = reviewed.value.request.post_data_json
    assert payload["visual"]["results"] == expected
    assert (layout.read_bytes() if layout.exists() else None) == previous
    digest = reviewed.value.json()["result"]["digest"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert "Hinge" not in safe(page)
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {**payload, "digest": digest}
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    content = layout.read_bytes()
    assert tomllib.loads(content.decode())["visual"][MODULE]["results"] == expected
    return content


def verify(page, reset):
    # Read actual geometry. Grid and list deliberately have the same spoken order.
    def check_rows(width, horizontal):
        page.set_viewport_size({"width": width, "height": 1550})
        expect(page.get_by_role("table")).to_have_count(0)
        expect(
            page.get_by_role(
                "group", name="Stock Label, Bolt Label, Clip Label, Hinge", exact=True
            )
        ).to_be_attached()
        cells = [
            page.locator("flt-semantics").get_by_text(f"Units {n}", exact=True)
            for n in (4, 6, 12)
        ]
        boxes = [cell.bounding_box() for cell in cells]
        across, down = ("x", "y") if horizontal else ("y", "x")
        assert len({box[down] for box in boxes}) == 1, boxes
        assert boxes[0][across] < boxes[1][across] < boxes[2][across], boxes
        text = safe(page)
        assert all(token not in text for token in ("Cabinet", "Bin", "Box"))

    check_rows(1390, not reset)
    calls = []
    page.on("request", lambda r: calls.append(r.method) if r.method == "POST" else None)
    # At 599 logical pixels Automatic has room for a table. At phone
    # width the same setting switches to cards. The field selection persists.
    page.set_viewport_size({"width": 599, "height": 1550})
    table = page.get_by_role("table")
    expect(table.get_by_role("row", name="Label Units", exact=True)).to_be_attached()
    expect(
        table.get_by_role("row", name="Label, Hinge Units, 12", exact=True)
    ).to_be_attached()
    assert "Shelf" not in table.aria_snapshot()
    check_rows(370, False)
    page.set_viewport_size({"width": 599, "height": 1550})
    expect(table).to_be_attached()
    check_rows(1390, not reset)
    assert not calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    editor = [args.launcher.resolve(), "hug", "design", "--web", "--no-open", MODULE]
    app = [args.app_launcher.resolve(), "hug", "web", "--no-open", MODULE]
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        (root / MODULE).write_bytes(SOURCE)
        browser = playwright.chromium.launch()
        try:
            for reset in (False, True):
                with visit(browser, root, editor) as page:
                    content = design(page, root, reset)
                imports = root / "imports"
                assert (imports.read_text() if imports.exists() else "") == (
                    "I" if reset else ""
                )
                assert (root / MODULE).read_bytes() == SOURCE
                with visit(browser, root, app) as page:
                    verify(page, reset)
                assert imports.read_text() == ("II" if reset else "I")
                assert not (root / "written").exists()
                assert (root / MODULE).read_bytes() == SOURCE
                assert (root / "hug.layout.toml").read_bytes() == content
        finally:
            browser.close()
    print(
        "Verified wide grid, narrow automatic table and cards, reset to inherited list and no POSTs on resize."
    )


if __name__ == "__main__":
    main()
