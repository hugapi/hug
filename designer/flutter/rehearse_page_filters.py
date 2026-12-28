"""Inspect two independent table placements, review their filters and run without studio."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_promotion import approve
from rehearse_visual import click, exchange, pick, safe

MODULE = "shelf.py"
INITIAL = b"""from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import hug


def _trace(action):
    with Path("trace").open("a") as log:
        print(action, file=log)


_trace("import")


@dataclass
class Piece:
    label: str


def recent(
    cursor: str | None = None,
    limit: int = 20,
    *,
    station: Literal["All", "Bench", "Lathe"] = "Bench",
    shift: Literal["Day", "Night"] = "Day",
) -> hug.Page[Piece]:
    _trace(f"{station} {shift}")
    return hug.Page([Piece(f"{station} {shift}")])


@hug.page("/")
def workshop():
    return hug.column(
        hug.table(recent, key="left", columns=["label"]),
        # Keep this comment and the table identity.
        hug.table(recent, key="right", columns=["label"], filters=["shift"]),
    )
"""
ORDERED = INITIAL.replace(b'filters=["shift"]', b'filters=["station", "shift"]')


def exercise(browser, app, saved):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / MODULE
        source.write_bytes(saved)
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            page.set_viewport_size({"width": 1420, "height": 1480})
            station = "Station · Right"
            shift = "Shift · Right"
            apply = "Apply filters · Right"
            expect(button(page, station + " Bench")).to_be_enabled()
            expect(button(page, shift + " Day")).to_be_enabled()
            expect(button(page, apply)).to_be_disabled()
            expect(button(page, "Apply filters · Left")).to_have_count(0)
            baseline = ["import", "Bench Day", "Bench Day"]
            trace = root / "trace"
            left = page.get_by_role("group", name="Left Label Bench Day", exact=True)
            expect(left).to_be_attached()
            expect(
                page.get_by_role("group", name="Right Label Bench Day")
            ).to_be_attached()
            assert trace.read_text().splitlines() == baseline

            pick(page, station, "Lathe")
            pick(page, shift, "Night")
            expect(button(page, apply)).to_be_enabled()
            assert trace.read_text().splitlines() == baseline
            with exchange(page, "action", "read") as read:
                button(page, apply).click()
            assert read.value.request.post_data_json == {
                "action": "read",
                "id": "right",
                "filters": {"station": "Lathe", "shift": "Night"},
            }
            expect(left).to_be_attached()
            expect(
                page.get_by_role("group", name="Right Label Lathe Night")
            ).to_be_attached()
            expect(button(page, apply)).to_be_disabled()
        assert trace.read_text().splitlines() == [*baseline, "Lathe Night"]
        assert source.read_bytes() == saved


def trial(root, browser, studio, app):
    source = root / MODULE
    source.write_bytes(INITIAL)
    editor = [studio, "hug", "design", "--web", "--no-open", MODULE]

    with visit(browser, root, editor) as page:
        page.set_viewport_size({"width": 1580, "height": 1680})
        settings = button(page, "Table settings")
        expect(settings).to_have_count(2)
        settings.last.dispatch_event("click")
        size = page.get_by_role("textbox", name="Rows per page", exact=True)
        size.click()
        page.keyboard.press("Control+a")
        page.keyboard.type("1")
        expect(size).to_have_value("1")
        click(page, "Compare page sizes")
        expect(button(page, "Close page preview")).to_be_enabled()
        for number, count in [(1, 4), (2, 2), (3, 2)]:
            expect(page.get_by_text(f"Example {number}", exact=False)).to_have_count(
                count
            )
        click(page, "Close page preview")
        assert source.read_bytes() == INITIAL
        assert not (root / "trace").exists()

    def edit(page):
        page.set_viewport_size({"width": 1580, "height": 1680})
        expect(button(page, "Open page workshop · shelf.py")).to_be_enabled()
        buttons = button(page, "Filters")
        expect(buttons).to_have_count(2)
        buttons.last.dispatch_event("click")
        station = page.get_by_role("checkbox", name="Show station", exact=True)
        shift = page.get_by_role("checkbox", name="Show shift", exact=True)
        expect(shift).to_be_checked()
        assert "Placement 0.1 · right" in safe(page)
        return station

    with visit(browser, root, editor) as page:
        station = edit(page)
        expect(station).not_to_be_checked()
        station.dispatch_event("click")
        expect(station).to_be_checked()
        click(page, "Move station up")
        click(page, "Compare page sizes")
        expect(button(page, "Close page preview")).to_be_enabled()
        for name in ["Station · Right Bench", "Shift · Right Day"]:
            controls = button(page, name)
            expect(controls).to_have_count(2)
            for control in controls.all():
                expect(control).to_be_disabled()
        expect(button(page, "Station · Left Bench")).to_have_count(0)
        click(page, "Close page preview")
        expect(station).to_be_checked()
        with exchange(page, "op", "manage") as review:
            click(page, "Review Python")
        request = review.value.request.post_data_json
        assert request["mode"] == "review"
        assert request["operation"] == {
            "kind": "set_table_filters",
            "path": [1],
            "filters": ["station", "shift"],
        }
        result = review.value.json()["result"]
        assert 'filters=["station", "shift"]' in result["diff"]
        assert "Visitors" in str(result["review"])
        assert source.read_bytes() == INITIAL
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        assert source.read_bytes() == ORDERED
        click(page, "Undo")
        approve(page)
        expect(button(page, "Redo")).to_be_enabled()
        assert source.read_bytes() == INITIAL
        click(page, "Redo")
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        assert source.read_bytes() == ORDERED

    with visit(browser, root, editor) as page:
        station = edit(page)
        expect(station).to_be_checked()
        click(page, "Reset filters")
        expect(station).not_to_be_checked()
        with exchange(page, "op", "manage") as reset:
            click(page, "Review Python")
        assert reset.value.request.post_data_json["operation"]["filters"] == []
        assert "Remove filters" in str(reset.value.json()["result"]["review"])
        click(page, "Back")
        expect(station).not_to_be_checked()
    assert set(root.iterdir()) == {source}
    assert source.read_bytes() == ORDERED
    exercise(browser, app, source.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(
            Path(folder),
            browser,
            args.studio.resolve(),
            args.app_launcher.resolve(),
        )
    print("Passed ordered filter preview, review, undo, redo, reset and app reads.")
