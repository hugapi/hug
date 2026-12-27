"""Review display-only precision and search the independently installed app."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_gallery import MODULE, READER, SOURCE
from rehearse_visual import click, exchange, pick, safe

PARTS = (
    SOURCE.replace(b"units: int", b"units: float")
    .replace(b"12,", b"12.345,")
    .replace(b"6,", b"-1.005,")
    .replace(b"4,", b"0.0,")
)


def design(browser, root, launcher):
    layout = root / "hug.layout.toml"
    layout.write_bytes(b"# Fractional stock\n")
    command = [launcher, "hug", "design", "--web", "--no-open", MODULE]
    for saved in (False, True):
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1500, "height": 1580})
            expect(button(page, "Close canvas")).to_be_attached()
            click(page, "Stock Result")
            if not saved:
                click(page, "Table")
                click(page, "Hide shelf")
                page.get_by_role("switch", name="Search this page").dispatch_event(
                    "click"
                )
                pick(page, "Decimal places · units", "2")
            expect(button(page, "Decimal places · units 2")).to_be_attached()
            page.get_by_role("checkbox", name="Narrow", exact=True).dispatch_event(
                "click"
            )
            if saved:
                expect(button(page, "Decimal places · units Original")).to_be_attached()
                click(page, "Reset decimals")
                expect(button(page, "Decimal places · units 2")).to_be_attached()
                click(page, "Undo")
                expect(button(page, "Decimal places · units Original")).to_be_attached()
                continue
            pick(page, "Decimal places · units", "Original")
            with exchange(page, "op", "adaptive_layout") as reviewed:
                click(page, "Review changes")
            assert "decimals" in reviewed.value.json()["result"]["diff"]
            assert layout.read_bytes() == b"# Fractional stock\n"
            with exchange(page, "op", "adaptive_layout") as approved:
                click(page, "Save changes")
            assert approved.value.json()["result"]["saved"]
            assert layout.read_bytes().startswith(b"# Fractional stock\n")
            rules = tomllib.loads(layout.read_text())["visual"][MODULE]["results"][
                READER
            ]
            assert rules["shared"]["decimals"] == {"units": 2}
            assert rules["narrow"]["decimals"] == {}
            assert rules["shared"]["fields"] == ["label", "units"]
    assert not (root / "imports").exists()


def run(browser, root, launcher):
    with visit(browser, root, [launcher, "hug", "web", "--no-open", MODULE]) as page:
        page.set_viewport_size({"width": 1300, "height": 1240})
        table = page.get_by_role("table")

        def row(label, value):
            expect(
                table.get_by_role(
                    "row", name=f"Label, {label} Units, {value}", exact=True
                )
            ).to_be_attached()

        row("Hinge", "12.35")
        row("Clip", "-1.01")
        row("Bolt", "0.00")
        calls = []
        page.on(
            "request", lambda r: calls.append(r.method) if r.method == "POST" else None
        )
        enter(page, "Search this page", "12.345")
        expect(
            page.get_by_role("group", name="No matches on this page.")
        ).to_be_attached()
        enter(page, "Search this page", "12.35")
        row("Hinge", "12.35")
        page.set_viewport_size({"width": 390, "height": 1240})
        expect(
            page.get_by_role("group", name="No matches on this page.")
        ).to_be_attached()
        click(page, "Clear search")
        row("Hinge", "12.345")
        row("Clip", "-1.005")
        page.set_viewport_size({"width": 1300, "height": 1240})
        row("Hinge", "12.35")
        assert not calls
        assert "Cabinet" not in safe(page)
    assert (root / "imports").read_text() == "I"
    assert not (root / "written").exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        root = Path(tmp)
        (root / MODULE).write_bytes(PARTS)
        browser = playwright.chromium.launch()
        try:
            design(browser, root, args.launcher.resolve())
            run(browser, root, args.app_launcher.resolve())
            assert (root / MODULE).read_bytes() == PARTS
        finally:
            browser.close()
    print(
        "Verified precision, original values, local search, undo and resize without a read."
    )


if __name__ == "__main__":
    main()
